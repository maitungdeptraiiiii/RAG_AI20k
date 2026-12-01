"""Khóa vector theo nội dung: uuid5(model, task, sha256(NFC văn bản được embed))."""

from __future__ import annotations

import hashlib
import uuid

from rag.index.embedder import Embedder
from rag.schema import nfc

PASSAGE_TASK = "retrieval.passage"
_NS = uuid.UUID("0b7e5d52-8c1f-4e0a-b6f3-5a1c9d2e7f44")


def content_key(embedder: Embedder, text: str) -> str:
    digest = hashlib.sha256(nfc(text).encode("utf-8")).hexdigest()
    return str(uuid.uuid5(_NS, f"{embedder.model_id}\n{PASSAGE_TASK}\n{digest}"))
