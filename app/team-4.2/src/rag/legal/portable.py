"""Bản kho luật di động (Docker / máy khác): chỉ snapshot đang công bố, đường dẫn tuyệt đối đổi về thư mục đích.

Kho luật lưu `raw_text_path` tuyệt đối của máy đã nạp văn bản (vd. `D:\\VINAI\\...\\data\\team-4.2\\legal\\raw\\...`),
trong catalog của snapshot và trong `supplements/**/*.json`. Bản di động đổi phần trước `data/team-4.2/legal/` thành
`target_root` để kho chạy được ở nơi khác (xem docs/W05_CHAY_MAY_KHAC.md).
"""
from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

MARK = "data/team-4.2/legal/"
_COPY_DIRS = ("raw", "attachments", "supplements", "vector-v2")      # `vector` cũ (BM25 / hybrid) không còn dùng


def _rebase(value: str, target_root: str) -> str:
    v = value.replace("\\", "/")
    i = v.find(MARK)
    return target_root.rstrip("/") + "/" + v[i + len(MARK):] if i >= 0 else value


def _walk(obj, target_root: str):
    if isinstance(obj, dict):
        return {k: _walk(v, target_root) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_walk(v, target_root) for v in obj]
    return _rebase(obj, target_root) if isinstance(obj, str) else obj


def prepare_legal(src: Path, out: Path, target_root: str) -> dict:
    """Chép kho `src` sang `out` (chưa tồn tại) ở dạng di động; trả số liệu và các văn bản thiếu file gốc."""
    src, out = Path(src), Path(out)
    if out.exists():
        raise FileExistsError(f"{out} đã tồn tại — xóa trước khi chuẩn bị lại")
    current = (src / "CURRENT").read_text(encoding="utf-8").strip()
    out.mkdir(parents=True)
    shutil.copy2(src / "CURRENT", out / "CURRENT")
    for name in _COPY_DIRS:
        if (src / name).is_dir():
            shutil.copytree(src / name, out / name)
    (out / "snapshots").mkdir()
    shutil.copytree(src / "snapshots" / current, out / "snapshots" / current)
    shutil.copy2(src / "snapshots" / "index.sqlite", out / "snapshots" / "index.sqlite")

    now = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(out / "snapshots" / "index.sqlite") as con:
        con.execute("UPDATE snapshots SET removed_at=? WHERE snapshot_id<>? AND removed_at IS NULL", (now, current))

    rebased, documents, missing = 0, 0, []
    with sqlite3.connect(out / "snapshots" / current / "catalog.sqlite") as con:
        for key, payload in con.execute("SELECT document_key, payload FROM documents").fetchall():
            documents += 1
            data = json.loads(payload)
            new = _walk(data, target_root)
            if new != data:
                con.execute("UPDATE documents SET payload=? WHERE document_key=?",
                            (json.dumps(new, ensure_ascii=False), key))
                rebased += 1
            path = new.get("raw_text_path")
            if path and path.startswith(target_root):
                local = out / path[len(target_root):].lstrip("/")
                if not local.exists():
                    missing.append(path)
    for db in (out / "snapshots" / current / "catalog.sqlite", out / "snapshots" / "index.sqlite"):
        con = sqlite3.connect(db)
        con.execute("VACUUM")             # UPDATE để lại bytes cũ (đường dẫn máy nguồn) trong trang trống
        con.close()
    for f in sorted((out / "supplements").rglob("*.json")) if (out / "supplements").is_dir() else []:
        data = json.loads(f.read_text(encoding="utf-8"))
        new = _walk(data, target_root)
        if new != data:
            f.write_text(json.dumps(new, ensure_ascii=False, indent=2), encoding="utf-8")
            rebased += 1
    return {"snapshot": current, "documents": documents, "rebased": rebased, "missing": missing}


__all__ = ["prepare_legal"]
