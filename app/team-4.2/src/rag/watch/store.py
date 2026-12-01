"""Kho trạng thái W05 (spec 2026-11-29-w05-law-change-impact-design §7): mục duyệt, audit, lần kiểm nguồn, bản phát
hành, cảnh báo, số liệu — một file SQLite. Mỗi chuyển trạng thái và dòng audit của nó ghi trong CÙNG một giao dịch."""
from __future__ import annotations

import json
import secrets
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

ItemKind = Literal["law_change", "source_error", "pack_change", "impact", "amendment"]

# Trạng thái kế tiếp hợp lệ. Sửa nội dung = chuyển về chính trạng thái nháp tương ứng (có payload).
TRANSITIONS: dict[str, dict[str, set[str]]] = {
    "law_change": {
        "detected": {"detected", "analyzing", "rejected"},
        "analyzing": {"analyzing", "applied", "held"},      # tự chuyển: ghi diff / digest trong lúc phân tích
        "held": {"held", "analyzing", "rejected"},
        "applied": {"rolled_back"},
        "rolled_back": set(), "rejected": set(),
        # trạng thái của luồng duyệt tay cũ: giữ để đọc và khép các hàng đã có, không mục mới nào đi vào
        "approved": {"published", "blocked"},
        "blocked": {"detected", "rejected"},
        "published": {"rolled_back"},
    },
    "source_error": {"open": {"dismissed"}, "dismissed": set()},
    "pack_change": {
        "proposed": {"proposed", "approved", "rejected"},
        "approved": {"published", "blocked", "proposed"},
        "blocked": {"proposed", "rejected"},
        "published": set(), "rejected": set(),
    },
    "impact": {
        "open": {"open", "action_needed", "info", "missing_facts"},
        "missing_facts": {"action_needed", "info", "missing_facts"},
        "action_needed": {"action_needed", "info", "missing_facts"},
        "info": {"action_needed", "info", "missing_facts"},
        "stale": set(),
    },
    "amendment": {
        "brief": {"brief", "outline", "rejected"},
        "outline": {"brief", "outline", "draft", "rejected"},
        "draft": {"brief", "outline", "draft", "checked", "rejected"},
        "checked": {"brief", "outline", "draft", "approved", "rejected"},
        "approved": {"brief", "outline", "draft", "published", "rejected"},
        "published": set(), "rejected": set(),
    },
}
STALE_FROM_ANY = {"impact"}          # mục ảnh hưởng của bản phát hành cũ -> stale từ mọi trạng thái còn mở

_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (item_id TEXT PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL, title TEXT NOT NULL,
    dedupe_key TEXT UNIQUE, release_id TEXT, contract_id TEXT, payload TEXT NOT NULL, content_version INTEGER NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, seq INTEGER);
CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT NOT NULL, actor TEXT NOT NULL,
    action TEXT NOT NULL, from_state TEXT, to_state TEXT NOT NULL, diff TEXT, content_version INTEGER NOT NULL,
    reason TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS watch_runs (run_id TEXT PRIMARY KEY, mode TEXT NOT NULL, started_at TEXT NOT NULL,
    finished_at TEXT, checked INTEGER, new INTEGER, errors INTEGER, error TEXT, seq INTEGER);
CREATE TABLE IF NOT EXISTS releases (seq INTEGER PRIMARY KEY AUTOINCREMENT, release_id TEXT UNIQUE NOT NULL,
    data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alerts (alert_id INTEGER PRIMARY KEY AUTOINCREMENT, release_id TEXT NOT NULL,
    contract_id TEXT NOT NULL, rule_key TEXT NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL, item_id TEXT,
    created_at TEXT NOT NULL, closed_at TEXT, closed_by TEXT, UNIQUE (release_id, contract_id, rule_key));
CREATE TABLE IF NOT EXISTS metrics (seq INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, value REAL NOT NULL,
    labels TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""


class InvalidTransition(ValueError):
    pass


class StaleItemError(ValueError):
    """Mục đã bị người khác sửa sau phiên bản mà người gọi đang xem."""


class BusyError(StaleItemError):
    """Đang có thao tác phát hành khác (duyệt luật / duyệt gói / rollback) ở tiến trình hoặc luồng khác."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Item:
    item_id: str
    kind: str
    state: str
    title: str
    dedupe_key: str | None
    release_id: str | None
    contract_id: str | None
    payload: dict
    content_version: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class AuditRow:
    item_id: str
    actor: str
    action: str
    from_state: str | None
    to_state: str
    diff: dict | None
    content_version: int
    reason: str | None
    at: datetime


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _diff(before: dict, after: dict) -> dict:
    return {k: {"before": before.get(k), "after": after.get(k)}
            for k in sorted(set(before) | set(after)) if before.get(k) != after.get(k)}


class WorkflowStore:
    def __init__(self, path: Path, *, now: Callable[[], datetime] = utcnow) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.now = now
        with self._db(write=False) as c:
            c.executescript(_SCHEMA)

    @contextmanager
    def _db(self, write: bool = True) -> Iterator[sqlite3.Connection]:
        """Ghi: `BEGIN IMMEDIATE` giữ khóa ghi từ bước kiểm (trạng thái, phiên bản, khóa chống lặp) tới bước ghi, nên hai
        tiến trình / luồng không thể cùng qua bước kiểm (review I2). Đọc: không mở giao dịch."""
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                if write:
                    conn.execute("ROLLBACK")
                raise
            if write:
                conn.execute("COMMIT")
        finally:
            conn.close()

    @staticmethod
    def _next(c: sqlite3.Connection, name: str) -> int:
        c.execute("INSERT INTO counters VALUES (?, 1) ON CONFLICT(name) DO UPDATE SET value = value + 1", (name,))
        return int(c.execute("SELECT value FROM counters WHERE name=?", (name,)).fetchone()[0])

    # --- mục ---------------------------------------------------------------------------

    @staticmethod
    def _item(row: tuple) -> Item:
        iid, kind, state, title, dk, rel, cid, payload, ver, created, updated = row
        return Item(iid, kind, state, title, dk, rel, cid, json.loads(payload), ver, datetime.fromisoformat(created),
                    datetime.fromisoformat(updated))

    _COLS = ("item_id, kind, state, title, dedupe_key, release_id, contract_id, payload, content_version, created_at, "
             "updated_at")

    def create(self, kind: str, state: str, title: str, payload: dict, *, actor: str, dedupe_key: str | None = None,
               release_id: str | None = None, contract_id: str | None = None) -> Item | None:
        """Mục mới + dòng audit `create`. `dedupe_key` đã có (ở bất kỳ trạng thái nào) -> None, không ghi gì."""
        if kind not in TRANSITIONS or state not in TRANSITIONS[kind]:
            raise InvalidTransition(f"Trạng thái {state!r} không hợp lệ cho {kind!r}")
        if not actor.strip():
            raise ValueError("Cần tên người thực hiện")
        at = self.now().isoformat()
        with self._db() as c:
            if dedupe_key is not None and c.execute("SELECT 1 FROM items WHERE dedupe_key=?", (dedupe_key,)).fetchone():
                return None
            seq = self._next(c, "item")
            iid = f"{kind}-{seq:04d}"
            c.execute(f"INSERT INTO items ({self._COLS}, seq) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                      (iid, kind, state, title, dedupe_key, release_id, contract_id, _dump(payload), at, at, seq))
            c.execute("INSERT INTO audit (item_id, actor, action, from_state, to_state, diff, content_version, reason, at)"
                      " VALUES (?, ?, 'create', NULL, ?, NULL, 1, NULL, ?)", (iid, actor, state, at))
        return self.get(iid)

    def get(self, item_id: str) -> Item:
        with self._db(write=False) as c:
            row = c.execute(f"SELECT {self._COLS} FROM items WHERE item_id=?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        return self._item(row)

    def list(self, kind: str | None = None, states: Iterable[str] | None = None, *,
             release_id: str | None = None, contract_id: str | None = None) -> list[Item]:
        sql, args = f"SELECT {self._COLS} FROM items WHERE 1=1", []
        if kind is not None:
            sql, args = sql + " AND kind=?", [*args, kind]
        if states is not None:
            states = list(states)
            sql, args = sql + f" AND state IN ({','.join('?' * len(states))})", [*args, *states]
        if release_id is not None:
            sql, args = sql + " AND release_id=?", [*args, release_id]
        if contract_id is not None:
            sql, args = sql + " AND contract_id=?", [*args, contract_id]
        with self._db(write=False) as c:
            rows = c.execute(sql + " ORDER BY seq", args).fetchall()
        return [self._item(r) for r in rows]

    def transition(self, item_id: str, to_state: str, *, actor: str, action: str, reason: str | None = None,
                   payload: dict | None = None, expected_version: int | None = None,
                   release_id: str | None = None) -> Item:
        if not actor or not actor.strip():
            raise ValueError("Cần tên người thực hiện")
        if action == "reject" and not (reason or "").strip():
            raise ValueError("Từ chối phải có lý do")
        at = self.now().isoformat()
        with self._db() as c:
            row = c.execute(f"SELECT {self._COLS} FROM items WHERE item_id=?", (item_id,)).fetchone()
            if row is None:
                raise KeyError(item_id)
            item = self._item(row)
            if expected_version is not None and expected_version != item.content_version:
                raise StaleItemError(f"Mục {item_id} đã đổi (phiên bản {item.content_version}, bạn đang xem "
                                     f"{expected_version}) — hãy tải lại")
            allowed = TRANSITIONS[item.kind].get(item.state, set())
            stale_ok = to_state == "stale" and item.kind in STALE_FROM_ANY and item.state != "stale"
            if to_state not in allowed and not stale_ok:
                raise InvalidTransition(f"Không chuyển được {item.kind} từ {item.state!r} sang {to_state!r}")
            diff, version, new_payload = None, item.content_version, item.payload
            if payload is not None and payload != item.payload:
                diff, version, new_payload = _diff(item.payload, payload), version + 1, payload
            c.execute("UPDATE items SET state=?, payload=?, content_version=?, updated_at=?, "
                      "release_id=COALESCE(?, release_id) WHERE item_id=?",
                      (to_state, _dump(new_payload), version, at, release_id, item_id))
            c.execute("INSERT INTO audit (item_id, actor, action, from_state, to_state, diff, content_version, reason, at)"
                      " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (item_id, actor, action, item.state, to_state, _dump(diff) if diff else None, version, reason, at))
        return self.get(item_id)

    def audit(self, item_id: str | None = None) -> list[AuditRow]:
        sql = "SELECT item_id, actor, action, from_state, to_state, diff, content_version, reason, at FROM audit"
        with self._db(write=False) as c:
            rows = (c.execute(sql + " WHERE item_id=? ORDER BY seq", (item_id,)) if item_id
                    else c.execute(sql + " ORDER BY seq")).fetchall()
        return [AuditRow(r[0], r[1], r[2], r[3], r[4], json.loads(r[5]) if r[5] else None, r[6], r[7],
                         datetime.fromisoformat(r[8])) for r in rows]

    # --- cảnh báo ----------------------------------------------------------------------

    def add_alert(self, release_id: str, contract_id: str, rule_key: str, level: str, message: str,
                  item_id: str | None) -> bool:
        with self._db() as c:
            if c.execute("SELECT 1 FROM alerts WHERE contract_id=? AND rule_key=? AND closed_at IS NULL",
                         (contract_id, rule_key)).fetchone():
                return False                    # cùng hợp đồng + quy định còn cảnh báo mở: không báo lặp
            cur = c.execute("INSERT OR IGNORE INTO alerts (release_id, contract_id, rule_key, level, message, item_id, "
                            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (release_id, contract_id, rule_key, level, message, item_id, self.now().isoformat()))
            return cur.rowcount == 1

    def alerts(self, open_only: bool = True, *, contract_id: str | None = None) -> list[dict]:
        where, args = [], []
        if open_only:
            where.append("closed_at IS NULL")
        if contract_id is not None:
            where, args = [*where, "contract_id=?"], [contract_id]
        sql = ("SELECT alert_id, release_id, contract_id, rule_key, level, message, item_id, created_at, closed_at, "
               "closed_by FROM alerts" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY alert_id")
        keys = ("alert_id", "release_id", "contract_id", "rule_key", "level", "message", "item_id", "created_at",
                "closed_at", "closed_by")
        with self._db(write=False) as c:
            return [dict(zip(keys, r)) for r in c.execute(sql, args).fetchall()]

    def close_alert(self, alert_id: int, actor: str) -> None:
        if not actor.strip():
            raise ValueError("Cần tên người thực hiện")
        with self._db() as c:
            if c.execute("UPDATE alerts SET closed_at=?, closed_by=? WHERE alert_id=? AND closed_at IS NULL",
                         (self.now().isoformat(), actor, alert_id)).rowcount != 1:
                raise KeyError(alert_id)

    # --- số liệu, lần kiểm nguồn --------------------------------------------------------

    def record_metric(self, name: str, value: float, labels: dict | None = None) -> None:
        with self._db() as c:
            c.execute("INSERT INTO metrics (name, value, labels, at) VALUES (?, ?, ?, ?)",
                      (name, float(value), _dump(labels or {}), self.now().isoformat()))

    def metrics(self, name: str | None = None, since: datetime | None = None) -> list[dict]:
        sql, args = "SELECT name, value, labels, at FROM metrics WHERE 1=1", []
        if name is not None:
            sql, args = sql + " AND name=?", [*args, name]
        if since is not None:
            sql, args = sql + " AND at>=?", [*args, since.isoformat()]
        with self._db(write=False) as c:
            rows = c.execute(sql + " ORDER BY seq", args).fetchall()
        return [{"name": r[0], "value": r[1], "labels": json.loads(r[2] or "{}"), "at": r[3]} for r in rows]

    def start_run(self, mode: str) -> str:
        with self._db() as c:
            seq = self._next(c, "run")
            rid = f"run-{seq:05d}-{secrets.token_hex(2)}"
            c.execute("INSERT INTO watch_runs (run_id, mode, started_at, seq) VALUES (?, ?, ?, ?)",
                      (rid, mode, self.now().isoformat(), seq))
        return rid

    def finish_run(self, run_id: str, *, checked: int, new: int, errors: int, error: str | None = None) -> None:
        with self._db() as c:
            c.execute("UPDATE watch_runs SET finished_at=?, checked=?, new=?, errors=?, error=? WHERE run_id=?",
                      (self.now().isoformat(), checked, new, errors, error, run_id))

    def runs(self, limit: int = 20) -> list[dict]:
        keys = ("run_id", "mode", "started_at", "finished_at", "checked", "new", "errors", "error")
        with self._db(write=False) as c:
            rows = c.execute(f"SELECT {', '.join(keys)} FROM watch_runs ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(keys, r)) for r in rows]

    # --- bản phát hành (ReleaseManager dùng) -------------------------------------------

    def put_release(self, release_id: str, data: dict) -> None:
        with self._db() as c:
            c.execute("INSERT INTO releases (release_id, data) VALUES (?, ?)", (release_id, _dump(data)))

    def delete_release(self, release_id: str) -> None:
        """Chỉ cho bản phát hành tạo dở (chưa từng thành bản hiện hành)."""
        with self._db() as c:
            c.execute("DELETE FROM releases WHERE release_id=?", (release_id,))

    def update_release(self, release_id: str, data: dict) -> None:
        with self._db() as c:
            if c.execute("UPDATE releases SET data=? WHERE release_id=?", (_dump(data), release_id)).rowcount != 1:
                raise KeyError(release_id)

    def log_event(self, subject: str, *, actor: str, action: str, from_state: str | None, to_state: str,
                  reason: str | None = None, diff: dict | None = None) -> None:
        """Dòng audit cho việc không gắn với một mục duyệt (vd. rollback: subject = "release:<id>")."""
        if not actor.strip():
            raise ValueError("Cần tên người thực hiện")
        with self._db() as c:
            c.execute("INSERT INTO audit (item_id, actor, action, from_state, to_state, diff, content_version, reason, at)"
                      " VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)",
                      (subject, actor, action, from_state, to_state, _dump(diff) if diff else None, reason,
                       self.now().isoformat()))

    def release_rows(self) -> list[dict]:
        with self._db(write=False) as c:
            return [json.loads(r[0]) for r in c.execute("SELECT data FROM releases ORDER BY seq").fetchall()]

    def next_number(self, name: str) -> int:
        with self._db() as c:
            return self._next(c, name)


__all__ = ["AuditRow", "BusyError", "InvalidTransition", "Item", "ItemKind", "StaleItemError", "TRANSITIONS", "WorkflowStore",
           "utcnow"]
