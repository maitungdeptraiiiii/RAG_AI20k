import { test } from "node:test";
import assert from "node:assert/strict";
import { allowedActions, waiting, demoSteps, nextStep, OUTCOME_LABEL, BUSY_HINT, isDemoDoc, serverChanged } from "./w05";
import { approve, approveDigest, heldMessage, NO_DIGEST, STATE_LABEL } from "./w05";

const item = (kind: string, state: string) => ({ kind, state }) as any;

test("law_change: only held can be approved; detected edit/reject; analyzing/applied/published nothing", () => {
  assert.deepEqual(allowedActions(item("law_change", "held")), ["edit", "approve", "reject"]);
  assert.deepEqual(allowedActions(item("law_change", "detected")), ["edit", "reject"]);
  assert.deepEqual(allowedActions(item("law_change", "blocked")), ["reject"]);
  for (const s of ["analyzing", "applied", "rolled_back", "rejected", "published"]) {
    assert.deepEqual(allowedActions(item("law_change", s)), [], s);
  }
  assert.ok(waiting(item("law_change", "held")) && !waiting(item("law_change", "applied")));
});

test("every law_change state has a Vietnamese label, old rows keep theirs", () => {
  assert.equal(STATE_LABEL.analyzing, "Đang phân tích");
  assert.equal(STATE_LABEL.applied, "Đã tự áp dụng");
  assert.equal(STATE_LABEL.held, "Cần Admin xử lý");
  assert.equal(STATE_LABEL.rolled_back, "Đã rollback");
  assert.equal(STATE_LABEL.published, "Đã phát hành");
  assert.equal(STATE_LABEL.blocked, "Bị cổng chặn");
});

test("approve sends the digest of the version on screen; without analysis it asks for a new one", async () => {
  assert.equal(approveDigest({ payload: { digest: "abc" } }), "abc");
  assert.equal(approveDigest({ payload: {} }), NO_DIGEST);
  const calls: [string, any][] = [];
  const real = globalThis.fetch;
  globalThis.fetch = (async (url: any, init: any) => {
    calls.push([String(url), JSON.parse(init.body)]);
    return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
  }) as typeof fetch;
  try {
    await approve("law_change-0001", "tung", "ok", "abc", 5);
    await approve("pack_change-0002", "tung", "ok");
  } finally {
    globalThis.fetch = real;
  }
  assert.deepEqual(calls, [
    ["/api/w05/items/law_change-0001/approve", { actor: "tung", note: "ok", digest: "abc", content_version: 5 }],
    ["/api/w05/items/pack_change-0002/approve", { actor: "tung", note: "ok" }],
  ]);
});

test("heldMessage explains why an approved law item is still held", () => {
  assert.equal(heldMessage({ state: "applied", payload: {} }), "");
  assert.equal(heldMessage({ state: "published", payload: {} }), "");
  assert.match(heldMessage({ state: "held", payload: { digest_changed: true } }), /khác bản đã xem/);
  assert.match(heldMessage({ state: "held", payload: {} }), /Lịch sử/);
});

test("pack_change: approved can be edited again (back to proposed)", () => {
  assert.deepEqual(allowedActions(item("pack_change", "proposed")), ["edit", "approve", "reject"]);
  assert.deepEqual(allowedActions(item("pack_change", "approved")), []);
});

test("amendment: only checked can be approved, only approved can be published, only published downloaded", () => {
  assert.ok(!allowedActions(item("amendment", "draft")).includes("approve"));
  assert.ok(allowedActions(item("amendment", "draft")).includes("check"));
  assert.ok(allowedActions(item("amendment", "checked")).includes("approve"));
  assert.ok(!allowedActions(item("amendment", "checked")).includes("publish"));
  assert.deepEqual(allowedActions(item("amendment", "approved")), ["edit", "publish"]);
  assert.deepEqual(allowedActions(item("amendment", "published")), ["download"]);
  assert.deepEqual(allowedActions(item("amendment", "brief")), ["edit", "outline", "reject"]);
  assert.deepEqual(allowedActions(item("amendment", "outline")), ["edit", "draft", "reject"]);
});

test("amendment: Admin is read-only (download only); other kinds keep full actions; no role keeps all", () => {
  assert.deepEqual(allowedActions(item("amendment", "brief"), "admin"), []);
  assert.deepEqual(allowedActions(item("amendment", "checked"), "admin"), []);
  assert.deepEqual(allowedActions(item("amendment", "approved"), "admin"), []);
  assert.deepEqual(allowedActions(item("amendment", "published"), "admin"), ["download"]);
  assert.deepEqual(allowedActions(item("amendment", "approved"), "user"), ["edit", "publish"]);
  assert.deepEqual(allowedActions(item("law_change", "held"), "admin"), ["edit", "approve", "reject"]);
  assert.deepEqual(allowedActions(item("impact", "missing_facts"), "admin"), ["answer"]);
});

test("impact: missing facts can be answered; source_error can be dismissed", () => {
  assert.deepEqual(allowedActions(item("impact", "missing_facts")), ["answer"]);
  assert.deepEqual(allowedActions(item("impact", "info")), []);
  assert.deepEqual(allowedActions(item("source_error", "open")), ["reject"]);
});

test("waiting mirrors server WAITING states", () => {
  assert.ok(waiting(item("amendment", "approved")));
  assert.ok(!waiting(item("amendment", "published")));
  assert.ok(waiting(item("impact", "action_needed")) && !waiting(item("impact", "stale")));
});

import { addOutlineItem, moveItem, withoutPoint } from "./w05";

test("withoutPoint removes one point and keeps the rest; never removes the last one", () => {
  const brief = { note: "", points: [{ rule_key: "a/r1" }, { rule_key: "b/r1" }] } as any;
  assert.deepEqual(withoutPoint(brief, "a/r1").points.map((p: any) => p.rule_key), ["b/r1"]);
  assert.equal(brief.points.length, 2);                                   // không sửa bản gốc
  const one = withoutPoint(brief, "a/r1");
  assert.deepEqual(withoutPoint(one, "b/r1").points.map((p: any) => p.rule_key), ["b/r1"]);
});

test("moveItem swaps within bounds and ignores moves past the ends", () => {
  assert.deepEqual(moveItem(["x", "y", "z"], 0, 1), ["y", "x", "z"]);
  assert.deepEqual(moveItem(["x", "y", "z"], 2, -1), ["x", "z", "y"]);
  assert.deepEqual(moveItem(["x", "y"], 0, -1), ["x", "y"]);
  assert.deepEqual(moveItem(["x", "y"], 1, 1), ["x", "y"]);
});

test("addOutlineItem appends an empty item bound to the first brief rule", () => {
  const out = addOutlineItem({ items: [{ clause_ref: "Điều 2", change: "a", rule_key: "a/r1" }] }, ["a/r1", "b/r1"]);
  assert.equal(out.items.length, 2);
  assert.deepEqual(out.items[1], { clause_ref: "", change: "", rule_key: "a/r1" });
});

import { diffLineKind } from "./w05";

test("diffLineKind classifies unified diff lines", () => {
  assert.equal(diffLineKind("+++ b/labor/concepts.yaml"), "file");
  assert.equal(diffLineKind("--- a/labor/concepts.yaml"), "file");
  assert.equal(diffLineKind("@@ -1,3 +1,4 @@"), "hunk");
  assert.equal(diffLineKind('+  - {valid_from: "2026-01-01"}'), "add");
  assert.equal(diffLineKind("-version: '0.1'"), "del");
  assert.equal(diffLineKind("   values:"), "ctx");
});

import { alertSummary } from "./w05";

test("alertSummary counts contracts per level, empty when no alerts", () => {
  const a = (contract_id: string, level: string) => ({ contract_id, level }) as any;
  assert.equal(alertSummary([]), "");
  assert.equal(alertSummary([a("c1", "action"), a("c1", "action"), a("c2", "action"), a("c3", "missing_facts")]),
    "2 hợp đồng cần hành động · 1 hợp đồng thiếu dữ kiện");
  assert.equal(alertSummary([a("c3", "missing_facts")]), "1 hợp đồng thiếu dữ kiện");
});

// --- thanh kịch bản demo -----------------------------------------------------------------------------------
let seq = 0;
const mk = (kind: string, state: string, extra: Record<string, any> = {}) =>
  ({ item_id: `${kind}-${++seq}`, kind, state, title: kind, release_id: null, contract_id: null, payload: {},
    content_version: 1, created_at: "", updated_at: "", ...extra }) as any;
const law = (state: string, via = "seed") => mk("law_change", state, { payload: { document: { discovered_via: via } } });
const boot = [{ reason: "bootstrap" }];

test("demoSteps: empty -> step 1 next with replay action", () => {
  const steps = demoSteps([], boot, false);
  assert.equal(steps.length, 9);
  assert.equal(nextStep(steps)!.id, 1);
  assert.equal(nextStep(steps)!.target.action, "replay");
});

test("demoSteps: law 293 published -> steps 1,2 done, next is 3", () => {
  const steps = demoSteps([law("published")], boot, false);
  assert.ok(steps[0].done && steps[1].done);
  assert.equal(nextStep(steps)!.id, 3);
});

test("demoSteps: law auto applied -> steps 1,2 done; applied demo docs count for step 8", () => {
  const steps = demoSteps([law("applied")], boot, false);
  assert.ok(steps[0].done && steps[1].done);
  assert.equal(nextStep(steps)!.id, 3);
  assert.ok(demoSteps([law("applied", "demo"), law("applied", "demo")], boot, false)[7].done);
  const held = law("held", "demo");
  const one = demoSteps([law("applied", "demo"), held], boot, false);
  assert.ok(!one[7].done);
  assert.equal(one[7].target.itemId, held.item_id);
});

test("demoSteps: law held -> step 2 targets that item", () => {
  const it = law("held");
  const steps = demoSteps([it], boot, false);
  assert.ok(steps[0].done && !steps[1].done);
  assert.equal(nextStep(steps)!.target.itemId, it.item_id);
});

test("demoSteps: pack blocked once -> step 4 done", () => {
  const steps = demoSteps([law("published"), mk("pack_change", "proposed")], boot, true);
  assert.ok(steps[3].done && !steps[3].skipped);
  assert.equal(nextStep(steps)!.id, 5);
});

test("demoSteps: pack published without block -> step 4 skipped, not next", () => {
  const steps = demoSteps([law("published"), mk("pack_change", "published")], boot, false);
  assert.ok(steps[3].skipped && !steps[3].done);
  assert.ok(steps[4].done);
  assert.equal(nextStep(steps)!.id, 6);
});

test("demoSteps: demo docs do not count for step 1; both published -> step 8 done", () => {
  const onlyDemo = demoSteps([law("published", "demo"), law("published", "demo")], boot, false);
  assert.ok(!onlyDemo[0].done && onlyDemo[7].done);
  const one = demoSteps([law("published", "demo"), law("detected", "demo")], boot, false);
  assert.ok(!one[7].done);
  assert.equal(demoSteps([], boot, false)[7].target.action, "conflict");
});

test("demoSteps: after rollback (impacts stale, amendment published) steps 6,7,9 stay done", () => {
  const items = [law("published"), mk("pack_change", "published"), mk("impact", "stale"),
    mk("amendment", "published"), mk("amendment", "rejected")];
  const steps = demoSteps(items, [...boot, { reason: "rollback:r-0001: diễn tập" }], true);
  assert.ok(steps[5].done && steps[6].done && steps[8].done);
  assert.equal(steps[8].target.tab, "releases");
});

test("demoSteps: step 7 targets newest unpublished amendment", () => {
  const a1 = mk("amendment", "brief"), a2 = mk("amendment", "draft");
  const steps = demoSteps([law("published"), mk("pack_change", "published"), a1, a2], boot, true);
  assert.equal(nextStep(steps)!.id, 7);
  assert.equal(nextStep(steps)!.target.itemId, a2.item_id);
});

test("isDemoDoc only for law_change discovered via demo", () => {
  assert.ok(isDemoDoc(law("detected", "demo")));
  assert.ok(!isDemoDoc(law("detected")));
  assert.ok(!isDemoDoc(mk("pack_change", "proposed", { payload: { document: { discovered_via: "demo" } } })));
});

test("OUTCOME_LABEL and BUSY_HINT cover all keys", () => {
  assert.deepEqual(OUTCOME_LABEL, { PASS: "Đạt", FAIL: "Vi phạm", UNKNOWN: "Chưa xác định" });
  for (const k of ["detect", "replay", "conflict", "approve:law_change", "approve:pack_change", "approve:amendment",
    "outline", "draft", "check", "publish", "answer", "rollback", "edit", "reject", "close", "reprocess"]) {
    assert.ok(BUSY_HINT[k]?.doing && BUSY_HINT[k]?.typical, k);
  }
});

test("serverChanged: refetch of the same item keeps unsaved edits; new content version or state discards them", () => {
  const a = mk("amendment", "draft", { content_version: 3 });
  assert.ok(!serverChanged(null, a));                                    // lần tải đầu
  assert.ok(!serverChanged(a, { ...a }));                                // thao tác lỗi -> tải lại, không đổi
  assert.ok(serverChanged(a, { ...a, content_version: 4 }));             // đã lưu / AI viết lại
  assert.ok(serverChanged(a, { ...a, state: "checked" }));               // chuyển trạng thái
});
