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


# ── Đợt 1 (User / Admin): biến môi trường tài khoản, không mật khẩu mặc định ──

ACCOUNT_ENV = (
    "ADMIN_USERNAME", "ADMIN_PASSWORD", "DEMO_USER_USERNAME", "DEMO_USER_PASSWORD", "SESSION_SECRET",
)
ALL_AUTH_ENV = ACCOUNT_ENV + ("AUTH_DIR", "COOKIE_SECURE", "CORS_ORIGINS", "ALLOWED_HOSTS")
APP_DIR = DOCKER.parent


def test_compose_passes_account_env_without_defaults():
    text = (DOCKER / "docker-compose.yml").read_text(encoding="utf-8")
    env = COMPOSE["services"]["app"]["environment"]
    for name in ACCOUNT_ENV:
        assert name in env, name
        value = str(env[name] or "")
        assert value in ("", f"${{{name}:-}}", f"${{{name}}}"), f"{name} không được có giá trị mặc định: {value!r}"
    assert "ADMIN_PASSWORD:-" not in text.replace("${ADMIN_PASSWORD:-}", "")
    assert "DEMO_USER_PASSWORD:-" not in text.replace("${DEMO_USER_PASSWORD:-}", "")


def test_compose_comment_no_longer_says_app_has_no_login():
    text = (DOCKER / "docker-compose.yml").read_text(encoding="utf-8")
    assert "không có đăng nhập" not in text


def test_entrypoint_warns_when_admin_env_missing():
    text = (DOCKER / "entrypoint.sh").read_text(encoding="utf-8")
    assert 'if [ -z "${ADMIN_USERNAME:-}" ] || [ -z "${ADMIN_PASSWORD:-}" ]' in text
    block = text.split('if [ -z "${ADMIN_USERNAME:-}" ] || [ -z "${ADMIN_PASSWORD:-}" ]', 1)[1].split("fi", 1)[0]
    assert "warn" in block and "không ai đăng nhập được" in block
    assert "openssl" not in text and "urandom" not in text  # không sinh mật khẩu


def test_dockerfile_healthcheck_uses_api_health():
    text = (DOCKER / "Dockerfile").read_text(encoding="utf-8")
    health = text.split("HEALTHCHECK", 1)[1].split("ENTRYPOINT", 1)[0]
    assert "/api/health" in health and "/contract-studio/" not in health


def test_docs_mention_every_env_var():
    doc = (APP_DIR / "docs" / "PHAN_QUYEN.md").read_text(encoding="utf-8")
    for name in ALL_AUTH_ENV:
        assert f"`{name}`" in doc, name


def test_env_example_has_no_real_password_values():
    for path in (DOCKER / ".env.example", APP_DIR / ".env.example"):
        lines = path.read_text(encoding="utf-8").splitlines()
        values = {}
        for line in lines:
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                values[k.strip()] = v.split("#", 1)[0].strip()
        for name in ("ADMIN_PASSWORD", "DEMO_USER_PASSWORD", "SESSION_SECRET"):
            assert name in values, f"{path.name} thiếu {name}"
            assert values[name] == "", f"{path.name}: {name} phải để trống"
        for name in ("ADMIN_USERNAME", "DEMO_USER_USERNAME"):
            assert name in values, f"{path.name} thiếu {name}"


def test_env_examples_parse_to_empty_account_values():
    """Chép mẫu thành .env: parse_env_file chỉ cắt ` #` sau giá trị, nên chú thích phải nằm riêng một dòng."""
    from rag.config import parse_env_file

    keys = (
        "ADMIN_USERNAME", "ADMIN_PASSWORD", "DEMO_USER_USERNAME", "DEMO_USER_PASSWORD",
        "SESSION_SECRET", "AUTH_DIR", "COOKIE_SECURE", "CORS_ORIGINS", "ALLOWED_HOSTS",
    )
    for path in (APP_DIR / ".env.example", DOCKER / ".env.example"):
        parsed = parse_env_file(path)
        for key in keys:
            if key in parsed:
                assert parsed[key] == "", f"{path.parent.name}/{path.name}: {key}={parsed[key]!r}"
        assert parsed["SESSION_SECRET"] == "" and parsed["ADMIN_PASSWORD"] == ""
