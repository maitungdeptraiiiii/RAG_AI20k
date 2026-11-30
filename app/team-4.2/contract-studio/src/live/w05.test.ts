import { test } from "node:test";
import assert from "node:assert/strict";
import { allowedActions, waiting } from "./w05";

const item = (kind: string, state: string) => ({ kind, state }) as any;

test("law_change: detected can edit/approve/reject; blocked can edit/reject; published nothing", () => {
  assert.deepEqual(allowedActions(item("law_change", "detected")), ["edit", "approve", "reject"]);
  assert.deepEqual(allowedActions(item("law_change", "blocked")), ["edit", "reject"]);
  assert.deepEqual(allowedActions(item("law_change", "published")), []);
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
