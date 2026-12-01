"""W05 Task 9: đề xuất kỳ giá trị luật mới (LLM) + tự kiểm + ghép YAML + duyệt -> bộ gói / bản phát hành mới."""
import json
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml

from rag.contracts.llm_json import ContractAIError
from rag.rules.loader import PACKS_ROOT, load_packs, use_packs_root
from rag.watch import W05Context
from rag.watch.gates import GateConfig
from rag.watch.impact import Change, Touch
from rag.watch.llm import metered
from rag.watch.pack_change import (apply_period, approve_pack_change, create_pack_changes, edit_pack_change,
                                   propose_period, reject_pack_change, remove_period, self_check)
from rag.legal.snapshots import SnapshotManager
from rag.watch.releases import ReleaseManager
from rag.watch.store import InvalidTransition, WorkflowStore
from tests.w05_helpers import add_second_law, make_manager

ND293 = (Path(__file__).parent / "fixtures" / "w05" / "nd293_trich.txt").read_text(encoding="utf-8")
GOLD = {"I": 5310000, "II": 4730000, "III": 4140000, "IV": 3700000}
QUOTES = {k: f"Vùng {k}\n{v:,}".replace(",", ".") for k, v in GOLD.items()}
CONCEPT, RULE, LAW = "wage.minimum_regional", "r1", "min_wage"
P74 = {"valid_from": "2024-07-01", "source": "nghi-dinh:74/2024/NĐ-CP",
       "values": {"I": 4960000, "II": 4410000, "III": 3860000, "IV": 3450000}}


def proposal(values=GOLD, valid_from="2026-01-01", quotes=QUOTES):
    return {"valid_from": valid_from, "source": "nghi-dinh:293/2025/NĐ-CP", "values": dict(values),
            "quotes": dict(quotes)}


@pytest.fixture
def packs_without_293(tmp_path):
    root = tmp_path / "packs"
    shutil.copytree(PACKS_ROOT, root, ignore=shutil.ignore_patterns("__pycache__"))
    remove_period(root, "labor", CONCEPT, RULE, LAW, "2026-01-01")
    cat = load_packs(["labor"], root=root)
    periods = cat.concepts[CONCEPT].rules[0].law[LAW]["periods"]
    assert [p["valid_from"] for p in periods] == ["2022-07-01", "2024-07-01"]
    return root


class FakeLLM:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def complete(self, system, user):
        self.calls.append(json.loads(user))
        if isinstance(self.reply, Exception):
            raise self.reply
        return json.dumps(self.reply, ensure_ascii=False)


def _check(prop, root, effective=date(2026, 1, 1)):
    return self_check(prop, current=P74, new_text=ND293, effective_from=effective, pack_dir=root, pack_id="labor",
                      concept_id=CONCEPT, rule_id=RULE, law_value=LAW)


def test_self_check_accepts_gold(packs_without_293):
    out = _check(proposal(), packs_without_293)
    assert out["errors"] == [] and out["warnings"] == []


def test_self_check_catches_ungrounded_number(packs_without_293):
    out = _check(proposal({**GOLD, "I": 5400000}), packs_without_293)
    assert any("Vùng I" in e or "'I'" in e for e in out["errors"])


def test_self_check_fake_quote(packs_without_293):
    out = _check(proposal(quotes={**QUOTES, "II": "Vùng II 9.999.999"}), packs_without_293)
    assert any("II" in e and "trích" in e for e in out["errors"])


def test_self_check_missing_region(packs_without_293):
    v = dict(GOLD)
    v.pop("IV")
    assert any("IV" in e for e in _check(proposal(v), packs_without_293)["errors"])


def test_self_check_valid_from_mismatch_is_warning(packs_without_293):
    out = _check(proposal(valid_from="2025-01-01"), packs_without_293)
    assert out["errors"] == [] and any("2026-01-01" in w for w in out["warnings"])


def test_self_check_period_not_after_last(packs_without_293):
    assert _check(proposal(valid_from="2024-01-01"), packs_without_293, effective=None)["errors"]


def test_apply_period_sorted_and_version_bumped(packs_without_293):
    apply_period(packs_without_293, "labor", CONCEPT, RULE, LAW, proposal())
    cat = load_packs(["labor"], root=packs_without_293)
    periods = cat.concepts[CONCEPT].rules[0].law[LAW]["periods"]
    assert [p["valid_from"] for p in periods] == ["2022-07-01", "2024-07-01", "2026-01-01"]
    assert periods[-1]["values"] == GOLD and periods[-1]["source"] == "nghi-dinh:293/2025/NĐ-CP"
    assert yaml.safe_load((packs_without_293 / "labor" / "pack.yaml").read_text(encoding="utf-8"))["version"] == "0.2"
    text = (packs_without_293 / "labor" / "concepts.yaml").read_text(encoding="utf-8")
    assert "# ĐỊNH DẠNG" in text                            # giữ chú thích (ruamel round-trip)


def test_propose_period_sends_domain_and_returns_source(packs_without_293):
    llm = FakeLLM({"valid_from": "2026-01-01", "values": GOLD, "quotes": QUOTES})
    out = propose_period(llm, concept_id=CONCEPT, rule_id=RULE, law_value=LAW, current=P74, unit="vnd",
                         new_doc_key="nghi-dinh:293/2025/NĐ-CP", new_text=ND293, effective_from=date(2026, 1, 1))
    assert out["source"] == "nghi-dinh:293/2025/NĐ-CP" and out["values"] == GOLD
    sent = llm.calls[0]
    assert sent["keys"] == ["I", "II", "III", "IV"] and "Vùng I" in sent["text"]


def test_metered_records_error_kind(tmp_path):
    ws = WorkflowStore(tmp_path / "w.sqlite")
    llm = metered(FakeLLM(TimeoutError("read timed out")), ws, "pack")
    with pytest.raises(TimeoutError):
        llm.complete("s", "{}")
    m = ws.metrics("llm.errors")
    assert m and m[0]["labels"] == {"step": "pack", "kind": "timeout"}
    ok = metered(FakeLLM({"a": 1}), ws, "pack")
    ok.complete("s", "{}")
    assert ws.metrics("llm.calls") and ws.metrics("llm.latency_s")


# --- luồng duyệt -------------------------------------------------------------------------

@pytest.fixture
def ctx(tmp_path, packs_without_293):
    mgr = make_manager(tmp_path / "legal")
    w05 = tmp_path / "w05"
    ws = WorkflowStore(w05 / "workflow.sqlite")
    llm = FakeLLM({"valid_from": "2026-01-01", "values": GOLD, "quotes": QUOTES})
    c = W05Context(ws, mgr, ReleaseManager(w05, mgr, ws, default_packs=packs_without_293), w05,
                   GateConfig("t", "network", 3, 2), [], llm_factory=lambda: llm, contracts=lambda: None)
    c.fake_llm = llm
    c.events = []
    c.on_published = lambda old, new: c.events.append((old.release_id, new.release_id))
    c.releases.current()
    yield c
    use_packs_root(None)


TOUCH = Touch(CONCEPT, RULE, "value_source",
              Change("nghi-dinh:74/2024/NĐ-CP", None, "THAY_THE", date(2026, 1, 1), "nghi-dinh:293/2025/NĐ-CP"), LAW)


@pytest.fixture
def pack_item(ctx, monkeypatch):
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")               # đề xuất giữ `proposed` cho Admin
    monkeypatch.setattr("rag.watch.pack_change._law_text", lambda ctx, key: ND293)
    items = create_pack_changes(ctx, [TOUCH, TOUCH], ctx.releases.current())
    assert len(items) == 1
    return items[0].item_id


def test_create_pack_change_has_proposal_and_no_errors(ctx, pack_item):
    it = ctx.ws.get(pack_item)
    assert it.state == "proposed" and it.payload["proposal"]["values"] == GOLD
    assert it.payload["errors"] == [] and it.payload["current"]["valid_from"] == "2024-07-01"


def test_approve_creates_release_with_new_pack_set(ctx, pack_item):
    old = ctx.releases.current()
    it = approve_pack_change(ctx, pack_item, actor="tung", note="đúng bảng Vùng")
    new = ctx.releases.current()
    assert it.state == "published" and new.pack_set_id != old.pack_set_id
    assert new.legal_snapshot_id == old.legal_snapshot_id and new.packs["labor"] == "0.2"
    assert ctx.events == [(old.release_id, new.release_id)]
    periods = load_packs(["labor"]).concepts[CONCEPT].rules[0].law[LAW]["periods"]
    assert periods[-1]["valid_from"] == "2026-01-01"


def test_approve_blocked_when_errors(ctx, pack_item):
    it = ctx.ws.get(pack_item)
    edit_pack_change(ctx, pack_item, actor="tung", proposal=proposal({**GOLD, "I": 5400000}),
                     expected_version=it.content_version)
    with pytest.raises(ValueError, match="lỗi"):
        approve_pack_change(ctx, pack_item, actor="tung", note="ok")
    assert ctx.ws.get(pack_item).state == "proposed"


def test_wrong_valid_from_is_blocked_by_rule_gate(ctx, pack_item):
    it = ctx.ws.get(pack_item)
    it = edit_pack_change(ctx, pack_item, actor="tung", proposal=proposal(valid_from="2025-01-01"),
                          expected_version=it.content_version)
    assert it.payload["warnings"] and not it.payload["errors"]
    before = ctx.releases.current()
    it = approve_pack_change(ctx, pack_item, actor="tung", note="ok")
    assert it.state == "blocked" and ctx.releases.current() == before
    assert "luong-2025" in ctx.ws.audit(pack_item)[-1].reason


def test_edit_after_approve_needs_reapproval(ctx, pack_item):
    approve_pack_change(ctx, pack_item, actor="tung", note="ok")
    with pytest.raises(InvalidTransition):
        edit_pack_change(ctx, pack_item, actor="tung", proposal=proposal(),
                         expected_version=ctx.ws.get(pack_item).content_version)


def test_llm_failure_leaves_manual_proposal(ctx, monkeypatch):
    monkeypatch.setattr("rag.watch.pack_change._law_text", lambda ctx, key: ND293)
    ctx.fake_llm.reply = ContractAIError("Không gọi được AI lúc này, hãy thử lại")
    it = create_pack_changes(ctx, [TOUCH], ctx.releases.current())[0]
    assert it.payload["proposal"] is None and "AI" in it.payload["errors"][0]
    it = edit_pack_change(ctx, it.item_id, actor="tung", proposal=proposal(), expected_version=it.content_version)
    assert it.payload["errors"] == []


def test_reject(ctx, pack_item):
    assert reject_pack_change(ctx.ws, pack_item, actor="tung", reason="không phải nghị định lương").state == "rejected"


def test_self_check_returns_yaml_diff(packs_without_293):
    """T4: tự kiểm trả diff YAML thật (concepts.yaml + pack.yaml) để người duyệt xem đúng thứ sẽ ghi."""
    out = _check(proposal(), packs_without_293)
    diff = out["yaml_diff"]
    added = [l for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
    assert any("2026-01-01" in l and "nghi-dinh:293/2025/NĐ-CP" in l for l in added)
    assert any("5310000" in l for l in added)
    assert any(l.startswith("-version") or l.startswith("-version:") for l in diff.splitlines()) \
        and any('+version: "0.2"' in l for l in diff.splitlines())
    assert "labor/concepts.yaml" in diff and "labor/pack.yaml" in diff


def test_self_check_with_errors_has_no_yaml_diff(packs_without_293):
    assert _check(proposal({**GOLD, "I": 5400000}), packs_without_293)["yaml_diff"] == ""


def test_self_check_predicts_rule_gate(packs_without_293):
    """T8: tự kiểm chạy thử cổng rule (test của gói) và báo trước khi duyệt."""
    ok = _check(proposal(), packs_without_293)
    assert ok["gate_preview"]["passed"] is True and not any("cổng rule" in w for w in ok["warnings"])
    bad = _check(proposal(valid_from="2025-01-01"), packs_without_293)
    assert bad["gate_preview"]["passed"] is False
    assert any("cổng rule sẽ chặn" in w and "luong-2025" in w for w in bad["warnings"])


def test_version_bump_touches_only_the_version_line(packs_without_293):
    """K4: tăng phiên bản gói chỉ sửa đúng dòng `version` của pack.yaml (không định dạng lại cả file)."""
    path = packs_without_293 / "labor" / "pack.yaml"
    before = path.read_text(encoding="utf-8").splitlines()
    apply_period(packs_without_293, "labor", CONCEPT, RULE, LAW, proposal())
    after = path.read_text(encoding="utf-8").splitlines()
    changed = [(a, b) for a, b in zip(before, after) if a != b]
    assert len(before) == len(after) and changed == [('version: "0.1"', 'version: "0.2"')]


def test_pack_apply_failure_blocks_instead_of_stuck_approved(ctx, pack_item, monkeypatch):
    """Review I1: ghép kỳ vào bộ gói lỗi lúc duyệt -> mục `blocked` kèm lý do, không kẹt `approved`."""
    import rag.watch.pack_change as pc
    monkeypatch.setattr(pc, "apply_period", lambda *a, **k: (_ for _ in ()).throw(ValueError("Đã có kỳ bắt đầu 2026-01-01")))
    it = approve_pack_change(ctx, pack_item, actor="tung", note="ok")
    assert it.state == "blocked" and "Đã có kỳ" in ctx.ws.audit(pack_item)[-1].reason
    assert ctx.releases.current().release_id == "r-0001"


# --- tự áp dụng qua cổng rule (Đợt 2 Task 7) ------------------------------------------------------

AUTO_LABEL = "tự động, chưa người xem"


@pytest.fixture
def auto_ctx(ctx, monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    monkeypatch.setattr("rag.watch.pack_change._law_text", lambda c, key: ND293)
    return ctx


def test_pack_proposal_auto_applies_when_rule_gate_passes_and_is_labeled(auto_ctx):
    """`after_release` chạy trong khóa phát hành: tự áp dụng phải chạy được ngay trong khóa đó (không BusyError)."""
    ctx, old = auto_ctx, auto_ctx.releases.current()
    with ctx.releases.lock():
        (made,) = create_pack_changes(ctx, [TOUCH, TOUCH], old)
    it = ctx.ws.get(made.item_id)
    new = ctx.releases.current()
    assert it.state == "published" and made.state == "published"
    assert it.payload["auto"] is True and it.payload["label"] == AUTO_LABEL
    assert it.payload["release_id"] == new.release_id == it.release_id and new.pack_set_id != old.pack_set_id
    assert new.legal_snapshot_id == old.legal_snapshot_id and new.actor == "system"
    assert new.gate_report["passed"] is True and new.reason == f"pack:{it.item_id}"
    assert ctx.events == [(old.release_id, new.release_id)]
    periods = load_packs(["labor"]).concepts[CONCEPT].rules[0].law[LAW]["periods"]
    assert periods[-1]["valid_from"] == "2026-01-01"
    assert [(a.action, a.actor) for a in ctx.ws.audit(it.item_id)] == [
        ("create", "system"), ("approve", "system"), ("publish", "system")]


def test_pack_proposal_blocked_when_rule_gate_fails_no_release(auto_ctx):
    """Ngày áp dụng sai (kết quả ngày đã qua đổi) chỉ là cảnh báo của tự kiểm; cổng rule chặn: không tạo release."""
    ctx, old = auto_ctx, auto_ctx.releases.current()
    ctx.fake_llm.reply = {"valid_from": "2025-01-01", "values": GOLD, "quotes": QUOTES}
    with ctx.releases.lock():
        (made,) = create_pack_changes(ctx, [TOUCH], old)
    it = ctx.ws.get(made.item_id)
    assert it.state == "blocked" and made.state == "blocked" and "Cổng rule chặn" in ctx.ws.audit(it.item_id)[-1].reason
    assert "label" not in it.payload and it.payload["gate_report"]
    assert ctx.releases.current() == old and ctx.events == []
    assert ctx.releases.drift() is None


def test_auto_off_leaves_proposal_for_admin(auto_ctx, monkeypatch):
    ctx, old = auto_ctx, auto_ctx.releases.current()
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    with ctx.releases.lock():
        (made,) = create_pack_changes(ctx, [TOUCH], old)
    assert made.state == "proposed" and "auto" not in ctx.ws.get(made.item_id).payload
    assert ctx.releases.current() == old and ctx.events == []
    it = approve_pack_change(ctx, made.item_id, actor="tung", note="đã xem")       # nút Admin vẫn chạy
    assert it.state == "published" and "label" not in it.payload and ctx.releases.current() != old


def test_proposal_with_errors_is_not_auto_applied(auto_ctx):
    ctx, old = auto_ctx, auto_ctx.releases.current()
    ctx.fake_llm.reply = {"valid_from": "2026-01-01", "values": {**GOLD, "I": 5400000}, "quotes": QUOTES}
    (made,) = create_pack_changes(ctx, [TOUCH], old)
    assert made.state == "proposed" and made.payload["errors"] and ctx.releases.current() == old


def test_auto_apply_with_drift_keeps_proposal(auto_ctx):
    ctx, old = auto_ctx, auto_ctx.releases.current()
    other = SnapshotManager(ctx.snapshots.legal_dir)
    other.write("upload:ngoài cổng", "khanh", add_second_law)
    assert ctx.releases.drift()
    (made,) = create_pack_changes(ctx, [TOUCH], old)
    assert made.state == "proposed" and ctx.releases.current() == old


def test_auto_apply_failure_does_not_stick_in_approved(auto_ctx, monkeypatch):
    import rag.watch.pack_change as pc
    ctx, old = auto_ctx, auto_ctx.releases.current()
    (made,) = create_pack_changes(ctx, [TOUCH], old, auto=False)
    assert made.state == "proposed"
    monkeypatch.setattr(pc, "apply_period", lambda *a, **k: (_ for _ in ()).throw(ValueError("đứt")))
    with ctx.releases.lock():
        made = pc.auto_apply_pack_change_locked(ctx, made.item_id)
    assert made.state == "blocked" and ctx.releases.current() == old


def test_auto_apply_survives_failing_on_published(auto_ctx):
    """Việc nối tiếp lỗi không làm hỏng lần tự áp dụng (bản phát hành đã ghi): chỉ ghi audit."""
    ctx = auto_ctx
    ctx.on_published = lambda old, new: (_ for _ in ()).throw(RuntimeError("chỉ mục đứt"))
    (made,) = create_pack_changes(ctx, [TOUCH], ctx.releases.current())
    assert made.state == "published"
    assert ctx.ws.audit(made.item_id)[-1].action == "on_published_error"


def test_auto_apply_outside_the_lock_takes_it_and_busy_keeps_proposal(auto_ctx):
    from rag.watch.pack_change import auto_apply_pack_change
    ctx, old = auto_ctx, auto_ctx.releases.current()
    (made,) = create_pack_changes(ctx, [TOUCH], old, auto=False)
    with ctx.releases.lock():
        assert auto_apply_pack_change(ctx, made.item_id).state == "proposed"      # khóa bận: giữ nguyên
    assert ctx.releases.current() == old
    assert auto_apply_pack_change(ctx, made.item_id).state == "published"
    assert ctx.releases.current() != old
