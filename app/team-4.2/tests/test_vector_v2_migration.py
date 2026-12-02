"""Task 11 (Đợt 3): điền `vector-v2` từ cache, ước lượng chi phí, đo bằng HashEmbedder (không gọi API thật)."""
from datetime import date, datetime, timezone

import pytest

from rag.index.content_key import content_key
from rag.index.embedder import HashEmbedder
from rag.index.vector_index import VectorIndex
from rag.index.vector_v2 import estimate_cost, migrate
from rag.legal.keys import document_key
from rag.legal.models import LegalDocument
from rag.legal.rawfiles import write_text
from rag.legal.service import LegalService
from rag.legal.store import LegalStore
from rag.temporal.index import VersionedIndex

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
N_DOCS, N_ART = 20, 5


def _law(n: int, edited: bool = False) -> str:
    arts = []
    for a in range(1, N_ART + 1):
        extra = " Nội dung đã được sửa đổi hoàn toàn." if edited and a == 3 else ""
        arts.append(f"Điều {a}. Quy định số {a} của luật {n}\nNgười thực hiện hành vi số {a} theo luật {n} phải tuân thủ "
                    f"các điều kiện riêng biệt thứ {n * 10 + a}.{extra}")
    return f"Luật số: {n}/2024/QH15\nLUẬT\nTHỬ NGHIỆM {n}\n" + "\n".join(arts) + \
        f"\nĐiều {N_ART + 1}. Hiệu lực thi hành\nLuật này có hiệu lực thi hành từ ngày 01 tháng 8 năm 2024.\n"


def _put(store: LegalStore, raw, n: int, edited: bool = False) -> str:
    key = document_key("Luật", f"{n}/2024/QH15")
    path, checksum = write_text(raw, key, _law(n, edited))
    store.upsert_document(LegalDocument(key, "1", f"Luật thử nghiệm {n}", "Luật", f"{n}/2024/QH15", "Quốc hội",
                                        date(2024, 1, 1), None, None, None, False, str(path), checksum, NOW))
    return key


@pytest.fixture
def world(tmp_path):
    store = LegalStore(tmp_path / "catalog.sqlite")
    for n in range(1, N_DOCS + 1):
        _put(store, tmp_path / "raw", n)
    svc = LegalService(store, now=lambda: NOW)
    svc.build_all()
    return tmp_path, store, svc


def _dense(emb):
    return VectorIndex(emb, key_fn=lambda c: content_key(emb, c.index_text))


def _texts(emb) -> int:
    return sum(len(c) for c in emb.calls)


def test_migrate_dry_run_never_calls_embedder(world):
    _, store, _ = world
    emb = HashEmbedder(dim=16)
    rep = migrate(store, emb, dense=_dense(emb), dry_run=True)
    assert emb.calls == []
    assert rep["chunks"] > 0 and rep["keys_missing"] == rep["keys"] and rep["keys_present"] == 0


def test_migrate_dry_run_without_store_creates_nothing(world):
    _, store, _ = world
    emb = HashEmbedder(dim=16)
    rep = migrate(store, emb, dense=None, dry_run=True)
    assert rep["keys_missing"] == rep["keys"] and emb.calls == []


def test_migrate_counts_unique_keys_less_than_chunks(world):
    tmp, store, svc = world
    # cùng nội dung ở hai văn bản khác nhau ⇒ cùng khóa; ở đây dùng chunk lịch sử trùng: sửa luật 1 điều khác để có phiên bản
    emb = HashEmbedder(dim=16)
    dense = _dense(emb)
    rep = migrate(store, emb, dense=dense)
    assert rep["keys"] <= rep["chunks"]
    rep2 = migrate(store, emb, dense=dense)
    assert rep2["keys_missing"] == 0 and rep2["keys_present"] == rep["keys"]
    # văn bản sửa một Điều: bản cũ + mới của các Điều không đổi dùng chung khóa ⇒ keys < chunks
    _put(store, tmp / "raw", 1, edited=True)
    svc.build_all()
    idx = VersionedIndex(store, dense=dense)
    chunks, _, _, rows = idx.collect()
    keys = {dense.key_fn(r) for r in rows}
    assert len(keys) < len(rows)


def test_change_one_article_embeds_only_new_chunks(world):
    tmp, store, svc = world
    emb = HashEmbedder(dim=16)
    dense = _dense(emb)
    a = VersionedIndex(store, dense=dense)
    a.build()
    first = _texts(emb)
    assert first > 0
    _put(store, tmp / "raw", 7, edited=True)           # sửa 1 Điều của 1 trong N luật
    svc.build_all()
    b = VersionedIndex(store, dense=dense)
    b.build()
    second = _texts(emb) - first
    new_keys = {k for k in b._state.by_key} - {k for k in a._state.by_key}
    assert second == len(new_keys) and 0 < second <= 3
    cost = estimate_cost(a, b)
    assert cost["keys_new"] == second and cost["reuse_ratio"] > 0.95
    assert cost["chunks_new"] >= cost["keys_new"] and cost["keys_reused"] == len(a._state.by_key) - 0 - sum(
        1 for k in a._state.by_key if k not in b._state.by_key)


def test_old_vector_dir_untouched(world):
    tmp, store, _ = world
    old = tmp / "legal" / "vector"
    old.mkdir(parents=True)
    (old / "marker.txt").write_text("giữ nguyên", encoding="utf-8")
    emb = HashEmbedder(dim=16)
    migrate(store, emb, dense=_dense(emb))
    assert (old / "marker.txt").read_text(encoding="utf-8") == "giữ nguyên"


def test_migrate_verifies_manifest_ok(world):
    _, store, _ = world
    emb = HashEmbedder(dim=16)
    rep = migrate(store, emb, dense=_dense(emb))
    assert rep["errors"] == []


def test_cli_dry_run_needs_no_key(world, monkeypatch, capsys):
    tmp, store, _ = world
    from rag.index import vector_v2

    monkeypatch.setattr(vector_v2, "_open_store", lambda settings, snapshot: (store, "s-test"))
    monkeypatch.setattr(vector_v2, "_settings", lambda: __import__("types").SimpleNamespace(
        embed_model="hash-16", embed_dim=16, data_dir=tmp))
    assert vector_v2.main(["migrate", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "chunk" in out and "cần embed" in out and not (tmp / "legal" / "vector-v2").exists()
