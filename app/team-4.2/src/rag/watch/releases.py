"""Bản phát hành W05 (spec §7): snapshot luật + bộ gói luật có phiên bản. Con trỏ `w05_dir/RELEASE`.

Bộ gói = bản sao đầy đủ thư mục gói dưới `w05_dir/packs/<set_id>/`; không sửa gói trong repo lúc chạy.
Rollback = bản phát hành MỚI: snapshot luật mới chép nội dung snapshot đích (`SnapshotManager.restore`) + bộ gói đích."""
from __future__ import annotations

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

from rag.legal.snapshots import SnapshotManager
from rag.rules.loader import PACKS_ROOT, load_pack, load_packs, use_packs_root
from rag.rules.model import CatalogError
from rag.watch.store import BusyError, WorkflowStore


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
            os.replace(tmp, self._pointer)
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
        return self.get(self._pointer.read_text(encoding="utf-8").strip())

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
        self.snapshots.pin(legal_snapshot_id, f"release:{rid}")
        self._write_pointer(rid)
        use_packs_root(self.pack_dir(pack_set_id))
        return rel

    def activate(self) -> Release:
        """Đặt thư mục gói của tiến trình theo bản phát hành hiện hành (gọi khi khởi động server / CLI)."""
        rel = self.current()
        use_packs_root(self.pack_dir(rel.pack_set_id))
        return rel

    def rollback(self, to_release_id: str, *, actor: str, reason: str) -> Release:
        if not reason.strip():
            raise ValueError("Rollback phải có lý do")
        target = self.get(to_release_id)
        snap = self.snapshots.restore(target.legal_snapshot_id, f"rollback:{to_release_id}", actor)
        return self.create(legal_snapshot_id=snap.snapshot_id, pack_set_id=target.pack_set_id, gate_report=None,
                           reason=f"rollback:{to_release_id}: {reason}", actor=actor, rolled_back_to=to_release_id)


__all__ = ["Release", "ReleaseManager"]
