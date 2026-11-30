"""Cấu hình Docker giao cho người nhận (review Docker): an toàn mạng, Neo4j không chặn app, không mang tài liệu nội bộ,
README / entrypoint đúng với người không có mã nguồn."""
from pathlib import Path

import yaml

DOCKER = Path(__file__).resolve().parents[1] / "docker"
COMPOSE = yaml.safe_load((DOCKER / "docker-compose.yml").read_text(encoding="utf-8"))


def test_app_port_binds_localhost_only():
    ports = COMPOSE["services"]["app"]["ports"]
    assert ports and all(str(p).startswith("127.0.0.1:") for p in ports)


def test_neo4j_failure_does_not_block_app_start():
    assert COMPOSE["services"]["app"]["depends_on"]["neo4j"]["condition"] == "service_started"


def test_entrypoint_waits_for_graph_with_bounded_retries():
    text = (DOCKER / "entrypoint.sh").read_text(encoding="utf-8")
    assert "GRAPH_WAIT_TRIES" in text


def test_image_does_not_ship_internal_docs():
    dockerfile = (DOCKER / "Dockerfile").read_text(encoding="utf-8")
    ignore = (DOCKER.parent / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "COPY docs" not in dockerfile and "!docs/" not in ignore


def test_entrypoint_prints_host_port():
    assert "APP_PORT" in (DOCKER / "entrypoint.sh").read_text(encoding="utf-8")


def test_readme_is_usable_without_source():
    readme = (DOCKER / "README.md").read_text(encoding="utf-8")
    assert "../docs/" not in readme                    # người nhận không có thư mục docs
    assert "2.24" in readme                            # env_file required:false cần Compose >= 2.24
    assert "down -v" in readme and "pull" in readme
    assert "chỉ cập nhật mã" in readme                 # pull không đổi dữ liệu đã có trong volume
    assert "127.0.0.1" in readme and "8 ký tự" in readme
