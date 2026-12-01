"""Bước 3 W05 (spec §5.3): luật đổi -> rule bị chạm -> hợp đồng còn hiệu lực có kết quả trên rule đó. Không gọi LLM.

Khớp hai đường: `anchor` (pid bị đổi và pid neo cùng nhánh Điều/khoản/điểm) và `value_source` (văn bản bị đổi / văn bản
mới nằm trong `value_sources` hoặc nguồn kỳ của giá trị luật)."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import date

from dateutil.relativedelta import relativedelta

from rag.bridge.facts_map import contract_facts
from rag.contracts.models import Contract, family_id, version_of
from rag.legal.builder import applicable, op_base, touches as unit_touches
from rag.legal.keys import parse_provision_id
from rag.legal.models import AmendmentOperation, ProvisionVersion
from rag.legal.store import LegalStore
from rag.rules.loader import load_packs, packs_for_kind
from rag.rules.model import Catalog
from rag.watch import W05Context
from rag.watch.diffs import differing_provisions
from rag.watch.releases import Release
from rag.watch.store import Item


@dataclass(frozen=True)
class Change:
    document_key: str            # văn bản bị đổi
    pid: str | None              # điều khoản bị đổi; None = cả văn bản (thay thế / hết hiệu lực)
    kind: str                    # loại thao tác hoặc quan hệ
    effective_from: date | None
    source_key: str              # văn bản gây ra thay đổi


@dataclass(frozen=True)
class Touch:
    concept_id: str
    rule_id: str
    via: str                     # "anchor" | "value_source"
    change: Change
    law_value: str | None

    @property
    def rule_key(self) -> str:
        return f"{self.concept_id}/{self.rule_id}"

    def to_json(self) -> dict:
        ch = asdict(self.change)
        ch["effective_from"] = self.change.effective_from.isoformat() if self.change.effective_from else None
        return {"rule_key": self.rule_key, "concept_id": self.concept_id, "rule_id": self.rule_id, "via": self.via,
                "law_value": self.law_value, "change": ch}


def changes_between(old: LegalStore, new: LegalStore) -> list[Change]:
    """Mỗi điều khoản của văn bản đã có mà text tại một ngày nào đó khác đi là một thay đổi, cộng quan hệ thay thế /
    bãi bỏ của văn bản mới. Điều khoản của chính văn bản mới không tính: ảnh hưởng đi qua luật đích và quan hệ."""
    ops = {o.operation_id: o for o in new.operations()}
    old_docs = {d.document_key for d in old.documents()}
    out: list[Change] = []
    for key, pid, before, after in differing_provisions(old, new):
        changed = _changed_on(before, after) if key in old_docs else None
        if changed is None:
            continue
        day, introduced = changed
        found = introduced.source_operations if introduced else ()
        op = next((ops[i] for i in found if i in ops), None)
        if op is None and not _in_force(after, day):
            op = _ending_op(ops.values(), key, pid, day)
        out.append(Change(key, pid, op.operation_type if op else "TEXT_CHANGED", day,
                          op.source_document_key if op else key))
    for d in new.documents():
        if d.document_key in old_docs:
            continue
        for r in new.relations(d.document_key):
            if r.source_key == d.document_key and r.relation in ("THAY_THE", "BAI_BO"):
                out.append(Change(r.target_key, None, r.relation, d.vbpl_effective_from, d.document_key))
    return out


def _ending_op(ops: Iterable[AmendmentOperation], key: str, pid: str, day: date) -> AmendmentOperation | None:
    """Thao tác bãi bỏ làm điều khoản hết text từ `day`: không phiên bản nào ghi nó trong `source_operations`."""
    for o in ops:
        if o.target_document_key != key or o.effective_from != day or not applicable(o):
            continue
        base = op_base(o)
        if o.operation_type == "REPEAL_DOCUMENT" or (o.operation_type.startswith("DELETE_") and base is not None
                                                     and unit_touches(base, pid)):
            return o
    return None


def _in_force(versions: Sequence[ProvisionVersion], day: date) -> list[ProvisionVersion]:
    return [v for v in versions if v.valid_from <= day and (v.valid_to is None or v.valid_to > day)]


def _changed_on(before: Sequence[ProvisionVersion],
                after: Sequence[ProvisionVersion]) -> tuple[date, ProvisionVersion | None] | None:
    """(ngày đầu tiên text đang hiệu lực khác nhau, phiên bản mới bắt đầu đúng ngày đó hoặc None). Phiên bản mới chỉ bị
    cắt / kéo dài không mang nguyên nhân: thao tác ghi trên nó là của lần sửa trước.
    None: text mọi ngày như nhau (chỉ tách / gộp khoảng)."""
    days = {d for v in (*before, *after) for d in (v.valid_from, v.valid_to) if d is not None}
    for day in sorted(days):
        now = _in_force(after, day)
        if sorted(v.text for v in _in_force(before, day)) != sorted(v.text for v in now):
            return day, next((v for v in now if v.valid_from == day), None)
    return None


def _path(pid: str) -> tuple[str, tuple[str, ...]]:
    key, addr, _ = parse_provision_id(pid)
    parts = tuple(x for x in (addr.article, addr.clause, addr.point) if x is not None)
    return key, parts


def pid_related(a: str, b: str) -> bool:
    """Cùng văn bản và địa chỉ này là tiền tố của địa chỉ kia (Điều > khoản > điểm)."""
    ka, pa = _path(a)
    kb, pb = _path(b)
    if ka != kb:
        return False
    n = min(len(pa), len(pb))
    return pa[:n] == pb[:n]


def _base(key: str) -> str:
    return str(key).split("#", 1)[0]


def touched_rules(changes: Sequence[Change], catalog: Catalog) -> list[Touch]:
    out: list[Touch] = []
    for c in catalog.concepts.values():
        anchors = [a["pid"] for a in c.anchors if a.get("pid")]
        concept_sources = {_base(v["document_key"]) for v in c.value_sources if v.get("document_key")}
        for r in c.rules:
            period_sources = {name: {_base(p["source"]) for p in (v.get("periods") or []) if p.get("source")}
                              for name, v in (r.law or {}).items() if isinstance(v, dict)}
            for ch in changes:
                docs = {ch.document_key, ch.source_key}
                via, law_value = None, None
                for name, srcs in period_sources.items():
                    if srcs & docs:
                        via, law_value = "value_source", name
                        break
                if via is None and concept_sources & docs:
                    via = "value_source"
                    law_value = next((n for n, s in period_sources.items() if s), None)
                if via is None and any(_base(a) == ch.document_key and (ch.pid is None or pid_related(ch.pid, a))
                                       for a in anchors):
                    via = "anchor"
                if via is not None:
                    out.append(Touch(c.id, r.id, via, ch, law_value))
    return out


def active_on(contract: Contract, day: date, catalog: Catalog) -> bool | None:
    """Hợp đồng còn hiệu lực vào `day`? None khi không đọc được (thiếu ngày ký / thời hạn)."""
    facts = contract_facts(contract.facts or {}, sign_date=contract.sign_date, ctx=catalog.context)
    kind = facts.get("contract_kind")
    if kind is not None and kind.value == "khong_xac_dinh_thoi_han":
        return True
    sign = contract.sign_date
    term = facts.get("term_months")
    if sign is None or term is None or term.unit != "month":
        return None
    if sign >= day:
        return True
    return sign + relativedelta(months=int(term.value), days=int(round((float(term.value) % 1) * 30))) > day


def _catalog_for_kind(kind: str, cache: dict) -> Catalog | None:
    if kind not in cache:
        packs = packs_for_kind(kind)
        cache[kind] = load_packs(packs) if packs else None
    return cache[kind]


def _current_contracts(store) -> list[Contract]:
    """Mỗi họ hợp đồng một bản: phiên bản `ready` mới nhất; bỏ nháp và hợp đồng chưa lưu (mất khi khởi động lại)."""
    latest: dict[str, Contract] = {}
    for cid in store.ids():
        try:
            c = store.get(cid)
        except Exception:  # noqa: BLE001 — một file hỏng không làm hỏng cả lần tính
            continue
        if not c.persist or c.lineage.get("status", "ready") not in ("ready", "member"):
            continue
        fid = family_id(c) if c.lineage.get("status") != "member" else c.contract_id
        if fid not in latest or version_of(c) > version_of(latest[fid]):
            latest[fid] = c
    return sorted(latest.values(), key=lambda c: c.contract_id)


@dataclass(frozen=True)
class _Hit:
    """Một hợp đồng chưa hết hiệu lực có kết quả trên rule bị chạm."""
    contract: Contract
    kind: str
    touches: list[Touch]
    check_day: date
    term_unknown: bool

    @property
    def rule_keys(self) -> list[str]:
        return sorted({t.rule_key for t in self.touches})


@dataclass(frozen=True)
class _Plan:
    hits: list[_Hit]
    touches: dict[str, list[Touch]]          # theo loại văn bản của các hợp đồng đã xét
    unchecked: list[str]
    expired: list[str]
    changes: int

    @property
    def unique_touches(self) -> list[Touch]:
        every = (t for ts in self.touches.values() for t in ts)
        return list({(t.concept_id, t.rule_id, t.via, t.change): t for t in every}.values())


def _plan(ctx: W05Context, old_store: LegalStore, new_store: LegalStore, new_day: date) -> _Plan:
    """Chọn hợp đồng bị ảnh hưởng, chỉ đọc. `new_day`: dùng khi các thay đổi chạm tới không có ngày hiệu lực."""
    changes = changes_between(old_store, new_store)
    cache: dict = {}
    hits: list[_Hit] = []
    unchecked, expired, all_touches = [], [], {}
    for c in _current_contracts(ctx.contracts()):
        kind = (c.facts or {}).get("document_kind") or "labor_contract"
        cat = _catalog_for_kind(kind, cache)
        if cat is None:
            continue
        if kind not in all_touches:
            all_touches[kind] = touched_rules(changes, cat)
        touches = all_touches[kind]
        if not touches:
            continue
        if not c.concept_check:
            unchecked.append(c.contract_id)
            continue
        results = (c.concept_check.get("result") or {}).get("report", {}).get("results") or []
        have = {f"{r['concept_id']}/{r['rule_id']}" for r in results}
        mine = [t for t in touches if t.rule_key in have]
        if not mine:
            continue
        eff = min((t.change.effective_from for t in mine if t.change.effective_from), default=new_day)
        day = max(eff, c.sign_date) if c.sign_date else eff
        active = active_on(c, day, cat)
        if active is False:
            expired.append(c.contract_id)
            continue
        hits.append(_Hit(c, kind, mine, day, active is None))
    return _Plan(hits, all_touches, unchecked, expired, len(changes))


def plan_impact(ctx: W05Context, old: Release, new_store: LegalStore, new_day: date) -> dict:
    """Chạy thử tác động của `new_store` so với bản phát hành `old`: không tạo / gộp mục nào."""
    plan = _plan(ctx, ctx.snapshots.store(old.legal_snapshot_id), new_store, new_day)
    return {"touches": [t.to_json() for t in plan.unique_touches],
            "contracts": [{"contract_id": h.contract.contract_id, "filename": h.contract.filename,
                           "rule_keys": h.rule_keys} for h in plan.hits],
            "unchecked": plan.unchecked, "expired": plan.expired, "changes": plan.changes}


def compute_impact(ctx: W05Context, old: Release, new: Release) -> dict:
    plan = _plan(ctx, ctx.snapshots.store(old.legal_snapshot_id), ctx.snapshots.store(new.legal_snapshot_id),
                 new.created_at.date())
    created: list[str] = []
    merged: list[str] = []
    for h in plan.hits:
        c = h.contract
        payload = {"touches": [t.to_json() for t in h.touches], "check_day": h.check_day.isoformat(),
                   "term_unknown": h.term_unknown, "from_release": old.release_id, "document_kind": h.kind}
        live = ctx.ws.list(kind="impact", states=("open", "action_needed", "info", "missing_facts"),
                           contract_id=c.contract_id)
        if live:                                # đã có mục đang mở cho hợp đồng này: gộp, không tạo mục / brief trùng
            it = live[-1]
            seen = {(t["rule_key"], t["change"]["source_key"], t["change"]["pid"]) for t in it.payload["touches"]}
            extra = [t for t in payload["touches"]
                     if (t["rule_key"], t["change"]["source_key"], t["change"]["pid"]) not in seen]
            if extra or it.release_id != new.release_id:
                merged_day = max(it.payload["check_day"], payload["check_day"])
                ctx.ws.transition(it.item_id, it.state, actor="system", action="merge", release_id=new.release_id,
                                  payload={**it.payload, "touches": it.payload["touches"] + extra,
                                           "check_day": merged_day},
                                  reason=f"Gộp thay đổi của bản phát hành {new.release_id}")
                merged.append(it.item_id)
            continue
        it: Item | None = ctx.ws.create("impact", "open", f"{c.filename}: {len(h.rule_keys)} quy định bị chạm", payload,
                                        actor="system", dedupe_key=f"impact:{new.release_id}:{c.contract_id}",
                                        release_id=new.release_id, contract_id=c.contract_id)
        if it is not None:
            created.append(it.item_id)
    touches_json = {k: [t.to_json() for t in v] for k, v in plan.touches.items()}
    return {"items": created, "merged": merged, "unchecked": plan.unchecked, "expired": plan.expired,
            "touches": touches_json, "touch_objs": plan.unique_touches, "changes": plan.changes}


__all__ = ["Change", "Touch", "active_on", "changes_between", "compute_impact", "pid_related", "plan_impact",
           "touched_rules"]
