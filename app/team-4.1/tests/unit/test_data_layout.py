from pathlib import Path

from scripts.migrate_data_layout import migrate
from scripts.scape.common.paths import artifact_path


def test_raw_sources_and_processed_inputs_use_the_same_resolver(tmp_path):
    raw = tmp_path / "raw"
    assert artifact_path(raw, "manual", "pdf", "manual") == raw / "manuals/pdf/manual.pdf"
    assert artifact_path(raw, "manual", "markdown", "manual") == (
        tmp_path / "processed/manuals/markdown/manual.md"
    )
    assert artifact_path(raw, "manual", "html", "manual") == (
        tmp_path / "processed/manuals/html/manual.html"
    )
    # Markdown chính sách bảo hành chung lưu tay ở raw/ (shared-policies.yaml)
    assert artifact_path(raw, "warranty", "markdown", "warranty_policy") == raw / "warranty.md"


def seed(root: Path, name: str, content: bytes) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def test_migration_keeps_original_html_and_archives_duplicate_generated_markdown(tmp_path):
    original = seed(tmp_path, "raw/vinfastvn/vinfastvn-car.html", b"original html")
    markdown = seed(tmp_path, "raw/vinfastvn/vinfastvn-car.md", b"markdown")
    seed(tmp_path, "processed/vinfast_cars/car/sections.md", b"markdown")
    before = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    plan = migrate(tmp_path)
    assert len(plan) == 2
    assert {
        p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()
    } == before
    result = migrate(tmp_path, apply=True)
    assert original.read_bytes() == b"original html"
    assert not markdown.exists()
    assert (tmp_path / "processed/vinfastvn/car/sections.md").read_bytes() == b"markdown"
    archived = next(row for row in result if row["action"] == "archive_duplicate")
    assert (tmp_path / archived["destination"]).read_bytes() == b"markdown"
    assert migrate(tmp_path) == []


def test_migration_preserves_both_versions_when_the_destination_differs(tmp_path):
    old = seed(tmp_path, "raw/manuals/html/car.md", b"old version")
    current = seed(tmp_path, "processed/manuals/markdown/car.md", b"current version")
    rows = migrate(tmp_path, apply=True)
    assert not old.exists()
    assert current.read_bytes() == b"current version"
    assert rows[0]["action"] == "archive_conflict"
    assert (tmp_path / rows[0]["destination"]).read_bytes() == b"old version"


def test_migration_moves_api_responses_to_raw_and_bundled_text_to_processed(tmp_path):
    seed(tmp_path, "processed/manuals/cache/car/menu.json", b'{"data":[]}')
    seed(tmp_path, "raw/manuals/html/car.md", b"# extracted")
    rows = migrate(tmp_path, apply=True)
    assert len(rows) == 2
    assert (tmp_path / "raw/manuals/api/car/menu.json").read_bytes() == b'{"data":[]}'
    assert (tmp_path / "processed/manuals/markdown/car.md").read_bytes() == b"# extracted"
