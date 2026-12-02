"""Đồng bộ đồ thị luật với snapshot kho luật đang công bố. Neo4j sập / cấu hình thiếu không làm hỏng kho:
hàm trả trạng thái, không ném lỗi kết nối ra ngoài."""
from __future__ import annotations

import logging
from pathlib import Path

from rag.legal.graph.build import LegalGraphBuild, build_legal_graph, graph_build_id, validate
from rag.legal.graph.fingerprint import graph_delta, graph_fingerprints, load_fingerprints, save_fingerprints
from rag.legal.graph.neo4j_store import GraphUnavailable, GraphPublicationBusy, LegalGraphStore, legal_graph_config_from_env

log = logging.getLogger(__name__)


def build_current(manager, snapshot_id: str | None = None) -> tuple[LegalGraphBuild, list[str]]:
    """(bản dựng từ snapshot đang công bố, lỗi kiểm tra). Không ghi gì."""
    snapshot_id = snapshot_id or manager.current().snapshot_id
    store = manager.store(snapshot_id)
    build = build_legal_graph(store, snapshot_id)
    return build, validate(build, store)


def open_store() -> LegalGraphStore | None:
    """Kho đồ thị theo biến môi trường; None khi LEGAL_GRAPH != "1"."""
    config = legal_graph_config_from_env()
    return LegalGraphStore(config) if config else None


def graph_status(manager, store: LegalGraphStore | None) -> dict:
    """So snapshot mà đồ thị đang phản ánh với snapshot kho đang công bố."""
    current = manager.current().snapshot_id
    out = {"store_snapshot": current, "graph_snapshot": None, "graph_build": None, "stale": True, "enabled": store is not None}
    if store is None:
        return out
    try:
        meta = store.current()
    except GraphUnavailable as e:
        return out | {"error": str(e)}
    if meta:
        out |= {"graph_snapshot": meta.get("snapshot_id"), "graph_build": meta.get("current_build"),
                "published_at": meta.get("published_at"),
                "stale": meta.get("current_build") != graph_build_id(current)}
    return out


def sync_legal_graph(manager, store: LegalGraphStore | None, *, release=None, base_snapshot_id: str | None = None,
                     fp_dir: Path | None = None) -> dict:
    """Dựng, kiểm tra và công bố đồ thị cho snapshot đang công bố. Trả {"status": ...}:
    disabled / up_to_date / published / invalid (kèm errors) / unavailable (kèm error). Khi `published` thêm
    `mode` ("delta" nếu có dấu vân tay của build cha `base_snapshot_id`, ngược lại "full"), `nodes_written`, `nodes_cloned`.
    Luôn dựng đầy đủ bằng Python; chỉ phần ghi vào Neo4j là delta. `fp_dir` mặc định `<legal_dir>/graph_fp`."""
    if store is None:
        return {"status": "disabled"}
    snapshot_id = release.legal_snapshot_id if release is not None else manager.current().snapshot_id
    try:
        meta = store.current()
        if meta and meta.get("current_build") == graph_build_id(snapshot_id):
            return {"status": "up_to_date", "snapshot_id": snapshot_id, "build_id": meta["current_build"]}
        build, errors = build_current(manager, snapshot_id)
        if errors:
            log.error("Đồ thị luật không hợp lệ, không công bố: %s", errors[:5])
            return {"status": "invalid", "snapshot_id": snapshot_id, "errors": errors, "report": build.report}
        if base_snapshot_id is None and meta:
            base_snapshot_id = meta.get("snapshot_id")        # CLI không biết bản cũ: lấy snapshot đồ thị đang phản ánh
        if fp_dir is None and getattr(manager, "legal_dir", None) is not None:
            fp_dir = Path(manager.legal_dir) / "graph_fp"
        fp = graph_fingerprints(build) if fp_dir is not None else None
        base_fp = None
        if fp is not None and base_snapshot_id and base_snapshot_id != snapshot_id:
            base_fp = load_fingerprints(fp_dir, graph_build_id(base_snapshot_id))
        if base_fp is not None:
            info = store.publish_delta(build, graph_build_id(base_snapshot_id), graph_delta(base_fp, fp))
            info = {"mode": info.pop("fallback", "delta")} | info
        else:
            store.publish(build)
            info = {"mode": "full", "nodes_written": len(getattr(build, "nodes", ())), "nodes_cloned": 0}
        if fp is not None:
            try:
                save_fingerprints(fp_dir, build.build_id, fp)
            except OSError as e:                      # chỉ mất tối ưu lần sau (sẽ ghi đầy đủ), không hỏng công bố
                log.warning("Không lưu được dấu vân tay đồ thị %s: %s", build.build_id, e)
        return {"status": "published", "snapshot_id": snapshot_id, "build_id": build.build_id, "report": build.report} | info
    except GraphPublicationBusy as e:
        return {"status": "busy", "snapshot_id": snapshot_id, "error": str(e)}
    except GraphUnavailable as e:
        log.warning("Đồ thị luật chưa cập nhật (snapshot %s): %s", snapshot_id, e)
        return {"status": "unavailable", "snapshot_id": snapshot_id, "error": str(e)}


__all__ = ["build_current", "graph_status", "open_store", "sync_legal_graph"]
