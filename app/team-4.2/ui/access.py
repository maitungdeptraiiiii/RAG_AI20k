"""Tài khoản cục bộ cho UI: kho người dùng SQLite, băm scrypt, tạo tài khoản từ môi trường.

Task 2: lớp tài khoản. Task 3: phiên đăng nhập ký, /api/auth/*, kiểm Origin / Host, giới hạn đoán mật khẩu.
Chính sách route (Task 4) bổ sung ở file này.
Không bao giờ ghi log / in mật khẩu, giá trị băm hay giá trị cookie.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import logging
import math
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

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


# ───────────────────────── Phiên đăng nhập (Task 3) ─────────────────────────

SESSION_COOKIE = "rag_session"
SESSION_MAX_AGE = 43200  # 12 giờ
_SECRET_BYTES = 32
_THROTTLE_LIMIT = 5
_THROTTLE_WINDOW = 300.0
_THROTTLE_MAX_KEYS = 10_000
_MAX_PASSWORD_LEN = 1024
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_DEFAULT_CORS = "http://127.0.0.1:5173,http://localhost:5173"
GENERIC_LOGIN_ERROR = "Sai tên đăng nhập hoặc mật khẩu"


class AccessSetupError(RuntimeError):
    """Kho tài khoản / khóa phiên không dùng được (thư mục, quyền, đĩa). Thông điệp tiếng Việt, không chứa bí mật."""


class Unauthorized(Exception):
    """Chưa đăng nhập."""


def principal_of(request) -> Principal | None:
    return request.scope.get("principal")


def require_principal(request) -> Principal:
    p = principal_of(request)
    if p is None:
        raise Unauthorized()
    return p


def _fresh_state() -> dict:
    return {
        "auth_dir": None, "env": None, "clock": time.monotonic,
        "store": None, "secret": None, "throttle": {},
    }


_state: dict = _fresh_state()
_lock = threading.RLock()


def configure(
    *, auth_dir: Callable[[], Path], env: Mapping[str, str] | None = None,
    clock: Callable[[], float] | None = None,
) -> None:
    """Server đăng ký nơi đặt dữ liệu tài khoản. Kho / khóa phiên dựng lười ở lần dùng đầu."""
    with _lock:
        _state.update(_fresh_state())
        _state["auth_dir"], _state["env"] = auth_dir, env
        if clock is not None:
            _state["clock"] = clock


def reset_for_tests() -> None:
    with _lock:
        _state.update(_fresh_state())


def _env() -> Mapping[str, str]:
    return _state["env"] if _state["env"] is not None else os.environ


def _best_effort_chmod(path: Path, mode: int) -> None:
    try:
        os.chmod(path, mode)
    except OSError:  # ví dụ Windows / hệ tệp không hỗ trợ
        pass


def _auth_dir() -> Path:
    if _state["auth_dir"] is None:
        raise AccessSetupError("Chưa cấu hình thư mục tài khoản (access.configure).")
    return Path(_state["auth_dir"]())


def _setup_error(d: Path | None, exc: Exception) -> AccessSetupError:
    log.error("Không khởi tạo được kho tài khoản: %s: %s", type(exc).__name__, exc)
    where = f" tại thư mục '{d}'" if d is not None else ""
    return AccessSetupError(
        f"Không khởi tạo được kho tài khoản{where}. "
        "Kiểm tra thư mục (AUTH_DIR) có tồn tại, ghi được và còn dung lượng đĩa."
    )


def _store() -> UserStore:
    """Kho tài khoản, dựng lười và tạo tài khoản đầu tiên từ môi trường ở lần gọi đầu."""
    with _lock:
        if _state["store"] is not None:
            return _state["store"]
        d = None
        try:
            d = _auth_dir()
            d.mkdir(parents=True, exist_ok=True)
            _best_effort_chmod(d, 0o700)
            store = UserStore(d / "users.sqlite")
            _best_effort_chmod(store.path, 0o600)
            bootstrap_users(store, _env())
        except AccessSetupError:
            raise
        except (sqlite3.OperationalError, OSError) as exc:
            raise _setup_error(d, exc) from None
        _state["store"] = store
        return store


def _secret() -> str:
    """Khóa ký cookie: SESSION_SECRET nếu đặt, nếu không thì <auth_dir>/session.key (tạo một lần, 32 byte ngẫu nhiên)."""
    with _lock:
        if _state["secret"] is not None:
            return _state["secret"]
        env_secret = _env().get("SESSION_SECRET", "")
        if env_secret:
            _state["secret"] = env_secret
            return env_secret
        d = None
        try:
            d = _auth_dir()
            d.mkdir(parents=True, exist_ok=True)
            _best_effort_chmod(d, 0o700)
            key = d / "session.key"
            raw = key.read_bytes() if key.exists() else b""
            if len(raw) < _SECRET_BYTES:
                raw = os.urandom(_SECRET_BYTES)
                tmp = d / f".session.key.{secrets.token_hex(4)}.tmp"
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(raw)
                try:
                    os.link(tmp, key)  # tạo nguyên tử, không ghi đè khóa của tiến trình khác
                except FileExistsError:
                    raw = key.read_bytes()
                finally:
                    tmp.unlink(missing_ok=True)
            _best_effort_chmod(key, 0o600)
        except AccessSetupError:
            raise
        except OSError as exc:
            raise _setup_error(d, exc) from None
        if len(raw) < _SECRET_BYTES:
            raise _setup_error(d, ValueError("session.key quá ngắn"))
        _state["secret"] = raw.hex()
        return _state["secret"]


def ensure_ready() -> None:
    """Dựng kho + khóa phiên ngay (server gọi lúc khởi động để lỗi cấu hình hiện sớm, rõ ràng)."""
    _store()
    _secret()


# ── Giới hạn đoán mật khẩu ──

def _throttle_check_and_reserve(key: tuple[str, str]) -> int | None:
    """None nếu được thử (và ghi nhận ngay một lần thử); ngược lại số giây phải chờ.

    Ghi nhận trước khi băm để các yêu cầu song song không lách được giới hạn; thành công thì xóa bộ đếm."""
    now = _state["clock"]()
    table: dict = _state["throttle"]
    dq = table.get(key)
    if dq is not None:
        while dq and now - dq[0] >= _THROTTLE_WINDOW:
            dq.popleft()
        if not dq:
            del table[key]
            dq = None
    if dq is not None and len(dq) >= _THROTTLE_LIMIT:
        return max(1, math.ceil(dq[0] + _THROTTLE_WINDOW - now))
    if dq is None:
        if len(table) >= _THROTTLE_MAX_KEYS:
            for k in [k for k, v in table.items() if now - v[-1] >= _THROTTLE_WINDOW]:
                del table[k]
            while len(table) >= _THROTTLE_MAX_KEYS:  # vẫn đầy: bỏ khóa cũ nhất (dict giữ thứ tự thêm)
                del table[next(iter(table))]
        dq = table[key] = deque(maxlen=_THROTTLE_LIMIT)
    dq.append(now)
    return None


def _throttle_clear(key: tuple[str, str]) -> None:
    _state["throttle"].pop(key, None)


# ── Route /api/auth/* ──

def _err(message: str, status: int, **kw) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status, **kw)


async def _login(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except ValueError:
        body = None
    username = body.get("username") if isinstance(body, dict) else None
    password = body.get("password") if isinstance(body, dict) else None
    if not isinstance(username, str) or not isinstance(password, str) or len(password) > _MAX_PASSWORD_LEN:
        return _err("Yêu cầu đăng nhập không hợp lệ", 400)
    try:
        store = _store()
    except AccessSetupError as exc:
        return _err(str(exc), 503)
    name = normalize_username(username)
    ip = request.client.host if request.client else "?"
    key = (ip, name[:64])
    wait = _throttle_check_and_reserve(key)
    if wait is not None:
        return _err("Thử sai quá nhiều lần, vui lòng đợi rồi thử lại", 429, headers={"Retry-After": str(wait)})
    principal = await run_in_threadpool(store.verify, name, password)
    if principal is None:
        return _err(GENERIC_LOGIN_ERROR, 401)
    _throttle_clear(key)
    request.session.clear()  # đổi phiên: không giữ gì từ phiên trước
    request.session.update(
        {"u": principal.username, "e": store.epoch(principal.username), "n": secrets.token_hex(8)}
    )
    return JSONResponse({"username": principal.username, "role": principal.role})


async def _logout(request: Request) -> JSONResponse:
    principal = principal_of(request)
    if principal is not None:
        try:
            # cookie cũ chép lại từ trước khi đăng xuất cũng hết hiệu lực
            await run_in_threadpool(_store().bump_epoch, principal.username)
        except AccessSetupError as exc:
            return _err(str(exc), 503)
    request.session.clear()
    return JSONResponse({"ok": True})


async def _me(request: Request) -> JSONResponse:
    try:
        p = require_principal(request)
    except Unauthorized:
        return _err("Chưa đăng nhập", 401)
    return JSONResponse({"username": p.username, "role": p.role})


async def _health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def auth_routes() -> list[Route]:
    return [
        Route("/api/auth/login", _login, methods=["POST"]),
        Route("/api/auth/logout", _logout, methods=["POST"]),
        Route("/api/auth/me", _me, methods=["GET"]),
        Route("/api/health", _health, methods=["GET"]),
    ]


# ── Middleware: Origin / Host → phiên ký → nạp principal ──

def _csv(value: str) -> list[str]:
    return [o.strip() for o in value.split(",") if o.strip()]


def _host_only(host: str) -> str:
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


class _OriginGuard:
    """Chặn POST/PUT/PATCH/DELETE có Origin lạ (CSRF) và, nếu đặt ALLOWED_HOSTS, Host lạ."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        host = headers.get("host", "")
        env = _env()
        allowed_hosts = _csv(env.get("ALLOWED_HOSTS", ""))
        if allowed_hosts and host not in allowed_hosts and _host_only(host) not in allowed_hosts:
            return await _err("Host không hợp lệ", 400)(scope, receive, send)
        origin = headers.get("origin")
        if origin is not None and scope["method"] in _UNSAFE_METHODS:
            allowed = _csv(env.get("CORS_ORIGINS") or _DEFAULT_CORS)
            netloc = urlsplit(origin).netloc
            if not (origin.rstrip("/") in allowed or (netloc and netloc.lower() == host.lower())):
                return await _err("Origin không hợp lệ", 403)(scope, receive, send)
        await self.app(scope, receive, send)


class _LazySession:
    """SessionMiddleware của Starlette, dựng khi có yêu cầu đầu (khóa ký đọc lười, không lúc lắp ứng dụng)."""

    def __init__(self, app) -> None:
        self.app = app
        self._inner = None

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        if self._inner is None:
            try:
                secret = _secret()
            except AccessSetupError as exc:
                if scope["type"] == "http":
                    return await _err(str(exc), 503)(scope, receive, send)
                raise
            self._inner = SessionMiddleware(
                self.app, secret_key=secret, session_cookie=SESSION_COOKIE, max_age=SESSION_MAX_AGE,
                same_site="lax", https_only=_env().get("COOKIE_SECURE", "") == "1",
            )
        await self._inner(scope, receive, send)


def _lookup(username: str, epoch: int) -> Principal | None:
    store = _store()
    try:
        # get() là None nếu không có / đã khóa; epoch của tên lạ là 0 nên không được dựa vào epoch một mình
        p = store.get(username)
        if p is None or store.epoch(username) != epoch:
            return None
        return p
    except sqlite3.OperationalError as exc:
        raise _setup_error(store.path.parent, exc) from None


class _PrincipalLoader:
    """Mỗi request: cookie hợp lệ + tài khoản còn dùng được + đúng đợt phiên -> scope["principal"]; không thì None.

    Vai trò luôn tra lại từ kho, không lấy từ cookie."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        scope["principal"] = None
        sess = scope.get("session") or {}
        username, epoch = sess.get("u"), sess.get("e")
        if isinstance(username, str) and isinstance(epoch, int) and not isinstance(epoch, bool):
            try:
                scope["principal"] = await run_in_threadpool(_lookup, username, epoch)
            except AccessSetupError as exc:
                if scope["type"] == "http":
                    return await _err(str(exc), 503)(scope, receive, send)
                raise
        await self.app(scope, receive, send)


def session_middleware() -> list[Middleware]:
    return [Middleware(_OriginGuard), Middleware(_LazySession), Middleware(_PrincipalLoader)]
