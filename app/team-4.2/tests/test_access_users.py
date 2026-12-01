"""Đợt 1 Task 2: tài khoản cục bộ — UserStore, băm scrypt, tạo từ biến môi trường."""
import logging
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
import access  # noqa: E402
from access import Principal, UserStore, bootstrap_users  # noqa: E402

PW = "mat-khau-gia-1"


@pytest.fixture
def store(tmp_path):
    return UserStore(tmp_path / "auth" / "users.sqlite")


def test_create_and_verify(store):
    p = store.create("Alice", PW, "user")
    assert p == Principal("alice", "user")
    assert store.verify("alice", PW) == Principal("alice", "user")
    assert store.verify("ALICE", PW) == Principal("alice", "user")
    assert store.get("alice") == Principal("alice", "user")
    assert store.list() == [Principal("alice", "user")]


def test_verify_wrong_password_and_unknown_user_return_none(store):
    store.create("alice", PW, "user")
    assert store.verify("alice", "sai-mat-khau-1") is None
    assert store.verify("nobody", PW) is None
    assert store.get("nobody") is None


def test_username_is_case_insensitive_and_unique(store):
    store.create("Admin", PW, "admin")
    with pytest.raises(ValueError):
        store.create("admin", PW, "user")
    assert len(store.list()) == 1


@pytest.mark.parametrize("name", ["system", "scheduler", "System", "ab", "co khoang trang", "a/b/c", "x" * 33, ""])
def test_reserved_and_invalid_usernames_rejected(store, name):
    with pytest.raises(ValueError):
        store.create(name, PW, "user")
    assert store.list() == []


def test_short_password_rejected(store):
    with pytest.raises(ValueError):
        store.create("alice", "ngan", "user")
    store.create("alice", PW, "user")
    with pytest.raises(ValueError):
        store.set_password("alice", "ngan")
    assert store.verify("alice", PW) is not None


def test_unknown_role_rejected(store):
    with pytest.raises(ValueError):
        store.create("alice", PW, "root")


def test_hash_is_not_plaintext_and_salted(store):
    store.create("alice", PW, "user")
    store.create("bob", PW, "user")
    with sqlite3.connect(store.path) as db:
        rows = dict(db.execute("SELECT username, pw_hash FROM users").fetchall())
    assert rows["alice"] != rows["bob"]
    for h in rows.values():
        assert PW not in h
        parts = h.split("$")
        assert parts[:4] == ["scrypt", str(2**14), "8", "1"] and len(parts) == 6


def test_disabled_user_cannot_verify_or_get(store):
    store.create("alice", PW, "user")
    store.set_disabled("alice", True)
    assert store.verify("alice", PW) is None
    assert store.get("alice") is None
    store.set_disabled("alice", False)
    assert store.verify("alice", PW) is not None
    with pytest.raises(ValueError):
        store.set_disabled("nobody", True)


def test_set_password_invalidates_old(store):
    store.create("alice", PW, "user")
    store.set_password("alice", "mat-khau-moi-2")
    assert store.verify("alice", PW) is None
    assert store.verify("alice", "mat-khau-moi-2") is not None
    with pytest.raises(ValueError):
        store.set_password("nobody", "mat-khau-moi-2")


def test_session_epoch(store):
    store.create("alice", PW, "user")
    assert store.epoch("alice") == 0
    store.bump_epoch("alice")
    store.bump_epoch("alice")
    assert store.epoch("alice") == 2
    assert store.epoch("Alice") == 2
    assert store.epoch("nobody") == 0
    store.bump_epoch("nobody")  # không lỗi
    assert store.epoch("nobody") == 0


def test_bootstrap_creates_admin_and_demo_from_env(store):
    env = {
        "ADMIN_USERNAME": "Root", "ADMIN_PASSWORD": "admin-pass-1",
        "DEMO_USER_USERNAME": "demo", "DEMO_USER_PASSWORD": "demo-pass-1",
    }
    assert bootstrap_users(store, env) == ["root", "demo"]
    assert store.get("root") == Principal("root", "admin")
    assert store.get("demo") == Principal("demo", "user")
    assert store.verify("demo", "demo-pass-1") is not None


def test_bootstrap_without_env_creates_nothing_and_warns(store, caplog):
    with caplog.at_level(logging.WARNING):
        assert bootstrap_users(store, {}) == []
    assert store.list() == []
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_bootstrap_is_idempotent_and_does_not_overwrite_password(store):
    env = {"ADMIN_USERNAME": "root", "ADMIN_PASSWORD": "admin-pass-1"}
    assert bootstrap_users(store, env) == ["root"]
    store.set_password("root", "da-doi-mat-khau-2")
    assert bootstrap_users(store, env) == []
    assert store.verify("root", "da-doi-mat-khau-2") is not None
    assert store.verify("root", "admin-pass-1") is None
    assert len(store.list()) == 1


def test_bootstrap_rejects_short_env_password_without_crash(store, caplog):
    env = {"ADMIN_USERNAME": "root", "ADMIN_PASSWORD": "k9z!",
           "DEMO_USER_USERNAME": "demo", "DEMO_USER_PASSWORD": "demo-pass-1"}
    with caplog.at_level(logging.WARNING):
        assert bootstrap_users(store, env) == ["demo"]
    assert store.get("root") is None
    assert "k9z!" not in caplog.text
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_log_never_contains_password(store, caplog):
    secret = "bi-mat-khong-duoc-log-9"
    with caplog.at_level(logging.DEBUG):
        store.create("alice", secret, "user")
        store.verify("alice", secret)
        store.verify("alice", "sai-" + secret)
        store.verify("nobody", secret)
        store.set_password("alice", secret + "x")
        bootstrap_users(store, {"ADMIN_USERNAME": "root", "ADMIN_PASSWORD": secret})
        bootstrap_users(store, {"ADMIN_USERNAME": "ro", "ADMIN_PASSWORD": secret})
    with sqlite3.connect(store.path) as db:
        h = db.execute("SELECT pw_hash FROM users WHERE username='alice'").fetchone()[0]
    assert secret not in caplog.text
    assert h not in caplog.text


def test_manage_users_cli_create_via_subprocess(tmp_path):
    auth = tmp_path / "auth"
    env = {**os.environ, "AUTH_DIR": str(auth), "NEW_PASSWORD": PW}
    r = subprocess.run(
        [sys.executable, str(ROOT / "ui" / "manage_users.py"), "create", "Carol", "user"],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert r.returncode == 0, r.stderr
    assert PW not in r.stdout + r.stderr
    store = UserStore(auth / "users.sqlite")
    assert store.verify("carol", PW) == Principal("carol", "user")

    r = subprocess.run(
        [sys.executable, str(ROOT / "ui" / "manage_users.py"), "list"],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert r.returncode == 0 and "carol" in r.stdout and "user" in r.stdout

    r = subprocess.run(
        [sys.executable, str(ROOT / "ui" / "manage_users.py"), "disable", "carol"],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert r.returncode == 0 and store.verify("carol", PW) is None


def test_set_password_and_set_disabled_bump_epoch(store):
    store.create("alice", PW, "user")
    e0 = store.epoch("alice")
    store.set_password("alice", "mat-khau-moi-2")
    e1 = store.epoch("alice")
    assert e1 > e0
    store.set_disabled("alice", True)
    e2 = store.epoch("alice")
    assert e2 > e1
    store.set_disabled("alice", False)
    assert store.epoch("alice") > e2
    with pytest.raises(ValueError):
        store.set_password("nobody", "mat-khau-moi-2")
    with pytest.raises(ValueError):
        store.set_disabled("nobody", True)
    assert store.epoch("nobody") == 0


def test_non_utf8_password_rejected_without_leaking_characters(store, caplog):
    bad = "bimat\udcff\udcfeXYZ"  # surrogate như POSIX surrogateescape
    with pytest.raises(ValueError) as ei:
        store.create("alice", bad, "user")
    msg = str(ei.value)
    assert type(ei.value) is ValueError  # không phải UnicodeEncodeError (thông báo tiếng Anh, có vị trí)
    assert "codec" not in msg and "position" not in msg and "bimat" not in msg and "XYZ" not in msg
    with caplog.at_level(logging.DEBUG):
        assert bootstrap_users(store, {"ADMIN_USERNAME": "root", "ADMIN_PASSWORD": bad}) == []
    assert store.get("root") is None
    assert caplog.records
    for leak in ("bimat", "XYZ", "udcff", "udcfe", "codec", "position"):
        assert leak not in caplog.text
    store.create("root", PW, "user")
    with pytest.raises(ValueError):
        store.set_password("root", bad)
    assert store.verify("root", PW) is not None
