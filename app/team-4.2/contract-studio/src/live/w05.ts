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
  // `blocked`: hàng của luồng duyệt cũ, chỉ còn khép được
  law_change: { detected: ["edit", "reject"], held: ["edit", "approve", "reject"], blocked: ["reject"] },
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
  law_change: ["detected", "held", "blocked"],
  source_error: ["open"],
  pack_change: ["proposed", "blocked"],
  impact: ["action_needed", "missing_facts"],
  amendment: ["brief", "outline", "draft", "checked", "approved"],
};

/** Thao tác người xem được làm trên mục. Admin chỉ xem phụ lục (server trả 403 khi ghi), nên chỉ còn "tải về". */
export const allowedActions = (it: Pick<W05Item, "kind" | "state">, role?: "admin" | "user"): Action[] => {
  const acts = ACTIONS[it.kind]?.[it.state] ?? [];
  if (role === "admin" && it.kind === "impact") return [];        // dữ kiện hợp đồng do chủ hợp đồng bổ sung
  return it.kind === "amendment" && role === "admin" ? acts.filter((a) => a === "download") : acts;
};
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
  analyzing: "Đang phân tích",
  applied: "Đã tự áp dụng",
  held: "Cần Admin xử lý",
  rolled_back: "Đã rollback",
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
/** `digest`: chỉ văn bản luật bị giữ cần — server chỉ áp dụng đúng bản đã xem. */
export const approve = (id: string, actor: string, note: string, digest?: string, contentVersion?: number): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/approve`, jsonBody({ actor, note, digest, content_version: contentVersion }));
/** Mục bị giữ mà lần dựng gần nhất lỗi thì chưa có digest: gửi giá trị này để server phân tích lại (không bao giờ
 *  trùng digest thật nên không công bố gì). */
export const NO_DIGEST = "chua-phan-tich";
export const approveDigest = (it: Pick<W05Item, "payload">): string => it.payload?.digest || NO_DIGEST;
/** Sau khi bấm Duyệt văn bản luật mà mục vẫn `held`: lời giải thích cho người dùng (rỗng nếu không còn bị giữ). */
export const heldMessage = (it: Pick<W05Item, "state" | "payload">): string => {
  if (it.state !== "held") return "";
  return it.payload?.digest_changed
    ? "Nội dung thay đổi khác bản đã xem — hãy xem lại rồi bấm Duyệt lần nữa"
    : "Mục vẫn cần Admin xử lý — xem lý do trong Lịch sử";
};
export const reject = (id: string, actor: string, reason: string): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/reject`, jsonBody({ actor, reason }));
export const step = (id: string, which: "outline" | "draft" | "check", actor: string): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/${which}`, jsonBody({ actor }));
export const answer = (id: string, actor: string, answers: Record<string, unknown>): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/answer`, jsonBody({ actor, answers }));
export const publish = (id: string, actor: string): Promise<W05Item> =>
  request(`/api/w05/items/${enc(id)}/publish`, jsonBody({ actor }));
export const downloadUrl = (id: string) => `/api/w05/items/${enc(id)}/download`;
export const detect = (actor: string, replay: boolean | "main" | "conflict") =>
  request("/api/w05/detect", jsonBody({ actor, replay }));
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

// --- trình bày demo (trang /thay-doi-luat) -------------------------------------------------------------------
export type DemoTab = "queue" | "alerts" | "impacts" | "releases" | "monitor";
export type DemoStep = {
  id: number;
  label: string;
  done: boolean;
  skipped: boolean;
  hint: string;
  target: { tab: DemoTab; itemId?: string; action?: "replay" | "conflict" };
};

/** Văn bản luật GIẢ LẬP của kịch bản xung đột (demo.py ghi discovered_via = "demo"). */
export const isDemoDoc = (it: Pick<W05Item, "kind" | "payload">): boolean =>
  it.kind === "law_change" && it.payload?.document?.discovered_via === "demo";

const newest = <T extends { item_id: string }>(list: T[]): T | undefined =>
  [...list].sort((a, b) => Number(b.item_id.split("-").pop()) - Number(a.item_id.split("-").pop()))[0];

/** 9 bước kịch bản demo (spec 2026-12-01 §4.4), tính từ trạng thái server. `packBlocked`: đề xuất gói từng bị cổng chặn. */
export function demoSteps(items: W05Item[], releases: Pick<W05Release, "reason">[], packBlocked: boolean): DemoStep[] {
  const of = (kind: Kind) => items.filter((i) => i.kind === kind);
  const laws = of("law_change").filter((i) => !isDemoDoc(i));
  const demoLaws = of("law_change").filter(isDemoDoc);
  const packs = of("pack_change");
  const live = (i: W05Item) => i.state === "applied" || i.state === "published";   // `published`: dữ liệu cũ
  const law = newest(laws.filter(live)) ?? newest(laws);
  const pack = newest(packs.filter((i) => i.state !== "rejected")) ?? newest(packs);
  const packPublished = packs.some((i) => i.state === "published");
  const pendingDemo = demoLaws.find((i) => !live(i));
  const q = (itemId?: string) => ({ tab: "queue" as DemoTab, itemId });
  return [
    { id: 1, label: "Phát hiện luật mới", done: laws.length > 0, skipped: false,
      hint: "Bấm \"Phát lại NĐ 293 (demo)\": nguồn phát lại trả Nghị định 293/2025 về lương tối thiểu vùng.",
      target: { tab: "queue", action: "replay" } },
    { id: 2, label: "Áp dụng văn bản luật", done: laws.some(live), skipped: false,
      hint: "Văn bản qua cổng thì tự áp dụng. Mở NĐ 293/2025 để xem ngày hiệu lực và quan hệ thay thế NĐ 74/2024; nếu mục \"Cần Admin xử lý\" thì xem lý do, ghi chú rồi Duyệt.",
      target: q(law?.item_id) },
    { id: 3, label: "AI đề xuất gói luật", done: packs.length > 0, skipped: false,
      hint: "Sau khi văn bản được áp dụng, AI đọc bảng lương vùng và đề xuất kỳ mới cho gói luật lao động.",
      target: q(pack?.item_id) },
    { id: 4, label: "Thử cổng chặn", done: packBlocked, skipped: !packBlocked && packPublished,
      hint: "Mở Gói luật, đổi \"Kỳ mới áp dụng từ\" sang năm 2025, Lưu rồi Duyệt: cổng rule sẽ chặn vì kết quả quá khứ bị đổi.",
      target: q(pack?.item_id) },
    { id: 5, label: "Duyệt gói luật", done: packPublished, skipped: false,
      hint: "Sửa lại ngày 01/01/2026, Lưu và tự kiểm lại, rồi Duyệt. Hệ thống tự soát lại hợp đồng và báo cho chủ hợp đồng.",
      target: q(pack?.item_id) },
    { id: 6, label: "Hai văn bản xung đột", done: demoLaws.length >= 2 && !pendingDemo, skipped: false,
      hint: demoLaws.length ? "Văn bản 998 tự áp dụng; 999 bị giữ vì xung đột → chọn \"Bỏ\" thao tác trùng, Lưu, rồi Duyệt (nếu nội dung khác bản đã xem thì xem lại rồi Duyệt lần nữa)."
        : "Bấm \"Nạp 2 văn bản xung đột (demo)\": hai văn bản GIẢ LẬP cùng sửa một khoản của NĐ 293.",
      target: demoLaws.length ? q(pendingDemo?.item_id) : { tab: "queue", action: "conflict" } },
    { id: 7, label: "Rollback", done: releases.some((r) => r.reason.startsWith("rollback:")), skipped: false,
      hint: "Tab Bản phát hành: nhập lý do, Rollback về r-0001 → hệ thống kiểm lại 22 câu truy xuất khớp bản đích.",
      target: { tab: "releases" } },
  ];
}

export const nextStep = (steps: DemoStep[]): DemoStep | null => steps.find((s) => !s.done && !s.skipped) ?? null;

/** Mục trên server đã đổi (phiên bản nội dung / trạng thái) so với lần tải trước -> bỏ phần đang sửa dở trên trang.
 *  Tải lại sau một thao tác lỗi (mục không đổi) phải giữ nguyên chữ người dùng đang sửa. */
export const serverChanged = (
  prev: Pick<W05Item, "content_version" | "state"> | null,
  next: Pick<W05Item, "content_version" | "state">,
): boolean => !!prev && (prev.content_version !== next.content_version || prev.state !== next.state);

export const OUTCOME_LABEL: Record<string, string> = { PASS: "Đạt", FAIL: "Vi phạm", UNKNOWN: "Chưa xác định" };

/** Việc server đang làm + thời gian thường gặp (diễn tập 30/11) cho dải "đang chạy". */
export const BUSY_HINT: Record<string, { doing: string; typical: string }> = {
  detect: { doing: "Đang kiểm nguồn vbpl.vn", typical: "khoảng 1 phút" },
  replay: { doing: "Đang phát lại NĐ 293/2025: so với văn bản đang theo dõi, chạy cổng, tự áp dụng nếu đạt", typical: "3–8 phút khi áp dụng" },
  conflict: { doing: "Đang nạp 2 văn bản giả lập và đưa qua cổng", typical: "vài phút khi áp dụng" },
  "approve:law_change": { doing: "Đang áp dụng văn bản luật: dựng snapshot, chạy cổng, phát hành, dựng lại chỉ mục, AI đề xuất gói", typical: "3–8 phút (đo 30/11 và 01/12)" },
  "approve:pack_change": { doing: "Đang duyệt gói luật: chạy cổng rule, phát hành, soát lại hợp đồng", typical: "khoảng 20 giây" },
  "approve:amendment": { doing: "Đang duyệt phụ lục", typical: "vài giây" },
  outline: { doing: "AI đang lập dàn ý phụ lục", typical: "khoảng 20 giây" },
  draft: { doing: "AI đang viết nháp theo dàn ý", typical: "khoảng 20 giây" },
  check: { doing: "Đang ghép phụ lục vào hợp đồng và chạy lại luật", typical: "khoảng 10 giây" },
  publish: { doing: "Đang xuất bản phụ lục", typical: "vài giây" },
  answer: { doing: "Đang soát lại hợp đồng với dữ kiện mới", typical: "vài giây" },
  rollback: { doing: "Đang rollback: tạo bản phát hành mới, dựng lại chỉ mục, kiểm 22 câu truy xuất", typical: "2–9 phút (đo 30/11 và 01/12)" },
  edit: { doing: "Đang lưu và tự kiểm lại", typical: "vài giây" },
  reject: { doing: "Đang từ chối mục", typical: "vài giây" },
  close: { doing: "Đang đóng cảnh báo", typical: "vài giây" },
  reprocess: { doing: "Đang chạy lại nối chuỗi sau phát hành", typical: "khoảng 1 phút" },
};

// Hợp đồng của người đăng nhập bị luật mới ảnh hưởng: điều luật đổi -> khái niệm neo vào -> điều khoản hợp đồng.
export type LawChange = {
  document_key: string; document_title: string | null; pid: string | null; provision: string;
  change: string; change_label: string; effective_from: string | null;
  source_key: string; source_title: string | null; via: "anchor" | "value_source";
  anchor: string | null; anchor_label: string | null; law_value: string | null;
};
export type LawValues = Record<string, { value: unknown; unit?: string | null }> | null;
export type ImpactConcept = {
  concept_id: string; label: string; describe: string;
  law_changes: LawChange[];
  rules: { rule_key: string; rule_id: string; before: string | null; after: string | null;
           law_before: LawValues; law_after: LawValues; missing_facts: string[] }[];
  contract_clauses: { uid: string; label: string | null; quote: string }[];
  facts_used: { name: string; value: unknown; unit: string | null; uid: string | null; label: string | null }[];
};
export type MyImpact = {
  item_id: string; contract_id: string; filename: string; state: string; status_label: string;
  release_id: string | null; updated_at: string; check_day: string | null;
  questions: { fact?: string; question?: string; options?: { value: string; label: string }[] }[];
  concepts: ImpactConcept[];
};
export const myImpacts = (): Promise<MyImpact[]> => request("/api/w05/my-impacts");

// Bản phát hành thay đổi gì so với bản trước (Admin): luật mới + nguồn, quan hệ, điều khoản, cổng; hoặc giá trị gói.
export type ReleaseChanges = {
  release: { release_id: string; legal_snapshot_id: string; pack_set_id: string; created_at: string; reason: string; actor: string };
  parent: { release_id: string; legal_snapshot_id: string; pack_set_id: string; created_at: string } | null;
  kind: "bootstrap" | "law" | "pack" | "rollback" | "other";
  rolled_back_to: string | null;
  legal_changed: boolean;
  packs_changed: { pack_id: string; from: string | null; to: string }[];
  contracts_affected: number | null;
  law: null | {
    title: string; document_key: string; doc_type: string; doc_number: string; issuer: string | null;
    issued_on: string | null; effective_from: string | null; eff_status: string | null;
    source: { name: string; url: string | null; verified: boolean | null; fetched_at: string | null };
    relations: { relation: string; label: string; target_key: string; target_title: string; evidence: string | null }[];
    operations: { type: string; label: string; target_key: string | null; target_title: string | null; provision: string; effective_from: string | null }[];
    provisions: { added: number; changed: number; removed: number; total: number;
      items: { provision_id: string; label: string; kind: string; kind_label: string; valid_from: string | null }[] };
    gates: { gate: string; ok: boolean; reason: string }[];
  };
  pack: null | {
    pack_id: string; concept_id: string; concept_label: string; law_value: string; effective_from: string | null;
    source_key: string | null; values_before: Record<string, unknown> | null; before_from: string | null;
    before_source: string | null; values_after: Record<string, unknown> | null; auto: boolean; label: string | null;
  };
};
export const releaseChanges = (id: string): Promise<ReleaseChanges> => request(`/api/w05/releases/${enc(id)}/changes`);
