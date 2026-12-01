"""Tập tài liệu thường mà Admin đánh dấu "dùng cho User": chỉ những tài liệu này vào câu trả lời Think của User.

Lưu một file JSON (danh sách `doc_id`), ghi nguyên tử; file thiếu / hỏng được coi là rỗng (có log cảnh báo).
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger(__name__)

_write_lock = threading.Lock()        # một tiến trình: đọc-sửa-ghi không chồng lên nhau (mỗi request dựng một đối tượng)


class UserVisibleDocs:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def visible_ids(self) -> frozenset[str]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return frozenset()
        except OSError as exc:
            log.warning("Không đọc được %s (%s) — coi như chưa có tài liệu nào dùng cho User", self.path.name, exc)
            return frozenset()
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
            log.warning("File %s hỏng hoặc sai định dạng — coi như chưa có tài liệu nào dùng cho User", self.path.name)
            return frozenset()
        return frozenset(data)

    def is_visible(self, doc_id: str) -> bool:
        return doc_id in self.visible_ids()

    def set_visible(self, doc_id: str, visible: bool) -> None:
        with _write_lock:
            ids = set(self.visible_ids())
            if visible:
                ids.add(doc_id)
            else:
                ids.discard(doc_id)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            try:
                tmp.write_text(json.dumps(sorted(ids), ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.path)
            finally:
                tmp.unlink(missing_ok=True)
