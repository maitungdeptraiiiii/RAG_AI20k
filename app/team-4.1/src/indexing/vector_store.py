"""Lưu và tìm vector. Tuần 1 dùng InMemoryVectorStore (numpy); PgVectorStore thêm khi có DB."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol, runtime_checkable

import numpy as np

from src.domain.documents import Chunk


@runtime_checkable
class VectorStore(Protocol):
    """Khóa là (chunk_id, embedding_model), giống bảng `chunk_embeddings` trong contract."""

    def existing_ids(self, model: str) -> set[str]: ...

    def get_chunks(self, model: str) -> dict[str, Chunk]: ...

    def add(self, model: str, items: list[tuple[Chunk, list[float]]]) -> None: ...

    def update_chunks(self, model: str, chunks: list[Chunk]) -> None: ...

    def retain(self, model: str, chunk_ids: set[str]) -> None: ...

    def delete_doc(self, doc_id: str) -> None: ...

    def search(
        self, model: str, query: list[float], top_k: int, doc_ids: set[str] | None = None
    ) -> list[tuple[Chunk, float]]: ...


class InMemoryVectorStore:
    """Cosine similarity bằng numpy; kết quả giống câu SQL `<=>` của contract.

    score = 1 - cosine distance = cosine similarity; sắp (-score, chunk_id) như
    `order by distance, chunk_id`. Vector được chuẩn hóa (độ dài 1) khi thêm vào.
    """

    def __init__(self) -> None:
        self._rows: dict[str, dict[str, tuple[Chunk, np.ndarray]]] = {}

    def existing_ids(self, model: str) -> set[str]:
        return set(self._rows.get(model, {}))

    def get_chunks(self, model: str) -> dict[str, Chunk]:
        return {chunk_id: c for chunk_id, (c, _) in self._rows.get(model, {}).items()}

    def add(self, model: str, items: list[tuple[Chunk, list[float]]]) -> None:
        """Upsert theo chunk_id: chunk đã có thì ghi đè cả chunk lẫn vector."""
        rows = self._rows.setdefault(model, {})
        for chunk, vector in items:
            rows[chunk.chunk_id] = (chunk, _unit(vector))

    def update_chunks(self, model: str, chunks: list[Chunk]) -> None:
        """Thay metadata chunk, giữ vector cũ. Chunk chưa có embedding thì bỏ qua."""
        rows = self._rows.get(model, {})
        for chunk in chunks:
            if chunk.chunk_id in rows:
                rows[chunk.chunk_id] = (chunk, rows[chunk.chunk_id][1])

    def retain(self, model: str, chunk_ids: set[str]) -> None:
        """Xóa embedding của chunk không còn trong `chunk_ids` (snapshot chunk hiện tại)."""
        rows = self._rows.get(model, {})
        for chunk_id in [k for k in rows if k not in chunk_ids]:
            del rows[chunk_id]

    def delete_doc(self, doc_id: str) -> None:
        for rows in self._rows.values():
            for chunk_id in [k for k, (c, _) in rows.items() if c.doc_id == doc_id]:
                del rows[chunk_id]

    def search(
        self, model: str, query: list[float], top_k: int, doc_ids: set[str] | None = None
    ) -> list[tuple[Chunk, float]]:
        if top_k <= 0:
            return []
        rows = [
            (c, v)
            for c, v in self._rows.get(model, {}).values()
            if doc_ids is None or c.doc_id in doc_ids
        ]
        if not rows:
            return []
        scores = np.stack([v for _, v in rows]) @ _unit(query)
        ranked = sorted(
            ((c, float(s)) for (c, _), s in zip(rows, scores, strict=True)),
            key=lambda x: (-x[1], x[0].chunk_id),
        )
        return ranked[:top_k]

    def save(self, path: Path) -> None:
        """Ghi ra .npz (không dùng pickle). Ghi file tạm rồi đổi tên để không hỏng file cũ."""
        arrays: dict[str, np.ndarray] = {}
        non_empty = sorted((m, rows) for m, rows in self._rows.items() if rows)
        for i, (model, rows) in enumerate(non_empty):
            arrays[f"m{i}_model"] = np.array(model)
            arrays[f"m{i}_chunks"] = np.array([c.model_dump_json() for c, _ in rows.values()])
            arrays[f"m{i}_vectors"] = np.stack([v for _, v in rows.values()])
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with tmp.open("wb") as f:
            np.savez(f, **arrays)
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: Path) -> InMemoryVectorStore:
        store = cls()
        with np.load(path, allow_pickle=False) as data:
            i = 0
            while f"m{i}_model" in data:
                model = str(data[f"m{i}_model"])
                chunks = [Chunk.model_validate_json(s) for s in data[f"m{i}_chunks"]]
                vectors = data[f"m{i}_vectors"]
                store._rows[model] = {
                    c.chunk_id: (c, v) for c, v in zip(chunks, vectors, strict=True)
                }
                i += 1
        return store


def _unit(vector: list[float] | np.ndarray) -> np.ndarray:
    v = np.asarray(vector, dtype=np.float32)
    norm = np.linalg.norm(v)
    return v / norm if norm > 0 else v
