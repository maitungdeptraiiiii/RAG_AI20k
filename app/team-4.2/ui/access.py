"""Tài khoản cục bộ cho UI: kho người dùng SQLite, băm scrypt, tạo tài khoản từ môi trường.

Phần 1 (Task 2) — chỉ lớp tài khoản. Phiên (Task 3) và chính sách route (Task 4) bổ sung ở file này.
Không bao giờ ghi log / in mật khẩu hay giá trị băm.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import logging
import re
import secrets
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

log = logging.getLogger("rag.access")

ROLES = ("admin", "user")
RESERVED = frozenset({"system", "scheduler"})

_USERNAME = re.compile(r"[a-z0-9_.-]{3,32}")
_MIN_PASSWORD = 8
_N, _R, _P, _DKLEN = 2**14, 8, 1, 32
_SALT_BYTES = 16


@dataclass(frozen=True)
class Principal:
    username: str
    role: str  # "admin" | "user"


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=_DKLEN, maxmem=128 * n * r * 2
    )


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(_scrypt(password, salt, _N, _R, _P))}"


def _check_hash(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, want = stored.split("$")
        if scheme != "scrypt":
            return False
        got = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(got, base64.b64decode(want))
    except (ValueError, binascii.Error):
        return False


_DUMMY_HASH: str | None = None


def _dummy_hash() -> str:
    """Băm giả để verify tên không tồn tại vẫn tốn một lần scrypt (đều thời gian)."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
    return _DUMMY_HASH


def normalize_username(username: str) -> str:
    return (username or "").strip().lower()


def _validate_username(name: str) -> None:
    if name in RESERVED:
        raise ValueError(f"Tên người dùng '{name}' được dành riêng cho hệ thống.")
    if not _USERNAME.fullmatch(name):
        raise ValueError("Tên người dùng gồm 3–32 ký tự thường: chữ cái a-z, số, '_', '.', '-'.")


def _validate_password(password: str) -> None:
    if not isinstance(password, str) or len(password) < _MIN_PASSWORD:
        raise ValueError(f"Mật khẩu phải có ít nhất {_MIN_PASSWORD} ký tự.")
    try:
        password.encode("utf-8")
    except UnicodeError:  # không đưa ký tự / vị trí lỗi vào thông báo (có thể bị ghi log)
        raise ValueError("Mật khẩu chứa ký tự không hợp lệ (cần mã hóa UTF-8).") from None


class _Conn:
    """Kết nối SQLite ngắn: commit khi thoát êm, rollback khi lỗi, luôn đóng."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def __enter__(self) -> sqlite3.Connection:
        self._c = sqlite3.connect(self._path, timeout=10)
        return self._c

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            if exc_type is None:
                self._c.commit()
            else:
                self._c.rollback()
        finally:
            self._c.close()
        return False


class UserStore:
    """SQLite một bảng `users`; mỗi thao tác mở một kết nối ngắn nên dùng được từ nhiều luồng."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS users ("
                "username TEXT PRIMARY KEY, role TEXT NOT NULL, pw_hash TEXT NOT NULL, "
                "disabled INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, "
                "session_epoch INTEGER NOT NULL DEFAULT 0)"
            )

    def _db(self) -> _Conn:
        return _Conn(self.path)

    def create(self, username: str, password: str, role: str) -> Principal:
        name = normalize_username(username)
        _validate_username(name)
        _validate_password(password)
        if role not in ROLES:
            raise ValueError("Vai trò không hợp lệ: chỉ có 'admin' hoặc 'user'.")
        pw_hash = hash_password(password)
        try:
            with self._db() as db:
                db.execute(
                    "INSERT INTO users(username, role, pw_hash, disabled, created_at) VALUES (?,?,?,0,?)",
                    (name, role, pw_hash, time.time()),
                )
        except sqlite3.IntegrityError:
            raise ValueError(f"Tên người dùng '{name}' đã tồn tại.") from None
        return Principal(name, role)

    def verify(self, username: str, password: str) -> Principal | None:
        name = normalize_username(username)
        with self._db() as db:
            row = db.execute(
                "SELECT role, pw_hash, disabled FROM users WHERE username = ?", (name,)
            ).fetchone()
        stored = row[1] if row else _dummy_hash()
        ok = _check_hash(password if isinstance(password, str) else "", stored)
        if row is None or not ok or row[2]:
            return None
        return Principal(name, row[0])

    def get(self, username: str) -> Principal | None:
        name = normalize_username(username)
        with self._db() as db:
            row = db.execute(
                "SELECT role FROM users WHERE username = ? AND disabled = 0", (name,)
            ).fetchone()
        return Principal(name, row[0]) if row else None

    def exists(self, username: str) -> bool:
        with self._db() as db:
            return db.execute(
                "SELECT 1 FROM users WHERE username = ?", (normalize_username(username),)
            ).fetchone() is not None

    def set_password(self, username: str, password: str) -> None:
        _validate_password(password)
        name = normalize_username(username)
        pw_hash = hash_password(password)
        with self._db() as db:
            cur = db.execute("UPDATE users SET pw_hash = ?, session_epoch = session_epoch + 1 WHERE username = ?", (pw_hash, name))
        if cur.rowcount == 0:
            raise ValueError(f"Không có người dùng '{name}'.")

    def set_disabled(self, username: str, disabled: bool) -> None:
        name = normalize_username(username)
        with self._db() as db:
            cur = db.execute(
                "UPDATE users SET disabled = ?, session_epoch = session_epoch + 1 WHERE username = ?", (1 if disabled else 0, name)
            )
        if cur.rowcount == 0:
            raise ValueError(f"Không có người dùng '{name}'.")

    def list(self) -> list[Principal]:
        return [Principal(u, r) for u, r, _ in self.list_with_status()]

    def list_with_status(self) -> list[tuple[str, str, bool]]:
        """(tên, vai trò, đã khóa) của mọi tài khoản, kể cả đã khóa — dùng cho CLI quản trị."""
        with self._db() as db:
            rows = db.execute(
                "SELECT username, role, disabled FROM users ORDER BY created_at, username"
            ).fetchall()
        return [(u, r, bool(d)) for u, r, d in rows]

    def epoch(self, username: str) -> int:
        """Số thế hệ phiên của người dùng (0 nếu không có); đưa vào cookie để vô hiệu cookie cũ."""
        with self._db() as db:
            row = db.execute(
                "SELECT session_epoch FROM users WHERE username = ?", (normalize_username(username),)
            ).fetchone()
        return int(row[0]) if row else 0

    def bump_epoch(self, username: str) -> None:
        with self._db() as db:
            db.execute(
                "UPDATE users SET session_epoch = session_epoch + 1 WHERE username = ?",
                (normalize_username(username),),
            )


def bootstrap_users(store: UserStore, env: Mapping[str, str]) -> list[str]:
    """Tạo tài khoản đầu tiên từ biến môi trường; trả tên đã tạo. Đã có thì bỏ qua (không đổi mật khẩu)."""
    created: list[str] = []
    for prefix, role, required in (("ADMIN", "admin", True), ("DEMO_USER", "user", False)):
        name_key, pw_key = f"{prefix}_USERNAME", f"{prefix}_PASSWORD"
        username, password = env.get(name_key, ""), env.get(pw_key, "")
        if not username or not password:
            if required or username or password:
                log.warning(
                    "Thiếu biến môi trường %s hoặc %s: không tạo tài khoản %s.", name_key, pw_key, role
                )
            continue
        if store.exists(username):
            continue
        try:
            created.append(store.create(username, password, role).username)
        except ValueError as exc:
            log.warning("Không tạo được tài khoản %s từ %s/%s: %s", role, name_key, pw_key, exc)
    return created
