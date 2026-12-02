"""Dựng môi trường demo W05 (spec §10) từ kho luật thật: bản nền KHÔNG có NĐ 293/2025 (văn bản, quan hệ, thao tác) +
bộ gói KHÔNG có kỳ lương vùng 2026-01-01; nguồn phát lại trả lại đúng NĐ 293/2025 đã tải, nên đề xuất gói của LLM có
đáp án thật (kỳ đang có trong concepts.yaml của repo). Kèm 2 văn bản GIẢ LẬP ghi rõ "DEMO" cho kịch bản xung đột và
6 hợp đồng lao động mẫu đã soát trên bản nền. Không ghi gì vào kho thật."""
from __future__ import annotations

import copy
import json
import shutil
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from rag.bridge.check import check_contract, report_json
from rag.bridge.facts_map import fact_ops
from rag.contracts.doc import PageText
from rag.contracts.models import Contract
from rag.contracts.store import ContractStore
from rag.contracts.structure import parse_contract, to_contract_units
from rag.legal.keys import document_key
from rag.legal.models import DocumentRelation, LegalDocument
from rag.legal.rawfiles import write_text
from rag.legal.service import LegalService
from rag.legal.snapshots import SnapshotManager
from rag.legal.store import LegalStore, encode
from rag.rules.loader import PACKS_ROOT, load_packs, packs_root_override
from rag.watch.pack_change import remove_period
from rag.watch.releases import ReleaseManager
from rag.watch.store import WorkflowStore

REMOVED = document_key("Nghị định", "293/2025/NĐ-CP")
PERIOD = ("labor", "wage.minimum_regional", "r1", "min_wage", "2026-01-01")
NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
# (mã, lương, ngày ký, số tháng | None = không xác định thời hạn, vùng lương | None)
CONTRACTS = {
    "demo-low": ("5.000.000 đồng/tháng", date(2025, 6, 1), 36, "I"),
    "demo-high": ("6.000.000 đồng/tháng", date(2025, 6, 1), 36, "I"),
    "demo-expired": ("5.000.000 đồng/tháng", date(2024, 1, 1), 12, "I"),
    "demo-noregion": ("5.000.000 đồng/tháng", date(2025, 6, 1), 36, None),
    "demo-indefinite": ("5.000.000 đồng/tháng", date(2025, 3, 1), None, "I"),
    "demo-labor-6m": ("5.000.000 đồng/tháng", date(2025, 10, 1), 6, "I"),
}


def contract_text(salary: str, sign: date, months: int | None) -> str:
    term = (f"Hợp đồng lao động xác định thời hạn {months} tháng kể từ ngày {sign.day:02d} tháng {sign.month:02d} "
            f"năm {sign.year}." if months else
            f"Hợp đồng lao động không xác định thời hạn kể từ ngày {sign.day:02d} tháng {sign.month:02d} năm {sign.year}.")
    return ("HỢP ĐỒNG LAO ĐỘNG (MẪU DEMO)\n"
            f"Điều 1. Thời hạn hợp đồng: {term}\n"
            f"Điều 2. Mức lương chính: {salary}.\n")


def labor_contract(cid: str, salary: str, sign: date, months: int | None) -> Contract:
    """Hợp đồng lao động mẫu có dữ kiện (như bước trích đã chạy) và thao tác dữ kiện trong oplog."""
    text = contract_text(salary, sign, months)
    pages = [PageText(1, text)]
    doc = parse_contract(pages)
    units = to_contract_units(doc)
    u_term = next(u.uid for u in units if "Thời hạn" in u.text)
    u_sal = next(u.uid for u in units if "Mức lương" in u.text)
    kind = "Hợp đồng lao động xác định thời hạn" if months else "Hợp đồng lao động không xác định thời hạn"
    cands = {"labor_kind": [{"value": kind, "unit": u_term, "quote": kind}],
             "salary": [{"value": salary, "unit": u_sal, "quote": salary}]}
    if months:
        cands["term"] = [{"value": f"{months} tháng", "unit": u_term, "quote": f"{months} tháng"}]
    c = Contract(cid, f"{cid}.txt", True, NOW, text, list(units), len(units),
                 facts={"candidates": cands, "document_kind": "labor_contract"}, sign_date=sign,
                 page_texts=list(pages), doc=doc, file_checksum=cid)
    for op in fact_ops(c.facts, cid, at=NOW, ctx=load_packs(["labor"]).context):
        c.oplog.add(op)
    return c


def _strip(catalog: Path, key: str) -> dict:
    """Gỡ văn bản `key` (cùng quan hệ do nó tạo, thao tác của nó, mục duyệt của các thao tác đó) khỏi kho sqlite;
    trả bản ghi phát lại {legal_document, relations}."""
    conn = sqlite3.connect(catalog)
    try:
        with conn:
            row = conn.execute("SELECT payload FROM documents WHERE document_key=?", (key,)).fetchone()
            if row is None:
                raise KeyError(key)
            rels = [json.loads(r[0]) for r in conn.execute("SELECT payload FROM relations WHERE source_key=?", (key,))]
            ops = [r[0] for r in conn.execute("SELECT operation_id FROM operations WHERE source_key=?", (key,))]
            # thế giới TRƯỚC văn bản `key`: văn bản nó thay thế / bãi bỏ còn hiệu lực (vbpl hôm nay ghi "hết hiệu lực" vì
            # chính `key`); phát lại `key` mang lại quan hệ + thao tác bãi bỏ, nên hiệu lực mới được dựng đúng sau đó
            for rel in rels:
                if rel.get("relation") not in ("THAY_THE", "BAI_BO"):
                    continue
                got = conn.execute("SELECT payload FROM documents WHERE document_key=?", (rel["target_key"],)).fetchone()
                if got is not None:
                    target = {**json.loads(got[0]), "vbpl_effective_to": None, "eff_status": "Còn hiệu lực"}
                    conn.execute("UPDATE documents SET payload=? WHERE document_key=?",
                                 (json.dumps(target, ensure_ascii=False), rel["target_key"]))
            conn.execute("DELETE FROM documents WHERE document_key=?", (key,))
            conn.execute("DELETE FROM relations WHERE source_key=? OR target_key=?", (key, key))
            conn.execute("DELETE FROM operations WHERE source_key=?", (key,))
            for op in ops:
                conn.execute("DELETE FROM review_items WHERE operation_id=?", (op,))
            conn.execute("DELETE FROM versions WHERE document_key=?", (key,))
            conn.execute("DELETE FROM builds WHERE document_key=?", (key,))
    finally:
        conn.close()
    return {"legal_document": json.loads(row[0]), "relations": rels}


_DEMO_TEXT = """NGHỊ ĐỊNH
Số: {num}/2026/NĐ-CP
(VĂN BẢN GIẢ LẬP DÙNG CHO DEMO — KHÔNG PHẢI VĂN BẢN THẬT)
SỬA ĐỔI NGHỊ ĐỊNH SỐ 293/2025/NĐ-CP
Điều 1. Sửa đổi, bổ sung một số điều của Nghị định số 293/2025/NĐ-CP
1. Sửa đổi khoản 2 Điều 3 như sau:
“2. Danh mục địa bàn vùng I, vùng II, vùng III, vùng IV được quy định tại {appendix} ban hành kèm theo Nghị định này.”
Điều 2. Hiệu lực thi hành
Nghị định này có hiệu lực thi hành từ ngày 01 tháng 7 năm 2027.
"""


def _conflict_docs(raw: Path) -> list[dict]:
    """Hai văn bản GIẢ LẬP cùng sửa khoản 2 Điều 3 NĐ 293/2025, cùng ngày hiệu lực, khác nội dung."""
    out = []
    for num, appendix in ((998, "Phụ lục I"), (999, "Phụ lục II")):
        key = document_key("Nghị định", f"{num}/2026/NĐ-CP")
        path, checksum = write_text(raw, key, _DEMO_TEXT.format(num=num, appendix=appendix))
        doc = LegalDocument(key, f"demo-{num}", f"Nghị định số {num}/2026/NĐ-CP sửa đổi Nghị định số 293/2025/NĐ-CP "
                            "(DEMO — văn bản giả lập)", "Nghị định", f"{num}/2026/NĐ-CP", "Chính phủ",
                            date(2026, 12, 1), date(2027, 7, 1), None, None, False, str(path), checksum, NOW,
                            discovered_via="demo")
        out.append({"legal_document": encode(doc), "relations": [encode(DocumentRelation(
            key, REMOVED, "SUA_DOI_BO_SUNG", "Sửa đổi Nghị định số 293/2025/NĐ-CP (DEMO)", "confirmed"))]})
    return out


def build_demo(legal_src: Path, out: Path, *, default_packs: Path = PACKS_ROOT) -> dict:
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} đã có dữ liệu — chọn thư mục khác hoặc xóa trước")
    legal, w05 = out / "legal", out / "w05"
    legal.mkdir(parents=True)
    src = SnapshotManager(Path(legal_src)).current()
    s, d = sqlite3.connect(src.catalog_path), sqlite3.connect(legal / "catalog.sqlite")
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()
    replay = _strip(legal / "catalog.sqlite", REMOVED)
    LegalService(LegalStore(legal / "catalog.sqlite"), now=lambda: NOW).build_all()
    mgr = SnapshotManager(legal)                       # bootstrap snapshot từ kho đã gỡ
    w05.mkdir(parents=True)
    (w05 / "replay.json").write_text(json.dumps({"documents": [replay]}, ensure_ascii=False, indent=1), encoding="utf-8")
    (w05 / "replay-conflict.json").write_text(json.dumps({"documents": _conflict_docs(legal / "raw")},
                                                         ensure_ascii=False, indent=1), encoding="utf-8")
    base = out / "base-packs"
    shutil.copytree(default_packs, base, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    remove_period(base, *PERIOD)
    ws = WorkflowStore(w05 / "workflow.sqlite")
    rel = ReleaseManager(w05, mgr, ws, default_packs=base).current()
    store = ContractStore(out / "contracts")
    with packs_root_override(w05 / "packs" / rel.pack_set_id):
        for cid, (salary, sign, months, region) in CONTRACTS.items():
            c = labor_contract(cid, salary, sign, months)
            user = {"wage_region": region} if region else {}
            rep = report_json(check_contract(None, copy.deepcopy(c), at=NOW, rules_only=True, day=sign,
                                             user_facts=user, document_kind="labor_contract"))
            c.concept_check = {"checked_at": NOW.isoformat(), "facts_sig": _facts_sig(c), "user_facts": user,
                               "result": {"report": rep}, "release_id": rel.release_id}
            store.add(c, original=c.text.encode("utf-8"), suffix=".txt")
    env = [f"W05_ENABLED=1", f"W05_DIR={w05}", f"W05_LEGAL_DIR={legal}", f"W05_CONTRACTS_DIR={out / 'contracts'}"]
    return {"legal_snapshot": mgr.current().snapshot_id, "removed": REMOVED, "release": rel.release_id,
            "contracts": list(CONTRACTS), "env": env}


def _facts_sig(c: Contract) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(c.facts, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


__all__ = ["CONTRACTS", "REMOVED", "build_demo", "contract_text", "labor_contract"]
