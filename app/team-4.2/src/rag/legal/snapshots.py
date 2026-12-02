"""Snapshot kho luật: mọi lần ghi dựng một bản sao đầy đủ (staging), kiểm tra, rồi công bố nguyên khối bằng cách
đổi con trỏ `CURRENT`. Người đọc không bao giờ thấy kho dựng dở.

Bố cục trong `legal_dir`:
- `CURRENT`                          một dòng: snapshot_id đang công bố (ghi bằng file tạm + `os.replace`)
- `write.lock`                       khoá ghi toàn kho (một người ghi tại một thời điểm)
- `snapshots/index.sqlite`           metadata các snapshot (bảng `snapshots`)
- `snapshots/<id>/catalog.sqlite`    kho của từng snapshot
- `archive/<id>.sqlite.gz`           snapshot cũ đã nén (+ `.sha256` của catalog gốc); tự giải nén khi cần, không bao giờ xóa
- `raw/`                             text nguồn theo nội dung, dùng chung mọi snapshot (không sao chép)
- `catalog.sqlite`                   kho cũ (trước snapshot): chỉ đọc, sao chép một lần khi bootstrap

Cổng ghi: sau `bind_gateway()` kho chỉ đổi qua `stage` -> `publish(..., record)` / `restore(..., record)` với bản ghi do
chính đối tượng này cấp (`issue_record`); `write` bị từ chối. Chưa gắn cổng (công cụ, test) thì như cũ. Bootstrap và
chuyển đổi kho cũ (lúc khởi tạo, trước khi gắn) là thay đổi của hệ thống.

Khởi tạo: bootstrap (nếu chưa có CURRENT) -> chuyển đổi file text của kho crawl cũ (snapshot `migration` nếu cần)
-> cảnh báo nếu kho cũ có dữ liệu chưa được nhập (`legacy_catalog_warning`).
"""

from __future__ import annotations

import gzip
import hashlib
import logging
import os
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import zlib
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Generic, Literal, TypeVar

from filelock import FileLock, Timeout

from rag.legal.rawfiles import write_text
from rag.legal.service import LegalService
from rag.legal.store import LegalStore

log = logging.getLogger(__name__)

T = TypeVar("T")
SnapshotStatus = Literal["building", "validated", "published", "failed"]

_INDEX_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (seq INTEGER PRIMARY KEY AUTOINCREMENT, snapshot_id TEXT UNIQUE NOT NULL,
    parent_id TEXT, status TEXT NOT NULL, reason TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL,
    published_at TEXT, error TEXT, removed_at TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS pins (snapshot_id TEXT NOT NULL, pinned_by TEXT NOT NULL, pinned_at TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, pinned_by));
"""
_COLUMNS = "snapshot_id, parent_id, status, reason, actor, created_at, published_at, error"
_LEDGER_COLUMNS = ("gateway_item", "gateway_digest")     # bản ghi cổng đã công bố snapshot (thêm sau: `_add_ledger`)
_SELECT = _COLUMNS + ", seq, " + ", ".join(_LEDGER_COLUMNS)
_LEGACY_MTIME = "legacy_catalog_mtime_ns"     # mtime kho cũ lúc bootstrap ("" = lúc đó chưa có kho cũ)
_FAILED_RETENTION = timedelta(days=7)
_BOOTSTRAP_LOCK_TIMEOUT = 60.0
# Windows: open() không có FILE_SHARE_DELETE -> os.replace vào CURRENT lỗi PermissionError khi có người đang đọc nó,
# và đọc CURRENT có thể lỗi đúng lúc đang thay. Thử lại ngắn (~1s tổng).
_RETRY_DELAYS = (0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.4)


def _retry_on_permission(action: Callable[[], T]) -> T:
    for delay in _RETRY_DELAYS:
        try:
            return action()
        except PermissionError:
            time.sleep(delay)
    return action()


@dataclass(frozen=True)
class Snapshot:
    snapshot_id: str            # "s" + yyyymmddHHMMSS + "-" + 6 hex
    parent_id: str | None
    status: SnapshotStatus
    reason: str                 # "bootstrap" | "upload:<upload_id>" | "review:<review_id>" | "cli:build" | "cli:crawl"
    actor: str
    created_at: datetime
    published_at: datetime | None
    error: str | None
    catalog_path: Path          # legal_dir/snapshots/<id>/catalog.sqlite
    seq: int = 0                # thứ tự tạo trong index, tăng dần (không phụ thuộc đồng hồ): so "mới hơn" bằng seq
    gateway_item: str | None = None     # mục đã đưa snapshot qua cổng (None: hệ thống / ghi khi chưa gắn cổng)
    gateway_digest: str | None = None


@dataclass(frozen=True)
class GatewayRecord:
    """Giấy phép công bố một snapshot; chỉ `SnapshotManager.issue_record` cấp (token của đúng đối tượng đó)."""
    item_id: str
    digest: str
    token: object


@dataclass(frozen=True)
class WriteResult(Generic[T]):
    snapshot: Snapshot
    value: T


class WriteLockedError(RuntimeError):
    def __init__(self, message: str = "Đang có lần cập nhật kho khác") -> None:
        super().__init__(message)


class StaleStagingError(RuntimeError):
    """Staging không công bố được: không ở trạng thái `validated`, hoặc kho đã đổi sau khi dựng (cha khác CURRENT)."""


class GatewayRequiredError(RuntimeError):
    def __init__(self, message: str = "Kho luật chỉ được thay đổi qua cổng: thiếu bản ghi cổng hợp lệ") -> None:
        super().__init__(message)


class SnapshotValidationError(RuntimeError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("Kho dựng không hợp lệ: " + "; ".join(problems))
        self.problems = list(problems)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _copy_sqlite(src: Path, dst: Path) -> None:
    """Chép kho sqlite. Nguồn mở `mode=rw`: không còn file -> `sqlite3.OperationalError`, không bao giờ tạo file rỗng
    (nếu tạo, bản chép là một kho rỗng vẫn qua được kiểm tra)."""
    s = sqlite3.connect(src.resolve().as_uri() + "?mode=rw", uri=True)
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        d = sqlite3.connect(dst)
        try:
            s.backup(d)
        finally:
            d.close()
    finally:
        s.close()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _gunzip_sha256(path: Path) -> str:
    """sha256 của nội dung SAU khi giải nén file `.gz` (đọc theo luồng, không nạp hết vào RAM)."""
    h = hashlib.sha256()
    with gzip.open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _legacy_text_fix(path: Path, checksum: str) -> str | None:
    """Text đúng checksum của một file crawl cũ (ghi `text + "\\n"` ở chế độ text: CRLF trên Windows và một "\\n"
    cuối), hoặc None nếu không khôi phục được."""
    text = path.read_text(encoding="utf-8")         # newline phổ dụng: CRLF -> LF
    for cand in ((text[:-1],) if text.endswith("\n") else ()) + (text,):
        if hashlib.sha256(cand.encode("utf-8")).hexdigest() == checksum:
            return cand
    return None


def _count_documents(catalog: Path) -> int | None:
    """Số văn bản trong một kho sqlite, mở CHỈ ĐỌC (không đổi file / mtime). Lỗi -> None."""
    try:
        conn = sqlite3.connect(catalog.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            return int(conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        finally:
            conn.close()
    except sqlite3.Error:
        return None


class SnapshotManager:
    def __init__(self, legal_dir: Path, *, now: Callable[[], datetime] = _utcnow,
                 service_factory: Callable[[LegalStore], LegalService] = LegalService,
                 lock_timeout: float = 0.0) -> None:
        self.legal_dir = Path(legal_dir)
        self.now = now
        self.service_factory = service_factory
        self.lock_timeout = lock_timeout
        self._snapshots_dir = self.legal_dir / "snapshots"
        self._snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.archive_dir = self.legal_dir / "archive"      # tạo lười, khi có snapshot đầu tiên cần nén
        self._index = self._snapshots_dir / "index.sqlite"
        self._pointer = self.legal_dir / "CURRENT"
        self._lock_path = self.legal_dir / "write.lock"
        self._gateway_token: object | None = None
        self._held = threading.local()              # luồng này có đang giữ `write_lock` không
        with self._db() as c:
            c.executescript(_INDEX_SCHEMA)
        self._add_ledger()
        if not self._pointer.exists():
            self._bootstrap()
        self._migrate_legacy_text()
        warning = self.legacy_catalog_warning()
        if warning:
            log.warning("KHO LUẬT CŨ CHƯA ĐƯỢC NHẬP: %s", warning)

    # --- index -------------------------------------------------------------------------

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._index, timeout=30)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _add_ledger(self) -> None:
        """Index tạo bởi phiên bản trước chưa có cột sổ cổng: thêm (an toàn khi đã có / tiến trình khác vừa thêm)."""
        with self._db() as c:
            have = {r[1] for r in c.execute("PRAGMA table_info(snapshots)").fetchall()}
        for name in _LEDGER_COLUMNS:
            if name in have:
                continue
            try:
                with self._db() as c:
                    c.execute(f"ALTER TABLE snapshots ADD COLUMN {name} TEXT")
            except sqlite3.OperationalError as exc:
                if "duplicate column" not in str(exc):
                    raise

    def _catalog(self, snapshot_id: str) -> Path:
        return self._snapshots_dir / snapshot_id / "catalog.sqlite"

    def _archive_path(self, snapshot_id: str) -> Path:
        return self.archive_dir / f"{snapshot_id}.sqlite.gz"

    def _row(self, row: tuple) -> Snapshot:
        sid, parent, status, reason, actor, created, published, error, seq, item, digest = row
        return Snapshot(sid, parent, status, reason, actor, datetime.fromisoformat(created),
                        datetime.fromisoformat(published) if published else None, error, self._catalog(sid), seq,
                        item, digest)

    def _new_id(self) -> str:
        return "s" + self.now().strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(3)

    def _insert(self, snapshot_id: str, parent_id: str | None, status: SnapshotStatus, reason: str, actor: str) -> None:
        with self._db() as c:
            c.execute(f"INSERT INTO snapshots ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)",
                      (snapshot_id, parent_id, status, reason, actor, self.now().isoformat()))

    def _set_status(self, snapshot_id: str, status: SnapshotStatus, *, error: str | None = None,
                    published_at: datetime | None = None) -> None:
        with self._db() as c:
            c.execute("UPDATE snapshots SET status=?, error=COALESCE(?, error), "
                      "published_at=COALESCE(?, published_at) WHERE snapshot_id=?",
                      (status, error, published_at.isoformat() if published_at else None, snapshot_id))

    def _write_pointer(self, snapshot_id: str) -> None:
        fd, tmp = tempfile.mkstemp(dir=self.legal_dir, prefix="CURRENT.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(snapshot_id + "\n")
                f.flush()
                os.fsync(f.fileno())
            _retry_on_permission(lambda: os.replace(tmp, self._pointer))
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def _bootstrap(self) -> None:
        lock = FileLock(self._lock_path, timeout=max(self.lock_timeout, _BOOTSTRAP_LOCK_TIMEOUT))
        with lock:
            if self._pointer.exists():          # một tiến trình khác vừa khởi tạo
                return
            sid = self._new_id()
            path = self._catalog(sid)
            legacy = self.legal_dir / "catalog.sqlite"
            mtime = ""
            if legacy.exists():
                mtime = str(legacy.stat().st_mtime_ns)
                _copy_sqlite(legacy, path)
            with self._db() as c:
                c.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (_LEGACY_MTIME, mtime))
            LegalStore(path)                    # bảo đảm schema (kho rỗng nếu không có kho cũ)
            self._insert(sid, None, "building", "bootstrap", "system")
            now = self.now()
            self._set_status(sid, "published", published_at=now)
            self._write_pointer(sid)

    # --- cổng ghi ------------------------------------------------------------------------

    def bind_gateway(self) -> None:
        """Bật chế độ chặn: từ đây chỉ công bố được bằng bản ghi cổng. Gọi lại không đổi token."""
        if self._gateway_token is None:
            self._gateway_token = object()

    @property
    def gateway_bound(self) -> bool:
        return self._gateway_token is not None

    def issue_record(self, item_id: str, digest: str) -> GatewayRecord:
        if self._gateway_token is None:
            raise GatewayRequiredError("Chưa gắn cổng: không cấp được bản ghi cổng")
        return GatewayRecord(item_id, digest, self._gateway_token)

    def _require_record(self, record: GatewayRecord | None) -> None:
        if self._gateway_token is not None and (record is None or record.token is not self._gateway_token):
            raise GatewayRequiredError()

    # --- đọc ---------------------------------------------------------------------------

    def current(self) -> Snapshot:
        return self.get(_retry_on_permission(lambda: self._pointer.read_text(encoding="utf-8")).strip())

    def get(self, snapshot_id: str) -> Snapshot:
        with self._db() as c:
            row = c.execute(f"SELECT {_SELECT} FROM snapshots WHERE snapshot_id=?", (snapshot_id,)).fetchone()
        if row is None:
            raise KeyError(snapshot_id)
        return self._row(row)

    def list(self) -> list[Snapshot]:
        with self._db() as c:
            rows = c.execute(f"SELECT {_SELECT} FROM snapshots ORDER BY seq DESC").fetchall()
        return [self._row(r) for r in rows]

    def store(self, snapshot_id: str | None = None) -> LegalStore:
        """Kho của snapshot (mặc định: đang công bố). Không bao giờ tạo kho rỗng: snapshot đã nén được giải nén
        lại từ `archive/` (kiểm sha256); không còn catalog lẫn archive -> `FileNotFoundError` (thay vì một kho rỗng
        khiến chat trả lời "không có dữ liệu"); archive hỏng -> `FileNotFoundError`; id lạ -> `KeyError`."""
        snap = self.get(snapshot_id) if snapshot_id is not None else self.current()
        for _ in range(2):                      # `cleanup` không giữ khoá ghi: có thể dọn thư mục ngay trước khi mở
            if not snap.catalog_path.is_file():
                if not self._archive_path(snap.snapshot_id).is_file():
                    with self._db() as c:
                        removed = c.execute("SELECT removed_at FROM snapshots WHERE snapshot_id=?",
                                            (snap.snapshot_id,)).fetchone()
                    if removed and removed[0]:
                        raise FileNotFoundError(f"Snapshot {snap.snapshot_id} đã được dọn lúc {removed[0]} "
                                                f"và không có archive")
                    raise FileNotFoundError(f"Snapshot {snap.snapshot_id} không còn file kho: {snap.catalog_path}")
                self._unarchive(snap.snapshot_id)
            try:
                return LegalStore(snap.catalog_path, create=False)
            except sqlite3.OperationalError:
                if snap.catalog_path.is_file():
                    raise                       # file còn: lỗi khác (đang bị khoá, hỏng), không phải do dọn
        raise FileNotFoundError(f"Snapshot {snap.snapshot_id} bị dọn trong lúc đang mở: {snap.catalog_path}")

    def service(self, snapshot_id: str | None = None) -> LegalService:
        return self.service_factory(self.store(snapshot_id))

    # --- ghi ---------------------------------------------------------------------------

    def write(self, reason: str, actor: str, fn: Callable[[LegalService], T], *,
              progress: Callable[[str, int, int], None] | None = None) -> WriteResult[T]:
        """Dựng và công bố trong một bước. Đã gắn cổng -> `GatewayRequiredError`, không dựng gì."""
        if self.gateway_bound:
            raise GatewayRequiredError("Ghi thẳng vào kho luật bị chặn: thay đổi phải đi qua cổng")
        lock = self._locked()
        try:
            return self._write_locked(reason, actor, fn, progress)
        finally:
            lock.release()

    def _write_locked(self, reason: str, actor: str, fn: Callable[[LegalService], T],
                      progress: Callable[[str, int, int], None] | None) -> WriteResult[T]:
        """Thân của `write` (cũng là đường của chuyển đổi hệ thống lúc khởi tạo): người gọi đang giữ khoá ghi."""
        sid, value = self._build_locked(reason, actor, fn, progress)
        try:
            self._publish_locked(sid)
        except BaseException as exc:
            if self._exists(sid):
                self._set_status(sid, "failed", error=f"{type(exc).__name__}: {exc}")
            raise
        return WriteResult(self.get(sid), value)

    def _build_locked(self, reason: str, actor: str, fn: Callable[[LegalService], T],
                      progress: Callable[[str, int, int], None] | None, *,
                      source: Snapshot | None = None) -> tuple[str, T]:
        """Chép kho (`source`, mặc định snapshot đang công bố) sang staging mới, chạy `fn`, dựng lại, kiểm tra ->
        (id staging ở trạng thái `validated`, giá trị của fn). Cha của staging luôn là snapshot đang công bố."""
        parent = self.current()
        sid = self._new_id()
        path = self._catalog(sid)
        self._insert(sid, parent.snapshot_id, "building", reason, actor)
        try:
            self._copy_snapshot(source or parent, path)
            svc = self.service_factory(LegalStore(path))
            try:
                value = fn(svc)
            except (ValueError, KeyError):
                self._discard(sid)              # lỗi nghiệp vụ: không giữ staging
                raise
            svc.build_all(progress)
            problems = self.validate(svc)
            if problems:
                raise SnapshotValidationError(problems)
            self._set_status(sid, "validated")
        except BaseException as exc:
            if self._exists(sid):
                self._set_status(sid, "failed", error=f"{type(exc).__name__}: {exc}")
            raise
        return sid, value

    def _copy_snapshot(self, source: Snapshot, dst: Path) -> None:
        """Chép kho của `source` sang `dst`. `cleanup` không giữ khoá ghi nên có thể dọn thư mục nguồn bất cứ lúc nào:
        giải nén lại rồi chép; không còn dữ liệu -> `FileNotFoundError` (không bao giờ ra bản chép rỗng)."""
        for _ in range(2):
            self.store(source.snapshot_id)      # bảo đảm file nguồn đang có (giải nén từ archive nếu cần)
            try:
                _copy_sqlite(source.catalog_path, dst)
                return
            except sqlite3.OperationalError:
                if source.catalog_path.is_file():
                    raise                       # file còn: lỗi khác, không phải do dọn
        raise FileNotFoundError(f"Snapshot {source.snapshot_id} bị dọn trong lúc đang chép: {source.catalog_path}")

    def _publish_locked(self, snapshot_id: str, record: GatewayRecord | None = None) -> Snapshot:
        snap = self.get(snapshot_id)
        if snap.status != "validated":
            raise StaleStagingError(f"Snapshot {snapshot_id} đang ở trạng thái {snap.status}, không công bố được")
        current = self.current().snapshot_id
        if snap.parent_id != current:
            raise StaleStagingError(f"Kho luật đã đổi sau khi dựng {snapshot_id} (đang công bố {current})")
        # dòng index trước, con trỏ sau: lỗi khi đổi con trỏ -> `failed`, CURRENT không đổi
        with self._db() as c:
            c.execute("UPDATE snapshots SET status='published', published_at=?, gateway_item=?, gateway_digest=? "
                      "WHERE snapshot_id=?", (self.now().isoformat(), record.item_id if record else None,
                                              record.digest if record else None, snapshot_id))
        try:
            self._write_pointer(snapshot_id)
        except BaseException as exc:
            self._set_status(snapshot_id, "failed", error=f"{type(exc).__name__}: {exc}")
            raise
        return self.get(snapshot_id)

    def _locked(self) -> FileLock:
        lock = FileLock(self._lock_path, timeout=self.lock_timeout)
        try:
            lock.acquire()
        except Timeout:
            raise WriteLockedError() from None
        return lock

    # --- W05: dựng trước, công bố sau cổng; khôi phục; ghim ------------------------------

    def stage(self, reason: str, actor: str, fn: Callable[[LegalService], T], *,
              progress: Callable[[str, int, int], None] | None = None) -> WriteResult[T]:
        """Như `write` nhưng dừng ở `validated`: CURRENT không đổi cho tới `publish`."""
        lock = self._locked()
        try:
            sid, value = self._build_locked(reason, actor, fn, progress)
        finally:
            lock.release()
        return WriteResult(self.get(sid), value)

    @contextmanager
    def write_lock(self) -> Iterator[None]:
        """Khoá ghi cho một chuỗi bước (công bố -> việc đi kèm -> hoàn tác). Luồng đang giữ thì `publish` / `restore`
        dùng lại; người ghi khác -> `WriteLockedError`."""
        if getattr(self._held, "yes", False):
            yield
            return
        lock = self._locked()
        self._held.yes = True
        try:
            yield
        finally:
            self._held.yes = False
            lock.release()

    def publish(self, snapshot_id: str, record: GatewayRecord | None = None) -> Snapshot:
        """Công bố staging `validated` có cha là snapshot đang công bố; khác -> StaleStagingError (CURRENT không đổi).
        Đã gắn cổng mà thiếu / sai bản ghi cổng -> `GatewayRequiredError`."""
        self._require_record(record)
        with self.write_lock():
            return self._publish_locked(snapshot_id, record)

    def unpublish(self, snapshot_id: str, back_to: str, reason: str) -> None:
        """Hoàn tác lần công bố vừa xong: `CURRENT` về `back_to` (cha của `snapshot_id`), `snapshot_id` thành `failed`.
        Chỉ gọi khi đang giữ `write_lock` (cùng lần khoá với lúc công bố), và chỉ cho snapshot đang công bố."""
        if not getattr(self._held, "yes", False):
            raise RuntimeError("unpublish chỉ được gọi khi đang giữ khóa ghi (write_lock)")
        current = self.current().snapshot_id
        if current != snapshot_id or self.get(snapshot_id).parent_id != back_to:
            raise ValueError(f"Chỉ hoàn tác được lần công bố cuối: đang công bố {current}, không đưa {snapshot_id} "
                             f"về {back_to}")
        # con trỏ trước, dòng index sau: lỗi khi đổi con trỏ -> snapshot đang công bố không bị đánh `failed`
        self._write_pointer(back_to)
        self._set_status(snapshot_id, "failed", error=reason)

    def discard(self, snapshot_id: str, reason: str) -> None:
        """Bỏ một staging chưa công bố (vd. bị cổng regression chặn): `failed` kèm lý do; thư mục dọn theo `cleanup`."""
        snap = self.get(snapshot_id)
        if snap.status == "published":
            raise ValueError(f"Snapshot {snapshot_id} đã công bố, không bỏ được")
        self._set_status(snapshot_id, "failed", error=reason)

    def restore(self, target_id: str, reason: str, actor: str, record: GatewayRecord | None = None) -> Snapshot:
        """Snapshot MỚI (seq lớn hơn, cha = đang công bố) mang nguyên kho của `target_id`, kiểm tra rồi công bố.
        Không lùi CURRENT về snapshot cũ: runtime chat chỉ nhận snapshot mới hơn. Cần bản ghi cổng như `publish`."""
        self._require_record(record)
        target = self.get(target_id)
        self.store(target_id)                   # snapshot đã dọn / mất file -> lỗi trước khi tạo gì
        with self.write_lock():
            sid, _ = self._build_locked(reason, actor, lambda svc: None, None, source=target)
            try:
                return self._publish_locked(sid, record)
            except BaseException as exc:
                self._set_status(sid, "failed", error=f"{type(exc).__name__}: {exc}")
                raise

    def pin(self, snapshot_id: str, by: str) -> None:
        self.get(snapshot_id)
        with self._db() as c:
            c.execute("INSERT OR IGNORE INTO pins VALUES (?, ?, ?)", (snapshot_id, by, self.now().isoformat()))

    def unpin(self, snapshot_id: str, by: str) -> None:
        """Gỡ ghim của đúng `by` (không có thì thôi); ghim của người khác trên snapshot đó giữ nguyên."""
        with self._db() as c:
            c.execute("DELETE FROM pins WHERE snapshot_id=? AND pinned_by=?", (snapshot_id, by))

    def pinned(self) -> set[str]:
        with self._db() as c:
            return {r[0] for r in c.execute("SELECT DISTINCT snapshot_id FROM pins").fetchall()}

    # --- kho cũ ------------------------------------------------------------------------

    def _legacy_text_fixes(self, store: LegalStore) -> tuple[dict[str, str], list[str]]:
        """(document_key -> text đúng checksum, các văn bản lệch checksum không khôi phục được)."""
        fixes: dict[str, str] = {}
        broken: list[str] = []
        for d in store.documents():
            path = Path(d.raw_text_path)
            try:
                if not path.is_file() or _sha256(path) == d.raw_checksum:
                    continue                    # thiếu file: validate báo; khớp: không cần chuyển
                text = _legacy_text_fix(path, d.raw_checksum)
            except (OSError, UnicodeDecodeError):
                text = None
            if text is None:
                broken.append(f"{d.document_key} ({path})")
            else:
                fixes[d.document_key] = text
        return fixes, broken

    def _migrate_legacy_text(self) -> Snapshot | None:
        """Kho crawl cũ: file text ghi `text + "\\n"` ở chế độ text (CRLF trên Windows) nhưng checksum tính trên `text`
        -> mọi lần ghi sau đều lỗi validate. Ghi lại text đúng checksum bằng `rawfiles.write_text` (file mới, đánh địa
        chỉ theo nội dung; file cũ giữ nguyên) rồi công bố snapshot `migration` trỏ tới file mới, qua đúng luồng
        staging -> build_all -> validate -> publish. Không sửa snapshot đã công bố tại chỗ. Idempotent: không còn file
        lệch -> không làm gì. Còn file lệch không khôi phục được -> log lỗi, không chuyển (validate sẽ báo)."""
        try:
            fixes, broken = self._legacy_text_fixes(self.store())
        except Exception:                       # noqa: BLE001 - khởi tạo không được hỏng vì chuyển đổi
            log.exception("Không kiểm tra được file text của snapshot đang công bố")
            return None
        if broken:
            log.error("File text lệch checksum, KHÔNG tự sửa được (mọi lần ghi kho sẽ lỗi kiểm tra cho tới khi nạp lại "
                      "các văn bản này): %s", "; ".join(broken))
            return None
        if not fixes:
            return None
        lock = FileLock(self._lock_path, timeout=max(self.lock_timeout, _BOOTSTRAP_LOCK_TIMEOUT))
        try:
            lock.acquire()
        except Timeout:
            log.warning("Đang có lần ghi kho khác: hoãn chuyển đổi file text kho crawl cũ tới lần khởi động sau")
            return None
        try:
            fixes, broken = self._legacy_text_fixes(self.store())    # kiểm lại dưới khoá (tiến trình khác vừa làm?)
            if broken or not fixes:
                return None
            raw_dir = self.legal_dir / "raw"

            def apply(svc: LegalService) -> list[str]:
                for key, text in fixes.items():
                    doc = svc.store.document(key)
                    path, checksum = write_text(raw_dir, key, text)
                    if checksum != doc.raw_checksum:
                        raise RuntimeError(f"{key}: checksum sau chuyển đổi không khớp")
                    svc.store.upsert_document(replace(doc, raw_text_path=str(path)))
                return sorted(fixes)

            res = self._write_locked("migration", "system", apply, None)
            log.warning("Đã chuyển đổi file text của %d văn bản kho crawl cũ (snapshot %s): %s",
                        len(res.value), res.snapshot.snapshot_id, ", ".join(res.value))
            return res.snapshot
        except Exception:                       # noqa: BLE001
            log.exception("Chuyển đổi file text kho crawl cũ lỗi; snapshot đang công bố không đổi")
            return None
        finally:
            lock.release()

    def _meta(self, key: str) -> str | None:
        with self._db() as c:
            row = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def legacy_catalog_warning(self) -> str | None:
        """Kho cũ `legal_dir/catalog.sqlite` có văn bản mà kho có phiên bản chưa nhập (kho cũ được ghi sau lần
        bootstrap, hoặc bootstrap rỗng trong khi kho cũ có dữ liệu). Không tự nhập: trả lời nhắn cho người dùng."""
        legacy = self.legal_dir / "catalog.sqlite"
        if not legacy.is_file():
            return None
        n = _count_documents(legacy)
        if not n:
            return None
        mtime = legacy.stat().st_mtime_ns
        recorded = self._meta(_LEGACY_MTIME)
        if recorded is not None:                # bootstrap đã ghi mtime kho cũ lúc sao chép
            changed = recorded == "" or mtime > int(recorded)
        else:                                   # index của phiên bản code trước: so với thời điểm bootstrap
            with self._db() as c:
                row = c.execute("SELECT created_at FROM snapshots WHERE reason='bootstrap' ORDER BY seq "
                                "LIMIT 1").fetchone()
            changed = row is None or mtime / 1e9 > datetime.fromisoformat(row[0]).timestamp()
        if not changed:
            try:
                cur = self.current()
                changed = cur.reason == "bootstrap" and not LegalStore(cur.catalog_path, create=False).documents()
            except Exception:                   # noqa: BLE001
                changed = False
        if not changed:
            return None
        return (f"Kho luật cũ ({legacy}) có {n} văn bản và đã được ghi sau khi kho luật có phiên bản được khởi tạo; "
                f"các thay đổi đó KHÔNG có trong kho đang dùng (chat, /review, upload). Hãy nạp lại các văn bản cần "
                f"thiết bằng lệnh `python -m rag.legal crawl` hoặc trang Upload → \"Văn bản pháp luật\", rồi đổi tên "
                f"hoặc chuyển file catalog.sqlite cũ đi chỗ khác để tắt cảnh báo này.")

    def _exists(self, snapshot_id: str) -> bool:
        with self._db() as c:
            return c.execute("SELECT 1 FROM snapshots WHERE snapshot_id=?", (snapshot_id,)).fetchone() is not None

    def _discard(self, snapshot_id: str) -> None:
        shutil.rmtree(self._snapshots_dir / snapshot_id, ignore_errors=True)
        with self._db() as c:
            c.execute("DELETE FROM snapshots WHERE snapshot_id=?", (snapshot_id,))

    @contextmanager
    def scratch(self) -> Iterator[LegalService]:
        root = self.legal_dir / "scratch"
        root.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=root))
        try:
            path = folder / "catalog.sqlite"
            _copy_sqlite(self.current().catalog_path, path)
            yield self.service_factory(LegalStore(path))
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def mark_interrupted(self) -> list[str]:
        """Snapshot `building`/`validated` còn sót (tiến trình chết giữa chừng) -> `failed`.
        Bỏ qua nếu đang có người ghi: staging của họ vẫn đang chạy."""
        lock = FileLock(self._lock_path, timeout=0)
        try:
            lock.acquire()
        except Timeout:
            return []
        try:
            with self._db() as c:
                ids = [r[0] for r in c.execute("SELECT snapshot_id FROM snapshots WHERE status IN "
                                               "('building', 'validated') ORDER BY seq").fetchall()]
                c.executemany("UPDATE snapshots SET status='failed', error=? WHERE snapshot_id=?",
                              [("bị dừng giữa chừng", i) for i in ids])
            return ids
        finally:
            lock.release()

    def _archive(self, snapshot_id: str) -> bool:
        """Nén `catalog.sqlite` của snapshot vào `archive/<id>.sqlite.gz` (+ `.sha256` của file gốc). Nén ra file tạm,
        giải nén thử và so sha256 với file gốc rồi mới đổi tên; lỗi bất kỳ -> dọn file tạm, trả False, file gốc
        còn nguyên. Đã có archive -> True (không nén lại)."""
        gz = self._archive_path(snapshot_id)
        if gz.is_file():
            return True
        src = self._catalog(snapshot_id)
        if not src.is_file():
            return True                         # không có gì để nén (thư mục đã mất file kho): như cách dọn cũ
        if any(src.with_name(src.name + suffix).exists() for suffix in ("-wal", "-shm")):
            log.warning("Bỏ qua nén snapshot %s: còn file -wal/-shm cạnh catalog (đang có người mở kho)", snapshot_id)
            return False
        sha_file = gz.with_name(gz.name + ".sha256")
        tmp = gz.with_name(gz.name + ".tmp")
        try:
            self.archive_dir.mkdir(parents=True, exist_ok=True)
            expected = _file_sha256(src)
            with open(src, "rb") as fi, gzip.open(tmp, "wb", compresslevel=6) as fo:
                shutil.copyfileobj(fi, fo, 1 << 20)
            if _gunzip_sha256(tmp) != expected:
                raise ValueError("giải nén thử không khớp sha256 của file gốc")
            sha_file.write_text(expected, encoding="utf-8")
            os.replace(tmp, gz)
        except (OSError, EOFError, zlib.error, ValueError) as exc:
            log.warning("Không nén được snapshot %s, giữ nguyên thư mục: %s", snapshot_id, exc)
            tmp.unlink(missing_ok=True)
            sha_file.unlink(missing_ok=True)
            return False
        return True

    def _unarchive(self, snapshot_id: str) -> None:
        """Giải nén `archive/<id>.sqlite.gz` về `snapshots/<id>/catalog.sqlite` (file tạm + `os.replace`, kiểm
        sha256 ghi lúc nén). Hỏng -> `FileNotFoundError`, không để lại catalog dở."""
        gz = self._archive_path(snapshot_id)
        path = self._catalog(snapshot_id)
        tmp = path.with_name(f"catalog.sqlite.{secrets.token_hex(4)}.tmp")
        try:
            expected = gz.with_name(gz.name + ".sha256").read_text(encoding="utf-8").strip()
            path.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(gz, "rb") as fi, open(tmp, "wb") as fo:
                shutil.copyfileobj(fi, fo, 1 << 20)
            if _file_sha256(tmp) != expected:
                raise ValueError("sha256 không khớp")
            os.replace(tmp, path)
        except (OSError, EOFError, zlib.error, ValueError) as exc:
            tmp.unlink(missing_ok=True)
            if path.is_file():
                return                          # tiến trình khác vừa giải nén xong
            try:
                path.parent.rmdir()             # thư mục rỗng vừa tạo
            except OSError:
                pass
            raise FileNotFoundError(f"Snapshot {snapshot_id} có archive hỏng ({gz}): {exc}") from exc
        with self._db() as c:                   # thư mục đã có lại: cleanup lần sau sẽ dọn tiếp
            c.execute("UPDATE snapshots SET removed_at=NULL WHERE snapshot_id=?", (snapshot_id,))

    def cleanup(self, keep: int = 3, in_use: Collection[str] = ()) -> list[str]:
        """Snapshot `published` cũ hơn `keep` bản mới nhất được NÉN vào `archive/` (không bao giờ xoá dữ liệu đã công
        bố), rồi dọn thư mục; staging `failed` cũ hơn 7 ngày bị xoá thật. Trừ snapshot đang công bố và `in_use`.
        Snapshot đã ghim vẫn bị nén khi nằm ngoài `keep` (ghim = không bao giờ xoá dữ liệu, không phải giữ bản chưa
        nén); ghim và dòng index được giữ, `removed_at` = thư mục đã dọn; `store()` giải nén lại khi cần."""
        protected = {self.current().snapshot_id, *in_use}
        with self._db() as c:
            removed_ids = {r[0] for r in c.execute("SELECT snapshot_id FROM snapshots "
                                                   "WHERE removed_at IS NOT NULL").fetchall()}
        snaps = self.list()
        published = [s for s in snaps if s.status == "published"]
        cutoff = self.now() - _FAILED_RETENTION
        victims = published[keep:] + [s for s in snaps if s.status == "failed" and s.created_at < cutoff]
        removed = []
        for s in victims:
            folder = self._snapshots_dir / s.snapshot_id
            if s.snapshot_id in protected or (s.snapshot_id in removed_ids and not folder.exists()):
                continue
            if s.status == "published" and not self._archive(s.snapshot_id):
                continue                        # nén lỗi / còn mở: giữ nguyên, thử lại lần sau
            try:
                if folder.exists():
                    shutil.rmtree(folder)
            except OSError:
                continue                        # còn người đọc giữ file (Windows): thử lại lần sau
            with self._db() as c:
                c.execute("UPDATE snapshots SET removed_at=? WHERE snapshot_id=?",
                          (self.now().isoformat(), s.snapshot_id))
            removed.append(s.snapshot_id)
        return removed

    def disk_usage(self) -> dict[str, int]:
        """Dung lượng kho snapshot: bản đã giải nén (`snapshots/<id>/catalog.sqlite`) và bản nén (`archive/*.gz`)."""
        unpacked = [p for p in self._snapshots_dir.glob("*/catalog.sqlite") if p.is_file()]
        archived = [p for p in self.archive_dir.glob("*.sqlite.gz") if p.is_file()] if self.archive_dir.is_dir() else []
        return {"unpacked_bytes": sum(p.stat().st_size for p in unpacked),
                "archived_bytes": sum(p.stat().st_size for p in archived),
                "n_unpacked": len(unpacked), "n_archived": len(archived)}

    # --- kiểm tra ----------------------------------------------------------------------

    def validate(self, service: LegalService) -> list[str]:
        store = service.store
        docs = store.documents()
        keys = {d.document_key for d in docs}
        problems: list[str] = []
        text_ok: set[str] = set()
        for d in docs:
            path = Path(d.raw_text_path)
            if not path.is_file():
                problems.append(f"{d.document_key}: không thấy file text {path}")
            elif _sha256(path) != d.raw_checksum:
                problems.append(f"{d.document_key}: checksum file text không khớp ({path})")
            else:
                text_ok.add(d.document_key)
        for d in docs:
            if d.is_consolidated:
                continue
            run = store.latest_build(d.document_key)
            if run is None:
                problems.append(f"{d.document_key}: chưa có bản dựng")
                continue
            if d.document_key not in text_ok:
                continue
            if run.code_version != service.code_version:
                continue            # bản dựng theo công thức inputs của phiên bản mã cũ: vẫn hợp lệ, không so checksum
            try:
                expected = service.build_inputs(d.document_key)
            except Exception as exc:            # noqa: BLE001 - báo như một vấn đề, không làm hỏng validate
                problems.append(f"{d.document_key}: không tính được inputs ({type(exc).__name__}: {exc})")
                continue
            if run.inputs_checksum != expected:
                problems.append(f"{d.document_key}: bản dựng mới nhất không khớp thao tác hiện tại")
        for op in store.operations():
            if op.review_status in ("auto_accepted", "approved") and op.target_document_key \
                    and op.target_document_key not in keys:
                problems.append(f"thao tác {op.operation_id}: luật đích {op.target_document_key} không có trong kho")
        return problems


__all__ = ["GatewayRecord", "GatewayRequiredError", "Snapshot", "SnapshotManager", "SnapshotStatus",
           "SnapshotValidationError", "StaleStagingError", "WriteLockedError", "WriteResult"]
