"""Bối cảnh W05 đủ chuỗi cho test: kho luật có NĐ 74/2024 (text thật), bản phát hành nền thiếu kỳ 2026-01-01 của lương
vùng, nguồn phát lại NĐ 293/2025 (text thật, thay thế 74/2024), hợp đồng lao động mẫu, LLM giả theo payload."""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timezone
from pathlib import Path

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
from rag.rules.loader import PACKS_ROOT, load_packs
from rag.watch import W05Context
from rag.watch.gates import GateConfig, Probe
from rag.watch.pack_change import remove_period
from rag.watch.releases import ReleaseManager
from rag.watch.store import WorkflowStore

FIX = Path(__file__).parent / "fixtures" / "w05"
NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
K74, K293 = document_key("Nghị định", "74/2024/NĐ-CP"), document_key("Nghị định", "293/2025/NĐ-CP")
GOLD = {"I": 5310000, "II": 4730000, "III": 4140000, "IV": 3700000}
QUOTES = {k: f"Vùng {k}\n{v:,}".replace(",", ".") for k, v in GOLD.items()}
RULE_KEY = "wage.minimum_regional/r1"
PROBES = [Probe("luong-2026", "mức lương tối thiểu tháng vùng I", date(2026, 3, 1), f"{K293}#d3", (K293,)),
          Probe("luong-2025", "mức lương tối thiểu tháng vùng I", date(2025, 6, 1), f"{K74}#d3", (K74,))]


def decree(key: str, number: str, path: Path, checksum: str, issued: date, eff: date) -> LegalDocument:
    title = f"Nghị định số {number} Quy định mức lương tối thiểu đối với người lao động làm việc theo hợp đồng lao động"
    return LegalDocument(key, "1", title, "Nghị định", number, "Chính phủ", issued, eff, None, None, False, str(path),
                         checksum, NOW)


def contract_text(salary: str, sign: date, months: int) -> str:
    return ("HỢP ĐỒNG LAO ĐỘNG\n"
            f"Điều 1. Thời hạn hợp đồng: {months} tháng kể từ ngày {sign.day:02d} tháng {sign.month:02d} năm {sign.year}.\n"
            f"Điều 2. Mức lương chính: {salary}.\n")


def labor_contract(cid: str, salary: str, sign: date, months: int, region: str | None = "I") -> Contract:
    text = contract_text(salary, sign, months)
    pages = [PageText(1, text)]
    doc = parse_contract(pages)
    units = to_contract_units(doc)
    u_term = next(u.uid for u in units if "Thời hạn" in u.text)
    u_sal = next(u.uid for u in units if "Mức lương" in u.text)
    facts = {"candidates": {
        "term": [{"value": f"{months} tháng", "unit": u_term, "quote": f"{months} tháng"}],
        "labor_kind": [{"value": "Hợp đồng lao động xác định thời hạn", "unit": u_term, "quote": "Thời hạn hợp đồng"}],
        "salary": [{"value": salary, "unit": u_sal, "quote": salary}]}, "document_kind": "labor_contract"}
    c = Contract(cid, f"{cid}.txt", True, NOW, text, list(units), len(units), facts=facts, sign_date=sign,
                 page_texts=list(pages), doc=doc, file_checksum=cid)
    for op in fact_ops(c.facts, cid, at=NOW, ctx=load_packs(["labor"]).context):
        c.oplog.add(op)
    return c


class ChainLLM:
    """LLM giả: đề xuất kỳ lương vùng (đúng bảng NĐ 293), dàn ý, nháp, trích dữ kiện phụ lục, gán khái niệm (rỗng)."""

    def __init__(self) -> None:
        self.new_salary = "5.400.000 đồng/tháng"
        self.calls: list[list[str]] = []

    def complete(self, system, user):
        p = json.loads(user)
        self.calls.append(sorted(p))
        if "keys" in p and "current" in p:
            return json.dumps({"valid_from": "2026-01-01", "values": GOLD, "quotes": QUOTES}, ensure_ascii=False)
        if "fields_wanted" in p:
            for u in p["units"]:
                if "đồng/tháng" in u["text"] and "Sửa đổi" in u["text"]:
                    return json.dumps({"fields": {"salary": {"value": self.new_salary, "unit": u["uid"],
                                                             "quote": u["text"].strip()}}}, ensure_ascii=False)
            return json.dumps({"fields": {}})
        if "outline" in p and "brief" in p:
            return json.dumps({"title": "PHỤ LỤC HỢP ĐỒNG LAO ĐỘNG SỐ 01", "articles": [
                {"text": f"Sửa đổi Điều 2 Hợp đồng lao động như sau: Mức lương chính: {self.new_salary}.",
                 "citations": [{"kind": "contract", "ref": "Điều 2", "quote": "Mức lương chính: 5.000.000 đồng/tháng"},
                               {"kind": "law", "ref": "Nghị định 293/2025/NĐ-CP", "quote": "Vùng I\n5.310.000"}]}]},
                ensure_ascii=False)
        if "brief" in p:
            return json.dumps({"items": [{"clause_ref": "Điều 2", "change": "Nâng lương chính lên tối thiểu vùng I",
                                          "rule_key": RULE_KEY}]}, ensure_ascii=False)
        return json.dumps({"items": []})


def build_chain(tmp_path: Path, *, after_release=True) -> W05Context:
    legal = tmp_path / "legal"
    p74, c74 = write_text(legal / "raw", K74, (FIX / "nd74.txt").read_text(encoding="utf-8"))
    store = LegalStore(legal / "catalog.sqlite")
    store.upsert_document(decree(K74, "74/2024/NĐ-CP", p74, c74, date(2024, 6, 30), date(2024, 7, 1)))
    LegalService(store, now=lambda: NOW).build_all()
    mgr = SnapshotManager(legal)
    p293, c293 = write_text(legal / "raw", K293, (FIX / "nd293.txt").read_text(encoding="utf-8"))
    d293 = decree(K293, "293/2025/NĐ-CP", p293, c293, date(2025, 11, 10), date(2026, 1, 1))
    rel = DocumentRelation(K293, K74, "THAY_THE", "hết hiệu lực: Nghị định số 74/2024/NĐ-CP", "confirmed")
    replay = tmp_path / "replay.json"
    replay.write_text(json.dumps({"documents": [{"legal_document": encode(d293), "relations": [encode(rel)]}]},
                                 ensure_ascii=False), encoding="utf-8")
    base_packs = tmp_path / "base-packs"
    shutil.copytree(PACKS_ROOT, base_packs, ignore=shutil.ignore_patterns("__pycache__"))
    remove_period(base_packs, "labor", "wage.minimum_regional", "r1", "min_wage", "2026-01-01")
    w05 = tmp_path / "w05"
    ws = WorkflowStore(w05 / "workflow.sqlite")
    contracts = ContractStore(tmp_path / "contracts")
    llm = ChainLLM()
    ctx = W05Context(ws, mgr, ReleaseManager(w05, mgr, ws, default_packs=base_packs), w05,
                     GateConfig("t", "network", 3, 2), PROBES, llm_factory=lambda: llm, contracts=lambda: contracts)
    ctx.llm = llm
    ctx.replay = replay
    ctx.releases.activate()
    if after_release:
        from rag.watch import after_release as hook
        ctx.on_published = lambda old, new: hook(ctx, old, new)
    _seed_contracts(ctx)
    return ctx


def _seed_contracts(ctx: W05Context) -> None:
    """Hợp đồng đã soát trên bản phát hành nền (rules_only tại ngày ký, không LLM)."""
    from rag.bridge.check import check_contract, report_json
    import copy
    specs = [("demo-low", "5.000.000 đồng/tháng", date(2025, 6, 1), 36, "I"),
             ("demo-high", "6.000.000 đồng/tháng", date(2025, 6, 1), 36, "I"),
             ("demo-expired", "5.000.000 đồng/tháng", date(2024, 1, 1), 12, "I"),
             ("demo-noregion", "5.000.000 đồng/tháng", date(2025, 6, 1), 36, None)]
    for cid, salary, sign, months, region in specs:
        c = labor_contract(cid, salary, sign, months)
        user = {"wage_region": region} if region else {}
        rep = report_json(check_contract(None, copy.deepcopy(c), at=NOW, rules_only=True, day=sign, user_facts=user,
                                         document_kind="labor_contract"))
        c.concept_check = {"checked_at": NOW.isoformat(), "facts_sig": "x", "user_facts": user,
                           "result": {"report": rep}, "release_id": ctx.releases.current().release_id}
        ctx.contracts().add(c, original=c.text.encode(), suffix=".txt")
