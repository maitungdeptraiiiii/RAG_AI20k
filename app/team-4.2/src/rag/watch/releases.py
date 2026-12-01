"""Bản phát hành W05 (spec §7): snapshot luật + bộ gói luật có phiên bản. Con trỏ `w05_dir/RELEASE`.

Bộ gói = bản sao đầy đủ thư mục gói dưới `w05_dir/packs/<set_id>/`; không sửa gói trong repo lúc chạy.
Rollback = bản phát hành MỚI: snapshot luật mới chép nội dung snapshot đích (`SnapshotManager.restore`) + bộ gói đích.

Bộ quản lý này gắn cổng vào kho luật: công bố snapshot và tạo bản phát hành là MỘT bước (`publish_release`,
`rollback`), lỗi giữa chừng thì `CURRENT` trở lại như trước. Kho lệch bản phát hành do hệ thống (bootstrap, migration,
`system:*`) thành "release hệ thống"; lệch do ghi ngoài cổng chỉ được báo (`drift`), không bao giờ tự nhận."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path

import yaml
from filelock import FileLock, Timeout

from rag.legal.snapshots import GatewayRecord, Snapshot, SnapshotManager, _retry_on_permission
from rag.rules.loader import PACKS_ROOT, load_pack, load_packs, use_packs_root
from rag.rules.model import CatalogError
from rag.watch.store import BusyError, WorkflowStore

log = logging.getLogger(__name__)

_SYSTEM_REASONS = ("bootstrap", "migration")       # lý do snapshot do chính hệ thống ghi (cùng tiền tố `system:`)


class DriftError(RuntimeError):
    """Kho luật lệch bản phát hành ngoài cổng. `drift` = kết quả `ReleaseManager.drift`."""

    def __init__(self, drift: dict) -> None:
        super().__init__(
            f"Kho luật đang lệch bản phát hành: snapshot đang công bố {drift['current']} không đến từ cổng (ghi "
            f"ngoài cổng hoặc con trỏ CURRENT bị đổi; lý do \"{drift['reason']}\", người ghi {drift['actor']}), trong "
            f"khi bản phát hành hiện hành dùng snapshot {drift['release_snapshot']}. Hệ thống không tự nhận thay đổi "
            f"này. Cách xử lý: rollback về một bản phát hành để quay lại trạng thái nhất quán.")
        self.drift = drift


def _is_system(reason: str) -> bool:
    return reason in _SYSTEM_REASONS or reason.startswith("system:")


@dataclass(frozen=True)
class Release:
    release_id: str
    legal_snapshot_id: str
    pack_set_id: str
    packs: dict[str, str]
    gate_report: dict | None
    reason: str
    actor: str
    created_at: datetime
    parent_release_id: str | None
    rolled_back_to: str | None = None
    notes: dict = field(default_factory=dict)      # ghi thêm sau khi tạo: kiểm rollback, ảnh hưởng...

    def to_json(self) -> dict:
        return {**asdict(self), "created_at": self.created_at.isoformat()}

    @staticmethod
    def from_json(d: dict) -> Release:
        return Release(**{**d, "created_at": datetime.fromisoformat(d["created_at"])})


def _pack_ids(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir() if (p / "pack.yaml").is_file())


def _pack_versions(root: Path) -> dict[str, str]:
    return {pid: load_pack(pid, root=root).version for pid in _pack_ids(root)}


def _validate_pack_set(root: Path) -> None:
    """Nạp mọi gói có concepts.yaml (gồm gói cha qua `extends`); lỗi -> CatalogError."""
    for pid in _pack_ids(root):
        if (root / pid / "concepts.yaml").is_file():
            try:
                load_packs([pid], root=root)
            except yaml.YAMLError as e:
                raise CatalogError([f"{pid}: YAML hỏng ({e})"]) from e


class ReleaseManager:
    def __init__(self, w05_dir: Path, snapshots: SnapshotManager, store: WorkflowStore, *,
                 default_packs: Path = PACKS_ROOT) -> None:
        self.w05_dir = Path(w05_dir)
        self.snapshots = snapshots
        self.store = store
        self.default_packs = Path(default_packs)
        self._pointer = self.w05_dir / "RELEASE"
        (self.w05_dir / "packs").mkdir(parents=True, exist_ok=True)
        snapshots.bind_gateway()

    # --- bộ gói ------------------------------------------------------------------------

    def pack_dir(self, pack_set_id: str) -> Path:
        return self.w05_dir / "packs" / pack_set_id

    def _copy_packs(self, src: Path, dst: Path) -> None:
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    def new_pack_set(self, base_set_id: str, edit: Callable[[Path], None]) -> str:
        """Bộ gói mới chép từ `base_set_id` rồi `edit(thư mục)`; nạp thử mọi gói, lỗi -> xóa, ném lỗi."""
        self.current()                          # bảo đảm đã khởi tạo set-0000
        set_id = f"set-{self.store.next_number('pack_set'):04d}"
        dst = self.pack_dir(set_id)
        self._copy_packs(self.pack_dir(base_set_id), dst)
        try:
            edit(dst)
            _validate_pack_set(dst)
        except BaseException:
            shutil.rmtree(dst, ignore_errors=True)
            raise
        return set_id

    def discard_pack_set(self, set_id: str) -> None:
        if any(r.pack_set_id == set_id for r in self.list()):
            raise ValueError(f"Bộ gói {set_id} đang được một bản phát hành dùng")
        shutil.rmtree(self.pack_dir(set_id), ignore_errors=True)

    # --- bản phát hành -----------------------------------------------------------------

    def list(self) -> list[Release]:
        return [Release.from_json(d) for d in self.store.release_rows()]

    def get(self, release_id: str) -> Release:
        for r in self.list():
            if r.release_id == release_id:
                return r
        raise KeyError(release_id)

    @contextmanager
    def lock(self) -> Iterator[None]:
        """Khóa liên tiến trình cho mọi thao tác tạo bản phát hành (review I3): hai thao tác không cùng đọc bản hiện hành
        rồi ghi đè nhau. Đang bận -> BusyError ngay (không chờ)."""
        lock = FileLock(self.w05_dir / "release.lock", timeout=0)
        try:
            lock.acquire()
        except Timeout:
            raise BusyError("Đang có thao tác phát hành khác (duyệt luật / duyệt gói / rollback) — thử lại sau") from None
        try:
            yield
        finally:
            lock.release()

    def annotate(self, release_id: str, **notes) -> Release:
        """Gộp `notes` vào bản phát hành (phần bất biến giữ nguyên)."""
        rel = self.get(release_id)
        rel = replace(rel, notes={**rel.notes, **notes})
        self.store.update_release(release_id, rel.to_json())
        return rel

    def record_graph(self, release_id: str, result: dict | None) -> Release:
        """Ghi bản dựng đồ thị luật ứng với snapshot của bản phát hành và kết quả đồng bộ (published / up_to_date /
        unavailable / invalid / disabled)."""
        from rag.legal.graph.build import graph_build_id
        rel = self.get(release_id)
        result = result or {"status": "disabled"}
        return self.annotate(release_id, graph={"build_id": graph_build_id(rel.legal_snapshot_id),
                                                "status": result.get("status"), "error": result.get("error")})

    def _write_pointer(self, release_id: str) -> None:
        fd, tmp = tempfile.mkstemp(dir=self.w05_dir, prefix="RELEASE.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(release_id + "\n")
            _retry_on_permission(lambda: os.replace(tmp, self._pointer))
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def _bootstrap(self) -> Release:
        base = self.pack_dir("set-0000")
        if not base.exists():
            self._copy_packs(self.default_packs, base)
        return self.create(legal_snapshot_id=self.snapshots.current().snapshot_id, pack_set_id="set-0000",
                           gate_report=None, reason="bootstrap", actor="system", _parent=None)

    def current(self) -> Release:
        if not self._pointer.exists():
            return self._bootstrap()
        return self.get(_retry_on_permission(lambda: self._pointer.read_text(encoding="utf-8")).strip())

    def create(self, *, legal_snapshot_id: str, pack_set_id: str, gate_report: dict | None, reason: str, actor: str,
               rolled_back_to: str | None = None, _parent: str | None | type = ...) -> Release:
        parent = self.current().release_id if _parent is ... else _parent
        if not self.pack_dir(pack_set_id).is_dir():
            raise KeyError(f"Không có bộ gói {pack_set_id}")
        self.snapshots.get(legal_snapshot_id)
        rid = f"r-{self.store.next_number('release'):04d}"
        rel = Release(rid, legal_snapshot_id, pack_set_id, _pack_versions(self.pack_dir(pack_set_id)), gate_report,
                      reason, actor, self.store.now(), parent, rolled_back_to)
        self.store.put_release(rid, rel.to_json())
        try:
            self.snapshots.pin(legal_snapshot_id, f"release:{rid}")
            self._write_pointer(rid)
        except BaseException:
            self.store.delete_release(rid)      # chưa từng có hiệu lực: không để lại trong lịch sử, không giữ ghim
            self.snapshots.unpin(legal_snapshot_id, f"release:{rid}")
            raise
        use_packs_root(self.pack_dir(pack_set_id))
        return rel

    def activate(self) -> Release:
        """Đặt thư mục gói của tiến trình theo bản phát hành hiện hành (gọi khi khởi động server / CLI). Kho đã được hệ
        thống đổi (migration...) -> ghi thành release hệ thống trước."""
        rel = self.current()
        if self.snapshots.current().snapshot_id != rel.legal_snapshot_id and self.drift() is None:
            try:
                with self.lock():
                    reason = self.snapshots.current().reason.removeprefix("system:")
                    rel = self.record_system(reason) or self.current()
            except BusyError:
                pass                            # đang có thao tác phát hành khác: lần kích hoạt sau ghi
        use_packs_root(self.pack_dir(rel.pack_set_id))
        return rel

    # --- công bố một bước, lệch bản phát hành ---------------------------------------------

    def publish_release(self, staged_id: str, *, pack_set_id: str, gate_report: dict | None, reason: str, actor: str,
                        record: GatewayRecord) -> Release:
        """Công bố staging `staged_id` và tạo bản phát hành của nó trong một bước (gọi dưới `lock()`). Lỗi giữa chừng:
        `CURRENT` về snapshot trước, staging đã công bố thành `failed`, `RELEASE` không đổi, lỗi được ném lại. Staging
        dựng trên một kho bị ghi ngoài cổng -> `DriftError` (công bố nó là tự nhận thay đổi đó)."""
        self.current()                          # bản gốc (nếu chưa có) phải gắn với kho TRƯỚC khi công bố

        def publish() -> Snapshot:
            if self.snapshots.get(staged_id).parent_id == self.snapshots.current().snapshot_id:
                drift = self.drift()            # staging cũ hơn CURRENT: để `publish` báo StaleStagingError
                if drift:
                    raise DriftError(drift)
            return self.snapshots.publish(staged_id, record)
        return self._publish_and_create(publish, pack_set_id=pack_set_id, gate_report=gate_report, reason=reason,
                                        actor=actor)

    def _publish_and_create(self, publish: Callable[[], Snapshot], **release) -> Release:
        with self.snapshots.write_lock():       # không người ghi nào chen giữa công bố và hoàn tác
            before = self.snapshots.current().snapshot_id
            try:
                snap = publish()
                return self.create(legal_snapshot_id=snap.snapshot_id, **release)
            except BaseException as exc:
                self._undo_publish(before, exc)
                raise

    def _undo_publish(self, before: str, exc: BaseException) -> None:
        """`CURRENT` đã rời `before` mà chưa có bản phát hành cho nó -> đưa về. Hoàn tác lỗi thì chỉ ghi log (lỗi gốc
        vẫn được ném; `drift` sẽ báo kho lệch)."""
        try:
            now = self.snapshots.current().snapshot_id
            if now != before and self.current().legal_snapshot_id != now:
                self.snapshots.unpublish(now, back_to=before,
                                         reason=f"hoàn tác phát hành: {type(exc).__name__}: {exc}")
        except Exception:                       # noqa: BLE001
            log.exception("Không hoàn tác được lần công bố sau lỗi; kho luật có thể lệch bản phát hành")

    def _foreign_write(self, rel: Release, current: Snapshot) -> Snapshot | None:
        """Đi theo cha từ `current` tới snapshot của bản phát hành. None nếu tới được và mọi bước đều do hệ thống (hoặc
        không lệch). Gặp ghi ngoài cổng -> snapshot đó (mới nhất): migration đè lên không biến nó thành của hệ thống.
        Hết chuỗi mà không gặp bản phát hành (con trỏ CURRENT bị đổi, kho bootstrap lại) -> `current`."""
        snap = current
        while snap.snapshot_id != rel.legal_snapshot_id:
            if not _is_system(snap.reason):
                return snap
            if snap.parent_id is None:
                return current
            snap = self.snapshots.get(snap.parent_id)
        return None

    def drift(self) -> dict | None:
        """Kho đang công bố lệch bản phát hành KHÔNG do hệ thống -> mô tả; không lệch -> None. Không tạo gì."""
        if not self._pointer.exists():
            return None
        rel = self.current()
        current = self.snapshots.current()
        foreign = self._foreign_write(rel, current)
        if foreign is None:
            return None
        return {"current": current.snapshot_id, "release_snapshot": rel.legal_snapshot_id, "reason": foreign.reason,
                "actor": foreign.actor}

    def record_system(self, reason: str) -> Release | None:
        """Kho lệch bản phát hành chỉ do hệ thống -> release `system:<reason>` (giữ bộ gói). Không lệch, hoặc có ghi
        ngoài cổng -> None."""
        if not self._pointer.exists():
            return None
        rel = self.current()
        current = self.snapshots.current()
        if current.snapshot_id == rel.legal_snapshot_id or self._foreign_write(rel, current) is not None:
            return None
        return self.create(legal_snapshot_id=current.snapshot_id, pack_set_id=rel.pack_set_id, gate_report=None,
                           reason=f"system:{reason}", actor="system")

    def rollback(self, to_release_id: str, *, actor: str, reason: str) -> Release:
        """Bản phát hành mới mang nội dung bản đích (gọi dưới `lock()`). Cũng là cách xử lý kho lệch bản phát hành."""
        if not reason.strip():
            raise ValueError("Rollback phải có lý do")
        target = self.get(to_release_id)
        spec = {"rollback_to": to_release_id, "snapshot": target.legal_snapshot_id, "pack_set": target.pack_set_id}
        digest = hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()
        record = self.snapshots.issue_record(f"rollback:{to_release_id}", digest)
        return self._publish_and_create(
            lambda: self.snapshots.restore(target.legal_snapshot_id, f"rollback:{to_release_id}", actor, record),
            pack_set_id=target.pack_set_id, gate_report=None, reason=f"rollback:{to_release_id}: {reason}",
            actor=actor, rolled_back_to=to_release_id)


__all__ = ["DriftError", "Release", "ReleaseManager"]
