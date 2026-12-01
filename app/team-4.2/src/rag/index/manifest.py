"""Manifest chỉ mục theo snapshot: danh sách chunk (không chứa văn bản), khóa vector, diff so với snapshot cha.
Nằm ở `legal/manifests/<snapshot_id>.json` nên còn nguyên sau khi thư mục snapshot bị nén/dọn. Chỉ kiểm dense."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from rag.legal.chunks import CHUNKER_VERSION, MAX_SYLLABLES
from rag.temporal.index import VersionedIndex

SCHEMA = 1


def default_chunker() -> dict:
    return {"max_syllables": MAX_SYLLABLES, "version": CHUNKER_VERSION}


def _iso(d) -> str | None:
    return d.isoformat() if d is not None else None


def _diff(chunks: list[dict], parent: dict | None) -> dict:
    if parent is None:
        return {"parent_manifest_missing": True}
    pc = parent.get("chunks", [])

    def ident(c):
        return (c["article_id"], c["valid_from"])

    old: dict[tuple, set] = {}
    for c in pc:
        old.setdefault(ident(c), set()).add(c["text_sha"])
    new: dict[tuple, set] = {}
    for c in chunks:
        new.setdefault(ident(c), set()).add(c["text_sha"])
    added = {i[0] for i in new if i not in old}
    changed = {i[0] for i, s in new.items() if i in old and s != old[i]}
    # left_active: Điều đang hoạt động ở cha mà không còn bản nào hoạt động ở con (Điều chỉ bị sửa thì không tính)
    left = ({c["article_id"] for c in pc if c["valid_to"] is None}
            - {c["article_id"] for c in chunks if c["valid_to"] is None})
    return {"added": sorted(added), "changed": sorted(changed), "left_active": sorted(left)}


def build_manifest(index: VersionedIndex, snapshot_id: str, *, parent: dict | None, chunker: dict) -> dict:
    st = index._state
    key_of = {cid: key for key, ids in st.by_key.items() for cid in ids}
    rows = []
    for cid in sorted(st.chunks):
        vc = st.chunks[cid]
        status = vc.verification_status
        rows.append({
            "chunk_id": cid, "key": key_of.get(cid, ""),
            "text_sha": hashlib.sha256(vc.text.encode("utf-8")).hexdigest(),
            "article_id": vc.article_id, "document_key": vc.document_key,
            "valid_from": _iso(vc.valid_from), "valid_to": _iso(vc.valid_to),
            "start_known": vc.start_known, "status": str(getattr(status, "value", status)),
        })
    return {
        "schema": SCHEMA, "snapshot_id": snapshot_id,
        "parent_snapshot_id": parent.get("snapshot_id") if parent else None,
        "embed_model": index.embedder.model_id, "dim": index.embedder.dim, "chunker": chunker,
        "counts": {"chunks": len(rows), "keys": len({r["key"] for r in rows}),
                   "active": sum(1 for r in rows if r["valid_to"] is None)},
        "chunks": rows, "diff": _diff(rows, parent),
    }


def write_manifest(dir: Path, manifest: dict) -> Path:
    dir = Path(dir)
    dir.mkdir(parents=True, exist_ok=True)
    target = dir / f"{manifest['snapshot_id']}.json"
    fd, tmp = tempfile.mkstemp(dir=dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(manifest, f, sort_keys=True, ensure_ascii=False, indent=1)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return target


def read_manifest(dir: Path, snapshot_id: str) -> dict | None:
    try:
        return json.loads((Path(dir) / f"{snapshot_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def verify_manifest(manifest: dict, index: VersionedIndex) -> list[str]:
    errors: list[str] = []
    need = ("schema", "counts", "embed_model", "dim", "chunker", "chunks")
    absent = [k for k in need if k not in manifest]
    if absent:
        return [f"Manifest thiếu trường bắt buộc: {', '.join(absent)}"]
    if manifest["schema"] != SCHEMA:
        return [f"Manifest có schema {manifest['schema']}, chỉ hỗ trợ {SCHEMA}"]
    if manifest["chunker"] != default_chunker():
        errors.append(f"Chunker của manifest {manifest['chunker']} khác hiện tại {default_chunker()}")
    n = len(index.chunks)
    if n != manifest["counts"]["chunks"]:
        errors.append(f"Số chunk của chỉ mục ({n}) khác manifest ({manifest['counts']['chunks']})")
    emb = index.embedder
    if manifest["embed_model"] != emb.model_id or manifest["dim"] != emb.dim:
        errors.append(f"Model/số chiều embedding khác manifest: manifest {manifest['embed_model']}/{manifest['dim']}, "
                      f"hiện tại {emb.model_id}/{emb.dim}")
    dense = index._state.dense
    if any(not c.get("key") for c in manifest["chunks"]):
        errors.append("Manifest có chunk không có khóa nội dung")
    keys = sorted({c.get("key", "") for c in manifest["chunks"] if c.get("key")})
    extra = set(index._state.by_key) ^ set(keys)
    if extra:
        errors.append(f"Tập khóa nội dung của chỉ mục lệch manifest ({len(extra)} khóa khác nhau)")
    present = dense.keys_present(keys) if dense is not None else set()
    missing = [k for k in keys if k not in present]
    if missing:
        errors.append(f"Vector dense thiếu {len(missing)}/{len(keys)} khóa nội dung (phải phủ 100%)")
    return errors
