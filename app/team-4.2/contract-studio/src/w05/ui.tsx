// Lớp giao diện chung của trang "Thay đổi luật" — tông ui/review.html (trang chính): nền #f7f7f8, thẻ trắng bo 16px,
// tab đen, chữ Inter, màu good/warning/critical.
import * as api from "../live/w05";

export const box =
  "border border-neutral-300 rounded-lg px-2.5 py-1.5 text-[13px] bg-white focus:outline-none focus:border-neutral-500 disabled:bg-neutral-50 disabled:text-neutral-500";
const btn =
  "inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-[12.5px] border transition-colors disabled:opacity-40 disabled:cursor-not-allowed";
export const primary = `${btn} bg-[#0d0d0d] text-white border-[#0d0d0d] hover:bg-neutral-800`;
export const plain = `${btn} bg-white text-neutral-800 border-neutral-300 hover:bg-neutral-100`;
export const danger = `${btn} bg-white text-[#b42318] border-red-200 hover:bg-red-50`;
export const card = "bg-white border border-[#e5e5e5] rounded-2xl";
export const chip =
  "inline-block border border-[#e5e5e5] rounded-full px-2 py-0.5 text-[11px] text-[#525252] bg-white whitespace-nowrap";
export const tabCls = (on: boolean) =>
  `rounded-lg px-2.5 py-1 text-[12.5px] transition-colors ${on ? "bg-[#0d0d0d] text-white" : "text-[#525252] hover:bg-neutral-100"}`;

const RED = "bg-red-50 text-[#b42318] border-red-200";
const AMBER = "bg-amber-50 text-[#8a5a00] border-amber-200";
const GREEN = "bg-green-50 text-[#006300] border-green-200";
const GREY = "bg-neutral-100 text-neutral-500 border-neutral-200";
const STATE_CLS: Record<string, string> = {
  action_needed: RED, blocked: RED, open: RED, held: RED,
  missing_facts: AMBER, analyzing: AMBER,
  published: GREEN, applied: GREEN, checked: GREEN, approved: GREEN,
  rejected: GREY, stale: GREY, dismissed: GREY, info: GREY, rolled_back: GREY,
};

export function Badge({ state }: { state: string }) {
  return (
    <span className={`inline-block border rounded-full px-2 py-0.5 text-[11px] whitespace-nowrap ${STATE_CLS[state] || "bg-white text-[#525252] border-[#e5e5e5]"}`}>
      {api.STATE_LABEL[state] || state}
    </span>
  );
}

const OUTCOME_CLS: Record<string, string> = {
  PASS: "text-[#006300]", FAIL: "text-[#b42318] font-medium", UNKNOWN: "text-[#8a5a00]",
};

export function Outcome({ v }: { v: string | null | undefined }) {
  return <span className={OUTCOME_CLS[v ?? ""] || "text-neutral-500"}>{v ? api.OUTCOME_LABEL[v] ?? v : "—"}</span>;
}

export const vnd = (v: unknown) => (typeof v === "number" ? v.toLocaleString("vi-VN") : String(v ?? "—"));
