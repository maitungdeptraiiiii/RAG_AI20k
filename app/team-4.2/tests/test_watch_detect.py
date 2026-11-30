"""W05 Task 6: danh sách theo dõi, phát hiện từ vbpl / phát lại, chống lặp, lỗi nguồn."""
import json
from datetime import date

import pytest

from rag.legal.keys import document_key
from rag.legal.models import DocumentRelation
from rag.legal.rawfiles import write_text
from rag.legal.store import encode
from rag.watch import detect
from rag.watch.detect import Found, ReplaySource, VbplSource, run_detection, watch_keys
from rag.watch.store import WorkflowStore
from tests.w05_helpers import KEY, LAW_TEXT, law_doc, make_manager

NEW_KEY = document_key("Luật", "97/2026/QH15")
NEW_TEXT = """Luật số: 97/2026/QH15
LUẬT
SỬA ĐỔI, BỔ SUNG MỘT SỐ ĐIỀU CỦA LUẬT THỬ NGHIỆM
Điều 1. Sửa đổi, bổ sung một số điều của Luật Thử nghiệm số 99/2024/QH15
1. Sửa đổi Điều 2 như sau:
“Điều 2. Đối tượng
Luật này áp dụng cho cơ quan, tổ chức và cá nhân.”
Điều 2. Hiệu lực thi hành
Luật này có hiệu lực thi hành từ ngày 01 tháng 01 năm 2027.
"""


@pytest.fixture
def mgr(tmp_path):
    return make_manager(tmp_path / "legal")


@pytest.fixture
def ws(tmp_path):
    return WorkflowStore(tmp_path / "w05" / "workflow.sqlite")


def _replay(tmp_path, text=NEW_TEXT, key=NEW_KEY, number="97/2026/QH15", name="replay.json"):
    path, checksum = write_text(tmp_path / "legal" / "raw", key, text)
    doc = law_doc(key, number, "Luật sửa đổi Luật thử nghiệm", date(2026, 6, 1), path, checksum)
    rel = DocumentRelation(key, KEY, "SUA_DOI_BO_SUNG", "Sửa đổi Luật Thử nghiệm", "confirmed")
    f = tmp_path / name
    f.write_text(json.dumps({"documents": [{"legal_document": encode(doc), "relations": [encode(rel)]}]},
                            ensure_ascii=False), encoding="utf-8")
    return f


def test_watch_keys_include_value_sources_and_anchors():
    keys = watch_keys()
    assert "nghi-dinh:293/2025/NĐ-CP" in keys and "nghi-dinh:74/2024/NĐ-CP" in keys
    assert "bo-luat:45/2019/QH14" in keys and "bo-luat:91/2015/QH13" in keys
    assert all("#" not in k for k in keys)


def test_replay_creates_one_law_change(ws, mgr, tmp_path):
    out = run_detection(ws, mgr, ReplaySource(_replay(tmp_path)), mode="replay", watched={KEY})
    items = ws.list(kind="law_change")
    assert len(out["new_items"]) == 1 and len(items) == 1 and items[0].state == "detected"
    p = items[0].payload
    assert p["document"]["document_key"] == NEW_KEY and p["watched_targets"] == [KEY]
    preview = p["op_preview"]
    assert any(op["type"] == "REPLACE_ARTICLE" and op["target"] == f"{KEY}#d2" for op in preview)
    assert NEW_KEY not in {d.document_key for d in mgr.store().documents()}      # kho thật không đổi


def test_rejected_change_not_recreated(ws, mgr, tmp_path):
    src = ReplaySource(_replay(tmp_path))
    run_detection(ws, mgr, src, mode="replay", watched={KEY})
    it = ws.list(kind="law_change")[0]
    ws.transition(it.item_id, "rejected", actor="tung", action="reject", reason="không liên quan")
    out = run_detection(ws, mgr, src, mode="replay", watched={KEY})
    assert out["new_items"] == [] and len(ws.list(kind="law_change")) == 1


def test_empty_text_is_source_error(ws, mgr, tmp_path):
    run_detection(ws, mgr, ReplaySource(_replay(tmp_path, text="   \n")), mode="replay", watched={KEY})
    assert ws.list(kind="source_error") and not ws.list(kind="law_change")
    assert "rỗng" in ws.list(kind="source_error")[0].payload["reason"]


def test_text_without_articles_is_source_error(ws, mgr, tmp_path):
    run_detection(ws, mgr, ReplaySource(_replay(tmp_path, text="Trang này đang bảo trì, vui lòng quay lại sau.")),
                  mode="replay", watched={KEY})
    assert ws.list(kind="source_error") and "Điều" in ws.list(kind="source_error")[0].payload["reason"]


def test_changed_text_of_known_document_is_law_change_with_diff(ws, mgr, tmp_path):
    changed = LAW_TEXT.replace("mọi tổ chức", "mọi cơ quan, tổ chức")
    run_detection(ws, mgr, ReplaySource(_replay(tmp_path, text=changed, key=KEY, number="99/2024/QH15")),
                  mode="replay", watched={KEY})
    it = ws.list(kind="law_change")[0]
    diff = it.payload["text_changed"]
    assert [c["article"] for c in diff["changed"]] == ["2"]


def test_run_recorded(ws, mgr, tmp_path):
    run_detection(ws, mgr, ReplaySource(_replay(tmp_path)), mode="replay", watched={KEY})
    run = ws.runs()[0]
    assert run["new"] == 1 and run["mode"] == "replay" and run["errors"] == 0 and run["checked"] == 1
    assert ws.metrics("watch.latency_s")


def test_vbpl_source_uses_scratch_copy(mgr, monkeypatch, tmp_path):
    path, checksum = write_text(tmp_path / "legal" / "raw", NEW_KEY, NEW_TEXT)
    doc = law_doc(NEW_KEY, "97/2026/QH15", "Luật sửa đổi", date(2026, 6, 1), path, checksum)

    def fake_discover(client, store, seeds, raw_dir, *, max_depth):
        assert {s.doc_number for s in seeds} == {"99/2024/QH15"}
        store.upsert_document(doc)
        store.add_relation(DocumentRelation(NEW_KEY, KEY, "SUA_DOI_BO_SUNG", "sửa đổi", "confirmed"))
        rep = detect.DiscoveryReport()
        rep.added.append((NEW_KEY, "SUA_DOI_BO_SUNG", "sửa đổi"))
        rep.rejected.append(("Văn bản lạ", "discovery.no_content"))
        return rep
    monkeypatch.setattr(detect, "discover", fake_discover)
    found, errors = VbplSource(object(), tmp_path / "legal" / "raw").find(mgr, {KEY, "nghi-dinh:1/2000/NĐ-CP"})
    assert [f.document.document_key for f in found] == [NEW_KEY]
    assert found[0].relations[0].target_key == KEY
    assert errors == [("Văn bản lạ", "discovery.no_content")]
    assert NEW_KEY not in {d.document_key for d in mgr.store().documents()}


SAME_DAY_TEXT = NEW_TEXT.replace("97/2026/QH15", "96/2026/QH15").replace("cơ quan, tổ chức và cá nhân", "mọi cá nhân")


def test_same_day_conflict_marked_in_preview(ws, mgr, tmp_path):
    first = _replay(tmp_path, name="first.json")
    doc = ReplaySource(first).find(mgr, set())[0][0]

    def add_first(svc):
        svc.store.upsert_document(doc.document)
        for r in doc.relations:
            svc.store.add_relation(r)
    mgr.write("đã có luật sửa đổi A", "tung", add_first)
    other = _replay(tmp_path, text=SAME_DAY_TEXT, key=document_key("Luật", "96/2026/QH15"), number="96/2026/QH15",
                    name="second.json")
    run_detection(ws, mgr, ReplaySource(other), mode="replay", watched={KEY})
    preview = ws.list(kind="law_change")[0].payload["op_preview"]
    assert any(op["conflicted"] for op in preview if op["target"] == f"{KEY}#d2")


def test_duplicates_counted(ws, mgr, tmp_path):
    """T7: lần kiểm sau gặp lại văn bản đã có mục -> không tạo mục, đếm 1 lần trùng."""
    src = ReplaySource(_replay(tmp_path))
    run_detection(ws, mgr, src, mode="replay", watched={KEY})
    run_detection(ws, mgr, src, mode="replay", watched={KEY})
    assert [m["value"] for m in ws.metrics("watch.duplicates")] == [0, 1]


def test_watch_keys_include_seeds(tmp_path):
    """T10: luật gốc trong seeds.yaml (dù gói chưa neo) cũng được theo dõi."""
    seeds = tmp_path / "seeds.yaml"
    seeds.write_text('laws:\n  - {type: "Luật", number: "31/2024/QH15"}\n  - {type: "Nghị định", number: "1/2099/NĐ-CP"}\n',
                     encoding="utf-8")
    keys = watch_keys(seeds=seeds)
    assert {"luat:31/2024/QH15", "nghi-dinh:1/2099/NĐ-CP"} <= keys
    assert "nghi-dinh:293/2025/NĐ-CP" in keys
    assert watch_keys(seeds=tmp_path / "khong-co.yaml") == watch_keys(seeds=None)


def test_default_watch_keys_use_repo_seeds():
    from rag.watch.detect import DEFAULT_SEEDS
    assert DEFAULT_SEEDS.name == "seeds.yaml" and DEFAULT_SEEDS.is_file()
    assert "bo-luat:100/2015/QH13" in watch_keys()          # Bộ luật Hình sự: có trong seeds, gói không neo


def test_truncated_known_document_is_source_error(ws, mgr, tmp_path):
    """T11: bản tải lại của văn bản đã có chỉ còn 1/3 Điều -> lỗi nguồn (cắt cụt), không vào luồng duyệt luật."""
    truncated = LAW_TEXT.split("Điều 2.")[0]
    run_detection(ws, mgr, ReplaySource(_replay(tmp_path, text=truncated, key=KEY, number="99/2024/QH15")),
                  mode="replay", watched={KEY})
    assert not ws.list(kind="law_change")
    reason = ws.list(kind="source_error")[0].payload["reason"]
    assert "1" in reason and "3" in reason and "Điều" in reason
