"""Test double dùng chung cho unit test retrieval (không gọi API)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.domain.documents import Chunk
from src.retrieval.tokenize import tokenize

FIXTURE = Path(__file__).parents[1] / "fixtures" / "retrieval" / "chunks.jsonl"


def load_chunks() -> list[Chunk]:
    with FIXTURE.open(encoding="utf-8") as f:
        return [Chunk.model_validate(json.loads(line)) for line in f if line.strip()]


class FakeEmbedder:
    """Vector tất định kiểu bag-of-words: mỗi token cộng 1 vào ô hash(token) % dim.

    Text trùng nhiều token thì cosine cao, nên test xếp hạng đoán trước được.
    Ghi lại các lần gọi để kiểm tra chunk đã có embedding không bị embed lại.
    """

    def __init__(self, dim: int = 64, model_name: str = "fake/bow-64") -> None:
        self.dim = dim
        self.model_name = model_name
        self.calls: list[list[str]] = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]

    def _vector(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for token in tokenize(text):
            v[int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim] += 1.0
        return v
