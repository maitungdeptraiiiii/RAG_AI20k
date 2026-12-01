import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from rag.index.embedder import HashEmbedder
from rag.legal.models import LegalDocument
from rag.legal.service import LegalService
from rag.legal.store import LegalStore, decode
from rag.temporal.index import VersionedIndex

FIX = Path(__file__).parent / "fixtures" / "legal" / "realestate"
NOW = datetime(2026, 11, 9, tzinfo=timezone.utc)
QUERY = "điều kiện làm chủ đầu tư dự án xây dựng nhà ở thương mại"


def realestate_service(tmp) -> LegalService:
    store = LegalStore(tmp / "catalog.sqlite")
    for row in json.loads((FIX / "manifest.json").read_text(encoding="utf-8")):
        row["raw_text_path"] = str(FIX / row["raw_text_path"])
        store.upsert_document(decode(LegalDocument, row))
    svc = LegalService(store, now=lambda: NOW)
    svc.build_all()
    return svc


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    svc = realestate_service(tmp_path_factory.mktemp("tindex"))
    index = VersionedIndex(svc.store, HashEmbedder(dim=64))
    index.build()
    return svc, index


def docs(results):
    return {c.document_key for c, _ in results}


def test_filter_before_rank_returns_version_valid_at_date(built):
    _, index = built
    early = index.search(QUERY, date(2023, 6, 15), date(2023, 6, 15), k=30)
    late = index.search(QUERY, date(2025, 6, 15), date(2025, 6, 15), k=30)
    assert "luat:65/2014/QH13" in docs(early) and "luat:27/2023/QH15" not in docs(early)
    assert "luat:27/2023/QH15" in docs(late) and "luat:65/2014/QH13" not in docs(late)
    for c, _ in early:
        assert c.valid_from <= date(2023, 6, 15) and (c.valid_to is None or c.valid_to > date(2023, 6, 15))


def test_year_range_returns_both_versions(built):
    _, index = built
    year = index.search(QUERY, date(2024, 1, 1), date(2024, 12, 31), k=60)
    assert {"luat:65/2014/QH13", "luat:27/2023/QH15"} <= docs(year)


def test_amendment_only_docs_not_indexed(built):
    _, index = built
    assert all(c.document_key not in ("luat:43/2024/QH15", "luat:03/2022/QH15") for c in index.chunks.values())


def test_versions_of_article(built):
    _, index = built
    chunk = next(c for c in index.chunks.values() if c.article_id == "luat:65/2014/QH13#d23")
    vs = index.versions_of(chunk.article_id, date(2015, 1, 1), date(2024, 12, 31))
    assert len({v.valid_from for v in vs}) >= 2           # khoản 1 Điều 23 đổi ngày 01/3/2022


def test_stale_after_new_build(built):
    svc, index = built
    assert not index.stale()
    svc.build_law("luat:65/2014/QH13")                   # cùng đầu vào: cùng build_id -> không cũ
    assert not index.stale()
    svc.store.set_review(svc.store.operations(target_key="luat:65/2014/QH13")[0].operation_id, "rejected", "T", "x", NOW)
    svc.build_law("luat:65/2014/QH13")
    assert index.stale()


def test_deterministic(built):
    _, index = built
    assert index.search(QUERY, date(2023, 6, 15), date(2023, 6, 15), k=10) == \
        index.search(QUERY, date(2023, 6, 15), date(2023, 6, 15), k=10)


def test_rebuild_keeps_old_state_visible_until_swap(built, monkeypatch):
    # review I3: trong lúc build lại, search đồng thời vẫn thấy chỉ mục cũ đầy đủ (đổi nguyên khối)
    import rag.temporal.index as mod
    _, index = built
    before = len(index.chunks)
    seen = []
    real = mod.export_chunks

    def spy(store, key):
        seen.append(len(index.chunks))
        return real(store, key)

    monkeypatch.setattr(mod, "export_chunks", spy)
    index.build()
    assert seen and all(n == before for n in seen)


class CountingEmbedder(HashEmbedder):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.texts = 0

    def embed(self, texts):
        self.texts += len(texts)
        return super().embed(texts)


def _first_chunk(index):
    return next(c for c in index.chunks.values() if c.document_key == "luat:65/2014/QH13")


def test_two_versions_same_text_filtered_by_day(tmp_path, monkeypatch):
    import dataclasses
    import rag.temporal.index as mod
    svc = realestate_service(tmp_path)
    probe = VersionedIndex(svc.store, HashEmbedder(dim=64))
    probe.build()
    base = _first_chunk(probe)
    v1 = dataclasses.replace(base, chunk_id="same-v1", valid_from=date(2020, 1, 1), valid_to=date(2022, 1, 1))
    v2 = dataclasses.replace(base, chunk_id="same-v2", valid_from=date(2022, 1, 1), valid_to=None)
    monkeypatch.setattr(mod, "export_chunks",
                        lambda store, key: [v1, v2] if key == base.document_key else [])
    index = VersionedIndex(svc.store, HashEmbedder(dim=64))
    index.build()
    (keys,) = {tuple(v) for v in index._state.by_key.values()}
    assert set(keys) == {"same-v1", "same-v2"}
    q = base.text[:80]
    d1, d2 = date(2021, 1, 1), date(2023, 1, 1)
    assert [c.chunk_id for c, _ in index.search(q, d1, d1, k=5)] == ["same-v1"]
    assert [c.chunk_id for c, _ in index.search(q, d2, d2, k=5)] == ["same-v2"]


def test_chunk_ids_change_vectors_reused(tmp_path, monkeypatch):
    import dataclasses
    import rag.temporal.index as mod
    svc = realestate_service(tmp_path)
    emb = CountingEmbedder(dim=64)
    index = VersionedIndex(svc.store, emb)
    assert index.build() > 0 and emb.texts > 0
    real = mod.export_chunks
    monkeypatch.setattr(mod, "export_chunks", lambda store, key: [
        dataclasses.replace(c, chunk_id=c.chunk_id + "-b2", build_id="b2") for c in real(store, key)])
    emb.texts = 0
    index.build()
    assert emb.texts == 0
    assert all(cid.endswith("-b2") for cid in index.chunks)


def test_no_embedder_raises(tmp_path):
    with pytest.raises(ValueError, match="cần embedder"):
        VersionedIndex(LegalStore(tmp_path / "c.sqlite"))


def test_search_respects_validity_before_ranking(built):
    _, index = built
    day = date(2025, 6, 15)
    res = index.search(QUERY, day, day, k=10)
    assert res and all(c.valid_from <= day and (c.valid_to is None or c.valid_to > day) for c, _ in res)
    assert index.has_dense and not hasattr(index._state, "bm25")


class _StubInner:
    """Arm dense giả: trả Hit theo khóa nội dung với điểm giảm dần."""

    def __init__(self, keys):
        self.keys = keys

    def __len__(self):
        return len(self.keys)

    def search(self, query, k):
        from rag.schema import Hit
        return [Hit(key, 1.0 - i / 10, i + 1, "dense") for i, key in enumerate(self.keys[:k], start=0)]


def test_key_expanding_arm_expands_shared_key_to_all_chunks():
    from rag.temporal.index import KeyExpandingArm
    arm = KeyExpandingArm(_StubInner(["k1", "k2"]), {"k1": ("a", "b", "c"), "k2": ("d",)}, {"a", "b", "c", "d"})
    hits = arm.search("q", 10)
    assert [h.chunk_id for h in hits] == ["a", "b", "c", "d"]
    assert [h.rank for h in hits] == [1, 2, 3, 4] and hits[0].score == hits[2].score > hits[3].score
    assert [h.chunk_id for h in arm.search("q", 2)] == ["a", "b"]


def test_key_expanding_arm_filters_by_allowed_and_handles_empty_and_missing():
    from rag.temporal.index import KeyExpandingArm
    inner = _StubInner(["k1", "ghost", "k2"])
    by_key = {"k1": ("a", "b"), "k2": ("c",)}
    assert KeyExpandingArm(inner, by_key, set()).search("q", 5) == []                      # allowed rỗng
    only_b = KeyExpandingArm(inner, by_key, {"b", "c"}).search("q", 5)
    assert [h.chunk_id for h in only_b] == ["b", "c"]                                      # chunk ngoài allowed bị bỏ
    assert [h.chunk_id for h in KeyExpandingArm(inner, {}, {"a"}).search("q", 5)] == []   # khóa thiếu trong by_key
