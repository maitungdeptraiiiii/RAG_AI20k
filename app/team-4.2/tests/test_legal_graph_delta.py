"""Đồ thị luật chỉ ghi phần bị ảnh hưởng: dấu vân tay, delta và công bố delta (store giả trong bộ nhớ, không cần Neo4j)."""
from types import SimpleNamespace as NS

import pytest

from rag.legal.graph import service
from rag.legal.graph.build import Edge, LegalGraphBuild, Node, graph_build_id
from rag.legal.graph.fingerprint import GraphDelta, graph_delta, graph_fingerprints, load_fingerprints, save_fingerprints
from rag.legal.graph.neo4j_store import GraphUnavailable, LegalGraphStore, paginate


def make_build(sid: str, texts: dict, refs: dict | None = None, extra: list | None = None) -> LegalGraphBuild:
    """Hai văn bản A, B; mỗi văn bản có các Điều (nhãn Provision + ProvisionVersion). `refs`: cạnh REFERS_TO nguồn -> đích."""
    bid = graph_build_id(sid)
    nodes = [Node(f"doc:{d}", "LawDoc", {"build_id": bid, "title": d}) for d in ("A", "B")]
    edges = []
    for pid, text in texts.items():
        doc = pid.split("#")[0]
        nodes.append(Node(f"p:{pid}", "Provision", {"build_id": bid, "address": pid}))
        nodes.append(Node(f"v:{pid}", "ProvisionVersion", {"build_id": bid, "text": text, "provision_id": pid}))
        edges.append(Edge("HAS_VERSION", f"p:{pid}", f"v:{pid}", {}))
        edges.append(Edge("HAS_PROVISION", f"doc:{doc}", f"p:{pid}", {}))
    for src, dst in (refs or {}).items():
        edges.append(Edge("REFERS_TO", f"p:{src}", f"p:{dst}", {"kind": "article"}))
    edges.extend(extra or [])
    return LegalGraphBuild(bid, sid, tuple(nodes), tuple(edges), {"nodes": len(nodes), "edges": len(edges), "refs": 0})


TEXTS = {f"{d}#d{i}": f"nội dung {d}{i}" for d in "AB" for i in range(1, 6)}


class FakeStore(LegalGraphStore):
    """Thay các thao tác thô bằng bộ nhớ; logic công bố (full / delta, kiểm đếm, con trỏ) là mã thật."""
    def __init__(self):
        self.name = "fake"
        self.nodes = {}        # (build, node_id) -> {label, props}
        self.edges = []        # (build, typ, src, dst, frozenset(props))
        self.pointer = None

    def ensure_schema(self): pass
    def _acquire(self, token): return True
    def _release(self, token): pass
    def _renew(self, token): pass
    def current(self): return self.pointer

    def _delete_build(self, where, **params):
        bid = params["bid"]
        self.nodes = {k: v for k, v in self.nodes.items() if k[0] != bid}
        self.edges = [e for e in self.edges if e[0] != bid]

    def _create_nodes(self, label, rows):
        for r in rows:
            self.nodes[(r["props"]["build_id"], r["node_id"])] = {"label": label, "props": dict(r["props"])}

    def _create_edges(self, typ, rows, bid):
        for r in rows:
            if (bid, r["src"]) not in self.nodes or (bid, r["dst"]) not in self.nodes:
                continue                                    # như Cypher MATCH: thiếu đầu mút thì không tạo cạnh
            self.edges.append((bid, typ, r["src"], r["dst"], frozenset(r["props"].items())))

    def _clone_nodes(self, label, base, bid, dropped, batch):
        n = 0
        for (b, nid), v in list(self.nodes.items()):
            if b == base and v["label"] == label and nid not in dropped:
                self.nodes[(bid, nid)] = {"label": label, "props": v["props"] | {"build_id": bid}}
                n += 1
        return n

    def _clone_edges(self, typ, base, bid, dropped, dropped_pairs, batch):
        n = 0
        for (b, t, s, d, p) in list(self.edges):
            if b == base and t == typ and s not in dropped and d not in dropped and [s, d] not in dropped_pairs \
                    and (bid, s) in self.nodes and (bid, d) in self.nodes:
                self.edges.append((bid, t, s, d, p))
                n += 1
        return n

    def _count_build(self, bid):
        return (sum(1 for k in self.nodes if k[0] == bid), sum(1 for e in self.edges if e[0] == bid))

    def _set_pointer(self, build):
        self.pointer = {"current_build": build.build_id, "snapshot_id": build.snapshot_id}

    def snapshot(self, bid):
        nodes = {(k[1], v["label"], frozenset((kk, vv) for kk, vv in v["props"].items()))
                 for k, v in self.nodes.items() if k[0] == bid}
        return nodes, {e[1:] for e in self.edges if e[0] == bid}


def test_fingerprint_ignores_build_id():
    a, b = make_build("s1", TEXTS), make_build("s2", TEXTS)
    assert a.build_id != b.build_id
    fa, fb = graph_fingerprints(a), graph_fingerprints(b)
    assert fa == fb
    d = graph_delta(fa, fb)
    assert not (d.dropped_nodes or d.new_nodes or d.dropped_edges or d.new_edges)


def test_delta_only_changed_article_touches_few_nodes():
    base = make_build("s1", TEXTS)
    new = make_build("s2", TEXTS | {"A#d3": "nội dung đã sửa"})
    d = graph_delta(graph_fingerprints(base), graph_fingerprints(new))
    assert d.new_nodes == d.dropped_nodes == {"v:A#d3"}
    assert not d.new_edges and not d.dropped_edges          # cạnh không đổi (đầu mút giữ nguyên node_id)
    assert len(d.new_nodes) * 10 < len(new.nodes)


def test_delta_covers_cross_document_edge_change():
    base = make_build("s1", TEXTS, refs={"A#d1": "B#d2"})
    new = make_build("s2", TEXTS | {"B#d2": "B đổi"}, refs={"A#d1": "B#d3"})
    d = graph_delta(graph_fingerprints(base), graph_fingerprints(new))
    assert len(d.new_edges) == 1 and next(iter(d.new_edges)).startswith("REFERS_TO|p:A#d1|p:B#d3|")
    assert len(d.dropped_edges) == 1 and next(iter(d.dropped_edges)).startswith("REFERS_TO|p:A#d1|p:B#d2|")


def _publish_both(base, new):
    delta_store, full_store = FakeStore(), FakeStore()
    delta_store.publish(base)
    delta = graph_delta(graph_fingerprints(base), graph_fingerprints(new))
    info = delta_store.publish_delta(new, base.build_id, delta)
    full_store.publish(new)
    return delta_store, full_store, info


def test_delta_publish_equals_full_publish():
    base = make_build("s1", TEXTS, refs={"A#d1": "B#d2", "A#d2": "B#d1"})
    texts = {k: v for k, v in TEXTS.items() if k != "B#d5"} | {"B#d2": "B đổi"}
    new = make_build("s2", texts, refs={"A#d1": "B#d3", "A#d2": "B#d1"})
    ds, fs, info = _publish_both(base, new)
    assert ds.snapshot(new.build_id) == fs.snapshot(base.build_id if False else new.build_id)
    assert ds.pointer["current_build"] == new.build_id
    assert info["nodes_written"] < len(new.nodes) and info["nodes_cloned"] > 0
    assert any(k[0] == base.build_id for k in ds.nodes)          # build cũ không bị xóa (người đọc ghim)


def test_delta_unchanged_edge_is_recreated_when_endpoint_node_changes():
    base = make_build("s1", TEXTS, refs={"A#d1": "B#d2"})
    new = make_build("s2", TEXTS | {"A#d1": "A đổi"}, refs={"A#d1": "B#d2"})
    ds, fs, _ = _publish_both(base, new)
    assert ds.snapshot(new.build_id) == fs.snapshot(new.build_id)


def test_delta_count_mismatch_keeps_pointer():
    base = make_build("s1", TEXTS)
    new = make_build("s2", TEXTS | {"A#d3": "đổi"})
    store = FakeStore()
    store.publish(base)
    delta = graph_delta(graph_fingerprints(base), graph_fingerprints(new))
    bad = GraphDelta(dropped_nodes={"v:A#d1"}, new_nodes=set(), dropped_edges=set(), new_edges=set())   # delta sai: thiếu nút
    with pytest.raises(GraphUnavailable):
        store.publish_delta(new, base.build_id, bad)
    assert store.pointer["current_build"] == base.build_id
    assert not any(k[0] == new.build_id for k in store.nodes)       # build dở bị xóa


def test_missing_fingerprint_falls_back_to_full(tmp_path, monkeypatch):
    builds = {"s1": make_build("s1", TEXTS), "s2": make_build("s2", TEXTS | {"A#d3": "đổi"})}
    monkeypatch.setattr(service, "build_current", lambda manager, sid: (builds[sid], []))
    manager = NS(current=lambda: NS(snapshot_id="s1"))
    store, fp_dir = FakeStore(), tmp_path / "graph_fp"
    out = service.sync_legal_graph(manager, store, release=NS(legal_snapshot_id="s1"), fp_dir=fp_dir)
    assert out["mode"] == "full" and out["nodes_cloned"] == 0
    assert load_fingerprints(fp_dir, builds["s1"].build_id) == graph_fingerprints(builds["s1"])
    out = service.sync_legal_graph(manager, FakeStore(), release=NS(legal_snapshot_id="s2"),
                                   base_snapshot_id="s0", fp_dir=fp_dir)           # cha không có vân tay
    assert out["mode"] == "full"
    out = service.sync_legal_graph(manager, store, release=NS(legal_snapshot_id="s2"),
                                   base_snapshot_id="s1", fp_dir=fp_dir)
    assert out["status"] == "published" and out["mode"] == "delta"
    assert out["nodes_written"] == 1 and out["nodes_cloned"] == len(builds["s2"].nodes) - 1
    assert load_fingerprints(fp_dir, builds["s2"].build_id) is not None


def test_fingerprint_roundtrip(tmp_path):
    fp = graph_fingerprints(make_build("s1", TEXTS))
    save_fingerprints(tmp_path / "x", "b1", fp)
    assert load_fingerprints(tmp_path / "x", "b1") == fp
    assert load_fingerprints(tmp_path / "x", "b2") is None


def test_delta_base_build_gone_falls_back_to_full():
    base = make_build("s1", TEXTS)
    new = make_build("s2", TEXTS | {"A#d3": "đổi"})
    delta = graph_delta(graph_fingerprints(base), graph_fingerprints(new))
    store, full = FakeStore(), FakeStore()
    store.publish(base)
    store._delete_build("", bid=base.build_id)                 # clear() / dọn: vân tay còn, build cha mất
    info = store.publish_delta(new, base.build_id, delta)
    full.publish(new)
    assert store.pointer["current_build"] == new.build_id
    assert store.snapshot(new.build_id) == full.snapshot(new.build_id)
    assert info["nodes_cloned"] == 0 and info["nodes_written"] == len(new.nodes)


def test_delta_base_equals_new_build_does_not_delete_base():
    a, b = make_build("s1", TEXTS), make_build("s2", TEXTS | {"A#d3": "đổi"})
    store = FakeStore()
    store.publish(a)
    store.publish(b)
    store.publish_delta(a, a.build_id, graph_delta(graph_fingerprints(a), graph_fingerprints(a)))
    assert store.pointer["current_build"] == a.build_id
    assert len(store.snapshot(a.build_id)[0]) == len(a.nodes)


def test_delta_endpoint_version_changes_under_refers_to():
    ref = Edge("REFERS_TO", "p:A#d1", "v:B#d2", {"kind": "version"})
    base = make_build("s1", TEXTS, extra=[ref])
    new = make_build("s2", TEXTS | {"B#d2": "B đổi"}, extra=[ref])
    ds, fs, _ = _publish_both(base, new)
    assert ds.snapshot(new.build_id) == fs.snapshot(new.build_id)


def test_delta_two_edges_same_pair_only_one_dropped():
    x, y = (Edge("REFERS_TO", "p:A#d1", "p:B#d2", {"kind": k}) for k in ("article", "clause"))
    base = make_build("s1", TEXTS, extra=[x, y])
    new = make_build("s2", TEXTS, extra=[y])
    ds, fs, _ = _publish_both(base, new)
    assert ds.snapshot(new.build_id) == fs.snapshot(new.build_id)
    assert sum(1 for e in ds.edges if e[0] == new.build_id and e[1] == "REFERS_TO") == 1


def test_paginate_continues_when_page_read_full_but_created_less():
    pages = {0: (3, 1), 3: (3, 0), 6: (2, 2)}       # (đọc, tạo)
    seen = []
    def page(skip):
        seen.append(skip)
        return pages[skip]
    assert paginate(page, 3) == 3
    assert seen == [0, 3, 6]


def test_clone_nodes_query_sets_new_build_id_in_one_assignment():
    """Hồi quy (lộ ra trên Neo4j thật): không được tạo nút mới mang build_id của build cha dù chỉ trong chốc lát."""
    from rag.legal.graph.neo4j_store import clone_nodes_query
    q = clone_nodes_query("Provision")
    assert "SET m = n {.*, build_id: $bid}" in q
    assert "properties(n)" not in q
