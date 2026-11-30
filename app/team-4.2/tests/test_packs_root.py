"""W05 Task 1: thư mục gói luật chọn được lúc chạy (bộ gói có phiên bản của bản phát hành)."""
import shutil
from pathlib import Path

import pytest

from rag.bridge.catalog import load_catalog
from rag.contracts.classify import document_kinds
from rag.rules import loader
from rag.rules.bench.cases import catalog_for
from rag.rules.loader import PACKS_ROOT, load_pack, packs_for_kind, packs_root, packs_root_override, use_packs_root


@pytest.fixture
def bumped(tmp_path: Path) -> Path:
    root = tmp_path / "packs"
    shutil.copytree(PACKS_ROOT, root, ignore=shutil.ignore_patterns("__pycache__"))
    pack_yaml = root / "labor" / "pack.yaml"
    text = pack_yaml.read_text(encoding="utf-8")
    assert 'version: "0.1"' in text
    pack_yaml.write_text(text.replace('version: "0.1"', 'version: "9.9"'), encoding="utf-8")
    return root


def test_override_switches_loaded_pack(bumped: Path):
    assert load_pack("labor").version == "0.1"
    with packs_root_override(bumped):
        assert packs_root() == bumped
        assert load_pack("labor").version == "9.9"
        assert load_catalog().version.startswith("labor@9.9/")
        assert catalog_for(("labor",)).version.startswith("labor@9.9/")
        assert packs_for_kind("labor_contract") == ["labor"]
        assert "labor_contract" in document_kinds()
    assert load_pack("labor").version == "0.1"
    assert load_catalog().version.startswith("labor@0.1/")
    assert catalog_for(("labor",)).version.startswith("labor@0.1/")


def test_use_packs_root_none_restores_default(bumped: Path):
    use_packs_root(bumped)
    try:
        assert packs_root() == bumped
    finally:
        use_packs_root(None)
    assert packs_root() == PACKS_ROOT


def test_override_restores_previous_on_error(bumped: Path):
    with pytest.raises(RuntimeError):
        with packs_root_override(bumped):
            raise RuntimeError("x")
    assert packs_root() == PACKS_ROOT
    assert loader.packs_root() == PACKS_ROOT


def test_override_is_per_thread_and_survives_global_changes(bumped: Path, tmp_path: Path):
    """Review C1: cổng rule tạm đổi thư mục gói trên luồng của nó; luồng khác đổi gói toàn cục không ảnh hưởng, và
    ngược lại luồng khác không thấy thư mục tạm của cổng."""
    import threading
    other = tmp_path / "other"
    seen = {}
    inside = threading.Event()
    changed = threading.Event()

    def gate():
        with packs_root_override(bumped):
            inside.set()
            changed.wait(5)
            seen["gate"] = packs_root()
        seen["gate_after"] = packs_root()

    t = threading.Thread(target=gate)
    t.start()
    inside.wait(5)
    seen["server_during"] = packs_root()              # luồng khác không thấy thư mục tạm của cổng
    use_packs_root(other)                             # server kích hoạt bản phát hành khác giữa chừng
    changed.set()
    t.join(5)
    try:
        assert seen["server_during"] == PACKS_ROOT
        assert seen["gate"] == bumped                  # cổng vẫn đọc đúng bộ gói ứng viên
        assert seen["gate_after"] == other             # ra khỏi khối: thấy giá trị toàn cục mới, không bị kéo lùi
        assert packs_root() == other
    finally:
        use_packs_root(None)
