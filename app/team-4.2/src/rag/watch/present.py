"""Chế độ trình diễn W05: nút "Cập nhật luật" của Admin chạy trong vài giây bằng kết quả đã chạy thật từ trước.

Bước chuẩn bị (`prepare`, chạy một lần trước buổi trình bày, server tắt) dựng hai bản dữ liệu mẫu trong `root`:
- `before/`: bản demo W05 (kho luật thiếu NĐ 293/2025, bộ gói thiếu kỳ lương 2026, hợp đồng lao động mẫu của User);
- `after/`: bản sao của `before/` rồi chạy THẬT luồng cập nhật luật (phát lại NĐ 293 qua cổng, tự áp dụng, đề xuất
  gói, tính ảnh hưởng, soát lại hợp đồng). `present.json` ghi tóm tắt + thời gian chạy thật.

Lúc trình diễn server không đọc / ghi hai bản mẫu: mỗi lần chuyển trạng thái chép bản mẫu sang `runs/NNN-<tên>/` rồi
trỏ W05_DIR / W05_LEGAL_DIR / W05_CONTRACTS_DIR sang đó (`activate`). Đặt lại = chép lại `before/`."""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

TEMPLATES = ("before", "after", "rolledback")
# Tên hiển thị của hợp đồng mẫu (mã giữ nguyên để khớp kịch bản W05)
NAMES = {
    "demo-low": "HĐLĐ nhân viên kho - lương 5 triệu.txt",
    "demo-high": "HĐLĐ nhân viên bán hàng - lương 6 triệu.txt",
    "demo-expired": "HĐLĐ thời vụ 2024 (đã hết hạn).txt",
    "demo-noregion": "HĐLĐ nhân viên giao hàng - chưa ghi vùng.txt",
    "demo-indefinite": "HĐLĐ không xác định thời hạn - lương 5 triệu.txt",
    "demo-labor-6m": "HĐLĐ 6 tháng - lương 5 triệu.txt",
}


def _immutable(rel: Path) -> bool:
    """File trong `legal/snapshots/<sid>/`: snapshot đã công bố không bao giờ bị ghi lại (lưu trữ = tạo file mới)."""
    parts = rel.parts
    return len(parts) >= 4 and parts[0] == "legal" and parts[1] == "snapshots"


def clone(src: Path, dst: Path) -> dict:
    """Chép `src` sang `dst` (chưa có): file snapshot bất biến dùng hard link (không tốn đĩa), còn lại chép thật."""
    src, dst = Path(src), Path(dst)
    linked = copied = 0
    for f in sorted(src.rglob("*")):
        rel = f.relative_to(src)
        if "scratch" in rel.parts or not f.is_file():
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if _immutable(rel):
            try:
                os.link(f, out)
                linked += 1
                continue
            except OSError:
                pass
        shutil.copy2(f, out)
        copied += 1
    dst.mkdir(parents=True, exist_ok=True)
    return {"linked": linked, "copied": copied}


def env_for(run: Path) -> dict[str, str]:
    run = Path(run).resolve()
    return {"W05_DIR": str(run / "w05"), "W05_LEGAL_DIR": str(run / "legal"),
            "W05_CONTRACTS_DIR": str(run / "contracts")}


def _set_owner(root: Path, owner: str) -> list[str]:
    from rag.contracts.store import ContractStore
    store = ContractStore(root / "contracts")
    done = []
    for cid in store.ids():
        c = store.get(cid)
        c.owner_id = owner
        c.filename = NAMES.get(cid, c.filename)
        store.update(c)
        done.append(cid)
    return done


def prepare(root: Path, legal_src: Path, owner: str, run_after: Callable[[Path], dict], *,
            build: Callable[[Path, Path], dict] | None = None) -> dict:
    """Dựng `before/` + `after/` trong `root` (phải trống). `run_after(dir)`: chạy luồng cập nhật luật thật trên `dir`
    và trả tóm tắt (`law`, `release`, `impacted`...). `build`: dựng bản demo (mặc định `demo.build_demo`)."""
    root = Path(root)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"{root} đã có dữ liệu — xóa trước khi chuẩn bị lại")
    if build is None:
        from rag.watch.demo import build_demo as build
    base = build(Path(legal_src), root / "before")
    contracts = _set_owner(root / "before", owner)
    clone(root / "before", root / "after")
    t0 = datetime.now(timezone.utc)
    result = run_after(root / "after")
    seconds = round((datetime.now(timezone.utc) - t0).total_seconds(), 1)
    info = {"prepared_at": t0.isoformat(), "owner": owner, "contracts": contracts,
            "before_release": base.get("release"), "real_seconds": seconds, **result}
    (root / "present.json").write_text(json.dumps(info, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return info


def prepare_rollback(root: Path, run_rollback: Callable[[Path], dict]) -> dict:
    """Dựng `rolledback/` từ `after/` (không đụng `after/`): `run_rollback(dir)` chạy THẬT bước Admin duyệt gói rồi
    rollback về bản đầu (khoảng 2-10 phút), để lúc trình diễn nút Rollback chỉ phải chuyển sang bản này."""
    root = Path(root)
    if not (root / "after").is_dir():
        raise FileNotFoundError(f"Chưa có bản 'after' trong {root}: chạy scripts/w05_present_prepare.py trước")
    if (root / "rolledback").exists():
        raise FileExistsError(f"{root / 'rolledback'} đã có — xóa trước khi chuẩn bị lại")
    clone(root / "after", root / "rolledback")
    t0 = datetime.now(timezone.utc)
    result = run_rollback(root / "rolledback")
    info = {**summary(root), "rollback": {**result, "real_seconds": round(
        (datetime.now(timezone.utc) - t0).total_seconds(), 1)}}
    (root / "present.json").write_text(json.dumps(info, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return info


# --- đóng gói sang máy khác (image Docker) ------------------------------------------------------------------------

_SEP = r"""(?:\\\\|[\\/])"""
_NOQ = r"""[^"'\s]"""
# Có ổ đĩa (đường dẫn tuyệt đối của máy nguồn) hoặc bắt đầu thẳng bằng `data` (đường dẫn tương đối theo thư mục chạy)
_SRC_PATH = re.compile(
    r"""(?:[A-Za-z]:""" + _SEP + _NOQ + r"""*?|(?<![\w.-]))data""" + _SEP + r"""team-4\.2"""
    + r"""(?:""" + _SEP + r"""(""" + _NOQ + r"""*)|(?=["'\s]|$))""")
_TEXT_SUFFIXES = {".json", ".md", ".txt", ".yaml", ".yml", ".jsonl"}
_MAX_TEXT = 64 * 1024 * 1024


def rebase_text(text: str, target_root: str = "/app/data/team-4.2") -> str:
    """Đổi đường dẫn tuyệt đối của máy nguồn (ổ đĩa + ... + data/team-4.2 + đuôi; gạch ngược thường, gạch ngược đôi của
    JSON hoặc gạch xuôi) thành `<target_root>/<đuôi>` với gạch xuôi."""
    root = target_root.rstrip("/")

    def repl(m: re.Match) -> str:
        tail = m.group(1)
        return root if tail is None else root + "/" + re.sub(r"\\\\|\\", "/", tail)

    return _SRC_PATH.sub(repl, text)


def _rebase_sqlite(path: Path, target_root: str) -> int:
    """Đổi đường dẫn trong mọi cột chữ của file sqlite (tại chỗ), rồi VACUUM để không còn byte cũ. Không phải sqlite: bỏ."""
    try:
        con = sqlite3.connect(path)
        con.create_function("rebase", 1, lambda v: rebase_text(v, target_root) if isinstance(v, str) else v)
        n = 0
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    except sqlite3.DatabaseError:
        return 0
    try:
        with con:
            for t in tables:
                for col in [r[1] for r in con.execute(f'PRAGMA table_info("{t}")')]:
                    n += con.execute(f'UPDATE "{t}" SET "{col}"=rebase("{col}") WHERE typeof("{col}")=\'text\' '
                                     f'AND "{col}" LIKE \'%team-4.2%\'').rowcount
        con.execute("VACUUM")
    except sqlite3.DatabaseError:
        return 0
    finally:
        con.close()
    return n


def export_portable(root: Path, tar_path: Path, *, tmp_dir: Path, target_root: str = "/app/data/team-4.2") -> dict:
    """Gói `before/ after/ rolledback/` (+ present.json) của `root` vào một file tar để đưa vào image Docker.

    Đổi đường dẫn tuyệt đối của máy nguồn sang `target_root` (trên bản chép tạm, nguồn không bị đổi). File snapshot bất
    biến cùng một inode giữa các bản mẫu chỉ nằm một lần trong tar, các bản sau là hard link. Bỏ: `runs/`, `ACTIVE`,
    kho làm việc `legal/catalog.sqlite` (chỉ dùng lúc dựng demo), thư mục `scratch`."""
    root, tmp_dir = Path(root), Path(tmp_dir)
    templates = [t for t in TEMPLATES if (root / t).is_dir()]
    if "before" not in templates or "after" not in templates:
        raise FileNotFoundError(f"Thiếu bản 'before' hoặc 'after' trong {root}")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    seen: dict[tuple[int, int], str] = {}
    linked = files = 0
    with tarfile.open(tar_path, "w") as tar:
        for tpl in templates:
            for f in sorted((root / tpl).rglob("*")):
                rel = f.relative_to(root / tpl)
                if not f.is_file() or "scratch" in rel.parts or rel == Path("legal/catalog.sqlite"):
                    continue
                arc = f"w05-present/{tpl}/{rel.as_posix()}"
                st = f.stat()
                key = (st.st_dev, st.st_ino)
                if _immutable(Path("legal") / rel if rel.parts[0] != "legal" else rel) and key in seen:
                    link = tarfile.TarInfo(arc)
                    link.type, link.linkname, link.mtime = tarfile.LNKTYPE, seen[key], int(st.st_mtime)
                    tar.addfile(link)
                    linked += 1
                    continue
                work = tmp_dir / ("x" + f.suffix)
                shutil.copy2(f, work)
                if f.suffix == ".sqlite":
                    _rebase_sqlite(work, target_root)
                elif f.suffix in _TEXT_SUFFIXES and st.st_size <= _MAX_TEXT:
                    text = work.read_text(encoding="utf-8", errors="surrogateescape")
                    new = rebase_text(text, target_root)
                    if new != text:
                        work.write_text(new, encoding="utf-8", errors="surrogateescape")
                tar.add(work, arcname=arc)
                work.unlink()
                files += 1
                if _immutable(rel):
                    seen[key] = arc
        info_file = root / "present.json"
        if info_file.is_file():
            work = tmp_dir / "x.json"
            work.write_text(rebase_text(info_file.read_text(encoding="utf-8"), target_root), encoding="utf-8")
            tar.add(work, arcname="w05-present/present.json")
            work.unlink()
    return {"templates": templates, "files": files, "linked": linked, "tar_bytes": Path(tar_path).stat().st_size}


def summary(root: Path) -> dict:
    p = Path(root) / "present.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def _state_file(root: Path) -> Path:
    return Path(root) / "ACTIVE"


def state(root: Path) -> dict:
    p = _state_file(root)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def new_run(root: Path, which: str) -> Path:
    """Chép bản mẫu `which` sang `runs/NNN-which` (thư mục mới, server chưa mở gì trong đó)."""
    if which not in TEMPLATES:
        raise ValueError(f"Trạng thái trình diễn không hợp lệ: {which}")
    root = Path(root)
    src = root / which
    if not src.is_dir():
        raise FileNotFoundError(f"Chưa chuẩn bị bản {which} trong {root} (chạy scripts/w05_present_prepare.py)")
    runs = root / "runs"
    runs.mkdir(exist_ok=True)
    n = 1 + max((int(p.name.split("-", 1)[0]) for p in runs.iterdir() if p.name.split("-", 1)[0].isdigit()),
                default=0)
    dst = runs / f"{n:03d}-{which}"
    clone(src, dst)
    return dst


def activate(root: Path, which: str, *, environ=os.environ) -> dict:
    """Chép bản mẫu và trỏ biến môi trường W05 sang bản chép; ghi trạng thái. Người gọi tự bỏ backend đang mở."""
    run = new_run(root, which)
    environ.update(env_for(run))
    st = {"state": which, "run": str(run), "at": datetime.now(timezone.utc).isoformat()}
    _state_file(root).write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    return st


def switch(root: Path, which: str, *, lock, reset, environ=os.environ) -> dict:
    """Chuyển server sang bản `which` khi không có thao tác phát hành nào đang chạy trên bản hiện tại.

    `lock()`: khóa phát hành của bối cảnh đang mở (đang bận -> BusyError, không chuyển gì); `reset()`: bỏ kho đang mở.
    Bản chép liền trước được giữ lại: thao tác đang chạy dở trên nó (vd. quét nguồn chưa tới bước áp dụng) ghi vào
    một thư mục còn tồn tại, không tạo kho rỗng; các bản cũ hơn bị xóa."""
    previous = state(root).get("run")
    with lock():
        st = activate(root, which, environ=environ)
        st["carried"] = (carry_contracts(Path(previous), Path(st["run"]))
                         if which in ("after", "rolledback") and previous else [])
        reset()
    cleanup_runs(root, keep=[p for p in (st["run"], previous) if p])
    return st


def carry_contracts(src_run: Path, dst_run: Path) -> list[str]:
    """Hợp đồng User tải lên trong lúc trình diễn (có ở bản đang chạy, không có trong bản mẫu kế tiếp) đi theo sang bản
    mới: cập nhật luật không làm mất hợp đồng vừa tải. Chép cả thư mục hợp đồng (file gốc, kết quả soát, chủ)."""
    src, dst = Path(src_run) / "contracts", Path(dst_run) / "contracts"
    if not src.is_dir():
        return []
    out = []
    for folder in sorted(p for p in src.iterdir() if p.is_dir() and (p / "contract.json").is_file()):
        if (dst / folder.name).exists():
            continue
        shutil.copytree(folder, dst / folder.name)
        out.append(folder.name)
    return out


def refresh_impacts(ctx) -> list[str]:
    """Tính ảnh hưởng của bản phát hành luật gần nhất cho hợp đồng chưa có mục ảnh hưởng (vd. hợp đồng vừa chép sang)
    rồi soát lại các mục mới tạo (chỉ theo rule, không LLM). Hợp đồng đã có mục: không đổi. Trả mã các mục mới."""
    from rag.watch.impact import compute_impact
    from rag.watch.recheck import recheck_impact
    law = next((r for r in reversed(ctx.releases.list()) if r.reason.startswith("law:") and r.parent_release_id), None)
    if law is None:
        return []
    made = compute_impact(ctx, ctx.releases.get(law.parent_release_id), law)["items"]
    current = ctx.releases.current().release_id
    for iid in made:
        recheck_impact(ctx, iid, release_id=current if current != law.release_id else None)
    return made


def cleanup_runs(root: Path, keep=None) -> int:
    """Xóa các bản chép trừ `keep` (một đường dẫn hoặc danh sách); lỗi xóa được bỏ qua (file còn mở)."""
    runs = Path(root) / "runs"
    kept = {Path(k).resolve() for k in ([keep] if isinstance(keep, (str, Path)) else keep or [])}
    n = 0
    for p in sorted(runs.iterdir()) if runs.is_dir() else []:
        if p.resolve() in kept:
            continue
        shutil.rmtree(p, ignore_errors=True)
        n += 0 if p.exists() else 1
    return n


__all__ = ["NAMES", "TEMPLATES", "activate", "cleanup_runs", "env_for", "new_run", "carry_contracts", "export_portable", "prepare", "prepare_rollback", "refresh_impacts", "rebase_text", "state", "summary", "switch"]
