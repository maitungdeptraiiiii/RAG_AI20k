"""W05: theo dõi thay đổi luật, tính hợp đồng bị ảnh hưởng, duyệt và soạn phụ lục (spec 2026-11-29)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rag.legal.snapshots import SnapshotManager
from rag.watch.gates import GateConfig, Probe
from rag.watch.releases import Release, ReleaseManager
from rag.watch.store import WorkflowStore


@dataclass
class W05Context:
    """Mọi thứ một bước W05 cần. `on_published(cũ, mới)` chạy sau mỗi bản phát hành mới (nối chuỗi, dựng lại chỉ mục)."""
    ws: WorkflowStore
    snapshots: SnapshotManager
    releases: ReleaseManager
    w05_dir: Path
    gates: GateConfig
    probes: list[Probe]
    llm_factory: Callable[[], Any]
    contracts: Callable[[], Any]
    on_published: Callable[[Release, Release], None] = field(default=lambda old, new: None)


def open_context(data_dir: Path, *, llm_factory: Callable[[], Any], contracts: Callable[[], Any],
                 snapshots: SnapshotManager | None = None, w05_dir: Path | None = None) -> W05Context:
    """Bối cảnh mặc định: kho luật `data_dir/legal`, dữ liệu W05 `data_dir/w05`, cấu hình cổng trong gói."""
    from rag.watch.gates import load_gates, load_probes
    data_dir = Path(data_dir)
    w05 = Path(w05_dir) if w05_dir is not None else data_dir / "w05"
    snaps = snapshots or SnapshotManager(data_dir / "legal")
    ws = WorkflowStore(w05 / "workflow.sqlite")
    ctx = W05Context(ws, snaps, ReleaseManager(w05, snaps, ws), w05, load_gates(), load_probes(), llm_factory, contracts)
    ctx.releases.activate()
    return ctx


__all__ = ["W05Context", "open_context"]
