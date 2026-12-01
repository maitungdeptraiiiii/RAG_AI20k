import dataclasses
from datetime import date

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
    qa = TemporalQA(svc, index, llm, legacy_map=LEGACY_MAP, now=lambda: __import__("datetime").datetime(
        2026, 11, 9, 3, tzinfo=NOW.tzinfo))
    r = qa.ask("Hôm nay điều kiện làm chủ đầu tư dự án xây dựng nhà ở thương mại là gì?")
    assert r.items
    assert all(i.valid_from != FALLBACK_START for i in r.items)
    assert "1900-01-01" not in llm.answer_calls[0][1]
