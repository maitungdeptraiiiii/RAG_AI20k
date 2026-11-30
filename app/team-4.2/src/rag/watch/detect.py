"""Bước 1 W05 (spec §5.1): theo dõi nguồn — tìm văn bản mới liên quan tới gói luật, tạo mục duyệt, không ghi vào kho.

- Danh sách theo dõi sinh từ gói (neo, nguồn giá trị, nguồn kỳ), không khai tay.
- `VbplSource` chạy `discover` trên BẢN SAO kho (`scratch`); `ReplaySource` phát lại văn bản đã tải (demo).
- Văn bản tải lỗi / text rỗng / không ra Điều nào -> `source_error` (lỗi nguồn, không phải thay đổi luật).
- Chống lặp theo (document_key, checksum): đã có mục (kể cả bị từ chối) thì không tạo lại."""
from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from rag.legal.discovery import DiscoveryReport, Seed, discover, load_seeds
from rag.legal.keys import document_key, provision_id
from rag.legal.models import AmendmentOperation, DocumentRelation, LegalDocument
from rag.legal.snapshots import SnapshotManager
from rag.legal.store import decode, encode
from rag.legal.structure import parse_structure
from rag.legal.upload.diff import diff_articles
from rag.rules.loader import load_packs, packs_root
from rag.watch.store import WorkflowStore

__all__ = ["DEFAULT_SEEDS", "DiscoveryReport", "Found", "ReplaySource", "Source", "VbplSource", "classify_found", "run_detection",
           "watch_keys"]


def _pack_ids(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir() if (p / "pack.yaml").is_file() and (p / "concepts.yaml").is_file())


# seeds của kho luật (cùng file `python -m rag.legal crawl` dùng): luật gốc kho đang giữ
from rag.legal.seeds_path import default_seeds_path  # noqa: E402

DEFAULT_SEEDS = default_seeds_path()            # LEGAL_SEEDS hoặc bản trong repo; None nếu không có
_DEFAULT = object()


def watch_keys(root: Path | None = None, *, seeds: Path | None | object = _DEFAULT) -> set[str]:
    """document_key cần theo dõi: luật gốc trong `seeds` (mặc định seeds.yaml của kho luật; None = bỏ qua) cộng mọi
    văn bản gói luật dùng: neo (`anchors[].pid`), `value_sources`, nguồn của kỳ giá trị luật."""
    root = packs_root() if root is None else Path(root)
    seeds = DEFAULT_SEEDS if seeds is _DEFAULT else seeds
    keys: set[str] = set()
    if seeds is not None and Path(seeds).is_file():
        keys.update(document_key(s.doc_type, s.doc_number) for s in load_seeds(Path(seeds)))
    for pid in _pack_ids(root):
        cat = load_packs([pid], root=root)
        for c in cat.concepts.values():
            keys.update(a["pid"].split("#", 1)[0] for a in c.anchors if a.get("pid"))
            keys.update(v["document_key"].split("#", 1)[0] for v in c.value_sources if v.get("document_key"))
            for r in c.rules:
                for value in (r.law or {}).values():
                    for period in (value.get("periods") or []) if isinstance(value, dict) else []:
                        if period.get("source"):          # nguồn kỳ có thể là pid (văn bản#điều)
                            keys.add(str(period["source"]).split("#", 1)[0])
    return keys


@dataclass(frozen=True)
class Found:
    document: LegalDocument
    relations: tuple[DocumentRelation, ...]


class Source(Protocol):
    def find(self, snapshots: SnapshotManager, keys: set[str]) -> tuple[list[Found], list[tuple[str, str]]]: ...


class VbplSource:
    """Tìm trên vbpl.vn bằng `discover` (seed = văn bản đang theo dõi có trong kho), chạy trên bản sao kho."""

    def __init__(self, client: Any, raw_dir: Path, max_depth: int = 1) -> None:
        self.client, self.raw_dir, self.max_depth = client, Path(raw_dir), max_depth

    def find(self, snapshots: SnapshotManager, keys: set[str]) -> tuple[list[Found], list[tuple[str, str]]]:
        present = {d.document_key: d for d in snapshots.store().documents()}
        seeds = [Seed(present[k].doc_type, present[k].doc_number) for k in sorted(keys) if k in present]
        with snapshots.scratch() as svc:
            report = discover(self.client, svc.store, seeds, self.raw_dir, max_depth=self.max_depth)
            found = []
            for key in dict.fromkeys(k for k, _, _ in report.added):
                doc = svc.store.document(key)
                if doc is None or key in present:
                    continue
                rels = tuple(r for r in svc.store.relations(key) if r.source_key == key)
                found.append(Found(doc, rels))
        errors = [(label, why) for label, why in report.rejected if why == "discovery.no_content"]
        return found, errors


class ReplaySource:
    """Phát lại văn bản đã tải: `{"documents": [{"legal_document": {...}, "relations": [...]}]}`."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def find(self, snapshots: SnapshotManager, keys: set[str]) -> tuple[list[Found], list[tuple[str, str]]]:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        out = []
        for entry in data.get("documents") or []:
            doc = decode(LegalDocument, entry["legal_document"])
            rels = tuple(decode(DocumentRelation, r) for r in entry.get("relations") or [])
            out.append(Found(doc, rels))
        return out, []


def _text_problem(doc: LegalDocument) -> tuple[str | None, str | None]:
    """(lý do lỗi nguồn hoặc None, text)."""
    path = Path(doc.raw_text_path)
    if not path.is_file():
        return f"Không thấy file text {path}", None
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != doc.raw_checksum:
        return "Checksum file text không khớp metadata", None
    text = raw.decode("utf-8")
    if not text.strip():
        return "Text tải về rỗng", text
    if not any(p.kind == "article" for p in parse_structure(text, doc.document_key)):
        return "Không đọc được Điều nào trong text (có thể trang lỗi hoặc định dạng lạ)", text
    return None, text


def _article_count(text: str, key: str) -> int:
    return sum(1 for p in parse_structure(text, key) if p.kind == "article")


def _addr(op: AmendmentOperation) -> str | None:
    if op.target is None or op.target_document_key is None:
        return op.target_document_key
    kind = "point" if op.target.point else "clause" if op.target.clause else "article"
    return provision_id(op.target_document_key, op.target, kind)


def _op_preview(snapshots: SnapshotManager, found: Found) -> list[dict]:
    with snapshots.scratch() as svc:
        svc.store.upsert_document(found.document)
        for r in found.relations:
            svc.store.add_relation(r)
        ops = svc.plan_operations(found.document.document_key)
        stored = [svc.store.operation(o.operation_id) or o for o in ops]
        conflicted: set[str] = set()            # thao tác nằm trong phiên bản bị `status.py` đánh xung đột
        for target in {o.target_document_key for o in stored if o.target_document_key}:
            if svc.store.document(target) is None:
                continue
            run = svc.build_law(target)
            for v in svc.store.versions(target, build_id=run.build_id):
                if v.verification_status == "conflicted":
                    conflicted.update(v.source_operations)
    return [{"operation_id": o.operation_id, "type": o.operation_type, "target": _addr(o),
             "conflicted": o.operation_id in conflicted,
             "target_document_key": o.target_document_key, "review_status": o.review_status,
             "reasons": list(o.status_reasons), "effective_from": o.effective_from.isoformat() if o.effective_from else None,
             "new_text": (o.new_text or "")[:600]} for o in stored]


def classify_found(found: Found, snapshots: SnapshotManager) -> tuple[str, dict]:
    doc = found.document
    problem, text = _text_problem(doc)
    if problem:
        return "source_error", {"document": encode(doc), "reason": problem}
    known = snapshots.store().document(doc.document_key)
    payload: dict = {"document": encode(doc), "relations": [encode(r) for r in found.relations]}
    if known is not None:
        old = Path(known.raw_text_path).read_text(encoding="utf-8")
        n_old, n_new = _article_count(old, doc.document_key), _article_count(text, doc.document_key)
        if n_new * 2 < n_old:                   # mất quá nửa số Điều: trang lỗi / cắt cụt, không phải luật đổi
            return "source_error", {"document": encode(doc),
                                    "reason": f"Bản tải lại chỉ có {n_new} Điều, bản trong kho có {n_old} Điều "
                                              "(có thể trang lỗi hoặc bị cắt)"}
        payload["text_changed"] = encode(diff_articles(old, text, doc.document_key))
        payload["op_preview"] = []
    else:
        payload["op_preview"] = _op_preview(snapshots, found)
    return "law_change", payload


def run_detection(store: WorkflowStore, snapshots: SnapshotManager, source: Source, *, mode: str,
                  watched: Iterable[str] | None = None) -> dict:
    t0 = time.monotonic()
    keys = set(watched) if watched is not None else watch_keys()
    run_id = store.start_run(mode)
    new_items, errors, duplicates = [], 0, 0
    try:
        found, fetch_errors = source.find(snapshots, keys)
        for label, why in fetch_errors:
            it = store.create("source_error", "open", f"Lỗi tải: {label}", {"reason": why, "label": label},
                              actor="system", dedupe_key=f"fetch:{label}:{why}")
            errors += 1
            if it is not None:
                new_items.append(it.item_id)
        for f in found:
            kind, payload = classify_found(f, snapshots)
            payload["watched_targets"] = sorted({r.target_key for r in f.relations} & keys
                                                | ({f.document.document_key} & keys))
            title = f.document.title or f.document.document_key
            state = "open" if kind == "source_error" else "detected"
            it = store.create(kind, state, title, payload, actor="system",
                              dedupe_key=f"{kind}:{f.document.document_key}:{f.document.raw_checksum}")
            errors += kind == "source_error"
            if it is not None:
                new_items.append(it.item_id)
            else:
                duplicates += 1                     # đã có mục cùng (văn bản, checksum): không tạo lại
        store.finish_run(run_id, checked=len(found), new=len(new_items), errors=errors)
        store.record_metric("watch.duplicates", duplicates, {"mode": mode, "run": run_id})
    except Exception as exc:
        store.finish_run(run_id, checked=0, new=len(new_items), errors=errors + 1, error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        store.record_metric("watch.latency_s", time.monotonic() - t0, {"mode": mode})
    return {"run_id": run_id, "new_items": new_items, "errors": errors}
