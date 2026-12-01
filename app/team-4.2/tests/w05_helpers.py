"""Dữ liệu nhỏ dùng chung cho test W05: kho luật một văn bản, thêm văn bản thứ hai."""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

from rag.legal.keys import document_key
from rag.legal.models import LegalDocument
from rag.legal.rawfiles import write_text
from rag.legal.service import LegalService
from rag.legal.snapshots import SnapshotManager
from rag.legal.store import LegalStore

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
KEY = document_key("Luật", "99/2024/QH15")
KEY2 = document_key("Luật", "98/2025/QH15")
LAW_TEXT = """Luật số: 99/2024/QH15
LUẬT
THỬ NGHIỆM
Điều 1. Phạm vi
Luật này quy định về thử nghiệm.
Điều 2. Đối tượng
Luật này áp dụng cho mọi tổ chức.
Điều 3. Hiệu lực thi hành
Luật này có hiệu lực thi hành từ ngày 01 tháng 8 năm 2024.
"""
LAW2_TEXT = LAW_TEXT.replace("99/2024/QH15", "98/2025/QH15").replace("THỬ NGHIỆM", "KIỂM CHỨNG") \
    .replace("năm 2024", "năm 2025")


def law_doc(key: str, number: str, title: str, issued: date, path: Path, checksum: str) -> LegalDocument:
    return LegalDocument(key, "1", title, "Luật", number, "Quốc hội", issued, None, None, None, False, str(path),
                         checksum, NOW)


def make_manager(legal_dir: Path) -> SnapshotManager:
    """Kho cũ một văn bản đã dựng ở legal_dir/catalog.sqlite -> SnapshotManager (bootstrap từ kho đó)."""
    path, checksum = write_text(legal_dir / "raw", KEY, LAW_TEXT)
    store = LegalStore(legal_dir / "catalog.sqlite")
    store.upsert_document(law_doc(KEY, "99/2024/QH15", "Luật thử nghiệm", date(2024, 1, 1), path, checksum))
    LegalService(store, now=lambda: NOW).build_all()
    return SnapshotManager(legal_dir)


def add_second_law(svc: LegalService) -> None:
    raw = svc.store.path.parents[2] / "raw"         # legal_dir/snapshots/<id>/catalog.sqlite -> legal_dir/raw
    path, checksum = write_text(raw, KEY2, LAW2_TEXT)
    svc.store.upsert_document(law_doc(KEY2, "98/2025/QH15", "Luật kiểm chứng", date(2025, 1, 1), path, checksum))


def doc_keys(mgr: SnapshotManager, snapshot_id: str | None = None) -> set[str]:
    return {d.document_key for d in mgr.store(snapshot_id).documents()}


# --- hợp đồng nhỏ cho test ảnh hưởng / soát lại -----------------------------------------

def cand(value: str, quote: str | None = None) -> list[dict]:
    return [{"value": value, "unit": "p0.d1", "quote": quote or value}]


def make_contract(cid: str, *, sign: date | None, term: str | None = None, indefinite: bool = False,
                  salary: str | None = None, results: list[dict] | None = None, release_id: str | None = None,
                  checked: bool = True, kind: str = "labor_contract"):
    """Contract đã lưu tối thiểu: dữ kiện ứng viên + kết quả Kiểm tra concept (đã lưu) nếu `checked`."""
    from rag.contracts.models import Contract
    candidates = {}
    if term:
        candidates["term"] = cand(term)
    candidates["labor_kind"] = cand("Hợp đồng lao động không xác định thời hạn" if indefinite
                                    else "Hợp đồng lao động xác định thời hạn")
    if salary:
        candidates["salary"] = cand(salary)
    c = Contract(cid, f"{cid}.txt", True, NOW, "Hợp đồng lao động", [], 0,
                 facts={"candidates": candidates, "document_kind": kind}, sign_date=sign)
    from rag.bridge.facts_map import fact_ops
    from rag.rules.loader import load_packs, packs_for_kind
    for op in fact_ops(c.facts, cid, at=NOW, ctx=load_packs(packs_for_kind(kind)).context):
        c.oplog.add(op)                     # như check_contract đã làm: rule chạy lại (rules_only) đọc dữ kiện từ oplog
    if checked:
        c.concept_check = {"checked_at": NOW.isoformat(), "facts_sig": "x", "user_facts": {},
                           "result": {"report": {"results": results or []}}}
        if release_id:
            c.concept_check["release_id"] = release_id
    return c


def result(concept: str, rule: str, status: str, **kw) -> dict:
    return {"concept_id": concept, "rule_id": rule, "status": status, "object": None, "finding": kw.get("finding", ""),
            "law_values": kw.get("law_values", {}), "facts_used": kw.get("facts_used", {}),
            "missing_facts": kw.get("missing_facts", []), "evidence": [], "reasons": []}


def hash_prepare_index(snapshots: SnapshotManager, dim: int = 64):
    """`W05Context.prepare_index` cho test: chỉ mục dense (HashEmbedder) đã dựng trên snapshot `sid`."""
    from rag.index.embedder import HashEmbedder
    from rag.temporal.index import VersionedIndex

    def prepare(sid: str):
        index = VersionedIndex(snapshots.store(sid), HashEmbedder(dim=dim), snapshot_id=sid)
        index.build()
        return index
    return prepare
