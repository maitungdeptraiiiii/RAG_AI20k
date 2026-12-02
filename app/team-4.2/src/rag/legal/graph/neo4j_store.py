"""Publish a validated build by pointer under a renewable namespace writer lease.

Old builds remain available to pinned readers. Removal is explicit offline
maintenance, never part of the pointer switch.
"""
from __future__ import annotations

import os
import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping
from datetime import datetime, timezone

from rag.contracts.graph.neo4j_store import GraphConfig, GraphUnavailable
from rag.legal.graph.build import SCHEMA, LegalGraphBuild

_LABELS = frozenset(SCHEMA["nodes"])
_TYPES = frozenset(SCHEMA["relations"])


class GraphPublicationBusy(RuntimeError):
    """Another publisher holds this namespace's renewable lease."""


def legal_graph_config_from_env(env: Mapping[str, str] = os.environ) -> GraphConfig | None:
    """Cấu hình từ biến môi trường; None khi LEGAL_GRAPH != "1"."""
    if env.get("LEGAL_GRAPH") != "1":
        return None
    password = env.get("NEO4J_PASSWORD", "")
    if not password:
        raise ValueError("Thiếu NEO4J_PASSWORD")
    return GraphConfig(env.get("NEO4J_URI") or "bolt://localhost:7687", env.get("NEO4J_USER") or "neo4j", password,
                       env.get("NEO4J_DATABASE") or "neo4j")


def _check(value: str, allowed: frozenset, what: str) -> str:
    if value not in allowed:
        raise ValueError(f"{what} không hợp lệ: {value!r}")
    return value


def _batches(rows: list, size: int):
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


def clone_nodes_query(label: str) -> str:
    """Cypher sao chép nút `label` của build `$base` sang build `$bid`. Gán MỘT lần với build_id mới ngay trong map:
    `SET m = properties(n), m.build_id = $bid` làm nút mới thoáng có đủ (graph, build_id, node_id) của nút cha và Neo4j thật
    báo ConstraintValidationFailed (chỉ lộ ra khi chạy trên Neo4j, store giả không thấy)."""
    return (f"MATCH (n:LGNode:{label} {{graph: $graph, build_id: $base}}) WHERE NOT n.node_id IN $dropped "
            "WITH n ORDER BY id(n) SKIP $skip LIMIT $batch "
            f"CREATE (m:LGNode:{label}) SET m = n {{.*, build_id: $bid}} RETURN count(m) AS c")


def paginate(page: Callable[[int], tuple[int, int]], batch: int) -> int:
    """Chạy `page(skip) -> (số đọc, số tạo)` theo trang; dừng khi trang ĐỌC ngắn (không theo số tạo được). Trả tổng số tạo."""
    skip = made = 0
    while True:
        read, created = page(skip)
        made += created
        if read < batch:
            return made
        skip += batch


class LegalGraphStore:
    def __init__(self, config: GraphConfig, *, name: str = "legal"):
        """`name`: không gian tên của đồ thị (con trỏ LGMeta và thuộc tính `graph` trên nút); kiểm thử dùng tên
        riêng để không đụng đồ thị đang công bố."""
        from neo4j import GraphDatabase  # import muộn: extra [graph] có thể chưa cài
        self.config = config
        self.name = name
        self._driver = GraphDatabase.driver(config.uri, auth=(config.user, config.password),
                                            max_transaction_retry_time=5, connection_timeout=5,
                                            connection_acquisition_timeout=5,
                                            notifications_min_severity="OFF")   # nhãn chưa tồn tại ở lần đầu

    def _session(self):
        return self._driver.session(database=self.config.database)

    def _guard(self, fn):
        from neo4j.exceptions import AuthError, ServiceUnavailable, SessionExpired
        try:
            return fn()
        except (ServiceUnavailable, AuthError, SessionExpired, OSError) as e:
            reason = (str(e).splitlines() or [type(e).__name__])[0][:200]
            raise GraphUnavailable(f"Không kết nối được Neo4j: {reason}") from e

    def _write(self, query: str, **params) -> None:
        def go():
            with self._session() as s:
                s.execute_write(lambda t: t.run(query, **params).consume())
        self._guard(go)

    def ensure_schema(self) -> None:
        for q in ("CREATE INDEX lgnode_id IF NOT EXISTS FOR (n:LGNode) ON (n.node_id, n.build_id)",
                  "CREATE INDEX lgnode_build IF NOT EXISTS FOR (n:LGNode) ON (n.build_id)",
                  "CREATE INDEX lgversion_pid IF NOT EXISTS FOR (n:ProvisionVersion) ON (n.provision_id, n.build_id)",
                  "CREATE CONSTRAINT lgnode_identity IF NOT EXISTS FOR (n:LGNode) REQUIRE (n.graph, n.build_id, n.node_id) IS UNIQUE",
                  "CREATE INDEX lgprovision_lookup IF NOT EXISTS FOR (n:Provision) ON (n.graph, n.build_id, n.node_id)",
                  "CREATE CONSTRAINT lgmeta_id IF NOT EXISTS FOR (m:LGMeta) REQUIRE m.id IS UNIQUE"):
            def go(q=q):
                with self._session() as s:
                    s.run(q).consume()
            self._guard(go)

    def _delete_build(self, where: str, **params) -> None:
        """Xóa theo lô các nút LGNode thỏa `where` (kèm cạnh)."""
        while True:
            def go():
                with self._session() as s:
                    return s.execute_write(lambda t: t.run(
                        f"MATCH (n:LGNode) WHERE n.graph = $graph AND {where} WITH n LIMIT 5000 DETACH DELETE n "
                        "RETURN count(*) AS c", graph=self.name, **params).single()["c"])
            if not self._guard(go):
                return

    def _acquire(self, token: str) -> bool:
        def acquire():
            with self._session() as session:
                return session.execute_write(lambda tx: list(tx.run(
                    "MERGE (m:LGMeta {id: $graph}) "
                    "SET m.lock_version = coalesce(m.lock_version, 0) + 1 "
                    "WITH m WHERE m.publisher IS NULL OR m.lease_until < datetime() "
                    "SET m.publisher = $token, m.lease_until = datetime() + duration('PT10M') "
                    "RETURN m.id AS id", graph=self.name, token=token)))
        return bool(self._guard(acquire))

    def _release(self, token: str) -> None:
        self._write("MATCH (m:LGMeta {id: $graph}) WHERE m.publisher = $token "
                    "REMOVE m.publisher, m.lease_until", graph=self.name, token=token)

    def publish(self, build: LegalGraphBuild, *, batch: int = 2000,
                before_switch: Callable[[], None] | None = None) -> None:
        self.ensure_schema()
        token = uuid.uuid4().hex
        if not self._acquire(token):
            raise GraphPublicationBusy(f'Graph {self.name} đang được công bố')
        try:
            self._publish(build, token=token, batch=batch, before_switch=before_switch)
        finally:
            self._release(token)

    def publish_delta(self, build: LegalGraphBuild, base_build_id: str, delta, *, batch: int = 2000,
                      before_switch: Callable[[], None] | None = None) -> dict:
        """Như `publish` nhưng chỉ ghi nút / cạnh đổi từ Python; phần còn lại sao chép phía máy chủ từ build cha
        `base_build_id`. Kiểm đếm trước khi đổi con trỏ: lệch (vd. build cha không còn) -> xóa build dở, ném
        GraphUnavailable, con trỏ không đổi. Build cha không bị xóa."""
        self.ensure_schema()
        if base_build_id == build.build_id or self._count_build(base_build_id)[0] == 0:
            # build cha trùng build mới (xóa dở sẽ xóa luôn nó) hoặc đã bị dọn: không có gì để sao chép -> ghi đầy đủ
            self.publish(build, batch=batch, before_switch=before_switch)
            return {"nodes_written": len(build.nodes), "nodes_cloned": 0, "fallback": "full"}
        token = uuid.uuid4().hex
        if not self._acquire(token):
            raise GraphPublicationBusy(f'Graph {self.name} đang được công bố')
        try:
            return self._publish_delta(build, base_build_id, delta, token=token, batch=batch,
                                       before_switch=before_switch)
        finally:
            self._release(token)

    def _renew(self, token: str) -> None:
        def go():
            with self._session() as session:
                return session.execute_write(lambda tx: list(tx.run(
                    "MATCH (m:LGMeta {id: $graph}) WHERE m.publisher = $token "
                    "SET m.lease_until = datetime() + duration('PT10M') RETURN m.id AS id",
                    graph=self.name, token=token)))
        if not self._guard(go):
            raise GraphPublicationBusy('Mất quyền công bố graph')

    def _publish(self, build: LegalGraphBuild, *, token: str, batch: int = 2000,
                before_switch: Callable[[], None] | None = None) -> None:
        """Ghi build rồi đổi con trỏ. Lỗi trước bước đổi con trỏ: build cũ vẫn là build đang công bố.
        `before_switch` chỉ dùng cho kiểm thử (mô phỏng bị ngắt giữa chừng)."""
        bid = build.build_id
        by_label: dict[str, list] = defaultdict(list)
        for n in build.nodes:
            by_label[_check(n.label, _LABELS, "Nhãn nút")].append({"node_id": n.node_id, "props": n.props})
        by_type: dict[str, list] = defaultdict(list)
        for e in build.edges:
            by_type[_check(e.type, _TYPES, "Loại cạnh")].append({"src": e.src, "dst": e.dst, "props": e.props})
        self.ensure_schema()
        current = self.current()
        if current and current["current_build"] == bid:
            return                                         # cùng snapshot, cùng phiên bản đồ thị: đã công bố
        self._delete_build("n.build_id = $bid", bid=bid)   # dọn phần dở dang của một lần ghi trước bị ngắt
        for label, rows in by_label.items():
            for chunk in _batches(rows, batch):
                self._renew(token)
                self._create_nodes(label, chunk)
        for typ, rows in by_type.items():
            for chunk in _batches(rows, batch):
                self._renew(token)
                self._create_edges(typ, chunk, bid)
        if before_switch:
            before_switch()
        self._renew(token)
        self._set_pointer(build)
        # Do not delete old builds here: in-flight pinned readers still need them.
        # clear() remains the explicit offline maintenance operation.

    def _create_nodes(self, label: str, rows: list) -> None:
        self._write(f"UNWIND $rows AS r CREATE (n:LGNode:{label}) SET n = r.props, n.node_id = r.node_id, "
                    "n.graph = $graph", rows=rows, graph=self.name)

    def _create_edges(self, typ: str, rows: list, bid: str) -> None:
        self._write("UNWIND $rows AS r MATCH (a:LGNode {node_id: r.src, build_id: $bid, graph: $graph}) "
                    "MATCH (b:LGNode {node_id: r.dst, build_id: $bid, graph: $graph}) "
                    f"CREATE (a)-[e:{typ}]->(b) SET e = r.props", rows=rows, bid=bid, graph=self.name)

    def _set_pointer(self, build: LegalGraphBuild) -> None:
        self._write("MERGE (m:LGMeta {id: $graph}) SET m.current_build = $bid, m.snapshot_id = $sid, "
                    "m.published_at = $at, m.n_nodes = $nn, m.n_edges = $ne",
                    bid=build.build_id, sid=build.snapshot_id, at=datetime.now(timezone.utc).isoformat(),
                    nn=len(build.nodes), ne=len(build.edges), graph=self.name)

    def _clone_nodes(self, label: str, base: str, bid: str, dropped: list, batch: int) -> int:
        """Sao chép phía máy chủ các nút `label` của build `base` không nằm trong `dropped`; trả số nút đã tạo."""
        query = clone_nodes_query(label)

        def page(skip):
            def go():
                with self._session() as s:
                    return s.execute_write(lambda t: t.run(
                        query, graph=self.name, base=base, bid=bid, dropped=dropped, skip=skip, batch=batch
                    ).single()["c"])
            n = self._guard(go)
            return n, n
        return paginate(page, batch)

    def _clone_edges(self, typ: str, base: str, bid: str, dropped: list, dropped_pairs: list, batch: int) -> int:
        """Sao chép cạnh `typ` của build `base`, bỏ cạnh chạm nút `dropped` hoặc có cặp [src, dst] trong `dropped_pairs`;
        nối bằng `node_id` ở build mới (thiếu đầu mút thì bỏ qua, bước kiểm đếm sẽ bắt). Phân trang theo số cạnh ĐỌC."""
        query = (f"MATCH (a:LGNode {{graph: $graph, build_id: $base}})-[e:{typ}]->(b:LGNode {{graph: $graph, build_id: $base}}) "
                 "WHERE NOT a.node_id IN $dropped AND NOT b.node_id IN $dropped AND NOT [a.node_id, b.node_id] IN $pairs "
                 "WITH a, b, e ORDER BY id(e) SKIP $skip LIMIT $batch "
                 "OPTIONAL MATCH (a2:LGNode {node_id: a.node_id, build_id: $bid, graph: $graph}) "
                 "OPTIONAL MATCH (b2:LGNode {node_id: b.node_id, build_id: $bid, graph: $graph}) "
                 "FOREACH (_ IN CASE WHEN a2 IS NULL OR b2 IS NULL THEN [] ELSE [1] END | "
                 f"CREATE (a2)-[e2:{typ}]->(b2) SET e2 = properties(e)) "
                 "RETURN count(e) AS read, sum(CASE WHEN a2 IS NULL OR b2 IS NULL THEN 0 ELSE 1 END) AS made")

        def page(skip):
            def go():
                with self._session() as s:
                    return s.execute_write(lambda t: t.run(
                        query, graph=self.name, base=base, bid=bid, dropped=dropped, pairs=dropped_pairs,
                        skip=skip, batch=batch).single().data())
            row = self._guard(go)
            return row["read"], row["made"]
        return paginate(page, batch)

    def _count_build(self, bid: str) -> tuple[int, int]:
        nodes = self.run("MATCH (n:LGNode {graph: $graph, build_id: $bid}) RETURN count(n) AS c",
                         graph=self.name, bid=bid)[0]["c"]
        edges = self.run("MATCH (:LGNode {graph: $graph, build_id: $bid})-[e]->() RETURN count(e) AS c",
                         graph=self.name, bid=bid)[0]["c"]
        return nodes, edges

    def _publish_delta(self, build: LegalGraphBuild, base: str, delta, *, token: str, batch: int,
                       before_switch: Callable[[], None] | None) -> dict:
        from rag.legal.graph.fingerprint import edge_key, parse_edge_key
        bid = build.build_id
        current = self.current()
        if current and current["current_build"] == bid:
            return {"nodes_written": 0, "nodes_cloned": len(build.nodes)}
        dropped = sorted(delta.dropped_nodes)
        pairs: dict[str, set] = defaultdict(set)              # loại cạnh -> {(src, dst)} của cạnh bị bỏ
        for typ, src, dst in map(parse_edge_key, delta.dropped_edges):
            pairs[typ].add((src, dst))
        new_nodes = [n for n in build.nodes if n.node_id in delta.new_nodes]
        for n in new_nodes:
            _check(n.label, _LABELS, "Nhãn nút")
        by_type: dict[str, list] = defaultdict(list)
        for e in build.edges:
            _check(e.type, _TYPES, "Loại cạnh")
            if (e.src in delta.new_nodes or e.dst in delta.new_nodes or (e.src, e.dst) in pairs[e.type]
                    or edge_key(e.type, e.src, e.dst, e.props) in delta.new_edges):
                by_type[e.type].append({"src": e.src, "dst": e.dst, "props": e.props})
        self._delete_build("n.build_id = $bid", bid=bid)       # dọn phần dở dang của lần ghi trước bị ngắt
        by_label: dict[str, list] = defaultdict(list)
        for n in new_nodes:
            by_label[n.label].append({"node_id": n.node_id, "props": n.props})
        for label, rows in by_label.items():
            for chunk in _batches(rows, batch):
                self._renew(token)
                self._create_nodes(label, chunk)
        cloned = 0
        for label in sorted(_LABELS):
            self._renew(token)
            cloned += self._clone_nodes(label, base, bid, dropped, batch)
        for typ, rows in by_type.items():
            for chunk in _batches(rows, batch):
                self._renew(token)
                self._create_edges(typ, chunk, bid)
        for typ in sorted(_TYPES):
            self._renew(token)
            self._clone_edges(typ, base, bid, dropped, [list(p) for p in sorted(pairs.get(typ, ()))], batch)
        got, want = self._count_build(bid), (len(build.nodes), len(build.edges))
        if got != want:
            self._delete_build("n.build_id = $bid", bid=bid)
            raise GraphUnavailable(f"Công bố delta lệch số đếm nút/cạnh {got} != {want} (build cha {base} còn đủ không?); "
                                   "con trỏ không đổi")
        if before_switch:
            before_switch()
        self._renew(token)
        self._set_pointer(build)
        return {"nodes_written": len(new_nodes), "nodes_cloned": cloned}

    def current(self) -> dict | None:
        """Con trỏ đang công bố: current_build, snapshot_id, published_at, n_nodes, n_edges. None nếu chưa có."""
        rows = self.run("MATCH (m:LGMeta {id: $graph}) RETURN properties(m) AS p", graph=self.name)
        return rows[0]["p"] if rows and rows[0]['p'].get('current_build') else None

    def run(self, query: str, **params) -> list[dict]:
        """Truy vấn chỉ đọc."""
        def go():
            with self._session() as s:
                return s.execute_read(lambda t: [r.data() for r in t.run(query, **params)])
        return self._guard(go)

    def clear(self) -> None:
        """Xóa toàn bộ đồ thị luật và con trỏ (kiểm thử / dựng lại từ đầu)."""
        self._delete_build("true")
        self._write("MATCH (m:LGMeta {id: $graph}) DELETE m", graph=self.name)

    def close(self) -> None:
        self._driver.close()


__all__ = ["GraphUnavailable", "GraphPublicationBusy", "LegalGraphStore", "legal_graph_config_from_env"]
