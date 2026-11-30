"""Đường dẫn seeds.yaml (luật gốc cần theo dõi) không phụ thuộc bố cục repo: chạy được trong Docker (/app/src/...)."""
from pathlib import Path

from rag.legal.seeds_path import default_seeds_path, repo_seeds_path


def test_repo_seeds_path_does_not_crash_on_shallow_install():
    # trong container mã nằm ở /app/src/rag/watch/detect.py: không đủ 5 cấp thư mục như trong repo
    assert repo_seeds_path(Path("/app/src/rag/watch/detect.py")) is None


def test_repo_seeds_path_finds_repo_copy():
    here = Path(__file__).resolve()
    found = repo_seeds_path(here)
    assert found is not None and found.name == "seeds.yaml" and found.is_file()


def test_env_overrides_repo_location(tmp_path: Path):
    seeds = tmp_path / "seeds.yaml"
    seeds.write_text("seeds: []\n", encoding="utf-8")
    assert default_seeds_path({"LEGAL_SEEDS": str(seeds)}) == seeds


def test_detect_module_uses_shared_default():
    from rag.watch import detect
    assert detect.DEFAULT_SEEDS == default_seeds_path()
