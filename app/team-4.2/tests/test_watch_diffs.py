"""W05 Đợt 2 Task 2: diff mức phiên bản điều khoản + digest."""
from dataclasses import replace
from datetime import date

from rag.legal.models import Address, AmendmentOperation, BuildRun, ProvisionVersion
from rag.legal.rawfiles import write_text
from rag.legal.service import LegalService
from rag.legal.store import LegalStore
from rag.watch.detect import ReplaySource
from rag.watch.diffs import digest_of, version_diff
from rag.watch.impact import Change, changes_between
from tests.test_watch_detect import NEW_KEY, _replay
from tests.w05_helpers import KEY, LAW_TEXT, NOW, law_doc, make_manager

ISSUED = date(2024, 1, 1)
START = date(2024, 8, 1)


def _built(root, text=LAW_TEXT) -> LegalStore:
    """Kho một văn bản đã dựng từ `text`."""
    path, checksum = write_text(root / "raw", KEY, text)
    store = LegalStore(root / "catalog.sqlite")
    store.upsert_document(law_doc(KEY, "99/2024/QH15", "Luật thử nghiệm", ISSUED, path, checksum))
    LegalService(store, now=lambda: NOW).build_all()
    return store


def _stored(root, versions, *, consolidated=False) -> LegalStore:
    """Kho một văn bản với phiên bản ghi tay: [(địa chỉ, text, valid_from, valid_to, source_operations[, status])]."""
    path, checksum = write_text(root / "raw", KEY, LAW_TEXT)
    store = LegalStore(root / "catalog.sqlite")
    doc = law_doc(KEY, "99/2024/QH15", "Luật thử nghiệm", ISSUED, path, checksum)
    store.upsert_document(replace(doc, is_consolidated=consolidated))
    store.save_build(BuildRun("b1", KEY, (), "x", NOW, "t"),
                     [ProvisionVersion(f"{KEY}#{a}", KEY, "article", text, start, end,
                                       status[0] if status else "verified", (), (), ops, "b1")
                      for a, text, start, end, ops, *status in versions])
    return store


def test_added_changed_removed_versions(tmp_path):
    old = _built(tmp_path / "a")
    text = LAW_TEXT.replace("Điều 1. Phạm vi\nLuật này quy định về thử nghiệm.\n", "") \
        .replace("mọi tổ chức", "mọi cơ quan, tổ chức") + "Điều 4. Chuyển tiếp\nViệc đang làm được làm tiếp.\n"
    diff = version_diff(old, _built(tmp_path / "b", text))
    assert [(d["document_key"], d["provision_id"], d["kind"]) for d in diff] == [
        (KEY, f"{KEY}#d1", "removed"), (KEY, f"{KEY}#d1.title", "removed"), (KEY, f"{KEY}#d2", "changed"),
        (KEY, f"{KEY}#d4", "added"), (KEY, f"{KEY}#d4.title", "added")]
    removed, changed, added = diff[0], diff[2], diff[3]
    assert set(changed) == {"document_key", "provision_id", "kind", "before", "after", "versions_sha"}
    assert len(changed["versions_sha"]) == 64
    assert removed["after"] is None and added["before"] is None
    assert set(changed["before"]) == set(changed["after"]) == {"valid_from", "valid_to", "text_sha", "status"}
    assert changed["after"]["valid_from"] == "2024-08-01" and changed["after"]["valid_to"] is None
    assert changed["after"]["status"] == "verified"
    assert len(changed["after"]["text_sha"]) == 16 and changed["before"]["text_sha"] != changed["after"]["text_sha"]


def test_secondary_change_in_other_document_is_listed(tmp_path):
    """Nạp văn bản sửa đổi -> Điều của luật đích (văn bản khác) đổi phiên bản."""
    mgr = make_manager(tmp_path / "legal")
    old = mgr.current().snapshot_id
    found = ReplaySource(_replay(tmp_path)).find(mgr, set())[0][0]

    def add(svc):
        svc.store.upsert_document(found.document)
        for r in found.relations:
            svc.store.add_relation(r)
    new = mgr.write("add", "tung", add).snapshot.snapshot_id
    diff = version_diff(mgr.store(old), mgr.store(new))
    assert [(d["document_key"], d["provision_id"]) for d in diff] == sorted(
        (d["document_key"], d["provision_id"]) for d in diff)
    target = [d for d in diff if d["document_key"] == KEY]
    assert [(d["provision_id"], d["kind"]) for d in target] == [(f"{KEY}#d2", "changed")]
    assert target[0]["before"]["valid_to"] is None and target[0]["after"]["valid_from"] == "2027-01-01"
    assert {d["kind"] for d in diff if d["document_key"] == NEW_KEY} == {"added"}
    # điều khoản của chính văn bản mới không là thay đổi: ảnh hưởng đi qua điều khoản luật đích và quan hệ
    assert changes_between(mgr.store(old), mgr.store(new)) == [
        Change(KEY, f"{KEY}#d2", "REPLACE_ARTICLE", date(2027, 1, 1), NEW_KEY)]


def test_identical_stores_empty(tmp_path):
    a = _built(tmp_path / "a")
    b = _built(tmp_path / "b")
    assert version_diff(a, a) == [] and version_diff(a, b) == [] and changes_between(a, b) == []


def test_consolidated_documents_are_skipped(tmp_path):
    a = _stored(tmp_path / "a", [("d1", "một", START, None, ())], consolidated=True)
    b = _stored(tmp_path / "b", [("d1", "hai", START, None, ())], consolidated=True)
    assert version_diff(a, b) == []


def test_closed_provision_takes_end_date_and_not_an_earlier_operation(tmp_path):
    """Điều bị đóng (bãi bỏ): ngày đổi là ngày đóng; thao tác cũ còn ghi trên phiên bản bị cắt không phải nguyên nhân."""
    mid, end = date(2025, 1, 1), date(2027, 1, 1)
    a = _stored(tmp_path / "a", [("d1", "một", START, mid, ()), ("d1", "hai", mid, None, ("op-cu",))])
    b = _stored(tmp_path / "b", [("d1", "một", START, mid, ()), ("d1", "hai", mid, end, ("op-cu",))])
    assert changes_between(a, b) == [Change(KEY, f"{KEY}#d1", "TEXT_CHANGED", end, KEY)]


def _op(op_id, kind, target, day, status="auto_accepted") -> AmendmentOperation:
    return AmendmentOperation(op_id, NEW_KEY, None, "d1", None, (0, 1), 0, KEY, None, kind, target, None, None, None,
                              day, "exact", status)


def test_closed_provision_is_attributed_to_the_repeal_or_delete_operation(tmp_path):
    """Bãi bỏ không ghi thao tác vào phiên bản bị đóng: nguồn gây thay đổi vẫn là văn bản bãi bỏ."""
    end = date(2027, 1, 1)
    a = _stored(tmp_path / "a", [("d1", "một", START, None, ()), ("d2", "hai", START, None, ())])
    b = _stored(tmp_path / "b", [("d1", "một", START, end, ()), ("d2", "hai", START, end, ())])
    b.add_operations([_op("pending", "REPEAL_DOCUMENT", None, end, "pending"),
                      _op("xoa", "DELETE_ARTICLE", Address("1"), end)])
    assert changes_between(a, b) == [Change(KEY, f"{KEY}#d1", "DELETE_ARTICLE", end, NEW_KEY),
                                     Change(KEY, f"{KEY}#d2", "TEXT_CHANGED", end, KEY)]
    b.add_operations([_op("bai-bo", "REPEAL_DOCUMENT", None, end)])
    assert changes_between(a, b)[1] == Change(KEY, f"{KEY}#d2", "REPEAL_DOCUMENT", end, NEW_KEY)


def test_new_later_version_keeps_a_before(tmp_path):
    """Chỉ thêm phiên bản sau, phiên bản cũ giữ nguyên: dòng `changed` vẫn có `before`."""
    end, again = date(2025, 1, 1), date(2027, 1, 1)
    a = _stored(tmp_path / "a", [("d1", "một", START, end, ())])
    b = _stored(tmp_path / "b", [("d1", "một", START, end, ()), ("d1", "hai", again, None, ())])
    [d] = version_diff(a, b)
    assert d["kind"] == "changed" and d["before"]["valid_to"] == "2025-01-01"
    assert d["after"]["valid_from"] == "2027-01-01"
    assert changes_between(a, b) == [Change(KEY, f"{KEY}#d1", "TEXT_CHANGED", again, KEY)]


def test_split_only_intervals_are_not_a_change(tmp_path):
    """Chỉ tách / gộp khoảng liền nhau cùng text: vẫn nằm trong diff phiên bản nhưng không phải thay đổi luật."""
    mid, later = date(2025, 1, 1), date(2026, 1, 1)
    whole = _stored(tmp_path / "a", [("d1", "một", START, None, ())])
    split = _stored(tmp_path / "b", [("d1", "một", START, mid, ()), ("d1", "một", mid, later, (), "needs_review"),
                                     ("d1", "một", later, None, ())])
    assert [d["provision_id"] for d in version_diff(whole, split)] == [f"{KEY}#d1"]
    assert changes_between(whole, split) == [] and changes_between(split, whole) == []


def test_moved_effective_date_is_a_change(tmp_path):
    """Cùng hai text, ngày đổi dời đi: text tại các ngày ở giữa khác nhau -> vẫn là thay đổi."""
    mid, later = date(2025, 1, 1), date(2026, 1, 1)
    a = _stored(tmp_path / "a", [("d1", "một", START, mid, ()), ("d1", "hai", mid, None, ())])
    b = _stored(tmp_path / "b", [("d1", "một", START, later, ()), ("d1", "hai", later, None, ())])
    assert changes_between(a, b) == [Change(KEY, f"{KEY}#d1", "TEXT_CHANGED", mid, KEY)]


def test_digest_sees_versions_not_shown_as_before_or_after(tmp_path):
    """Đổi riêng phiên bản không được chọn làm before / after (text hoặc trạng thái) vẫn đổi digest."""
    mid, later = date(2025, 1, 1), date(2026, 1, 1)
    old = _stored(tmp_path / "old", [("d1", "một", START, None, ())])

    def new(name, middle, status="verified"):
        return _stored(tmp_path / name, [("d1", "một", START, mid, ()), ("d1", middle, mid, later, (), status),
                                         ("d1", "ba", later, None, ())])
    [x] = version_diff(old, new("x", "hai"))
    [y] = version_diff(old, new("y", "hay"))
    [z] = version_diff(old, new("z", "hai", "needs_review"))
    assert x["before"] == y["before"] == z["before"] and x["after"] == y["after"] == z["after"]
    assert len({x["versions_sha"], y["versions_sha"], z["versions_sha"]}) == 3
    assert len({digest_of([d], {}) for d in (x, y, z)}) == 3
    assert version_diff(old, new("x2", "hai"))[0]["versions_sha"] == x["versions_sha"]


def test_digest_stable_and_sensitive(tmp_path):
    a = _stored(tmp_path / "a", [("d1", "một", START, None, ())])
    b = _stored(tmp_path / "b", [("d1", "hai", START, None, ())])
    c = _stored(tmp_path / "c", [("d1", "hay", START, None, ())])
    impact = {"touches": ["wage.minimum_regional/r1"], "contracts": [{"contract_id": "a", "rule_keys": ["x"]}]}
    diff = version_diff(a, b)
    first = digest_of(diff, impact)
    assert len(first) == 64 and int(first, 16) >= 0
    shuffled = [dict(reversed(list(d.items()))) for d in diff]
    assert digest_of(shuffled, dict(reversed(list(impact.items())))) == first
    assert digest_of(version_diff(a, c), impact) != first
    assert digest_of(diff, {**impact, "touches": []}) != first
