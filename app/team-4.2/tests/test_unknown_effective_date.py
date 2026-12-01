import dataclasses
from datetime import date, datetime
from types import SimpleNamespace

import pytest

import rag.temporal.index as mod
from rag.index.embedder import HashEmbedder
from rag.legal.builder import FALLBACK_START
from rag.temporal.index import VersionedIndex
from rag.temporal.qa import TemporalQA
from tests.test_temporal_index import realestate_service
from tests.test_temporal_qa import FakeLLM, FIRM, LEGACY_MAP, NOW

TODAY = date(2026, 11, 9)


def _unknown(base):
    return dataclasses.replace(base, chunk_id="unk", valid_from=FALLBACK_START, valid_to=None,
                               verification_status="needs_review",
                               status_reasons=("effectivity.unresolved",))


def _known(base):
    return dataclasses.replace(base, chunk_id="kn", valid_from=date(2015, 7, 1), valid_to=None,
                               status_reasons=())


@pytest.fixture()
def build(tmp_path, monkeypatch):
    svc = realestate_service(tmp_path)
    probe = VersionedIndex(svc.store, HashEmbedder(dim=64))
    probe.build()
    base = next(c for c in probe.chunks.values() if c.document_key == "luat:65/2014/QH13")

    def make(*variants):
        monkeypatch.setattr(mod, "export_chunks",
                            lambda store, key: [f(base) for f in variants] if key == base.document_key else [])
        index = VersionedIndex(svc.store, HashEmbedder(dim=64), today=lambda: TODAY)
        index.build()
        return svc, index, base
    return make


def test_start_known_flag(build):
    _, _, base = build(_unknown)
    assert _unknown(base).start_known is False
    assert _known(base).start_known is True
    assert dataclasses.replace(base, valid_from=FALLBACK_START, status_reasons=()).start_known is True


def test_unknown_start_not_returned_for_past_day(build):
    _, index, base = build(_unknown)
    d = date(2010, 1, 1)
    assert index.search(base.text[:80], d, d, k=5) == []


def test_unknown_start_returned_for_today_with_needs_review(build):
    _, index, base = build(_unknown)
    got = index.search(base.text[:80], TODAY, TODAY, k=5)
    assert [c.chunk_id for c, _ in got] == ["unk"] and got[0][0].verification_status == "needs_review"


def test_known_start_unchanged(build):
    _, index, base = build(_known)
    d = date(2020, 1, 1)
    assert [c.chunk_id for c, _ in index.search(base.text[:80], d, d, k=5)] == ["kn"]
    assert index.search(base.text[:80], date(2010, 1, 1), date(2010, 1, 1), k=5) == []


def test_1900_never_in_answer_dates(build, tmp_path):
    svc, index, base = build(_unknown)
    llm = FakeLLM(FIRM)
    qa = TemporalQA(svc, index, llm, legacy_map=LEGACY_MAP, now=lambda: datetime(2026, 11, 9, 3, tzinfo=NOW.tzinfo))
    r = qa.ask("Hôm nay điều kiện làm chủ đầu tư dự án xây dựng nhà ở thương mại là gì?")
    unknown = [i for i in r.items if i.chunk_id == "unk"]
    assert unknown and unknown[0].valid_from is None
    assert all(i.valid_from != FALLBACK_START for i in r.items)
    assert "1900-01-01" not in llm.answer_calls[0][1]


def test_agent_view_unknown_start_only_for_today():
    from rag.contracts.agent_view import ContractAgentRetriever
    from tests.test_contracts_agent import LAW
    unk = dataclasses.replace(LAW, chunk_id="unk", valid_from=FALLBACK_START, valid_to=None,
                              status_reasons=("effectivity.unresolved",))
    runtime = SimpleNamespace(index=SimpleNamespace(chunks={"unk": unk}, today=lambda: TODAY),
                              service=SimpleNamespace(store=SimpleNamespace(document=lambda k: None)))
    past = ContractAgentRetriever(None, runtime, {}, None, anchor=date(2010, 1, 1))
    now = ContractAgentRetriever(None, runtime, {}, None, anchor=TODAY)
    assert "unk" not in past.law_chunks and "unk" in now.law_chunks


def test_evidence_does_not_expose_fallback_date():
    from rag.contracts.evidence import find_evidence
    from tests.test_contracts_agent import LAW
    unk = dataclasses.replace(LAW, chunk_id="unk", valid_from=FALLBACK_START, valid_to=None,
                              status_reasons=("effectivity.unresolved",))
    runtime = SimpleNamespace(index=SimpleNamespace(search=lambda q, s, e, k: [(unk, 1.0)]),
                              service=SimpleNamespace(store=SimpleNamespace(document=lambda k: None)))
    (ev,) = find_evidence(runtime, None, "x", TODAY)
    assert ev.valid_from is None and "1900" not in str(ev.to_dict())


@pytest.mark.parametrize("anchor_day", [date(2021, 6, 15), TODAY])
def test_agent_scope_unknown_start_only_for_today(build, monkeypatch, anchor_day):
    from rag.agent.contracts import Budget, ModelGateway
    from rag.agent.temporal import TemporalScopeFactory
    from tests.test_agent import build_agent
    from tests.test_dated_agent_e2e import DatedModel
    svc, index, base = build(_unknown)
    monkeypatch.setattr(VersionedIndex, "capture_state", lambda self: self._state, raising=False)
    model = DatedModel()
    agent, _ = build_agent(model)
    qa = TemporalQA(svc, index, model, now=lambda: datetime(2026, 11, 9, 3, tzinfo=NOW.tzinfo))
    scope = TemporalScopeFactory(agent.baseline, qa, anchor_day, agent.config)(
        "Điều kiện làm chủ đầu tư?", ModelGateway(model, Budget(agent.config)))
    if anchor_day == TODAY:
        trace = SimpleNamespace(context=SimpleNamespace(
            blocks=[SimpleNamespace(n=1, chunk=scope.retriever._chunks["unk"])]))
        (item,) = scope._items(trace)
        assert item.valid_from is None and "1900" not in repr(item)
        assert "unk" in scope.versioned and scope.metadata["unk"]["valid_from"] is None
        assert scope.metadata["unk"]["store"] == "versioned"
    else:
        assert "unk" not in scope.versioned


def test_agent_year_change_unknown_start_uses_valid_to(build, monkeypatch):
    from rag.agent.contracts import Budget, ModelGateway
    from rag.agent.temporal import TemporalScopeFactory
    from rag.temporal.models import TimeAnchor
    from tests.test_agent import build_agent
    from tests.test_dated_agent_e2e import DatedModel
    ends = lambda b: dataclasses.replace(_unknown(b), valid_to=date(2026, 11, 20))
    svc, index, base = build(ends)
    monkeypatch.setattr(VersionedIndex, "capture_state", lambda self: self._state, raising=False)
    model = DatedModel()
    agent, _ = build_agent(model)
    qa = TemporalQA(svc, index, model, now=lambda: datetime(2026, 11, 9, 3, tzinfo=NOW.tzinfo))
    scope = TemporalScopeFactory(agent.baseline, qa, TODAY, agent.config)(
        "Điều kiện?", ModelGateway(model, Budget(agent.config)))
    span = TimeAnchor("evaluation", date(2026, 11, 1), date(2026, 11, 30), "range", "question", None, None, 1.0)
    scope.anchors = {"T1": span}
    scope.versioned = {"unk": index.chunks["unk"]}
    trace = SimpleNamespace(context=SimpleNamespace(blocks=[SimpleNamespace(chunk=SimpleNamespace(chunk_id="unk"))]))
    assert scope._year_change(trace) is True
    plain = dataclasses.replace(index.chunks["unk"], valid_to=None)
    scope.versioned = {"unk": plain}
    assert scope._year_change(trace) is False


def test_document_status_ignores_unknown_start_for_past_day(build):
    from rag.temporal.status import versioned_status
    svc, index, base = build(_unknown)
    qa = TemporalQA(svc, index, FakeLLM(FIRM), legacy_map=LEGACY_MAP, now=lambda: datetime(2026, 11, 9, 3, tzinfo=NOW.tzinfo))
    past = date(2010, 1, 1)
    assert qa._document_status(base.document_key, past, past) == versioned_status([])
    assert qa._document_status(base.document_key, TODAY, TODAY) == versioned_status([index.chunks["unk"]])

