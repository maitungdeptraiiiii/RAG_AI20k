// Trang User "Luật mới ảnh hưởng hợp đồng" (#anh-huong): mỗi hợp đồng của mình bị luật mới chạm tới hiện thành chuỗi
// Điều luật bị đổi -> Khái niệm pháp lý neo vào điều đó -> Điều khoản trong hợp đồng, kèm kết quả soát lại.
// Không kết luận vi phạm thay hệ thống: chỉ hiện trạng thái do bước soát lại (theo rule) ghi.
import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, BookOpen, FileText, Lightbulb, RefreshCw } from "lucide-react";
import { answer, myImpacts } from "./live/w05";
import type { ImpactConcept, LawValues, MyImpact } from "./live/w05";

const STATE_CLS: Record<string, string> = {
  action_needed: "bg-red-50 text-red-800 border-red-200",
  missing_facts: "bg-amber-50 text-amber-800 border-amber-200",
  open: "bg-sky-50 text-sky-800 border-sky-200",
  info: "bg-stone-100 text-stone-600 border-stone-200",
};
const STATE_HINT: Record<string, string> = {
  action_needed: "Theo luật mới, điều khoản dưới đây không còn đạt. Nên làm phụ lục sửa đổi.",
  missing_facts: "Hệ thống chưa đủ thông tin để soát lại theo luật mới. Hãy bổ sung thông tin trong hợp đồng.",
  open: "Điều luật mà hợp đồng dựa vào vừa thay đổi; hệ thống đang soát lại.",
  info: "Căn cứ pháp lý đã đổi nhưng soát lại cho thấy hợp đồng không bị bất lợi.",
};
const OUTCOME: Record<string, [string, string]> = {
  PASS: ["Đạt", "text-green-700"], FAIL: ["Không đạt", "text-red-700 font-semibold"], UNKNOWN: ["Chưa rõ", "text-amber-700"],
};

const fmt = (v: unknown, unit?: string | null) => {
  const s = typeof v === "number" ? v.toLocaleString("vi-VN") : Array.isArray(v) ? v.join(", ") : String(v ?? "—");
  return unit === "vnd" ? `${s} đồng` : unit ? `${s} ${unit}` : s;
};
const lawText = (vals: LawValues) =>
  vals ? Object.values(vals).map((x) => fmt(x?.value, x?.unit)).join("; ") : null;
const day = (s: string | null) => (s ? s.split("-").reverse().join("/") : "—");

function Outcome({ v }: { v: string | null }) {
  const [label, cls] = OUTCOME[v ?? ""] || ["—", "text-stone-400"];
  return <span className={cls}>{label}</span>;
}

function Column({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <div className="flex-1 min-w-0 bg-white border border-stone-200 rounded-lg p-3">
      <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wide text-stone-500 font-semibold mb-2">
        {icon}
        {title}
      </div>
      {children}
    </div>
  );
}

function Chain({ c }: { c: ImpactConcept }) {
  const rule = c.rules.find((r) => r.after === "FAIL") || c.rules[0];
  const before = rule && lawText(rule.law_before);
  const after = rule && lawText(rule.law_after);
  return (
    <div className="space-y-2">
      <div className="flex flex-col lg:flex-row items-stretch gap-2">
        <Column icon={<BookOpen size={12} />} title="Điều luật thay đổi">
          <ul className="space-y-2">
            {c.law_changes.map((l, i) => (
              <li key={i} className="text-[12.5px]">
                <div className="font-medium text-stone-900">
                  {l.provision} · {l.document_title || l.document_key}
                </div>
                <div className="text-stone-600">
                  {l.change_label}
                  {l.source_key !== l.document_key && <> bởi {l.source_title || l.source_key}</>}
                </div>
                <div className="text-stone-500 text-[11.5px]">Hiệu lực từ {day(l.effective_from)}</div>
              </li>
            ))}
          </ul>
        </Column>
        <ArrowRight className="hidden lg:block self-center text-stone-400 shrink-0" size={18} />
        <Column icon={<Lightbulb size={12} />} title="Khái niệm pháp lý liên quan">
          <div className="text-[13px] font-medium text-[#1E3A5F]">{c.label}</div>
          {c.describe && <p className="text-[12px] text-stone-600 mt-0.5 line-clamp-3">{c.describe}</p>}
          <div className="mt-1.5 text-[11.5px] text-stone-500">
            {c.law_changes.some((l) => l.via === "anchor")
              ? `Neo vào ${[...new Set(c.law_changes.map((l) => l.anchor_label).filter(Boolean))].join(", ") || "điều luật bị đổi"}`
              : "Lấy giá trị từ văn bản bị đổi"}
          </div>
          {before && after && before !== after && (
            <div className="mt-2 text-[12px] bg-stone-50 rounded px-2 py-1">
              Mức luật: <span className="line-through text-stone-500">{before}</span> → <span className="font-semibold">{after}</span>
            </div>
          )}
        </Column>
        <ArrowRight className="hidden lg:block self-center text-stone-400 shrink-0" size={18} />
        <Column icon={<FileText size={12} />} title="Điều khoản trong hợp đồng">
          {c.contract_clauses.length ? (
            <ul className="space-y-1.5">
              {c.contract_clauses.map((cl) => (
                <li key={cl.uid} className="text-[12.5px]">
                  <span className="font-medium text-stone-900">{cl.label || cl.uid}: </span>
                  <span className="text-stone-700">“{cl.quote}”</span>
                </li>
              ))}
            </ul>
          ) : c.facts_used.length ? (
            <ul className="space-y-1 text-[12.5px] text-stone-700">
              {c.facts_used.map((f) => (
                <li key={f.name}>
                  {f.label ? <span className="font-medium">{f.label}: </span> : null}
                  {f.name} = <span className="font-medium">{fmt(f.value, f.unit)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[12px] text-stone-500">Chưa xác định được điều khoản cụ thể.</p>
          )}
          {rule && (
            <div className="mt-2 pt-2 border-t border-stone-100 text-[12px]">
              Kết quả soát: <Outcome v={rule.before} /> → <Outcome v={rule.after} />
            </div>
          )}
        </Column>
      </div>
    </div>
  );
}

/** Câu hỏi thiếu dữ kiện (vd. vùng lương): chủ hợp đồng trả lời, hệ thống soát lại theo luật mới ngay. */
function Questions({ it, onDone }: { it: MyImpact; onDone: () => void }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const qs = it.questions.filter((q) => q.fact);
  const ready = qs.every((q) => (values[q.fact!] || "").trim());
  async function submit() {
    setBusy(true);
    setError("");
    try {
      await answer(it.item_id, "", values);
      onDone();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="mt-2 bg-amber-50 border border-amber-200 rounded-lg p-3 space-y-2">
      {qs.map((q) => (
        <div key={q.fact} className="text-[12.5px]">
          <div className="font-medium text-amber-900 mb-1">{q.question || q.fact}</div>
          {q.options?.length ? (
            <div className="flex flex-wrap gap-1.5">
              {q.options.map((o) => (
                <button key={o.value} type="button" disabled={busy}
                  onClick={() => setValues({ ...values, [q.fact!]: o.value })}
                  className={`px-2.5 py-1 rounded border ${values[q.fact!] === o.value ? "bg-[#1E3A5F] text-white border-[#1E3A5F]" : "bg-white border-stone-300 hover:bg-stone-50"}`}>
                  {o.label}
                </button>
              ))}
            </div>
          ) : (
            <input className="border border-stone-300 rounded px-2 py-1 bg-white w-64" value={values[q.fact!] || ""} disabled={busy}
              onChange={(e) => setValues({ ...values, [q.fact!]: e.target.value })} />
          )}
        </div>
      ))}
      {error && <div className="text-[12px] text-red-700">Không soát lại được: {error}</div>}
      <button disabled={busy || !ready} onClick={submit}
        className="px-3 py-1.5 rounded bg-[#1E3A5F] text-white text-[12.5px] disabled:opacity-40">
        {busy ? "Đang soát lại…" : "Trả lời và soát lại"}
      </button>
    </div>
  );
}

function ImpactCard({ it, onChanged }: { it: MyImpact; onChanged: () => void }) {
  return (
    <article className="bg-stone-50 border border-stone-200 rounded-xl p-4">
      <header className="flex flex-wrap items-center gap-2">
        <FileText size={16} className="text-stone-500" />
        <h2 className="font-semibold text-[15px] text-stone-900 truncate">{it.filename}</h2>
        <span className={`text-[11px] border rounded-full px-2 py-0.5 ${STATE_CLS[it.state] || STATE_CLS.info}`}>{it.status_label}</span>
        <span className="flex-1" />
        <a
          href={`/contract-studio/?contract=${encodeURIComponent(it.contract_id)}`}
          className="px-3 py-1.5 rounded bg-[#1E3A5F] text-white text-[12.5px] hover:opacity-90"
        >
          Mở hợp đồng
        </a>
      </header>
      <p className="mt-1.5 text-[12.5px] text-stone-600">{STATE_HINT[it.state]}</p>
      {it.state === "missing_facts" && it.questions.length > 0 && <Questions it={it} onDone={onChanged} />}
      <div className="mt-3 space-y-3">
        {it.concepts.map((c) => <Chain key={c.concept_id} c={c} />)}
      </div>
      <p className="mt-2 text-[11px] text-stone-400">
        Soát theo luật tại ngày {day(it.check_day)} · cập nhật {it.updated_at.slice(0, 16).replace("T", " ")}
      </p>
    </article>
  );
}

export default function ImpactInbox({ onExit }: { onExit: () => void }) {
  const [list, setList] = useState<MyImpact[] | null>(null);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setError("");
    myImpacts().then((l) => live && setList(l)).catch((e) => live && (setError(e.message), setList([])));
    return () => { live = false; };
  }, [tick]);
  const urgent = (list || []).filter((i) => i.state === "action_needed").length;
  return (
    <div className="min-h-screen bg-[#f7f5f0]">
      <header className="h-16 px-6 bg-white border-b border-stone-200 flex items-center gap-4">
        <button onClick={onExit} className="flex items-center gap-1.5 text-[13px] text-stone-600 hover:text-stone-900">
          <ArrowLeft size={16} /> Contract Studio
        </button>
        <div className="flex-1">
          <h1 className="font-serif text-xl font-semibold">Luật mới ảnh hưởng hợp đồng của bạn</h1>
          <p className="text-xs text-stone-500">Điều luật thay đổi → khái niệm pháp lý neo vào → điều khoản trong hợp đồng</p>
        </div>
        <button onClick={() => setTick((t) => t + 1)} className="inline-flex items-center gap-1 text-[12.5px] text-stone-600 border border-stone-300 rounded px-2.5 py-1 hover:bg-stone-100">
          <RefreshCw size={13} /> Làm mới
        </button>
      </header>
      <main className="max-w-6xl mx-auto px-6 py-6 space-y-4">
        {error && <div role="alert" className="text-[13px] bg-red-50 border border-red-200 text-red-800 rounded px-3 py-2">Không tải được: {error}</div>}
        {list === null ? (
          <p className="text-stone-500 text-sm">Đang tải…</p>
        ) : list.length === 0 ? (
          <div className="bg-white border border-dashed border-stone-300 rounded-xl p-10 text-center text-stone-600">
            Chưa có thay đổi pháp luật nào ảnh hưởng tới hợp đồng đã lưu của bạn.
          </div>
        ) : (
          <>
            <p className="text-[13px] text-stone-700">
              {list.length} hợp đồng bị ảnh hưởng{urgent ? <>, trong đó <b className="text-red-700">{urgent} cần sửa</b></> : null}.
            </p>
            {list.map((it) => <ImpactCard key={it.item_id} it={it} onChanged={() => setTick((t) => t + 1)} />)}
          </>
        )}
      </main>
    </div>
  );
}
