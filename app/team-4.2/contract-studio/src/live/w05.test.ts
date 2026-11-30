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
