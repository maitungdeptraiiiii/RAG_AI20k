"""Cổng duy nhất đưa thay đổi kho luật tới người dùng (spec 2026-12-01-user-admin-law-update §3, §4 Đợt 2).

change set -> dựng bản nháp -> diff phiên bản điều khoản + tác động chạy thử -> cổng tự động -> đạt: công bố + bản phát
hành (một bước); không đạt / lỗi: mục `held` ("cần Admin xử lý"), `CURRENT` và `RELEASE` không đổi.

Bất biến:
- Mọi bước chạy dưới khóa phát hành; bản nháp không sống lâu hơn lần chạy (mục chờ chỉ giữ change set).
- Mục không kẹt ở `analyzing`: mọi lỗi đưa mục về `held`, trừ khi bản phát hành đã tạo (khi đó mục là `applied`).
- Admin chỉ áp dụng được đúng bản đã xem: digest (diff + tóm tắt tác động) dựng lại phải trùng.
- Kho lệch bản phát hành (ghi ngoài cổng) -> `DriftError`, không tự nhận."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Literal

from rag.legal.snapshots import Snapshot, StaleStagingError, WriteLockedError
from rag.index.manifest import build_manifest, default_chunker, read_manifest, verify_manifest, write_manifest
from rag.watch import W05Context
from rag.watch.auto_gates import GateFinding, check_mode, check_ops, check_size, check_source
from rag.watch.changeset import ChangeSet, build_fn
from rag.watch.diffs import digest_of, version_diff
from rag.watch.gates import NO_INDEX_REASON, cached_base_probes, probe_gate, run_probes, write_report
from rag.watch.impact import plan_impact
from rag.watch.releases import DriftError, Release
from rag.watch.store import BusyError, Item, StaleItemError

log = logging.getLogger(__name__)

SOURCES = ("upload", "review", "cli:crawl", "cli:build", "cli:supplement", "vbpl", "pack")
_STALE = "Kho luật đổi trong lúc xử lý"
_DIGEST_CHANGED = "Nội dung thay đổi khác bản đã xem — hãy xem lại rồi áp dụng"
_VERSION_CHANGED = "Mục đã bị sửa sau bản bạn xem — hãy xem lại rồi áp dụng"
_APPLIED = "Mục đã được áp dụng"
_INTERRUPTED = "Bị dừng giữa chừng"
# kết quả riêng của một lần chạy: bỏ khi bắt đầu lần mới (dựng lại lỗi thì mục không còn phân tích cũ)
_RUN_KEYS = ("gates", "gate_report", "override", "digest_changed", "diff", "impact", "digest")

Progress = Callable[[str, int, int], None] | None


@dataclass(frozen=True)
class GatewayResult:
    status: Literal["applied", "held", "error"]
    item: Item                     # mục law_change sau xử lý
    release: Release | None        # có khi applied
    snapshot_id: str | None        # snapshot đã công bố (applied)
    findings: list[GateFinding]    # kết quả mọi cổng đã chạy (kể cả đạt)
    error: str | None


@dataclass(frozen=True)
class _Admin:
    """Lần áp dụng tay: digest Admin đã xem và ghi chú."""
    digest: str
    note: str


@dataclass
class _Run:
    item_id: str
    tag: str                       # lý do của mọi bản nháp thuộc lần chạy này
    actor: str
    admin: _Admin | None
    progress: Progress
    findings: list[GateFinding] = field(default_factory=list)


# --- điểm vào ------------------------------------------------------------------------------

def apply_change(ctx: W05Context, change_set: ChangeSet, *, source: str, actor: str, item_id: str | None = None,
                 progress: Progress = None) -> GatewayResult:
    """Đưa một thay đổi qua cổng; đạt thì áp dụng ngay. `item_id`: mục `detected` đã có (không thì tạo mục mới).
    Khóa phát hành bận -> `BusyError`; kho lệch bản phát hành -> `DriftError` (cả hai: không tạo / đổi mục)."""
    if source not in SOURCES:
        raise ValueError(f"Nguồn thay đổi không hợp lệ: {source!r}")
    _require_actor(actor)
    with ctx.releases.lock():
        _served(ctx)
        by = {"actor": actor, "note": f"Áp dụng qua cổng (nguồn {source})"}
        if item_id is None:
            item = ctx.ws.create("law_change", "analyzing", change_set.describe(),
                                 _start_payload(ctx, {}, change_set, source, by), actor=actor)
        else:
            item = ctx.ws.get(item_id)
            if item.kind != "law_change" or item.state != "detected":
                raise ValueError(f"Mục {item_id} ({item.kind}) đang ở trạng thái {item.state}, không đưa qua cổng được")
            item = ctx.ws.transition(item_id, "analyzing", actor=actor, action="start",
                                     payload=_start_payload(ctx, item.payload, change_set, source, by),
                                     expected_version=item.content_version)
        run = _Run(item.item_id, _tag(source, item.item_id), actor, None, progress)
        return _guarded(ctx, change_set, run)


def apply_held(ctx: W05Context, item_id: str, *, actor: str, digest: str, note: str,
               expected_version: int | None = None) -> GatewayResult:
    """Admin áp dụng mục `held`: dựng lại trên kho đang công bố; digest khác bản đã xem (`digest`) -> vẫn `held` với
    diff / tác động mới. Trùng -> công bố kể cả khi cổng không đạt (ghi vào `payload["override"]`).
    `expected_version`: `content_version` của mục lúc Admin xem; đã đổi (sửa tiêu đề, ngày ban hành, quyết định thao tác —
    digest không phủ) -> `StaleItemError`, mục không đổi."""
    _require_actor(actor)
    if not (note or "").strip():
        raise ValueError("Ghi chú áp dụng là bắt buộc")
    with ctx.releases.lock():
        item = _law_item(ctx, item_id)
        if item.state == "applied":
            raise ValueError(_APPLIED)
        if expected_version is not None and item.content_version != expected_version:
            raise StaleItemError(_VERSION_CHANGED)
        if item.state == "analyzing" and _release_of(ctx, item_id) is None:
            raise ValueError(f"Mục {item_id} đang ở trạng thái analyzing, không áp dụng được")
        if item.state not in ("held", "analyzing"):
            raise ValueError(f"Mục {item_id} đang ở trạng thái {item.state}, không áp dụng được")
        _served(ctx)
        _refuse_if_released(ctx, item)
        if not item.payload.get("change_set"):
            raise ValueError(f"Mục {item_id} không có change set nên không dựng lại được — hãy từ chối rồi nạp lại")
        change_set = ChangeSet.from_json(item.payload["change_set"])
        source = item.payload.get("source") or "review"
        by = {"actor": actor, "note": note}         # trình dựng đọc từ mục: phải ghi TRƯỚC khi dựng
        ctx.ws.transition(item_id, "analyzing", actor=actor, action="reanalyze", reason=note,
                          payload=_start_payload(ctx, item.payload, change_set, source, by),
                          expected_version=item.content_version)
        run = _Run(item_id, _tag(source, item_id), actor, _Admin(digest, note), None)
        return _guarded(ctx, change_set, run)


def reject_held(ctx: W05Context, item_id: str, *, actor: str, reason: str) -> Item:
    item = _law_item(ctx, item_id)
    if item.state != "held":
        raise ValueError(f"Mục {item_id} đang ở trạng thái {item.state}, chỉ từ chối được mục held")
    if _release_of(ctx, item_id) is not None:       # đối chiếu tạo việc nối chuỗi: phải dưới khóa phát hành
        with ctx.releases.lock():
            _refuse_if_released(ctx, ctx.ws.get(item_id))
    return ctx.ws.transition(item_id, "rejected", actor=actor, action="reject", reason=reason,
                             expected_version=item.content_version)


# --- một lần chạy ---------------------------------------------------------------------------

def _guarded(ctx: W05Context, change_set: ChangeSet, run: _Run) -> GatewayResult:
    """Chạy cổng; mục đang `analyzing`. Mọi lỗi: bỏ bản nháp, mục về `held` (đã phát hành thì `applied`)."""
    try:
        return _attempts(ctx, change_set, run)
    except BaseException as exc:
        # trước mọi bước có thể lỗi tiếp (chỉ bỏ bản chưa công bố nên an toàn cả khi đã phát hành)
        _discard_staging(ctx, run.tag, f"lỗi khi xử lý {run.item_id}: {type(exc).__name__}")
        release = _release_of(ctx, run.item_id)
        if release is not None:             # thay đổi đã tới người dùng: không được ghi là đang giữ
            log.exception("Lỗi sau khi đã phát hành %s cho mục %s", release.release_id, run.item_id)
            try:
                if ctx.ws.get(run.item_id).state != "applied":
                    _mark_applied(ctx, run, release)
            except Exception:               # noqa: BLE001 — giữ lỗi gốc; `apply_held` đối chiếu lại sau
                log.exception("Chưa ghi được mục %s là đã áp dụng", run.item_id)
            raise
        if isinstance(exc, (DriftError, WriteLockedError)):
            reason = str(exc)
        else:
            reason = f"Lỗi khi xử lý ({_where(ctx, run)}): {type(exc).__name__}: {exc}"
        try:
            result = _hold(ctx, run, action="error", reason=reason, status="error", error=reason)
        except Exception:                   # noqa: BLE001
            log.exception("Không chuyển được mục %s về held", run.item_id)
            raise exc
        if isinstance(exc, (DriftError, WriteLockedError)) or not isinstance(exc, Exception):
            raise
        log.error("Cổng: lỗi khi xử lý mục %s", run.item_id, exc_info=exc)
        return result


def _attempts(ctx: W05Context, change_set: ChangeSet, run: _Run) -> GatewayResult:
    """Dựng -> phân tích -> cổng -> công bố. Kho đổi giữa dựng và công bố -> dựng lại đúng một lần."""
    first: str | None = None
    report: dict | None = None      # cổng của lần dựng gần nhất (đi cùng diff / digest đang lưu trên mục)
    for _ in range(2):
        run.findings = []
        old = _served(ctx)
        try:
            staged = ctx.snapshots.stage(run.tag, run.actor, build_fn(ctx, change_set), progress=run.progress).snapshot
        except (ValueError, KeyError) as exc:       # lỗi nghiệp vụ của thay đổi: kho không đổi
            why = str(exc.args[0]) if isinstance(exc, KeyError) and exc.args else str(exc)
            return _hold(ctx, run, action="error", reason=why, status="error", error=why)
        diff, digest = _analyze(ctx, run, old, staged)
        index = manifest = None
        if ctx.prepare_index is None:       # không có chỉ mục thì không công bố, kể cả Admin áp dụng tay
            return _hold_index(ctx, run, "index_not_ready", NO_INDEX_REASON)
        if ctx.prepare_index is not None:
            # chuẩn bị TRƯỚC khi công bố: vector của bản nháp đã đủ và khớp manifest thì mới được chuyển
            try:
                index = ctx.prepare_index(staged.snapshot_id)
            except Exception as exc:        # noqa: BLE001 — mọi lỗi dựng chỉ mục: giữ, không công bố
                return _hold_index(ctx, run, "index_not_ready",
                                   f"Chưa dựng được chỉ mục vector cho bản nháp: {type(exc).__name__}: {exc}")
            manifest = build_manifest(index, staged.snapshot_id, parent=read_manifest(_manifests(ctx), staged.parent_id),
                                      chunker=default_chunker())
            errors = verify_manifest(manifest, index)
            if errors:
                return _hold_index(ctx, run, "manifest_mismatch",
                                   "Chỉ mục vector không khớp manifest: " + "; ".join(errors))
        report = _run_gates(ctx, run, staged, diff, digest, index)
        failed = [f for f in run.findings if not f.ok]
        seen_other = run.admin is not None and digest != run.admin.digest
        extra = {"digest_changed": True} if seen_other else {}
        if first is not None and digest != first:
            return _hold(ctx, run, action="stale", reason=_STALE, update={**report, **extra})
        first = digest
        if seen_other:
            return _hold(ctx, run, action="digest_changed", reason=_DIGEST_CHANGED, update={**report, **extra})
        if run.admin is None and failed:
            return _hold(ctx, run, action="gate_block", update=report,
                         reason="Cổng tự động chặn: " + "; ".join(f.reason for f in failed))
        override = [f.gate for f in failed]         # khác rỗng chỉ khi Admin áp dụng tay
        try:
            release = ctx.releases.publish_release(
                staged.snapshot_id, pack_set_id=old.pack_set_id, reason=_release_reason(run.item_id), actor=run.actor,
                gate_report={"passed": not failed, "gate_version": ctx.gates.version, "gates": report["gates"],
                             "report": report["gate_report"], "override": override},
                record=ctx.snapshots.issue_record(run.item_id, digest))
        except StaleStagingError as exc:
            ctx.snapshots.discard(staged.snapshot_id, str(exc))
            continue
        _mark_applied(ctx, run, release, {**report, "override": override} if run.admin else report)
        if manifest is not None:
            try:
                write_manifest(_manifests(ctx), manifest)
            except Exception:               # noqa: BLE001 — bản phát hành đã tạo: không hoàn tác vì manifest
                log.exception("Chưa ghi được manifest chỉ mục của snapshot %s", staged.snapshot_id)
        _notify(ctx, old, release, run.item_id)
        return GatewayResult("applied", ctx.ws.get(run.item_id), release, release.legal_snapshot_id,
                             list(run.findings), None)
    return _hold(ctx, run, action="stale", reason=_STALE, update=report)


def _manifests(ctx: W05Context):
    return ctx.snapshots.legal_dir / "manifests"


def _served(ctx: W05Context) -> Release:
    """Bản phát hành đang phục vụ, khớp `CURRENT`: lệch do hệ thống thì ghi thành release hệ thống trước (diff không
    gộp thay đổi đó vào mục), lệch do ghi ngoài cổng -> `DriftError`."""
    ctx.releases.current()
    drift = ctx.releases.drift()
    if drift:
        raise DriftError(drift)
    reason = ctx.snapshots.current().reason.removeprefix("system:")
    return ctx.releases.record_system(reason) or ctx.releases.current()


def _analyze(ctx: W05Context, run: _Run, old: Release, staged: Snapshot) -> tuple[list[dict], str]:
    """Diff + tác động chạy thử của bản nháp, ghi vào mục cùng digest."""
    new_store = ctx.snapshots.store(staged.snapshot_id)
    diff = version_diff(ctx.snapshots.store(staged.parent_id), new_store)
    impact = plan_impact(ctx, old, new_store, ctx.ws.now().date())
    digest = digest_of(diff, _impact_summary(impact))
    _move(ctx, run.item_id, "analyzing", actor=run.actor, action="analyze",
          update={"diff": diff, "impact": impact, "digest": digest, "base_snapshot_id": staged.parent_id})
    return diff, digest


def _impact_summary(impact: dict) -> dict:
    """Phần tác động nằm trong digest: rule bị chạm và hợp đồng nào bị chạm rule nào (không phụ thuộc thứ tự)."""
    contracts = [{"contract_id": c["contract_id"], "rule_keys": sorted(c["rule_keys"])} for c in impact["contracts"]]
    return {"touches": sorted({t["rule_key"] for t in impact["touches"]}),
            "contracts": sorted(contracts, key=lambda c: c["contract_id"])}


def _run_gates(ctx: W05Context, run: _Run, staged: Snapshot, diff: list[dict], digest: str, index=None) -> dict:
    """Chạy HẾT các cổng vào `run.findings`, ghi báo cáo -> phần payload của mục (`gates`, `gate_report`)."""
    run.findings = found = []
    old = ctx.snapshots.store(staged.parent_id)
    new = ctx.snapshots.store(staged.snapshot_id)
    changed = {d["document_key"] for d in diff}
    # văn bản mới nạp / đổi text: kể cả khi không sinh phiên bản nào (text rỗng) nên không có trong diff
    before = {d.document_key: d.raw_checksum for d in old.documents()}
    loaded = {d.document_key for d in new.documents() if before.get(d.document_key) != d.raw_checksum}
    found.append(check_mode())
    found.append(check_ops(old, new))
    found.append(check_source(old, new, changed | loaded))
    found.append(check_size(diff, new, old))
    if index is None:
        base = cand = {}
        probes = {"passed": False, "regressed": [], "related_missed": [], "changed_docs": sorted(changed)}
    else:
        base = cached_base_probes(ctx, staged.parent_id, index.embedder.model_id)
        cand = run_probes(index, ctx.probes, ctx.gates.probe_k)
        probes = probe_gate(base, cand, ctx.probes, changed)
    if index is None:
        why = NO_INDEX_REASON
    elif probes["passed"]:
        why = f"Cổng truy xuất đạt ({len(ctx.probes)} câu)"
    else:
        why = ("Cổng truy xuất: câu không liên quan bị đổi: " + (", ".join(probes["regressed"]) or "không")
               + "; câu liên quan không tìm ra: " + (", ".join(probes["related_missed"]) or "không"))
    found.append(GateFinding("probes", probes["passed"], why, probes))
    gates = [asdict(f) for f in found]
    n = len([a for a in ctx.ws.audit(run.item_id) if a.action == "analyze"])
    path = write_report(ctx.w05_dir / "regression", f"{run.item_id}-{n}",
                        {"passed": all(f.ok for f in found), "gate_version": ctx.gates.version, "gates": gates,
                         "probes": {**probes, "base": base, "cand": cand}, "staging": staged.snapshot_id,
                         "item_id": run.item_id, "digest": digest})
    return {"gates": gates, "gate_report": str(path)}


def _mark_applied(ctx: W05Context, run: _Run, release: Release, report: dict | None = None) -> Item:
    """Bản phát hành đã tạo -> mục `applied`. Ghi lỗi (vd. database đang bận) -> thử lại một lần."""
    manual = run.admin is not None
    kwargs = {"actor": run.actor, "action": "admin_apply" if manual else "publish",
              "reason": run.admin.note if manual else None, "release_id": release.release_id,
              "update": {**(report or {}), "release_id": release.release_id}}
    try:
        return _move(ctx, run.item_id, "applied", **kwargs)
    except Exception:                       # noqa: BLE001
        log.exception("Chưa ghi được mục %s là đã áp dụng, thử lại", run.item_id)
        item = ctx.ws.get(run.item_id)
        return item if item.state == "applied" else _move(ctx, run.item_id, "applied", **kwargs)


def _notify(ctx: W05Context, old: Release, new: Release, item_id: str) -> None:
    """Việc nối tiếp sau phát hành. Lỗi không đổi trạng thái mục (thay đổi đã áp dụng), chỉ ghi audit."""
    try:
        ctx.on_published(old, new)
    except Exception as exc:                # noqa: BLE001
        log.exception("Việc sau bản phát hành %s lỗi", new.release_id)
        try:
            ctx.ws.log_event(item_id, actor="system", action="on_published_error", from_state="applied",
                             to_state="applied", reason=f"{type(exc).__name__}: {exc}")
        except Exception:                   # noqa: BLE001 — thay đổi đã áp dụng: không báo lần áp dụng là lỗi
            log.exception("Không ghi được audit cho mục %s", item_id)


def _hold(ctx: W05Context, run: _Run, *, action: str, reason: str, status: Literal["held", "error"] = "held",
          update: dict | None = None, error: str | None = None) -> GatewayResult:
    """Bỏ mọi bản nháp của lần chạy và đưa mục về `held`."""
    _discard_staging(ctx, run.tag, reason)
    item = _move(ctx, run.item_id, "held", actor="system", action=action, reason=reason, update=update)
    return GatewayResult(status, item, None, None, list(run.findings), error)


def _hold_index(ctx: W05Context, run: _Run, action: str, reason: str) -> GatewayResult:
    """Giữ vì chỉ mục chưa dùng được; lý do vào `findings` để CLI / worker hiển thị như mọi cổng không đạt."""
    run.findings = [GateFinding("index", False, reason, {})]
    return _hold(ctx, run, action=action, reason=reason)


# --- tiện ích ------------------------------------------------------------------------------

def _require_actor(actor: str) -> None:
    if not (actor or "").strip():
        raise ValueError("Cần tên người thực hiện")


def _law_item(ctx: W05Context, item_id: str) -> Item:
    item = ctx.ws.get(item_id)
    if item.kind != "law_change":
        raise ValueError(f"Mục {item_id} không phải thay đổi luật")
    return item


def _tag(source: str, item_id: str) -> str:
    return f"gateway:{source}:{item_id}"


def _release_reason(item_id: str) -> str:
    return f"law:{item_id}"


def _release_of(ctx: W05Context, item_id: str) -> Release | None:
    """Bản phát hành đã tạo cho mục (chỉ tồn tại khi đã công bố thành công)."""
    reason = _release_reason(item_id)
    return next((r for r in ctx.releases.list() if r.reason == reason), None)


def _refuse_if_released(ctx: W05Context, item: Item) -> None:
    """Tiến trình dừng giữa phát hành và ghi mục: sửa trạng thái mục thành `applied` thay vì phát hành lần hai, rồi chạy
    nốt việc nối chuỗi. Gọi dưới khóa phát hành."""
    release = _release_of(ctx, item.item_id)
    if release is None:
        return
    _reconcile(ctx, item, release)
    raise ValueError(_APPLIED)


def _reconcile(ctx: W05Context, item: Item, release: Release) -> None:
    """Mục `held` / `analyzing` đã có bản phát hành -> `applied`, và việc sau phát hành (nối chuỗi, đồ thị, chỉ mục) chạy
    nốt: tiến trình trước có thể chết ngay sau khi tạo bản phát hành. Mọi bước đó chống lặp nên chạy lại không hại."""
    if item.state == "held":
        ctx.ws.transition(item.item_id, "analyzing", actor="system", action="reconcile")
    _move(ctx, item.item_id, "applied", actor="system", action="reconcile", release_id=release.release_id,
          reason=f"Đã có bản phát hành {release.release_id}", update={"release_id": release.release_id})
    current = ctx.releases.current()
    if release.release_id != current.release_id or release.parent_release_id is None:
        # việc nối chuỗi chỉ chạy được cho bản hiện hành có bản cha: ghi lại để người vận hành biết
        ctx.ws.log_event(item.item_id, actor="system", action="reconcile_skipped", from_state="applied",
                         to_state="applied", reason=f"Bản phát hành {release.release_id} không còn là bản hiện hành: "
                                                    "việc nối chuỗi sau phát hành không chạy lại được")
        return
    _notify(ctx, ctx.releases.get(release.parent_release_id), release, item.item_id)


def recover_interrupted(ctx: W05Context) -> list[str]:
    """Khi khởi động: mục `analyzing` còn sót là của tiến trình đã chết. Đã có bản phát hành -> `applied` (nối chuỗi chạy
    nốt, xem `_reconcile`); chưa -> `held` ("Bị dừng giữa chừng"), bản nháp không còn nên Admin áp dụng lại từ change set.
    Khóa phát hành bận -> bỏ qua (tiến trình khác có thể đang chạy thật). Trả mã các mục đã xử lý."""
    done: list[str] = []
    try:
        with ctx.releases.lock():
            for item in ctx.ws.list(kind="law_change", states=("analyzing",)):
                release = _release_of(ctx, item.item_id)
                if release is not None:
                    _reconcile(ctx, item, release)
                else:
                    _move(ctx, item.item_id, "held", actor="system", action="interrupted", reason=_INTERRUPTED)
                done.append(item.item_id)
    except BusyError:
        return done
    return done


def _start_payload(ctx: W05Context, payload: dict, change_set: ChangeSet, source: str, applied_by: dict) -> dict:
    """Payload đầu một lần chạy. `attempt` tăng mỗi lần nên phiên bản mục luôn đổi: người đang sửa bản cũ bị từ chối
    thay vì kéo mục ra khỏi `analyzing`."""
    kept = {k: v for k, v in payload.items() if k not in _RUN_KEYS}
    return {**kept, "source": source, "change_set": change_set.to_json(), "applied_by": applied_by,
            "base_snapshot_id": ctx.snapshots.current().snapshot_id, "attempt": payload.get("attempt", 0) + 1}


def _move(ctx: W05Context, item_id: str, state: str, *, actor: str, action: str, reason: str | None = None,
          update: dict | None = None, release_id: str | None = None) -> Item:
    """Chuyển trạng thái, gộp `update` vào payload đang lưu."""
    payload = {**ctx.ws.get(item_id).payload, **update} if update else None
    return ctx.ws.transition(item_id, state, actor=actor, action=action, reason=reason, payload=payload,
                             release_id=release_id)


def _discard_staging(ctx: W05Context, tag: str, why: str) -> None:
    """Bỏ mọi bản nháp chưa công bố mang `tag` (tìm theo lý do nên không sót khi lỗi xảy ra giữa chừng)."""
    try:
        for snap in ctx.snapshots.list():
            if snap.reason == tag and snap.status in ("building", "validated"):
                ctx.snapshots.discard(snap.snapshot_id, why)
    except Exception:                       # noqa: BLE001 — không che lỗi gốc, mục vẫn phải về `held`
        log.exception("Không bỏ được bản nháp %s", tag)


def _where(ctx: W05Context, run: _Run) -> str:
    try:
        current = ctx.snapshots.current()
    except Exception:                       # noqa: BLE001
        return "không đọc được kho luật"
    if current.reason == run.tag:           # hoàn tác công bố không được: `drift` sẽ báo
        return f"đã công bố snapshot {current.snapshot_id} nhưng chưa tạo bản phát hành"
    return "chưa công bố gì"


__all__ = ["GatewayResult", "SOURCES", "apply_change", "apply_held", "recover_interrupted", "reject_held"]
