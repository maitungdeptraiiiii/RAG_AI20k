"""Điền `legal/vector-v2` (vector khóa theo nội dung) từ cache embedding, ước lượng chi phí.

    python -m rag.index.vector_v2 migrate [--snapshot ID] [--dry-run]

Mặc định lấy snapshot của bản phát hành hiện hành (không có release: CURRENT). `--dry-run` chỉ đếm khóa còn thiếu, không
gọi embedder, không đọc khóa API, không tạo thư mục. Không dry-run: `VersionedIndex.build()` (embedding cache trả vector,
chỉ phần chưa có trong cache mới gọi API) rồi kiểm manifest. Không bao giờ xóa `legal/vector` cũ."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from rag.index.content_key import content_key


class _KeyOnlyEmbedder:
    """Chỉ đủ để tính khóa nội dung (model_id, dim); không embed được (dùng cho --dry-run, không cần khóa API)."""

    def __init__(self, model_id: str, dim: int) -> None:
        self.model_id, self.dim = model_id, dim

    def embed(self, texts):  # pragma: no cover - không được gọi
        raise RuntimeError("Chế độ --dry-run không được gọi embedder")


def estimate_cost(old_index, new_index) -> dict:
    """So hai chỉ mục (cùng kho vector): bao nhiêu khóa nội dung của `new_index` phải embed mới, bao nhiêu dùng lại."""
    old_keys = set(old_index._state.by_key)
    new_keys = set(new_index._state.by_key)
    reused = len(new_keys & old_keys)
    new = len(new_keys - old_keys)
    chunks_new = sum(len(ids) for k, ids in new_index._state.by_key.items() if k not in old_keys)
    return {"chunks_new": chunks_new, "keys_new": new, "keys_reused": reused,
            "reuse_ratio": (reused / len(new_keys)) if new_keys else 1.0}


def migrate(store, embedder, *, dense: Any = None, dry_run: bool = False, snapshot_id: str | None = None) -> dict:
    """`dense=None` chỉ hợp lệ với dry-run (kho vector chưa có: coi như thiếu hết). Trả báo cáo số liệu + `errors`."""
    from rag.temporal.index import VersionedIndex

    index = VersionedIndex(store, embedder if dense is None else None, dense=dense, snapshot_id=snapshot_id)
    if not dry_run:
        if dense is None:
            raise ValueError("migrate cần kho vector (dense) khi không phải --dry-run")
        index.build()
        from rag.index.manifest import build_manifest, default_chunker, verify_manifest
        errors = verify_manifest(build_manifest(index, snapshot_id or "", parent=None, chunker=default_chunker()), index)
        rows = list(index.rows.values())
        keys = {k for k in index._state.by_key}
        return {"chunks": len(rows), "keys": len(keys), "keys_present": len(keys), "keys_missing": 0,
                "errors": errors, "dry_run": False}
    _, _, _, rows = index.collect()
    key_of = (dense.key_fn if dense is not None and dense.key_fn is not None
              else (lambda c: content_key(embedder, c.index_text)))
    keys = sorted({key_of(r) for r in rows})
    present = dense.keys_present(keys) if dense is not None else set()
    return {"chunks": len(rows), "keys": len(keys), "keys_present": len(present), "keys_missing": len(keys) - len(present),
            "errors": [], "dry_run": True}


def _settings():
    from rag.config import Settings

    return Settings.load()


def _open_store(settings, snapshot: str | None):
    """(kho, snapshot_id) của `--snapshot`, hoặc của bản phát hành hiện hành (không có thì CURRENT). Không tạo release."""
    from rag.legal.snapshots import SnapshotManager

    legal = Path(settings.data_dir) / "legal"
    snaps = SnapshotManager(legal)
    sid = snapshot
    if sid is None:
        w05 = Path(settings.data_dir) / "w05"
        if (w05 / "RELEASE").exists():
            from rag.watch.releases import ReleaseManager
            from rag.watch.store import WorkflowStore

            sid = ReleaseManager(w05, snaps, WorkflowStore(w05 / "workflow.sqlite")).current().legal_snapshot_id
        else:
            sid = snaps.current().snapshot_id
    return snaps.store(sid), sid


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # console Windows mặc định cp1252, không in được tiếng Việt
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m rag.index.vector_v2")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("migrate", help="điền legal/vector-v2 từ cache embedding")
    m.add_argument("--snapshot", help="snapshot_id (mặc định: bản phát hành hiện hành)")
    m.add_argument("--dry-run", action="store_true", help="chỉ đếm khóa thiếu, không gọi embedder")
    args = ap.parse_args(argv)

    settings = _settings()
    store, sid = _open_store(settings, args.snapshot)
    from rag.temporal import wiring

    vdir = wiring.legal_vector_dir(settings)
    if args.dry_run:
        emb = _KeyOnlyEmbedder(settings.embed_model, settings.embed_dim)
        dense = None
        if vdir.exists():
            from rag.index.vector_index import VectorIndex

            dense = VectorIndex.open_qdrant(vdir, emb, key_fn=lambda c: content_key(emb, c.index_text))
        rep = migrate(store, emb, dense=dense, dry_run=True, snapshot_id=sid)
    else:
        emb = wiring.legal_embedder(settings)
        rep = migrate(store, emb, dense=wiring.open_legal_dense(settings), snapshot_id=sid)
    print(f"Snapshot {sid}{' (dry-run)' if rep['dry_run'] else ''}")
    print(f"  chunk: {rep['chunks']}")
    print(f"  khóa nội dung duy nhất: {rep['keys']}")
    print(f"  khóa đã có trong vector-v2: {rep['keys_present']}")
    print(f"  khóa cần embed: {rep['keys_missing']}"
          + (" (tối đa; cache embedding có thể đã phủ một phần)" if rep["dry_run"] else ""))
    for e in rep["errors"]:
        print(f"  LỖI manifest: {e}", file=sys.stderr)
    return 1 if rep["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
