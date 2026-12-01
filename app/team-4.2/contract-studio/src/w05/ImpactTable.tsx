// Bảng "Hợp đồng bị ảnh hưởng": mỗi mục ảnh hưởng một hàng — kết quả trước / sau khi luật đổi (Đạt / Vi phạm / Chưa
// xác định), trả lời dữ kiện thiếu ngay trong hàng, mở phụ lục của hợp đồng cần hành động.
import { useState } from "react";
import type { W05Item } from "../live/w05";
import { Badge, Outcome, box, card, plain, primary } from "./ui";

type Props = {
  items: W05Item[];
  showAll: boolean;
  setShowAll: (v: boolean) => void;
  busy: boolean;
  onAnswer: (itemId: string, answers: Record<string, string>) => void;
  onOpen: (itemId: string) => void;
};

export function ImpactTable({ items, showAll, setShowAll, busy, onAnswer, onOpen }: Props) {
  const labels: Record<string, string> = {};
  for (const a of items.filter((i) => i.kind === "amendment"))
    for (const p of a.payload?.brief?.points || []) if (p.label) labels[p.rule_key] = p.label;
  const amendmentOf = (cid: string | null) =>
    items.filter((i) => i.kind === "amendment" && i.contract_id === cid && i.state !== "rejected").pop();
  const rows = items
    .filter((i) => i.kind === "impact" && (showAll || i.state !== "stale"))
    .sort((a, b) => String(a.contract_id).localeCompare(String(b.contract_id)));
  return (
    <section className={`${card} p-4`}>
      <div className="flex items-center justify-between mb-3">
        <div>
          <h2 className="text-[13px] font-semibold">Hợp đồng bị ảnh hưởng</h2>
          <p className="text-[12px] text-[#525252]">Soát lại các hợp đồng còn hiệu lực theo luật mới, tại ngày luật có hiệu lực.</p>
        </div>
        <label className="flex items-center gap-1.5 text-[12px] text-[#525252]">
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Hiện cả mục đã thay
        </label>
      </div>
      {!rows.length ? (
        <p className="text-[13px] text-[#525252] py-6 text-center">Chưa có hợp đồng nào bị ảnh hưởng — duyệt văn bản luật và gói luật trước.</p>
      ) : (
        <table className="w-full text-[13px]">
          <thead>
            <tr className="text-left text-[11.5px] text-[#737373] border-b border-neutral-200">
              <th className="py-2 pr-3 font-normal">Hợp đồng</th>
              <th className="pr-3 font-normal">Quy định</th>
              <th className="pr-3 font-normal">Trước</th>
              <th className="pr-3 font-normal">Sau</th>
              <th className="pr-3 font-normal">Tình trạng</th>
              <th className="font-normal">Việc tiếp theo</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((it) => (
              <Row key={it.item_id} it={it} labels={labels} busy={busy} amendment={amendmentOf(it.contract_id)}
                onAnswer={onAnswer} onOpen={onOpen} />
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Row({ it, labels, busy, amendment, onAnswer, onOpen }: {
  it: W05Item;
  labels: Record<string, string>;
  busy: boolean;
  amendment?: W05Item;
  onAnswer: Props["onAnswer"];
  onOpen: Props["onOpen"];
}) {
  const p = it.payload || {};
  const diff: any[] = p.diff?.length ? p.diff : [{ rule_key: (p.touches || [])[0]?.rule_key, before: null, after: null }];
  const [answers, setAnswers] = useState<Record<string, string>>({});
  return (
    <tr className="border-b border-neutral-100 align-top">
      <td className="py-2.5 pr-3">
        <div className="font-medium">{it.contract_id}</div>
        <div className="text-[11.5px] text-[#737373]">
          soát tại ngày {p.check_day || "—"}{p.term_unknown && " · không đọc được thời hạn"}
        </div>
      </td>
      <td className="py-2.5 pr-3">{diff.map((d, i) => <div key={i}>{labels[d.rule_key] || d.rule_key || "—"}</div>)}</td>
      <td className="py-2.5 pr-3">{diff.map((d, i) => <div key={i}><Outcome v={d.before} /></div>)}</td>
      <td className="py-2.5 pr-3">{diff.map((d, i) => <div key={i}><Outcome v={d.after} /></div>)}</td>
      <td className="py-2.5 pr-3"><Badge state={it.state} /></td>
      <td className="py-2.5">
        {it.state === "missing_facts" ? (
          <div className="space-y-1.5">
            {(p.questions || []).map((q: any) => (
              <label key={q.fact} className="flex items-center gap-2 text-[12px]">
                <span className="text-[#525252]">{q.question || q.label || q.fact}</span>
                <input className={`${box} w-20`} value={answers[q.fact] || ""}
                  onChange={(e) => setAnswers({ ...answers, [q.fact]: e.target.value })} />
              </label>
            ))}
            <button className={plain} disabled={busy || !Object.values(answers).some((v) => v.trim())}
              onClick={() => onAnswer(it.item_id, answers)}>Trả lời và soát lại</button>
          </div>
        ) : it.state === "action_needed" && amendment ? (
          <button className={primary} onClick={() => onOpen(amendment.item_id)}>Mở phụ lục</button>
        ) : (
          <button className={plain} onClick={() => onOpen(it.item_id)}>Xem</button>
        )}
      </td>
    </tr>
  );
}
