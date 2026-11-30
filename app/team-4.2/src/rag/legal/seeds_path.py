"""Vị trí `seeds.yaml` (danh sách luật gốc cần theo dõi / crawl).

Thứ tự: biến môi trường `LEGAL_SEEDS` (Docker đặt `/app/config/seeds.yaml`) → bản trong repo
`<repo>/data/team-4.2/legal/seeds.yaml` (mã ở `<repo>/app/team-4.2/src/rag/...`). Không bao giờ ném lỗi vì bố cục
thư mục khác repo (trước đây `parents[5]` làm import hỏng trong container).
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

_REL = Path("data") / "team-4.2" / "legal" / "seeds.yaml"


def repo_seeds_path(start: Path) -> Path | None:
    """`seeds.yaml` của repo tìm từ file mã `start` đi lên; None nếu không có (vd. cài đặt trong Docker)."""
    for parent in Path(start).resolve().parents:
        candidate = parent / _REL
        if candidate.is_file():
            return candidate
    return None


def default_seeds_path(env: Mapping[str, str] | None = None) -> Path | None:
    env = os.environ if env is None else env
    if env.get("LEGAL_SEEDS"):
        return Path(env["LEGAL_SEEDS"])
    return repo_seeds_path(Path(__file__))


__all__ = ["default_seeds_path", "repo_seeds_path"]
