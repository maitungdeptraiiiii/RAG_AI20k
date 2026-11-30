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
