"""Quản lý tài khoản cục bộ (chạy tại app/team-4.2).

    python ui/manage_users.py create <tên> <admin|user>
    python ui/manage_users.py set-password <tên>
    python ui/manage_users.py disable <tên>
    python ui/manage_users.py enable <tên>
    python ui/manage_users.py list

Mật khẩu đọc từ biến môi trường NEW_PASSWORD hoặc hỏi bằng getpass (không nhận qua đối số dòng lệnh).
Thư mục tài khoản theo AUTH_DIR (mặc định <data_dir>/auth).
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from access import ROLES, UserStore  # noqa: E402


def auth_dir() -> Path:
    if os.environ.get("AUTH_DIR"):
        return Path(os.environ["AUTH_DIR"])
    src = _HERE.parent / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    from rag.config import Settings

    return Settings.load().data_dir / "auth"


def _password() -> str:
    pw = os.environ.get("NEW_PASSWORD")
    if pw:
        return pw
    first = getpass.getpass("Mật khẩu: ")
    if getpass.getpass("Nhập lại mật khẩu: ") != first:
        raise ValueError("Hai lần nhập mật khẩu không khớp.")
    return first


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Quản lý tài khoản cục bộ.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create", help="tạo tài khoản")
    c.add_argument("username")
    c.add_argument("role", choices=ROLES)
    for name in ("set-password", "disable", "enable"):
        sub.add_parser(name).add_argument("username")
    sub.add_parser("list", help="liệt kê tài khoản")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # console Windows mặc định không in được tiếng Việt
        stream.reconfigure(encoding="utf-8", errors="replace")

    store = UserStore(auth_dir() / "users.sqlite")
    try:
        if args.cmd == "create":
            p = store.create(args.username, _password(), args.role)
            print(f"Đã tạo tài khoản '{p.username}' (vai trò {p.role}).")
        elif args.cmd == "set-password":
            store.set_password(args.username, _password())
            print(f"Đã đổi mật khẩu của '{args.username.strip().lower()}'.")
        elif args.cmd in ("disable", "enable"):
            store.set_disabled(args.username, args.cmd == "disable")
            verb = "khóa" if args.cmd == "disable" else "mở khóa"
            print(f"Đã {verb} tài khoản '{args.username.strip().lower()}'.")
        else:
            for name, role, disabled in store.list_with_status():
                print(f"{name}\t{role}\t{'đã khóa' if disabled else 'hoạt động'}")
    except ValueError as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
