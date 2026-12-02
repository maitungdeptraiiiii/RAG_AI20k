"""Cặp (snapshot kho luật, chỉ mục) mà chat dùng, và hàng đợi ghi duy nhất vào kho.

- `LegalRuntime`: một cặp dựng từ CÙNG một snapshot (service + chỉ mục + TemporalQA).
- `RuntimeHolder`: giữ runtime hiện tại; đổi sang runtime mới bằng một phép gán duy nhất, chỉ khi snapshot của nó mới
  hơn (theo `seq` tăng dần của index snapshot, không theo đồng hồ) — không bao giờ lùi; cùng snapshot thì không đổi.
  Mỗi request chat
  `lease()` một runtime và dùng nó đến hết; snapshot của runtime còn lease không bị dọn.
- `WriteWorker`: một luồng daemon chạy FIFO mọi lần ghi (upload / quyết định duyệt / dựng lại chỉ mục):
  `apply_change` (cổng: dựng -> phân tích -> cổng tự động -> công bố + bản phát hành) -> khi `applied` mới dựng chỉ mục
  cho snapshot vừa công bố -> `holder.offer`. Cổng giữ lại -> việc `held` (Admin xử lý ở trang Thay đổi luật), không
  dựng chỉ mục. Chỉ mục lỗi -> `index_failed`: kho đã công bố nhưng chat giữ cặp cũ.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from rag.legal.snapshots import Snapshot, SnapshotManager, WriteLockedError
from rag.temporal.index import VersionedIndex
from rag.temporal.qa import TemporalQA
from rag.watch import W05Context
from rag.watch.changeset import ChangeSet
from rag.watch.releases import DriftError
from rag.watch.store import BusyError

log = logging.getLogger(__name__)

JobState = Literal["queued", "building", "validating", "publishing", "indexing", "done", "failed", "index_failed", "held"]
JobKind = Literal["upload", "review", "reindex"]
_TERMINAL = ("done", "failed", "index_failed", "held")


@dataclass(eq=False)
class LegalRuntime:
    snapshot_id: str
    service: LegalService
    index: VersionedIndex
    qa: TemporalQA
    release_id: str | None = None
    leases: int = 0

    def bind_release(self, release_id: str | None) -> None:
        """Gắn nhãn bản phát hành sau khi công bố (runtime được dựng trước khi có bản phát hành)."""
        self.release_id = release_id
        if hasattr(self.qa, "release_id"):
            self.qa.release_id = release_id


RETRY_S = 300.0                # nền của backoff thử lại dựng chỉ mục (đổi được qua WriteWorker(retry_s=))


def backoff_delay(retry_s: float, attempts: int) -> float:
    return retry_s * 2 ** min(attempts, 5)


class RuntimeHolder:
    """Khởi tạo: dựng runtime cho snapshot đang công bố (lỗi -> `get()` trả None cho tới khi có runtime hợp lệ).
    `build_now=False`: holder rỗng, người gọi xếp việc dựng vào hàng đợi worker (không embed đồng bộ trong request)."""

    def __init__(self, snapshots: SnapshotManager, make_runtime: Callable[[str], LegalRuntime], *, releases=None,
                 build_now: bool = True) -> None:
        self._snapshots = snapshots
        self._make_runtime = make_runtime
        self._releases = releases
        self._lock = threading.Lock()          # bảo vệ _current/_current_snap/leases/_leased
        self._offer_lock = threading.Lock()    # mỗi lần chỉ một offer so sánh + gán
        self._current: LegalRuntime | None = None
        self._current_snap: Snapshot | None = None
        self._leased: dict[int, LegalRuntime] = {}     # runtime còn lease > 0 (kể cả đã bị thay)
        self._failure: dict[str, Any] | None = None     # lần dựng lỗi gần nhất (cho status); bảo vệ bởi _lock
        if not build_now:
            return
        try:
            sid = self.serving_snapshot_id()
        except Exception:                      # noqa: BLE001
            log.exception("Không đọc được snapshot đang công bố")
            return
        try:
            self.offer(make_runtime(sid))
        except Exception as exc:               # noqa: BLE001 - chat sẽ báo chưa sẵn sàng; "dựng lại chỉ mục" sửa được
            log.exception("Không dựng được chỉ mục cho snapshot đang công bố")
            self.mark_failure(sid, f"{type(exc).__name__}: {exc}")

    # --- trạng thái ----------------------------------------------------------------------

    def mark_failure(self, snapshot_id: str, error: str) -> int:
        """Ghi lần dựng lỗi; trả số lần lỗi liên tiếp."""
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            prev = self._failure
            attempts = (prev["attempts"] if prev else 0) + 1
            self._failure = {"snapshot_id": snapshot_id, "error": error, "attempts": attempts,
                             "since": prev["since"] if prev else now,
                             "next_retry_at": prev["next_retry_at"] if prev else None}
            return attempts

    def set_next_retry(self, at: datetime | None) -> None:
        with self._lock:
            if self._failure is not None:
                self._failure["next_retry_at"] = at.isoformat() if at else None

    def mark_ok(self) -> None:
        with self._lock:
            self._failure = None

    def status(self) -> dict[str, Any]:
        read_error = None
        try:
            wanted = self.serving_snapshot_id()
        except Exception as exc:               # noqa: BLE001 - đọc con trỏ lỗi: không biết bản cần phục vụ
            wanted, read_error = None, f"Không đọc được con trỏ RELEASE: {type(exc).__name__}: {exc}"
        with self._lock:
            rt = self._current
            serving = rt.snapshot_id if rt is not None else None
            if rt is None:
                state = "unavailable"
            elif wanted is None or wanted != serving:
                state = "degraded"
            else:
                state = "ok"
                self._failure = None           # đã khớp RELEASE: lỗi cũ hết hiệu lực
            fail = self._failure
        shown = fail if state != "ok" else None
        error = shown["error"] if shown else read_error
        return {"state": state, "serving_snapshot": serving, "wanted_snapshot": wanted,
                "error": error, "since": shown["since"] if shown else None,
                "attempts": shown["attempts"] if shown else 0,
                "next_retry_at": shown["next_retry_at"] if shown else None}

    def serving_snapshot_id(self) -> str:
        """Snapshot chat phải phục vụ: của bản phát hành hiện hành (không có release thì CURRENT). CURRENT có thể đi
        trước release khi tiến trình chết giữa công bố và tạo release: snapshot đó chưa được phép tới người dùng."""
        if self._releases is not None:
            return self._releases.current().legal_snapshot_id
        return self._snapshots.current().snapshot_id

    def get(self) -> LegalRuntime | None:
        return self._current

    @contextmanager
    def lease(self) -> Iterator[LegalRuntime | None]:
        with self._lock:
            rt = self._current
            if rt is not None:
                rt.leases += 1
                self._leased[id(rt)] = rt
        try:
            yield rt
        finally:
            if rt is not None:
                with self._lock:
                    rt.leases -= 1
                    if rt.leases <= 0:
                        self._leased.pop(id(rt), None)

    @staticmethod
    def _newer(cand: Snapshot, cur: Snapshot) -> bool:
        # thứ tự tạo trong index (các lần ghi nối tiếp nhau dưới khoá ghi), không phụ thuộc đồng hồ hệ thống
        return cand.seq > cur.seq

    def offer(self, rt: LegalRuntime) -> bool:
        """Nhận `rt` làm runtime hiện tại nếu cặp nhất quán và: snapshot của nó công bố sau snapshot hiện tại, hoặc
        nó là bản nâng cấp Dense của CHÍNH snapshot hiện tại (runtime hiện tại chưa có Dense)."""
        if getattr(rt.index, "snapshot_id", None) != rt.snapshot_id:
            log.error("Bỏ runtime: chỉ mục %s không khớp snapshot %s", getattr(rt.index, "snapshot_id", None),
                      rt.snapshot_id)
            return False
        with self._offer_lock:
            try:
                cand = self._snapshots.get(rt.snapshot_id)
            except KeyError:
                return False
            if cand.status != "published" or cand.published_at is None:
                return False
            if self._releases is not None:        # chỉ nhận runtime của bản đang phục vụ hoặc mới hơn
                release = self._releases.current()
                try:
                    floor_seq = self._snapshots.get(release.legal_snapshot_id).seq
                except KeyError:
                    floor_seq = cand.seq
                if cand.seq < floor_seq:
                    return False
                if cand.snapshot_id != release.legal_snapshot_id:
                    return False                  # mới hơn release = chưa có release (lệch): không phục vụ
                if cand.snapshot_id == release.legal_snapshot_id and rt.release_id not in (None, release.release_id):
                    log.error("Bỏ runtime: release %s không khớp release hiện hành %s", rt.release_id, release.release_id)
                    return False
            cur, cur_snap = self._current, self._current_snap
            if cur is not None and cur_snap is not None:
                if cur.snapshot_id == rt.snapshot_id:
                    return False                # cùng snapshot: giữ runtime đang dùng
                if not self._newer(cand, cur_snap):
                    return False
            with self._lock:
                self._current_snap = cand
                self._current = rt             # phép gán duy nhất mà chat nhìn thấy
            return True

    def in_use(self) -> set[str]:
        with self._lock:
            ids = {rt.snapshot_id for rt in self._leased.values()}
            if self._current is not None:
                ids.add(self._current.snapshot_id)
        return ids


@dataclass
class Job:
    job_id: str
    kind: JobKind
    ref: str                       # upload_id | review_id
    actor: str
    state: JobState
    progress: dict | None
    snapshot_id: str | None
    error: str | None
    result: dict | None            # `{"item_id", "release_id"}` khi áp dụng; `{"item_id", "reasons"}` khi bị giữ / lỗi


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def _held_message(item_id: str, reasons: list[str]) -> str:
    return f"Đang chờ Admin xử lý (mục {item_id}): " + "; ".join(reasons)


class WriteWorker:
    """Một luồng daemon, FIFO. Khởi tạo đánh dấu `failed` các staging còn sót do tiến trình trước chết giữa chừng.
    `job()`/`jobs()` trả bản sao (đọc nhất quán, không bị luồng ghi sửa dở)."""

    def __init__(self, snapshots: SnapshotManager, holder: RuntimeHolder, *, ctx: W05Context,
                 make_runtime: Callable[[str], LegalRuntime],
                 on_upload_done: Callable[[Job], None] | None = None,
                 retry_s: float = RETRY_S, sleep: Callable[[float], None] = time.sleep,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._retry_s = retry_s
        self._sleep = sleep
        self._now = now
        self._retry_pending = False
        self._snapshots = snapshots
        self._ctx = ctx
        self._holder = holder
        self._make_runtime = make_runtime
        self._on_upload_done = on_upload_done
        self._prepared: dict[str, LegalRuntime] = {}       # snapshot_id -> runtime đã dựng trước khi công bố
        self._prepared_lock = threading.Lock()
        self._cond = threading.Condition()
        self._jobs: dict[str, Job] = {}
        self._queue: deque[tuple[Job, ChangeSet | None]] = deque()
        self._busy = False
        try:
            interrupted = snapshots.mark_interrupted()
            if interrupted:
                log.warning("Snapshot bị dừng giữa chừng -> failed: %s", interrupted)
        except Exception:                      # noqa: BLE001
            log.exception("Không đánh dấu được snapshot bị dừng giữa chừng")
        self._thread = threading.Thread(target=self._run, name="legal-write-worker", daemon=True)
        self._thread.start()

    # --- API ---------------------------------------------------------------------------

    def submit(self, kind: str, ref: str, actor: str, change_set: ChangeSet) -> Job:
        """Đưa thay đổi vào hàng đợi: tới lượt sẽ đi qua cổng (`apply_change`, nguồn = `kind`)."""
        if kind not in ("upload", "review"):
            raise ValueError(f"Loại việc ghi không hợp lệ: {kind}")
        return self._enqueue(kind, ref, actor, change_set)

    def prepare(self, snapshot_id: str) -> VersionedIndex:
        """Hook `W05Context.prepare_index`: dựng runtime (chỉ mục dense) cho snapshot, giữ lại để `_index` chuyển sang
        đúng cái đã kiểm, không dựng lần hai. Ném khi dense lỗi."""
        with self._prepared_lock:
            rt = self._prepared.get(snapshot_id)
        if rt is None:
            rt = self._make_runtime(snapshot_id)
            if rt.snapshot_id != snapshot_id or getattr(rt.index, "snapshot_id", None) != snapshot_id:
                raise RuntimeError(f"Runtime dựng ra không khớp snapshot {snapshot_id}")
            with self._prepared_lock:
                self._prepared[snapshot_id] = rt
        return rt.index

    def reindex(self, force: bool = False) -> Job:
        """Dựng chỉ mục cho snapshot published mới nhất (vd. sau `index_failed`). Không `force`: bỏ qua (`done`) nếu chat
        đã dùng đúng snapshot đó (hook sau mỗi bản phát hành gọi kiểu này nên không dựng hai lần)."""
        return self._enqueue("reindex", "force" if force else "", "system", None)

    def job(self, job_id: str) -> Job:
        with self._cond:
            return replace(self._jobs[job_id])

    def jobs(self) -> list[Job]:
        with self._cond:
            return [replace(j) for j in self._jobs.values()]

    def wait_idle(self, timeout: float) -> bool:
        if threading.current_thread() is self._thread:
            raise RuntimeError("wait_idle không được gọi từ luồng ghi (vd. trong on_upload_done): sẽ tự chờ chính nó")
        with self._cond:
            return self._cond.wait_for(lambda: not self._queue and not self._busy, timeout)

    # --- nội bộ ------------------------------------------------------------------------

    def _enqueue(self, kind: str, ref: str, actor: str, change_set: ChangeSet | None) -> Job:
        job = Job(uuid.uuid4().hex, kind, ref, actor, "queued", None, None, None, None)  # type: ignore[arg-type]
        with self._cond:
            self._jobs[job.job_id] = job
            self._queue.append((job, change_set))
            self._cond.notify_all()
            return replace(job)

    def _update(self, job: Job, **fields: Any) -> None:
        with self._cond:
            for name, value in fields.items():
                setattr(job, name, value)

    def _run(self) -> None:
        while True:
            with self._cond:
                self._cond.wait_for(lambda: bool(self._queue))
                job, change_set = self._queue.popleft()
                self._busy = True
            try:
                self._process(job, change_set)
            except BaseException as exc:       # noqa: BLE001 - luồng ghi không bao giờ chết
                log.exception("Việc ghi %s lỗi ngoài dự kiến", job.job_id)
                if job.state not in _TERMINAL:
                    self._update(job, state="failed", error=_describe(exc))
            finally:
                if job.state not in _TERMINAL:     # phòng hờ: callback chỉ thấy trạng thái cuối
                    self._update(job, state="failed", error=job.error or "kết thúc không rõ trạng thái")
                self._after(job)
                with self._cond:
                    self._busy = False
                    self._cond.notify_all()

    def _process(self, job: Job, change_set: ChangeSet | None) -> None:
        if job.kind == "reindex":
            sid = self._holder.serving_snapshot_id()
            self._update(job, snapshot_id=sid)
            cur = self._holder.get()
            if job.ref != "force" and cur is not None and cur.snapshot_id == sid:
                log.info("Bỏ dựng lại chỉ mục: chat đã dùng snapshot %s", sid)
                self._update(job, state="done")
                return
        else:
            self._write(job, change_set)
            if job.state in _TERMINAL:      # bị giữ / lỗi: không có snapshot mới để dựng chỉ mục
                return
        self._index(job)

    def _after(self, job: Job) -> None:
        """Chạy trên luồng ghi khi việc đã ở trạng thái cuối, TRƯỚC khi worker rảnh (nên `wait_idle` trả True nghĩa
        là callback đã chạy xong). Callback không được gọi `wait_idle` (bị chặn bằng RuntimeError)."""
        if job.kind == "upload" and self._on_upload_done is not None:
            try:
                self._on_upload_done(replace(job))
            except BaseException:              # noqa: BLE001
                log.exception("on_upload_done lỗi cho việc %s", job.job_id)
        if job.kind != "reindex":               # bản nháp bị giữ / bản cha chỉ để đo cổng: không giữ lại bộ nhớ
            with self._prepared_lock:
                self._prepared.clear()
        try:
            in_use = self._holder.in_use()
            in_use.add(self._holder.serving_snapshot_id())      # snapshot của release hiện hành: không nén (ghim ≠ giữ)
            self._snapshots.cleanup(in_use=in_use)
        except BaseException:                  # noqa: BLE001
            log.exception("Dọn snapshot cũ lỗi")

    def _write(self, job: Job, change_set: ChangeSet | None) -> None:
        from rag.watch.gateway import apply_change

        assert change_set is not None
        self._update(job, state="building")

        def progress(stage: str, i: int, n: int) -> None:
            fields: dict[str, Any] = {"progress": {"stage": stage, "done": i, "total": n}}
            if stage == "build" and i >= n:
                fields["state"] = "validating"     # dựng xong luật cuối -> cổng phân tích, kiểm tra rồi mới công bố
            self._update(job, **fields)

        try:
            res = apply_change(self._ctx, change_set, source=job.kind, actor=job.actor, progress=progress)
        except BaseException as exc:           # noqa: BLE001 - BusyError / DriftError / WriteLockedError đều có thông điệp tiếng Việt
            self._update(job, state="failed", error=str(exc) if isinstance(exc, (BusyError, DriftError, WriteLockedError))
                         else _describe(exc))
            return
        item_id = res.item.item_id
        if res.status == "applied":
            self._update(job, snapshot_id=res.snapshot_id,
                         result={"item_id": item_id, "release_id": res.release.release_id if res.release else None})
        elif res.status == "held":
            reasons = self._reasons(res)
            self._update(job, state="held", error=_held_message(item_id, reasons),
                         result={"item_id": item_id, "reasons": reasons})
        else:
            self._update(job, state="failed", error=res.error or "Thay đổi bị lỗi khi qua cổng",
                         result={"item_id": item_id, "reasons": [res.error] if res.error else []})

    def _reasons(self, res: Any) -> list[str]:
        """Lý do bị giữ: các cổng không đạt; không có (vd. chế độ duyệt tay) -> lý do của lần chuyển trạng thái cuối."""
        reasons = [f.reason for f in res.findings if not f.ok]
        if reasons:
            return reasons
        try:
            last = [a.reason for a in self._ctx.ws.audit(res.item.item_id) if a.reason]
        except Exception:                       # noqa: BLE001 - chỉ để hiển thị
            last = []
        return last[-1:] or ["Cần Admin xử lý"]

    def _index(self, job: Job) -> None:
        sid = job.snapshot_id
        assert sid is not None
        self._update(job, state="indexing")
        try:
            with self._prepared_lock:
                rt = self._prepared.pop(sid, None)
            if rt is None:                      # khởi động / rollback / dựng lại: chưa qua bước chuẩn bị
                rt = self._make_runtime(sid)
            else:
                release = self._ctx.releases.current()
                if release.legal_snapshot_id == sid:
                    rt.bind_release(release.release_id)
            if rt.snapshot_id != sid or getattr(rt.index, "snapshot_id", None) != sid:
                raise RuntimeError(f"Runtime dựng ra không khớp snapshot {sid}")
        except BaseException as exc:           # noqa: BLE001 - kho đã công bố; chat giữ cặp cũ
            self._update(job, state="index_failed", error=_describe(exc))
            self._schedule_retry(sid, _describe(exc))
            return
        if not self._holder.offer(rt):
            log.info("Chỉ mục snapshot %s không được dùng: chat đang dùng snapshot mới hơn", sid)
        if self._holder.status()["state"] == "ok":     # offer bị từ chối (RELEASE đổi giữa chừng): giữ lỗi/attempts
            self._holder.mark_ok()
        self._update(job, state="done")

    def _schedule_retry(self, sid: str, error: str) -> None:
        """Dựng lỗi: ghi trạng thái degraded và hẹn `reindex(force=True)` sau backoff. Tối đa 1 việc chờ; không bao
        giờ dựng runtime kém hơn (chỉ gọi lại đúng `make_runtime`)."""
        attempts = self._holder.mark_failure(sid, error)
        with self._cond:
            if self._retry_pending:
                return
            self._retry_pending = True
        delay = backoff_delay(self._retry_s, attempts)
        self._holder.set_next_retry(self._now() + timedelta(seconds=delay))

        def wait_then_reindex() -> None:
            try:
                self._sleep(delay)
            finally:
                with self._cond:
                    self._retry_pending = False
            if self._holder.status()["state"] != "ok":
                self.reindex(force=True)

        threading.Thread(target=wait_then_reindex, name="legal-index-retry", daemon=True).start()


__all__ = ["Job", "JobState", "LegalRuntime", "RuntimeHolder", "WriteWorker"]
