"""W05 Task 15: dựng bản nền demo phát lại từ một kho luật có sẵn."""
import json
from datetime import date

import pytest

from rag.legal.rawfiles import write_text
from rag.legal.service import LegalService
from rag.legal.snapshots import SnapshotManager
from rag.legal.store import LegalStore
from rag.rules.loader import load_packs, use_packs_root
from rag.watch.demo import CONTRACTS, build_demo
from rag.watch.detect import ReplaySource
from tests.w05_chain import FIX, K74, K293, NOW, decree


@pytest.fixture
def source(tmp_path):
    legal = tmp_path / "src-legal"
    p74, c74 = write_text(legal / "raw", K74, (FIX / "nd74.txt").read_text(encoding="utf-8"))
    p293, c293 = write_text(legal / "raw", K293, (FIX / "nd293.txt").read_text(encoding="utf-8"))
    store = LegalStore(legal / "catalog.sqlite")
    from dataclasses import replace as _replace
    # vbpl.vn hôm nay ghi NĐ 74 hết hiệu lực từ 01/01/2026 (do NĐ 293 thay thế)
    store.upsert_document(_replace(decree(K74, "74/2024/NĐ-CP", p74, c74, date(2024, 6, 30), date(2024, 7, 1)),
                                   vbpl_effective_to=date(2026, 1, 1), eff_status="Hết hiệu lực toàn bộ"))
    store.upsert_document(decree(K293, "293/2025/NĐ-CP", p293, c293, date(2025, 11, 10), date(2026, 1, 1)))
    from rag.legal.models import DocumentRelation
    store.add_relation(DocumentRelation(K293, K74, "THAY_THE", "hết hiệu lực: 74/2024", "confirmed"))
    LegalService(store, now=lambda: NOW).build_all()
    SnapshotManager(legal)
    yield legal
    use_packs_root(None)


def test_demo_setup_builds_replay_baseline(source, tmp_path):
    out = build_demo(source, tmp_path / "demo")
    mgr = SnapshotManager(tmp_path / "demo" / "legal")
    keys = {d.document_key for d in mgr.store().documents()}
    assert K74 in keys and K293 not in keys
    assert not [o for o in mgr.store().operations() if o.source_document_key == K293]
    found, _ = ReplaySource(tmp_path / "demo" / "w05" / "replay.json").find(mgr, set())
    assert [f.document.document_key for f in found] == [K293]
    assert [(r.relation, r.target_key) for r in found[0].relations] == [("THAY_THE", K74)]
    conflict = json.loads((tmp_path / "demo" / "w05" / "replay-conflict.json").read_text(encoding="utf-8"))
    assert len(conflict["documents"]) == 2 and all("DEMO" in d["legal_document"]["title"]
                                                    for d in conflict["documents"])
    base = tmp_path / "demo" / "w05" / "packs" / "set-0000"
    periods = load_packs(["labor"], root=base).concepts["wage.minimum_regional"].rules[0].law["min_wage"]["periods"]
    assert [p["valid_from"] for p in periods] == ["2022-07-01", "2024-07-01"]
    assert sorted(out["contracts"]) == sorted(CONTRACTS)
    from rag.contracts.store import ContractStore
    store = ContractStore(tmp_path / "demo" / "contracts")
    low = store.get("demo-low")
    wage = [r for r in low.concept_check["result"]["report"]["results"]
            if r["concept_id"] == "wage.minimum_regional"][0]
    assert wage["status"] == "PASS" and wage["law_values"]["min_wage"]["value"] == 4960000
    assert low.concept_check["release_id"] == "r-0001"
    assert "W05_ENABLED=1" in "\n".join(out["env"])


def test_demo_setup_refuses_existing_output(source, tmp_path):
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "x").write_text("có dữ liệu", encoding="utf-8")
    with pytest.raises(FileExistsError):
        build_demo(source, tmp_path / "demo")


def test_demo_baseline_is_the_world_before_the_replacing_decree(source, tmp_path):
    """Bản nền chưa có NĐ 293 thì NĐ 74 còn hiệu lực hôm nay (chat trả lời được mức lương cũ); ngày hết hiệu lực vbpl
    ghi do NĐ 293 không được giữ lại. Phát lại NĐ 293 vẫn mang quan hệ thay thế."""
    build_demo(source, tmp_path / "demo")
    store = SnapshotManager(tmp_path / "demo" / "legal").store()
    d74 = store.document(K74)
    assert d74.vbpl_effective_to is None and "Hết hiệu lực" not in (d74.eff_status or "")
    assert any(v.provision_id.startswith(f"{K74}#d3") for v in store.provisions_as_of(K74, date(2026, 12, 2)))
