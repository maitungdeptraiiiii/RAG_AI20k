"""W05 Đợt 2 Task 4: cổng tự động (thao tác, nguồn, số lượng, chế độ) và cấu hình env."""
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from rag.legal.keys import document_key
from rag.legal.models import Address, AmendmentOperation
from rag.legal.rawfiles import write_text
from rag.legal.store import LegalStore
from rag.watch.auto_gates import (GateFinding, auto_apply_enabled, check_mode, check_ops, check_size, check_source,
                                  max_ops)
from rag.watch.detect import ReplaySource
from rag.watch.diffs import version_diff
from tests.test_watch_detect import NEW_KEY, NEW_TEXT, SAME_DAY_TEXT, _replay
from tests.test_watch_diffs import START, _op, _stored
from tests.w05_helpers import KEY, NOW, law_doc, make_manager

DAY = date(2027, 1, 1)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    monkeypatch.delenv("W_AUTO_MAX_OPS", raising=False)


def _pair(tmp_path, old_ops=(), new_ops=()) -> tuple[LegalStore, LegalStore]:
    """Hai kho một văn bản, khác nhau ở thao tác."""
    stores = []
    for name, ops in (("old", old_ops), ("new", new_ops)):
        store = _stored(tmp_path / name, [("d1", "một", START, None, ())])
        store.add_operations(list(ops))
        stores.append(store)
    return stores[0], stores[1]


def _ops(n, status="auto_accepted"):
    return [_op(f"op{i:03d}", "REPEAL_DOCUMENT", None, DAY, status) for i in range(n)]


def _with_text(root, text, key=KEY) -> LegalStore:
    """Kho chỉ có một văn bản với text cho trước (không dựng)."""
    path, checksum = write_text(root / "raw", key, text)
    store = LegalStore(root / "catalog.sqlite")
    store.upsert_document(law_doc(key, "99/2024/QH15", "Luật thử nghiệm", date(2024, 1, 1), path, checksum))
    return store


def _articles(n):
    return "".join(f"Điều {i}. Tên {i}\nNội dung {i}.\n" for i in range(1, n + 1))


# --- cổng thao tác ------------------------------------------------------------------------

def test_ops_gate_passes_accepted_ops_and_ignores_unchanged_pending(tmp_path):
    waiting = _op("cho-san", "REPEAL_DOCUMENT", None, DAY, "pending")
    old, new = _pair(tmp_path, [waiting], [waiting, _op("a", "REPEAL_DOCUMENT", None, DAY),
                                           _op("b", "REPEAL_DOCUMENT", None, DAY, "approved")])
    found = check_ops(old, new)
    assert isinstance(found, GateFinding) and found.gate == "ops" and found.ok
    assert found.detail == {"pending": [], "conflicted": [], "missing_target": [], "unapplied": []}
    assert "2" in found.reason


def test_ops_gate_blocks_pending(tmp_path):
    old, new = _pair(tmp_path, new_ops=_ops(3, "pending"))
    found = check_ops(old, new)
    assert not found.ok and found.detail["pending"] == ["op000", "op001", "op002"]
    assert "3 thao tác chờ duyệt" in found.reason


def test_ops_gate_blocks_status_changed_to_pending_and_caps_ids(tmp_path):
    old, new = _pair(tmp_path, _ops(25), _ops(25, "pending"))
    found = check_ops(old, new)
    assert not found.ok and len(found.detail["pending"]) == 20 and "25 thao tác chờ duyệt" in found.reason


def test_ops_gate_does_not_block_a_rejected_op(tmp_path):
    """Thao tác bị loại / bị thay bằng bản sửa không còn áp dụng: không phải thao tác chờ."""
    old, new = _pair(tmp_path, _ops(1, "pending"), _ops(1, "rejected"))
    assert check_ops(old, new).ok


def test_ops_gate_blocks_conflicted_version(tmp_path):
    old = _stored(tmp_path / "old", [("d1", "một", START, None, ())])
    new = _stored(tmp_path / "new", [("d1", "một", START, DAY, ()), ("d1", "hai", DAY, None, (), "conflicted")])
    found = check_ops(old, new)
    assert not found.ok and found.detail["conflicted"] == [f"{KEY}#d1"]
    assert "1 điều khoản" in found.reason and "xung đột" in found.reason
    assert check_ops(new, new).ok                       # xung đột đã có ở bản đang phục vụ: không phải mới


def test_ops_gate_blocks_version_that_became_conflicted(tmp_path):
    old = _stored(tmp_path / "old", [("d1", "một", START, None, ())])
    new = _stored(tmp_path / "new", [("d1", "một", START, None, (), "conflicted")])
    assert check_ops(old, new).detail["conflicted"] == [f"{KEY}#d1"]


def test_ops_gate_blocks_real_same_day_conflict(tmp_path):
    """Hai văn bản sửa cùng một Điều cùng ngày, dựng thật: cổng thấy phiên bản xung đột."""
    mgr = make_manager(tmp_path / "legal")

    def load(source):
        def fn(svc):
            found = source.find(mgr, set())[0][0]
            svc.store.upsert_document(found.document)
            for r in found.relations:
                svc.store.add_relation(r)
        return fn
    mgr.write("A", "tung", load(ReplaySource(_replay(tmp_path, name="first.json"))))
    old = mgr.current().snapshot_id
    other = _replay(tmp_path, text=SAME_DAY_TEXT, key=document_key("Luật", "96/2026/QH15"), number="96/2026/QH15", name="second.json")
    new = mgr.write("B", "tung", load(ReplaySource(other))).snapshot.snapshot_id
    found = check_ops(mgr.store(old), mgr.store(new))
    assert not found.ok and f"{KEY}#d2" in found.detail["conflicted"]


def test_ops_gate_blocks_missing_target(tmp_path):
    outside = replace(_op("ngoai-kho", "REPEAL_DOCUMENT", None, DAY), target_document_key="luat:1/2000/QH10")
    unknown = replace(_op("khong-ro", "REPEAL_DOCUMENT", None, DAY, "approved"), target_document_key=None)
    old, new = _pair(tmp_path, new_ops=[outside, unknown, _op("co", "REPEAL_DOCUMENT", None, DAY)])
    found = check_ops(old, new)
    assert not found.ok and sorted(found.detail["missing_target"]) == ["khong-ro", "ngoai-kho"]
    assert "2 thao tác thiếu luật đích" in found.reason


# --- thao tác đã nhận nhưng không áp dụng được (chỉ lộ ra lúc dựng) -----------------------

def _amending(number, body):
    """Text một luật sửa đổi Luật thử nghiệm với phần chỉ dẫn `body`."""
    head = NEW_TEXT.split("1. Sửa đổi Điều 2")[0].replace("97/2026/QH15", number)
    return head + body + "\nĐiều 2. Hiệu lực thi hành\nLuật này có hiệu lực thi hành từ ngày 01 tháng 01 năm 2027.\n"


def _load(mgr, source):
    def fn(svc):
        found = source.find(mgr, set())[0][0]
        svc.store.upsert_document(found.document)
        for r in found.relations:
            svc.store.add_relation(r)
    return fn


def _amend_the_directive(svc):
    """Thao tác (người đã duyệt) của một văn bản sau sửa chính Điều 1 chỉ dẫn của luật sửa đổi 97."""
    key = document_key("Luật", "96/2027/QH15")
    path, checksum = write_text(svc.store.path.parents[2] / "raw", key, "Điều 1. Sửa chỉ dẫn\nNội dung.\n")
    svc.store.upsert_document(law_doc(key, "96/2027/QH15", "Luật sửa chỉ dẫn", date(2026, 7, 1), path, checksum))
    svc.store.add_operations([AmendmentOperation(
        "sua-chi-dan", key, date(2026, 7, 1), "Điều 1", Address("1"), (0, 1), 1, NEW_KEY, None, "REPLACE_ARTICLE",
        Address("1"), None, "Điều 1. Sửa đổi\n1. Nội dung khác.", None, DAY, "exact", "approved", reviewer="tung",
        review_note="ok", reviewed_at=NOW)])


def test_ops_gate_blocks_approved_op_that_failed_to_apply(tmp_path):
    mgr = make_manager(tmp_path / "legal")
    old = mgr.current().snapshot_id
    text = _amending("97/2026/QH15", "1. Bãi bỏ khoản 5 Điều 2.")     # Điều 2 không có khoản nào
    mgr.write("A", "tung", _load(mgr, ReplaySource(_replay(tmp_path, text=text))))
    [op] = mgr.store().operations(source_key=NEW_KEY)
    assert op.review_status == "pending"

    def approve(svc):
        svc.store.set_review(op.operation_id, "approved", "tung", "ép áp dụng", NOW)
    new = mgr.store(mgr.write("B", "tung", approve).snapshot.snapshot_id)
    assert new.operation(op.operation_id).review_status == "approved"          # kho vẫn ghi là đã duyệt
    assert any(r == f"operation.apply_failed:{op.operation_id}"
               for v in new.versions(KEY) for r in v.status_reasons)
    found = check_ops(mgr.store(old), new)
    assert not found.ok and found.detail["unapplied"] == [op.operation_id]
    assert found.detail["pending"] == [] and found.detail["conflicted"] == []
    assert "không áp dụng được" in found.reason
    assert check_ops(new, new).ok                   # đã có ở bản đang phục vụ: không phải mới


@pytest.mark.parametrize("body, flagged_on_version", [
    ("1. Sửa đổi Điều 2 như sau:\n“Điều 2. Đối tượng\nLuật này áp dụng cho cơ quan.”", True),
    ("1. Bổ sung Điều 2a vào sau Điều 2 như sau:\n“Điều 2a. Nguyên tắc\nTự nguyện.”", False)])
def test_ops_gate_blocks_op_demoted_because_its_directive_was_amended(tmp_path, body, flagged_on_version):
    mgr = make_manager(tmp_path / "legal")
    source = ReplaySource(_replay(tmp_path, text=_amending("97/2026/QH15", body)))
    old = mgr.write("A", "tung", _load(mgr, source)).snapshot.snapshot_id
    [op] = mgr.store(old).operations(source_key=NEW_KEY)
    assert op.review_status == "auto_accepted"
    new = mgr.store(mgr.write("B", "tung", _amend_the_directive).snapshot.snapshot_id)
    # kho vẫn ghi thao tác là tự nhận; việc hạ cấp chỉ thấy ở phiên bản (`operation.pending`) và ở mục duyệt
    assert new.operation(op.operation_id).review_status == "auto_accepted"
    reasons = {r for v in new.versions(KEY) for r in v.status_reasons}
    assert (f"operation.pending:{op.operation_id}" in reasons) is flagged_on_version
    assert any(r.startswith("operation.source_amended:") for r in new.review_item(f"op:{op.operation_id}").reasons)
    found = check_ops(mgr.store(old), new)
    assert not found.ok and found.detail["unapplied"] == [op.operation_id]
    assert check_ops(new, new).ok


# --- cổng nguồn ---------------------------------------------------------------------------

def test_source_gate_passes_exactly_half_and_new_document(tmp_path):
    old = _with_text(tmp_path / "old", _articles(4))
    new = _with_text(tmp_path / "new", _articles(2))
    path, checksum = write_text(tmp_path / "new" / "raw", NEW_KEY, _articles(1))
    new.upsert_document(law_doc(NEW_KEY, "97/2026/QH15", "Luật mới", date(2026, 6, 1), path, checksum))
    found = check_source(old, new, [KEY, NEW_KEY, "luat:1/2000/QH10"])      # khóa ngoài kho dựng: bỏ qua
    assert found.gate == "source" and found.ok and found.detail == {"problems": []}
    assert "2 văn bản" in found.reason


def test_source_gate_blocks_empty_text(tmp_path):
    old = _with_text(tmp_path / "old", _articles(2))
    new = _with_text(tmp_path / "new", "   \n")
    found = check_source(old, new, [KEY])
    assert not found.ok and found.detail["problems"][0]["document_key"] == KEY
    assert "rỗng" in found.reason and "1 văn bản" in found.reason


def test_source_gate_blocks_missing_text_file(tmp_path):
    old = _with_text(tmp_path / "old", _articles(2))
    new = _with_text(tmp_path / "new", _articles(2))
    Path(new.document(KEY).raw_text_path).unlink()
    found = check_source(old, new, [KEY])
    assert not found.ok and "Không thấy file text" in found.detail["problems"][0]["reason"]


def test_source_gate_blocks_text_without_articles(tmp_path):
    new = _with_text(tmp_path / "new", "Trang đang bảo trì.")
    found = check_source(_with_text(tmp_path / "old", _articles(2)), new, [KEY])
    assert not found.ok and "Không đọc được Điều" in found.reason


def test_source_gate_blocks_lost_more_than_half_articles(tmp_path):
    old = _with_text(tmp_path / "old", _articles(5))
    new = _with_text(tmp_path / "new", _articles(2))
    found = check_source(old, new, [KEY, KEY])
    assert not found.ok and len(found.detail["problems"]) == 1
    assert "2 Điều" in found.reason and "5 Điều" in found.reason


def test_source_gate_blocks_when_previous_text_is_gone(tmp_path):
    """Không so được với bản trước thì không tự áp dụng."""
    old = _with_text(tmp_path / "old", _articles(5))
    new = _with_text(tmp_path / "new", _articles(5))
    Path(old.document(KEY).raw_text_path).unlink()
    found = check_source(old, new, [KEY])
    assert not found.ok and "bản trước" in found.reason


# --- cổng số lượng ------------------------------------------------------------------------

def test_size_gate_blocks_41_ops_passes_40(tmp_path, monkeypatch):
    monkeypatch.setenv("W_AUTO_MAX_OPS", "40")
    old, new40 = _pair(tmp_path / "a", new_ops=_ops(40))
    found = check_size(version_diff(old, new40), new40, old)
    assert found.gate == "size" and found.ok and found.detail == {"ops": 40, "limit": 40}
    old, new41 = _pair(tmp_path / "b", new_ops=_ops(41))
    found = check_size(version_diff(old, new41), new41, old)
    assert not found.ok and found.detail == {"ops": 41, "limit": 40}
    assert "41" in found.reason and "40" in found.reason
    monkeypatch.setenv("W_AUTO_MAX_OPS", "41")
    assert check_size([], new41, old).ok


def test_size_gate_counts_new_and_changed_ops_not_diff_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("W_AUTO_MAX_OPS", "2")
    same = _op("giu", "REPEAL_DOCUMENT", None, DAY)
    old, new = _pair(tmp_path, [same, _op("doi", "REPEAL_DOCUMENT", None, DAY)],
                     [same, _op("doi", "REPEAL_DOCUMENT", None, DAY, "rejected"),
                      _op("moi", "REPEAL_DOCUMENT", None, DAY)])
    rows = [{"provision_id": str(i)} for i in range(99)]
    found = check_size(rows, new, old)
    assert found.ok and found.detail == {"ops": 2, "limit": 2}


# --- chế độ + cấu hình --------------------------------------------------------------------

def test_mode_gate_respects_env(monkeypatch):
    assert auto_apply_enabled() and check_mode().ok
    monkeypatch.setenv("LAW_AUTO_APPLY", "1")
    assert auto_apply_enabled() and check_mode().gate == "mode"
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    found = check_mode()
    assert not auto_apply_enabled() and not found.ok
    assert found.reason == "Chế độ duyệt tay (LAW_AUTO_APPLY=0)"


def test_max_ops_reads_env(monkeypatch):
    assert max_ops() == 40
    for raw, value in (("5", 5), ("0", 0), (" 7 ", 7)):
        monkeypatch.setenv("W_AUTO_MAX_OPS", raw)
        assert max_ops() == value


def test_max_ops_bad_value_defaults_to_40(monkeypatch):
    for raw in ("", "abc", "4.5", "-1"):
        monkeypatch.setenv("W_AUTO_MAX_OPS", raw)
        assert max_ops() == 40
