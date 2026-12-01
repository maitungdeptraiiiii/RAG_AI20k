"""W05 Task 5: cổng regression — rule (ca lịch sử + bộ mẫu) và bộ truy xuất cố định."""
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml

from rag.rules.loader import PACKS_ROOT
from rag.watch.gates import (Probe, history_cases, load_gates, load_probes, probe_gate, rule_gate, run_probes,
                             write_report)
from tests.w05_helpers import KEY, hash_prepare_index, make_manager

RULE = "wage.minimum_regional/r1"


def copy_packs(tmp: Path, name: str) -> Path:
    dst = tmp / name
    shutil.copytree(PACKS_ROOT, dst, ignore=shutil.ignore_patterns("__pycache__"))
    return dst


def edit_min_wage(root: Path, fn) -> None:
    path = root / "labor" / "concepts.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for c in data["concepts"]:
        if c["id"] == "wage.minimum_regional":
            fn(c["rules"][0]["law"]["min_wage"]["periods"])
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_config_files_load():
    g = load_gates()
    assert g.rule_engine == "network" and g.probe_k == 5 and g.agent_max_drop == 2 and g.version
    probes = load_probes()
    assert len(probes) >= 20 and len({p.probe_id for p in probes}) == len(probes)
    assert sum("nghi-dinh:293/2025/NĐ-CP" in p.about for p in probes) >= 3
    assert len(history_cases()) >= 5


def test_rule_gate_same_packs_passes(tmp_path):
    base = copy_packs(tmp_path, "base")
    rep = rule_gate(base, base, {}, "network")
    assert rep["passed"] and rep["changed"] == [] and rep["cases"] > 5


def test_rule_gate_change_only_after_from_day_is_expected(tmp_path):
    base, cand = copy_packs(tmp_path, "base"), copy_packs(tmp_path, "cand")
    edit_min_wage(cand, lambda ps: ps[-1]["values"].__setitem__("I", 6_500_000))     # kỳ 2026-01-01
    assert not rule_gate(base, cand, {}, "network")["passed"]
    rep = rule_gate(base, cand, {RULE: date(2026, 1, 1)}, "network")
    assert rep["passed"] and any(x["case"] == "luong-2026-6tr" for x in rep["changed"])


def test_rule_gate_flags_change_in_the_past(tmp_path):
    base, cand = copy_packs(tmp_path, "base"), copy_packs(tmp_path, "cand")
    edit_min_wage(cand, lambda ps: ps[-1].__setitem__("valid_from", "2025-01-01"))     # người duyệt sửa sai ngày
    rep = rule_gate(base, cand, {RULE: date(2026, 1, 1)}, "network")
    assert not rep["passed"]
    past = {x["case"] for x in rep["unexpected"]}
    assert {"luong-2025-dat", "luong-2025-thap"} <= past            # ngưỡng của ngày đã qua đổi
    assert all(date.fromisoformat(x["day"]) < date(2026, 1, 1) for x in rep["unexpected"])
    assert next(x for x in rep["unexpected"] if x["case"] == "luong-2025-dat")["after"] == "FAIL"


def test_probe_gate_regression_and_related():
    probes = [Probe("p1", "q", date(2026, 3, 1), "A", ("x",)), Probe("p2", "q", date(2026, 3, 1), "B", ("y",))]
    base = {"p1": {"hit": True}, "p2": {"hit": False}}
    cand = {"p1": {"hit": False}, "p2": {"hit": True}}
    rep = probe_gate(base, cand, probes, changed_docs={"y"})
    assert not rep["passed"] and rep["regressed"] == ["p1"] and rep["related_missed"] == []
    rep2 = probe_gate(base, {"p1": {"hit": True}, "p2": {"hit": False}}, probes, changed_docs={"y"})
    assert not rep2["passed"] and rep2["related_missed"] == ["p2"]
    assert probe_gate(base, {"p1": {"hit": True}, "p2": {"hit": True}}, probes, changed_docs={"y"})["passed"]


def test_run_probes_on_small_store(tmp_path):
    mgr = make_manager(tmp_path / "legal")
    probes = [Probe("pv", "Luật này áp dụng cho mọi tổ chức", date(2025, 1, 1), f"{KEY}#d2", (KEY,)),
              Probe("miss", "Luật này áp dụng cho mọi tổ chức", date(2025, 1, 1), f"{KEY}#d9", (KEY,))]
    out = run_probes(hash_prepare_index(mgr)(mgr.current().snapshot_id), probes, 3)
    assert out["pv"]["hit"] and out["pv"]["rank"] == 1 and out["miss"]["hit"] is False


def test_write_report(tmp_path):
    path = write_report(tmp_path, "law_change-0001-1", {"passed": False, "probes": {"regressed": ["p1"]},
                                                         "rules": {"unexpected": []}})
    assert path.name == "REPORT.md" and "CHẶN" in path.read_text(encoding="utf-8")
    assert (path.parent / "report.json").is_file()
