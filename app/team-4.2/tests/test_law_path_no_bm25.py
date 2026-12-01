"""Đường luật không còn BM25 (Task 3 bổ sung phần agent/gates/server)."""

import pytest

from rag.index.embedder import HashEmbedder
from rag.legal.store import LegalStore
from rag.temporal import index as index_mod
from rag.temporal.index import VersionedIndex


def test_versioned_index_has_no_bm25_import():
    assert not hasattr(index_mod, "BM25Index")


def test_versioned_index_requires_embedder(tmp_path):
    with pytest.raises(ValueError, match="cần embedder"):
        VersionedIndex(LegalStore(tmp_path / "c.sqlite"))
    VersionedIndex(LegalStore(tmp_path / "d.sqlite"), HashEmbedder(dim=8))
