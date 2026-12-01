import json
from datetime import datetime, timezone

import pytest

from rag.contracts.models import Contract
from rag.contracts.parse import split_units
from rag.contracts.store import ContractStore
from rag.contracts.versions import copy_for_version

AT = datetime(2026, 11, 11, tzinfo=timezone.utc)


def _contract(cid="c1", persist=False, owner=None):
    c = Contract(cid, "hd.txt", persist, AT, "Điều 1. A", split_units("Điều 1. A"), 1)
    c.owner_id = owner
    return c


def test_owner_roundtrips_through_disk(tmp_path):
    store = ContractStore(tmp_path)
    store.add(_contract(persist=True, owner="minh"), original=b"Dieu 1", suffix=".txt")
    again = ContractStore(tmp_path)
    assert again.get("c1").owner_id == "minh"
    assert again.owner("c1") == "minh"


def test_legacy_file_without_owner_loads_as_none(tmp_path):
    store = ContractStore(tmp_path)
    store.add(_contract(persist=True, owner="minh"), original=b"Dieu 1", suffix=".txt")
    path = tmp_path / "c1" / "contract.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["owner_id"]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    fresh = ContractStore(tmp_path)
    assert fresh.get("c1").owner_id is None
    assert fresh.owner("c1") is None


def test_copy_for_version_inherits_owner():
    v = copy_for_version(_contract(owner="minh"), "v" * 24, AT)
    assert v.owner_id == "minh"


def test_owner_of_missing_contract_raises_keyerror(tmp_path):
    with pytest.raises(KeyError):
        ContractStore(tmp_path).owner("khong-co")


def test_adopt_unowned_assigns_only_unowned(tmp_path):
    store = ContractStore(tmp_path)
    store.add(_contract("a1", persist=True), original=b"x", suffix=".txt")        # đã lưu, chưa chủ
    store.add(_contract("b1", persist=False), original=b"x", suffix=".txt")       # trong phiên, chưa chủ
    store.add(_contract("c1", persist=True, owner="khac"), original=b"x", suffix=".txt")
    # hợp đồng chỉ có trên đĩa (chưa nạp vào bộ nhớ)
    ContractStore(tmp_path).add(_contract("d1", persist=True), original=b"x", suffix=".txt")

    assigned = store.adopt_unowned("minh")

    assert sorted(assigned) == ["a1", "b1", "d1"]
    assert store.owner("a1") == store.owner("b1") == store.owner("d1") == "minh"
    assert store.owner("c1") == "khac"
    fresh = ContractStore(tmp_path)
    assert fresh.owner("a1") == "minh" and fresh.owner("d1") == "minh" and fresh.owner("c1") == "khac"
    assert store.adopt_unowned("minh") == []
