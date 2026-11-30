// API trang "Thay đổi luật" (W05). Bảng thao tác chép theo TRANSITIONS / WAITING của server (rag.watch.store,
// rag.watch.monitor); w05.test.ts giữ hai bên khớp nhau.
import { jsonBody, request } from "./api";

export type Kind = "law_change" | "source_error" | "pack_change" | "impact" | "amendment";
export type W05Item = {
  item_id: string;
  kind: Kind;
  state: string;
  title: string;
  release_id: string | null;
  contract_id: string | null;
  payload: any;
  content_version: number;
  created_at: string;
  updated_at: string;
};
export type AuditRow = {
  actor: string;
  action: string;
  from_state: string | null;
  to_state: string;
  diff: Record<string, { before: unknown; after: unknown }> | null;
  content_version: number;
  reason: string | null;
  at: string;
};
export type W05Release = {
  release_id: string;
  legal_snapshot_id: string;
  pack_set_id: string;
  packs: Record<string, string>;
  gate_report: any;
  reason: string;
  actor: string;
  created_at: string;
  parent_release_id: string | null;
  rolled_back_to: string | null;
  notes: {
    verification?: { passed: boolean; checked: number; diff: { probe: string; expected: boolean; got: boolean }[]; target: string };
    impact?: { unchecked: string[]; expired: string[]; changes: number };
    graph?: { build_id: string; status: string; error?: string | null };
    after_release?: { ok: boolean; error: string | null; at: string };
  };
  audit: AuditRow[];
};
export type Alert = {
  alert_id: number;
  release_id: string;
  contract_id: string;
  rule_key: string;
  level: "action" | "missing_facts";
  message: string;
  item_id: string | null;
  created_at: string;
};
export type Action = "edit" | "approve" | "reject" | "outline" | "draft" | "check" | "publish" | "download" | "answer";

const ACTIONS: Record<Kind, Record<string, Action[]>> = {
  law_change: { detected: ["edit", "approve", "reject"], blocked: ["edit", "reject"] },
  source_error: { open: ["reject"] },
  pack_change: { proposed: ["edit", "approve", "reject"], blocked: ["edit", "reject"] },
  impact: { missing_facts: ["answer"] },
  amendment: {
    brief: ["edit", "outline", "reject"],
    outline: ["edit", "draft", "reject"],
    draft: ["edit", "check", "reject"],
    checked: ["edit", "approve", "reject"],
    approved: ["edit", "publish"],
    published: ["download"],
  },
};

const WAITING: Record<Kind, string[]> = {
  law_change: ["detected", "blocked"],
  source_error: ["open"],
  pack_change: ["proposed", "blocked"],
  impact: ["action_needed", "missing_facts"],
  amendment: ["brief", "outline", "draft", "checked", "approved"],
};

export const allowedActions = (it: Pick<W05Item, "kind" | "state">): Action[] => ACTIONS[it.kind]?.[it.state] ?? [];
export const waiting = (it: Pick<W05Item, "kind" | "state">): boolean => (WAITING[it.kind] ?? []).includes(it.state);

export const KIND_LABEL: Record<Kind, string> = {
  law_change: "Văn bản luật",
  source_error: "Lỗi nguồn",
  pack_change: "Gói luật",
  impact: "Ảnh hưởng",
  amendment: "Phụ lục",
};
export const STATE_LABEL: Record<string, string> = {
  detected: "Mới phát hiện",
  approved: "Đã duyệt",
  published: "Đã phát hành",
  blocked: "Bị cổng chặn",
  rejected: "Đã từ chối",
  open: "Mở",
  dismissed: "Đã bỏ qua",
  proposed: "Đề xuất",
  action_needed: "Cần hành động",
  missing_facts: "Thiếu dữ kiện",
  info: "Để biết",
  stale: "Đã thay",
  brief: "Brief",
  outline: "Dàn ý",
  draft: "Bản nháp",
  checked: "Đã kiểm tra",
};

const enc = encodeURIComponent;
export const listItems = (kind?: string, state?: string): Promise<W05Item[]> => {
  const q = new URLSearchParams();
  if (kind) q.set("kind", kind);
  if (state) q.set("state", state);
  return request(`/api/w05/items?${q}`);
};
export const getItem = (id: string): Promise<{ item: W05Item; audit: AuditRow[] }> => request(`/api/w05/items/${enc(id)}`);
export const editItem = (id: string, body: Record<string, unknown>): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/edit`, jsonBody(body));
export const approve = (id: string, actor: string, note: string): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/approve`, jsonBody({ actor, note }));
export const reject = (id: string, actor: string, reason: string): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/reject`, jsonBody({ actor, reason }));
export const step = (id: string, which: "outline" | "draft" | "check", actor: string): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/${which}`, jsonBody({ actor }));
export const answer = (id: string, actor: string, answers: Record<string, unknown>): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/answer`, jsonBody({ actor, answers }));
export const publish = (id: string, actor: string): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/publish`, jsonBody({ actor }));
export const downloadUrl = (id: string) => `/api/w05/items/${enc(id)}/download`;
export const detect = (actor: string, replay: boolean) => request("/api/w05/detect", jsonBody({ actor, replay }));
export const releases = (): Promise<W05Release[]> => request("/api/w05/releases");
export const rollback = (id: string, actor: string, reason: string) =>
  request(`/api/w05/releases/${enc(id)}/rollback`, jsonBody({ actor, reason }));
export const reprocess = (id: string, actor: string) =>
  request(`/api/w05/releases/${enc(id)}/reprocess`, jsonBody({ actor }));
export const alerts = (contractId?: string): Promise<Alert[]> =>
  request(`/api/w05/alerts${contractId ? `?contract_id=${enc(contractId)}` : ""}`);

export function alertSummary(list: Pick<Alert, "contract_id" | "level">[]): string {
  const action = new Set(list.filter((a) => a.level === "action").map((a) => a.contract_id)).size;
  const missing = new Set(list.filter((a) => a.level === "missing_facts").map((a) => a.contract_id)).size;
  return [action ? `${action} hợp đồng cần hành động` : "", missing ? `${missing} hợp đồng thiếu dữ kiện` : ""]
    .filter(Boolean).join(" · ");
}
export const closeAlert = (id: number, actor: string) => request(`/api/w05/alerts/${id}/close`, jsonBody({ actor }));
export const monitor = () => request("/api/w05/monitor");

// --- sửa brief / dàn ý trên trang (hàm thuần, không sửa đối tượng gốc) ---------------------------------------
export type OutlineItem = { clause_ref: string; change: string; rule_key: string };
export type Outline = { items: OutlineItem[]; [k: string]: unknown };

/** Bỏ một điểm khỏi brief; brief phải còn ít nhất một điểm (server cũng chặn). */
export function withoutPoint<B extends { points: { rule_key: string }[] }>(brief: B, ruleKey: string): B {
  if (brief.points.length <= 1) return brief;
  return { ...brief, points: brief.points.filter((p) => p.rule_key !== ruleKey) };
}

export function moveItem<T>(list: T[], i: number, delta: number): T[] {
  const j = i + delta;
  if (j < 0 || j >= list.length) return list;
  const out = [...list];
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}

export function addOutlineItem(outline: Outline, ruleKeys: string[]): Outline {
  return { ...outline, items: [...outline.items, { clause_ref: "", change: "", rule_key: ruleKeys[0] ?? "" }] };
}

export type DiffLine = "file" | "hunk" | "add" | "del" | "ctx";
export function diffLineKind(line: string): DiffLine {
  if (line.startsWith("+++") || line.startsWith("---")) return "file";
  if (line.startsWith("@@")) return "hunk";
  if (line.startsWith("+")) return "add";
  if (line.startsWith("-")) return "del";
  return "ctx";
}
