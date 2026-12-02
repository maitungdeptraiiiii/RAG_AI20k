"""Cổng regression W05 (spec §6): ngưỡng chốt trước trong `config/gates.yaml`.

- Cổng rule: chạy bộ mẫu `tests/fixtures/rete` + ca lịch sử `config/history_cases.yaml` trên bộ gói cũ và bộ gói ứng viên.
  Rule bị chạm (`expected`: rule -> ngày từ đó được đổi) chỉ được đổi kết quả ở ca có ngày >= ngày đó; mọi đổi khác chặn.
- Cổng truy xuất: bộ câu cố định `config/probes.yaml` (chỉ dense trên chỉ mục có phiên bản, dựng qua `ctx.prepare_index`). Câu không liên quan văn bản
  vừa đổi phải giữ nguyên `hit`; câu liên quan phải `hit`."""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from rag.bridge.check import user_fact_set
from rag.legal.store import LegalStore
from rag.rules.bench.cases import FIXTURES, Case, catalog_for, load_cases
from rag.rules.bench.evalrun import run_case
from rag.rules.loader import packs_root_override
from rag.rules.semantics import Fact
from rag.temporal.index import VersionedIndex

if TYPE_CHECKING:
    from rag.watch import W05Context

CONFIG_DIR = Path(__file__).with_name("config")


@dataclass(frozen=True)
class GateConfig:
    version: str
    rule_engine: str
    probe_k: int
    agent_max_drop: int


@dataclass(frozen=True)
class Probe:
    probe_id: str
    query: str
    day: date
    expect_article: str
    about: tuple[str, ...]


def _yaml(path: Path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def _day(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def load_gates(path: Path = CONFIG_DIR / "gates.yaml") -> GateConfig:
    d = _yaml(path)
    return GateConfig(str(d["version"]), str(d["rule_engine"]), int(d["probe_k"]), int(d["agent_max_drop"]))


def load_probes(path: Path = CONFIG_DIR / "probes.yaml") -> list[Probe]:
    return [Probe(p["id"], p["query"], _day(p["day"]), p["expect"], tuple(p.get("about") or ()))
            for p in _yaml(path)["probes"]]


def history_cases(path: Path = CONFIG_DIR / "history_cases.yaml") -> list[Case]:
    """Ca lịch sử (dữ kiện đã chuẩn hóa sẵn, không qua bộ trích) dưới thư mục gói đang dùng."""
    out = []
    for c in _yaml(path)["cases"]:
        packs = tuple(c["packs"])
        facts = dict(user_fact_set(c.get("user_facts") or {}, catalog_for(packs).context))
        facts.update({k: Fact(v[0], v[1], "contract") for k, v in (c.get("document_facts") or {}).items()})
        out.append(Case("w05-history", c["id"], path, packs, "", _day(c["day"]), facts,
                        frozenset(c.get("present") or ()), (), ()))
    return out


def _all_cases(fixtures: Path | None) -> list[Case]:
    cases = history_cases()
    if fixtures is not None and Path(fixtures).is_dir():
        cases += load_cases(fixtures)[0]
    return cases


def _rule_of(key: str) -> str:
    return key.split("@", 1)[0]


def rule_gate(base_root: Path, cand_root: Path, expected: Mapping[str, date | None], engine: str, *,
              fixtures: Path | None = FIXTURES) -> dict:
    """So kết quả rule giữa hai bộ gói trên cùng tập ca (dựng dưới bộ gói cũ).
    `expected`: `"<concept>/<rule>"` -> ngày từ đó được phép đổi (None = mọi ngày)."""
    with packs_root_override(base_root):
        cases = _all_cases(fixtures)
        before = {(c.suite, c.case_id): run_case(c, engine) for c in cases}
    with packs_root_override(cand_root):
        after = {(c.suite, c.case_id): run_case(c, engine) for c in cases}
    changed, unexpected = [], []
    for c in cases:
        b, a = before[(c.suite, c.case_id)], after[(c.suite, c.case_id)]
        for key in sorted(set(b) | set(a)):
            sb, sa = (b[key].status if key in b else None), (a[key].status if key in a else None)
            lb, la = (b[key].law_values if key in b else None), (a[key].law_values if key in a else None)
            if (sb, lb) == (sa, la):
                continue
            row = {"suite": c.suite, "case": c.case_id, "day": c.day.isoformat(), "rule": key,
                   "before": sb, "after": sa, "law_before": lb, "law_after": la}
            changed.append(row)
            rule = _rule_of(key)
            ok = rule in expected and (expected[rule] is None or c.day >= expected[rule])
            if not ok:
                unexpected.append(row)
    return {"passed": not unexpected, "cases": len(cases), "changed": changed, "unexpected": unexpected,
            "expected": {k: (v.isoformat() if v else None) for k, v in expected.items()}, "engine": engine}


NO_INDEX_REASON = "Không có chỉ mục vector để chạy cổng truy xuất"


def run_probes(index: VersionedIndex, probes: list[Probe], k: int) -> dict[str, dict]:
    """Chạy bộ câu cố định trên chỉ mục đã dựng (`ctx.prepare_index(snapshot_id)`). Chỉ dense thuần (không HyDE /
    rerank): không gọi LLM trong cổng nên kết quả tất định và không tốn chi phí; mỗi Điều tính một lần."""
    out = {}
    for p in probes:
        top: list[str] = []
        for chunk, _ in index.search_dense(p.query, p.day, p.day, k * 4):
            if chunk.article_id not in top:
                top.append(chunk.article_id)
        top = top[:k]
        rank = top.index(p.expect_article) + 1 if p.expect_article in top else None
        out[p.probe_id] = {"hit": rank is not None, "rank": rank, "top": top}
    return out


PROBE_METHOD = "dense-article-k4"


def cached_base_probes(ctx: W05Context, snapshot_id: str, embedder_id: str | None = None) -> dict:
    """Kết quả bộ truy xuất cố định trên một snapshot đã công bố (nội dung không đổi nên lưu lại dùng tiếp).
    Cache ghi phương pháp + embedder; file không có `method` (bản cũ) hoặc lệch phương pháp / embedder (khi biết
    `embedder_id`) bị bỏ qua và tính lại."""
    cache = ctx.w05_dir / "probe_cache" / f"{snapshot_id}-{ctx.gates.version}-dense.json"
    if cache.is_file():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            data = None
        if (isinstance(data, dict) and data.get("method") == PROBE_METHOD and isinstance(data.get("results"), dict)
                and (embedder_id is None or data.get("embedder") == embedder_id)):
            return data["results"]
    if ctx.prepare_index is None:
        raise RuntimeError(NO_INDEX_REASON)
    index = ctx.prepare_index(snapshot_id)
    out = run_probes(index, ctx.probes, ctx.gates.probe_k)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"method": PROBE_METHOD, "embedder": index.embedder.model_id, "results": out},
                                ensure_ascii=False), encoding="utf-8")
    return out


def probe_gate(base: Mapping[str, dict], cand: Mapping[str, dict], probes: list[Probe], changed_docs: set[str]) -> dict:
    regressed, related_missed = [], []
    for p in probes:
        if set(p.about) & set(changed_docs):
            if not cand.get(p.probe_id, {}).get("hit"):
                related_missed.append(p.probe_id)
        elif bool(base.get(p.probe_id, {}).get("hit")) != bool(cand.get(p.probe_id, {}).get("hit")):
            regressed.append(p.probe_id)
    return {"passed": not regressed and not related_missed, "regressed": regressed, "related_missed": related_missed,
            "changed_docs": sorted(changed_docs)}


def write_report(directory: Path, tag: str, report: dict) -> Path:
    """`<directory>/<tag>/report.json` + `REPORT.md`; trả đường dẫn REPORT.md."""
    out = Path(directory) / tag
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    rules, probes = report.get("rules") or {}, report.get("probes") or {}
    lines = [f"# Báo cáo cổng regression — {tag}", "",
             f"Kết luận: **{'ĐẠT' if report.get('passed') else 'CHẶN'}**"
             + (f" · ngưỡng `{report['gate_version']}`" if report.get("gate_version") else ""), ""]
    if rules:
        lines += [f"## Rule ({rules.get('cases', '?')} ca, engine {rules.get('engine', '?')})", "",
                  f"- Đổi kết quả: {len(rules.get('changed') or [])}; ngoài dự kiến: {len(rules.get('unexpected') or [])}"]
        lines += [f"  - `{x['rule']}` ca `{x['case']}` ngày {x['day']}: {x['before']} → {x['after']}"
                  for x in rules.get("unexpected") or []]
        lines.append("")
    if probes:
        lines += ["## Truy xuất cố định", "",
                  f"- Câu không liên quan bị đổi: {', '.join(probes.get('regressed') or []) or 'không'}",
                  f"- Câu liên quan không tìm ra phiên bản mới: {', '.join(probes.get('related_missed') or []) or 'không'}",
                  ""]
    path = out / "REPORT.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


__all__ = ["CONFIG_DIR", "NO_INDEX_REASON", "GateConfig", "Probe", "cached_base_probes", "history_cases", "load_gates", "load_probes",
           "probe_gate", "rule_gate", "run_probes", "write_report"]
