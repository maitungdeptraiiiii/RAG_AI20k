"""Dấu vân tay đồ thị luật: băm nội dung từng nút / cạnh (không tính `build_id`) để biết phần nào đổi giữa hai bản dựng.
Dựng đầy đủ bằng Python mỗi lần; chỉ phần GHI vào Neo4j dùng delta."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from rag.legal.graph.build import LegalGraphBuild


def _sha(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def edge_key(typ: str, src: str, dst: str, props: dict) -> str:
    return f"{typ}|{src}|{dst}|{_sha(props)}"


def parse_edge_key(key: str) -> tuple[str, str, str]:
    """(loại, src, dst) của khóa cạnh `typ|src|dst|sha` (node_id do bản dựng sinh, không chứa "|")."""
    typ, src, dst, _ = key.split("|")
    return typ, src, dst


def graph_fingerprints(build: LegalGraphBuild) -> dict:
    nodes = {n.node_id: _sha([n.label, {k: v for k, v in n.props.items() if k != "build_id"}]) for n in build.nodes}
    edges = {}
    for e in build.edges:
        key = edge_key(e.type, e.src, e.dst, e.props)
        edges[key] = key.rsplit("|", 1)[1]
    return {"nodes": nodes, "edges": edges}


@dataclass(frozen=True)
class GraphDelta:
    dropped_nodes: set
    new_nodes: set
    dropped_edges: set
    new_edges: set


def graph_delta(base_fp: dict, new_fp: dict) -> GraphDelta:
    bn, nn, be, ne = base_fp["nodes"], new_fp["nodes"], base_fp["edges"], new_fp["edges"]
    return GraphDelta(dropped_nodes={k for k, v in bn.items() if nn.get(k) != v},
                      new_nodes={k for k, v in nn.items() if bn.get(k) != v},
                      dropped_edges=set(be) - set(ne), new_edges=set(ne) - set(be))


def save_fingerprints(directory: Path, build_id: str, fp: dict) -> None:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / f"{build_id}.json.tmp"
    tmp.write_text(json.dumps(fp, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, directory / f"{build_id}.json")


def load_fingerprints(directory: Path, build_id: str) -> dict | None:
    path = Path(directory) / f"{build_id}.json"
    try:
        fp = json.loads(path.read_text(encoding="utf-8"))
        return fp if isinstance(fp, dict) and "nodes" in fp and "edges" in fp else None
    except (OSError, ValueError):
        return None


__all__ = ["GraphDelta", "edge_key", "graph_delta", "graph_fingerprints", "load_fingerprints", "parse_edge_key", "save_fingerprints"]
