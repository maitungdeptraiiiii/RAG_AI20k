// Trang "Thay đổi luật" (W05, #w05): hàng chờ duyệt (văn bản luật, đề xuất gói luật, ảnh hưởng, phụ lục), cảnh báo,
// bản phát hành + rollback, monitor. Mọi thao tác ghi người thực hiện; từ chối và rollback bắt buộc có lý do.
import { useEffect, useMemo, useState } from "react";
import { AlertCircle, ArrowLeft, Download, Loader2, RefreshCw, RotateCcw } from "lucide-react";
import * as api from "./live/w05";
import { W05Alerts } from "./components/W05Alerts";
import type { Action, Alert, AuditRow, Kind, W05Item, W05Release } from "./live/w05";

const box = "border border-stone-300 rounded px-2 py-1 text-xs bg-white";
const btn = "px-2.5 py-1 rounded text-xs border disabled:opacity-40";
const primary = `${btn} bg-[#1E3A5F] text-white border-[#1E3A5F]`;
const plain = `${btn} bg-white text-stone-700 border-stone-300 hover:bg-stone-50`;
const danger = `${btn} bg-white text-red-700 border-red-300 hover:bg-red-50`;
const STATE_CLS: Record<string, string> = {
  action_needed: "bg-red-50 text-red-800 border-red-200",
  blocked: "bg-red-50 text-red-800 border-red-200",
  missing_facts: "bg-amber-50 text-amber-800 border-amber-200",
  published: "bg-emerald-50 text-emerald-800 border-emerald-200",
  checked: "bg-emerald-50 text-emerald-800 border-emerald-200",
  rejected: "bg-stone-100 text-stone-500 border-stone-200",
  stale: "bg-stone-100 text-stone-500 border-stone-200",
};
const KINDS: Kind[] = ["law_change", "pack_change", "impact", "amendment", "source_error"];
const vnd = (v: unknown) => (typeof v === "number" ? v.toLocaleString("vi-VN") : String(v ?? "—"));

function Badge({ state }: { state: string }) {
  return (
    <span className={`inline-block border rounded px-1.5 py-0.5 text-[10px] ${STATE_CLS[state] || "bg-sky-50 text-sky-800 border-sky-200"}`}>
      {api.STATE_LABEL[state] || state}
    </span>
  );
}

export default function ChangeDesk({ onExit }: { onExit: () => void }) {
  const [tab, setTab] = useState<"queue" | "alerts" | "releases" | "monitor">("queue");
  const [actor, setActor] = useState(() => localStorage.getItem("w05.actor") || "");
  const [items, setItems] = useState<W05Item[]>([]);
  const [kind, setKind] = useState<Kind | "">("");
  const [showAll, setShowAll] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [tick, setTick] = useState(0);

  useEffect(() => localStorage.setItem("w05.actor", actor), [actor]);
  useEffect(() => {
    api.listItems(kind || undefined).then(setItems).catch((e) => setError(e.message));
  }, [kind, tick]);
  const shown = useMemo(() => items.filter((i) => showAll || api.waiting(i)).reverse(), [items, showAll]);

  async function run(label: string, fn: () => Promise<unknown>) {
    if (!actor.trim()) return setError("Nhập tên người thực hiện trước");
    setBusy(label);
    setError("");
    try {
      await fn();
      setTick((t) => t + 1);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="min-h-screen bg-stone-50 text-stone-900">
      <header className="flex items-center gap-3 px-5 py-3 border-b border-stone-200 bg-white">
        <button onClick={onExit} className={plain} title="Về trang soát hợp đồng">
          <ArrowLeft size={14} />
        </button>
        <h1 className="font-semibold text-sm">Thay đổi luật · duyệt và giám sát</h1>
        <nav className="flex gap-1 ml-4">
          {(["queue", "alerts", "releases", "monitor"] as const).map((t) => (
            <button key={t} onClick={() => setTab(t)} className={tab === t ? primary : plain}>
              {{ queue: "Chờ duyệt", alerts: "Cảnh báo", releases: "Bản phát hành", monitor: "Monitor" }[t]}
            </button>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <input className={box} placeholder="Người thực hiện" value={actor} onChange={(e) => setActor(e.target.value)} />
          <button className={plain} disabled={!!busy} onClick={() => run("detect", () => api.detect(actor, false))}>
            Kiểm nguồn vbpl
          </button>
          <button className={plain} disabled={!!busy} onClick={() => run("replay", () => api.detect(actor, true))}>
            Phát lại (demo)
          </button>
          {busy && <Loader2 size={14} className="animate-spin text-stone-500" />}
        </div>
      </header>
      {tab !== "alerts" && <W05Alerts refresh={tick} onOpen={() => setTab("alerts")} />}
      {error && (
        <div className="mx-5 mt-3 flex items-center gap-2 text-xs text-red-800 bg-red-50 border border-red-200 rounded px-3 py-2">
          <AlertCircle size={14} /> {error}
        </div>
      )}
      {tab === "queue" && (
        <main className="grid grid-cols-[340px_1fr] gap-4 p-5">
          <section>
            <div className="flex flex-wrap gap-1 mb-2">
              <button className={kind === "" ? primary : plain} onClick={() => setKind("")}>Tất cả</button>
              {KINDS.map((k) => (
                <button key={k} className={kind === k ? primary : plain} onClick={() => setKind(k)}>
                  {api.KIND_LABEL[k]}
                </button>
              ))}
            </div>
            <label className="flex items-center gap-1 text-[11px] text-stone-600 mb-2">
              <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Hiện cả mục đã xử lý
            </label>
            <ul className="space-y-1">
              {shown.map((i) => (
                <li key={i.item_id}>
                  <button
                    onClick={() => setSelected(i.item_id)}
                    className={`w-full text-left border rounded px-2 py-1.5 bg-white ${selected === i.item_id ? "border-[#1E3A5F]" : "border-stone-200"}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] text-stone-500">{api.KIND_LABEL[i.kind]} · {i.item_id}</span>
                      <Badge state={i.state} />
                    </div>
                    <div className="text-xs mt-0.5 line-clamp-2">{i.title}</div>
                  </button>
                </li>
              ))}
              {!shown.length && <li className="text-xs text-stone-500">Không có mục nào đang chờ.</li>}
            </ul>
          </section>
          <section>{selected && <Detail key={selected} id={selected} actor={actor} tick={tick} run={run} busy={busy} />}</section>
        </main>
      )}
      {tab === "alerts" && <Alerts actor={actor} run={run} tick={tick} onOpen={(id) => { setSelected(id); setTab("queue"); setShowAll(true); }} />}
      {tab === "releases" && <Releases actor={actor} run={run} tick={tick} />}
      {tab === "monitor" && <Monitor tick={tick} />}
    </div>
  );
}

type Run = (label: string, fn: () => Promise<unknown>) => Promise<void>;

function Detail({ id, actor, tick, run, busy }: { id: string; actor: string; tick: number; run: Run; busy: string }) {
  const [data, setData] = useState<{ item: W05Item; audit: AuditRow[] } | null>(null);
  const [note, setNote] = useState("");
  const [draftEdit, setDraftEdit] = useState<any>(null);
  useEffect(() => {
    api.getItem(id).then((d) => { setData(d); setDraftEdit(null); }).catch(() => setData(null));
  }, [id, tick]);
  if (!data) return null;
  const { item, audit } = data;
  const acts = api.allowedActions(item);
  const can = (a: Action) => acts.includes(a);
  const v = item.content_version;
  const save = (body: Record<string, unknown>) =>
    run("edit", () => api.editItem(item.item_id, { actor, expected_version: v, ...body }));

  return (
    <div className="bg-white border border-stone-200 rounded p-4 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[11px] text-stone-500">{api.KIND_LABEL[item.kind]} · {item.item_id} · phiên bản nội dung {v}
            {item.release_id && ` · bản phát hành ${item.release_id}`}</div>
          <h2 className="text-sm font-semibold mt-0.5">{item.title}</h2>
        </div>
        <Badge state={item.state} />
      </div>

      {item.kind === "law_change" && <LawChange item={item} canEdit={can("edit")} save={save} />}
      {item.kind === "source_error" && <p className="text-xs text-red-800">{item.payload.reason}</p>}
      {item.kind === "pack_change" && <PackChange item={item} canEdit={can("edit")} save={save} />}
      {item.kind === "impact" && <Impact item={item} canAnswer={can("answer")} onAnswer={(a) => run("answer", () => api.answer(item.item_id, actor, a))} />}
      {item.kind === "amendment" && (
        <Amendment item={item} canEdit={can("edit")} save={save} edit={draftEdit} setEdit={setDraftEdit} />
      )}

      {acts.length > 0 && (
        <div className="border-t border-stone-200 pt-3 space-y-2">
          {(can("approve") || can("reject")) && (
            <textarea className={`${box} w-full`} rows={2} placeholder="Ghi chú duyệt / lý do từ chối (bắt buộc)"
              value={note} onChange={(e) => setNote(e.target.value)} />
          )}
          <div className="flex flex-wrap gap-2">
            {can("outline") && <button className={primary} disabled={!!busy} onClick={() => run("outline", () => api.step(item.item_id, "outline", actor))}>AI lập dàn ý</button>}
            {can("draft") && <button className={primary} disabled={!!busy} onClick={() => run("draft", () => api.step(item.item_id, "draft", actor))}>AI viết nháp theo dàn ý</button>}
            {can("check") && <button className={primary} disabled={!!busy} onClick={() => run("check", () => api.step(item.item_id, "check", actor))}>Kiểm tra (ghép phụ lục, chạy lại luật)</button>}
            {can("approve") && <button className={primary} disabled={!!busy || !note.trim()} onClick={() => run("approve", () => api.approve(item.item_id, actor, note))}>Duyệt</button>}
            {can("reject") && <button className={danger} disabled={!!busy || !note.trim()} onClick={() => run("reject", () => api.reject(item.item_id, actor, note))}>{item.kind === "source_error" ? "Bỏ qua" : "Từ chối"}</button>}
            {can("publish") && <button className={primary} disabled={!!busy} onClick={() => run("publish", () => api.publish(item.item_id, actor))}>Xuất bản</button>}
            {can("download") && (
              <a className={plain} href={api.downloadUrl(item.item_id)}>
                <Download size={12} className="inline mr-1" />Tải phụ lục
              </a>
            )}
          </div>
        </div>
      )}

      <details className="text-xs">
        <summary className="cursor-pointer text-stone-600">Lịch sử ({audit.length})</summary>
        <ol className="mt-2 space-y-1">
          {audit.map((a, i) => (
            <li key={i} className="border-l-2 border-stone-200 pl-2">
              <span className="text-stone-500">{new Date(a.at).toLocaleString("vi-VN")}</span> · <b>{a.actor}</b> · {a.action}
              {" "}({a.from_state ?? "∅"} → {a.to_state}) · v{a.content_version}
              {a.reason && <div className="text-stone-700">Lý do: {a.reason}</div>}
              {a.diff && <div className="text-stone-500">Đổi: {Object.keys(a.diff).join(", ")}</div>}
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
}

const DIFF_CLS: Record<string, string> = {
  file: "text-stone-500 font-semibold", hunk: "text-sky-700", add: "bg-emerald-50 text-emerald-900",
  del: "bg-red-50 text-red-900", ctx: "text-stone-600",
};

function YamlDiff({ text }: { text: string }) {
  if (!text) return null;
  return (
    <pre className="text-[11px] border border-stone-200 rounded bg-white overflow-x-auto">
      {text.split("\n").map((l, i) => <div key={i} className={`px-2 ${DIFF_CLS[api.diffLineKind(l)]}`}>{l || " "}</div>)}
    </pre>
  );
}

function ArticleDiffView({ diff }: { diff: any }) {
  return (
    <div className="space-y-2">
      <div className="text-amber-800">Văn bản đã có trong kho nhưng text đổi: {diff.changed.length} Điều đổi, thêm {diff.added.length}{diff.added.length ? ` (${diff.added.join(", ")})` : ""}, bớt {diff.removed.length}{diff.removed.length ? ` (${diff.removed.join(", ")})` : ""}.</div>
      {diff.changed.map((c: any) => (
        <div key={c.article} className="border border-stone-200 rounded p-2 bg-white leading-relaxed">
          <div className="font-semibold mb-1">Điều {c.article}</div>
          {c.ops.map(([tag, text]: [string, string], i: number) =>
            tag === "equal" ? <span key={i}>{text} </span>
              : tag === "delete" ? <del key={i} className="bg-red-100 text-red-900">{text} </del>
                : <ins key={i} className="bg-emerald-100 text-emerald-900 no-underline">{text} </ins>)}
        </div>
      ))}
    </div>
  );
}

function LawChange({ item, canEdit, save }: { item: W05Item; canEdit: boolean; save: (b: any) => void }) {
  const p = item.payload;
  const edits = p.edits || {};
  const [eff, setEff] = useState(edits.effective_from || p.document.vbpl_effective_from || "");
  const [title, setTitle] = useState(edits.title || p.document.title || "");
  const [issued, setIssued] = useState(edits.issued_on || p.document.issued_on || "");
  const [decisions, setDecisions] = useState<Record<string, string>>(edits.op_decisions || {});
  const needs = (op: any) => op.review_status === "pending" || op.conflicted;
  return (
    <div className="space-y-3 text-xs">
      <div className="grid grid-cols-2 gap-2">
        <div><span className="text-stone-500">Văn bản:</span> {p.document.document_key}</div>
        <div className="col-span-2 flex items-center gap-1"><span className="text-stone-500">Tên:</span>
          <input className={`${box} flex-1`} value={title} disabled={!canEdit} onChange={(e) => setTitle(e.target.value)} /></div>
        <div className="flex items-center gap-1"><span className="text-stone-500">Ban hành:</span>
          <input className={box} type="date" value={issued} disabled={!canEdit} onChange={(e) => setIssued(e.target.value)} /></div>
        <div><span className="text-stone-500">Liên quan văn bản đang theo dõi:</span> {(p.watched_targets || []).join(", ") || "—"}</div>
        <div className="flex items-center gap-1"><span className="text-stone-500">Hiệu lực:</span>
          <input className={box} type="date" value={eff} disabled={!canEdit} onChange={(e) => setEff(e.target.value)} />
        </div>
      </div>
      {(p.relations || []).map((r: any, i: number) => (
        <div key={i} className="text-stone-700">Quan hệ: {r.relation} → {r.target_key} <span className="text-stone-500">({r.evidence})</span></div>
      ))}
      {p.text_changed && <ArticleDiffView diff={p.text_changed} />}
      {p.op_preview?.length > 0 && (
        <table className="w-full border-collapse">
          <thead><tr className="text-left text-stone-500"><th>Thao tác</th><th>Đích</th><th>Trạng thái</th><th>Quyết định</th></tr></thead>
          <tbody>
            {p.op_preview.map((op: any) => (
              <tr key={op.operation_id} className="border-t border-stone-100 align-top">
                <td className="py-1">{op.type}</td>
                <td>{op.target || "—"}</td>
                <td>{op.review_status}{op.conflicted && <span className="text-red-700"> · xung đột</span>}
                  {op.reasons?.length > 0 && <div className="text-stone-500">{op.reasons.join(", ")}</div>}</td>
                <td>{needs(op) ? (
                  <select className={box} disabled={!canEdit} value={decisions[op.operation_id] || ""}
                    onChange={(e) => setDecisions({ ...decisions, [op.operation_id]: e.target.value })}>
                    <option value="">— chọn —</option><option value="approve">Nhận</option><option value="reject">Bỏ</option>
                  </select>) : "tự nhận"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {p.gate_report && <div className="text-stone-600">Báo cáo cổng: <code>{p.gate_report}</code></div>}
      {canEdit && <button className={plain} onClick={() => save({ edits: { effective_from: eff || null, issued_on: issued || null, title, op_decisions: decisions } })}>Lưu chỉnh sửa</button>}
    </div>
  );
}

function PackChange({ item, canEdit, save }: { item: W05Item; canEdit: boolean; save: (b: any) => void }) {
  const p = item.payload;
  const base = p.proposal || { valid_from: p.effective_from || "", values: {}, quotes: {} };
  const [prop, setProp] = useState<any>(base);
  const keys = Object.keys(p.current.values || {});
  return (
    <div className="space-y-3 text-xs">
      <div>Giá trị luật <b>{p.law_value}</b> của <code>{p.rule_key}</code> · nguồn {p.doc_key} · hiệu lực văn bản {p.effective_from || "—"}</div>
      <div className="flex items-center gap-2">Kỳ mới áp dụng từ
        <input className={box} type="date" disabled={!canEdit} value={prop.valid_from || ""} onChange={(e) => setProp({ ...prop, valid_from: e.target.value })} />
        <span className="text-stone-500">(kỳ đang dùng từ {p.current.valid_from}, nguồn {p.current.source})</span>
      </div>
      <table className="w-full border-collapse">
        <thead><tr className="text-left text-stone-500"><th>Khóa</th><th>Kỳ đang dùng</th><th>Đề xuất</th><th>Câu trích trong văn bản</th></tr></thead>
        <tbody>
          {keys.map((k) => (
            <tr key={k} className="border-t border-stone-100 align-top">
              <td className="py-1 font-medium">{k}</td>
              <td>{vnd(p.current.values[k])}</td>
              <td><input className={`${box} w-28`} disabled={!canEdit} value={prop.values?.[k] ?? ""}
                onChange={(e) => setProp({ ...prop, values: { ...prop.values, [k]: Number(e.target.value.replace(/\D/g, "")) || e.target.value } })} /></td>
              <td><textarea className={`${box} w-full`} rows={2} disabled={!canEdit} value={prop.quotes?.[k] ?? ""}
                onChange={(e) => setProp({ ...prop, quotes: { ...prop.quotes, [k]: e.target.value } })} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      {p.yaml_diff && (
        <details open>
          <summary className="cursor-pointer text-stone-600">Thay đổi sẽ ghi vào gói luật (diff YAML)</summary>
          <YamlDiff text={p.yaml_diff} />
        </details>
      )}
      {p.gate_preview && (
        <div className={p.gate_preview.passed ? "text-emerald-700" : "text-red-700"}>
          Chạy thử cổng rule: {p.gate_preview.passed ? `đạt (${p.gate_preview.changed} kết quả đổi, đều trong phạm vi được phép)` : "sẽ CHẶN khi duyệt"}
        </div>)}
      {(p.errors || []).map((e: string, i: number) => <div key={i} className="text-red-800">Lỗi tự kiểm: {e}</div>)}
      {(p.warnings || []).map((w: string, i: number) => <div key={i} className="text-amber-800">Cảnh báo: {w}</div>)}
      {canEdit && <button className={plain} onClick={() => save({ proposal: prop })}>Lưu và tự kiểm lại</button>}
    </div>
  );
}

function Impact({ item, canAnswer, onAnswer }: { item: W05Item; canAnswer: boolean; onAnswer: (a: Record<string, unknown>) => void }) {
  const p = item.payload;
  const [answers, setAnswers] = useState<Record<string, string>>({});
  return (
    <div className="space-y-2 text-xs">
      <div>Hợp đồng <b>{item.contract_id}</b> · soát tại ngày {p.check_day}{p.term_unknown && <span className="text-amber-800"> · không đọc được thời hạn</span>}</div>
      <ul className="space-y-1">
        {(p.touches || []).map((t: any, i: number) => (
          <li key={i} className="text-stone-700">{t.rule_key} — khớp qua {t.via === "anchor" ? "điều luật neo" : "nguồn giá trị luật"} ({t.change.source_key})</li>
        ))}
      </ul>
      {(p.diff || []).map((d: any) => (
        <div key={d.rule_key} className="border border-stone-200 rounded px-2 py-1">
          <b>{d.rule_key}</b>: {d.before ?? "—"} → <b>{d.after ?? "—"}</b>
          {d.law_after && <span className="text-stone-600"> · ngưỡng mới {Object.values(d.law_after).map((x: any) => vnd(x?.value)).join(", ")}</span>}
        </div>
      ))}
      {canAnswer && (p.questions || []).map((q: any) => (
        <div key={q.fact} className="flex items-center gap-2">
          <span>{q.question || q.label || q.fact}</span>
          <input className={box} value={answers[q.fact] || ""} onChange={(e) => setAnswers({ ...answers, [q.fact]: e.target.value })} />
        </div>
      ))}
      {canAnswer && <button className={plain} onClick={() => onAnswer(answers)}>Trả lời và soát lại</button>}
    </div>
  );
}

function Amendment({ item, canEdit, save, edit, setEdit }: { item: W05Item; canEdit: boolean; save: (b: any) => void; edit: any; setEdit: (x: any) => void }) {
  const p = item.payload;
  const [note, setNote] = useState(p.brief.note || "");
  const outline = edit?.outline ?? p.outline;
  const draft = edit?.draft ?? p.draft;
  const brief = edit?.brief ?? p.brief;
  const ruleKeys: string[] = p.brief.points.map((pt: any) => pt.rule_key);
  const setOutline = (o: any) => setEdit({ ...edit, outline: o });
  const setOutlineItem = (i: number, patch: any) =>
    setOutline({ ...outline, items: outline.items.map((y: any, j: number) => (j === i ? { ...y, ...patch } : y)) });
  return (
    <div className="space-y-4 text-xs">
      <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded px-2 py-1">{p.label}</div>
      <section>
        <h3 className="font-semibold mb-1">1. Brief — điểm cần sửa</h3>
        {brief.points.map((pt: any) => (
          <div key={pt.rule_key} className="border border-stone-200 rounded p-2 mb-1">
            <div className="flex items-center gap-2"><b>{pt.label}</b> <code className="text-stone-500">{pt.rule_key}</code>
              {canEdit && brief.points.length > 1 && (
                <button className={`${danger} ml-auto`} title="Không sửa điểm này trong phụ lục"
                  onClick={() => setEdit({ ...edit, brief: api.withoutPoint(brief, pt.rule_key) })}>Bỏ điểm</button>)}
            </div>
            <div>Hợp đồng: {Object.entries(pt.contract_facts || {}).map(([k, f]: any) => `${k} = ${vnd(f?.value)}`).join("; ") || "—"}</div>
            {pt.law_values_old && Object.keys(pt.law_values_old).length > 0 && (
              <div>Luật cũ: {Object.entries(pt.law_values_old).map(([k, f]: any) => `${k} = ${vnd(f?.value)}`).join("; ")}</div>)}
            <div>Luật mới: {Object.entries(pt.law_values || {}).map(([k, f]: any) => `${k} = ${vnd(f?.value)}`).join("; ")} ({pt.law_source})</div>
            <div className="grid grid-cols-2 gap-2">
              {pt.law_quote_old && <details><summary className="cursor-pointer text-stone-600">Luật cũ: {pt.law_quote_old.pid}</summary><pre className="whitespace-pre-wrap text-[11px] bg-red-50">{pt.law_quote_old.text}</pre></details>}
              {pt.law_quote && <details><summary className="cursor-pointer text-stone-600">Luật mới: {pt.law_quote.pid}</summary><pre className="whitespace-pre-wrap text-[11px] bg-emerald-50">{pt.law_quote.text}</pre></details>}
            </div>
          </div>
        ))}
        {canEdit && (
          <div className="flex gap-2 items-start">
            <textarea className={`${box} flex-1`} rows={2} placeholder="Yêu cầu thêm cho phụ lục (vd. chỉ sửa lương)" value={note} onChange={(e) => setNote(e.target.value)} />
            <button className={plain} onClick={() => save({ brief: { ...brief, note } })}>Lưu brief (dàn ý, nháp sẽ phải làm lại)</button>
          </div>
        )}
      </section>
      {outline && (
        <section>
          <h3 className="font-semibold mb-1">2. Dàn ý</h3>
          {outline.items.map((x: any, i: number) => (
            <div key={i} className="flex gap-2 mb-1 items-center">
              <input className={`${box} w-24`} disabled={!canEdit} value={x.clause_ref} placeholder="Điều …"
                onChange={(e) => setOutlineItem(i, { clause_ref: e.target.value })} />
              <input className={`${box} flex-1`} disabled={!canEdit} value={x.change} placeholder="Sửa thành …"
                onChange={(e) => setOutlineItem(i, { change: e.target.value })} />
              <select className={box} disabled={!canEdit} value={x.rule_key} onChange={(e) => setOutlineItem(i, { rule_key: e.target.value })}>
                {ruleKeys.map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
              {canEdit && <>
                <button className={plain} disabled={i === 0} title="Lên" onClick={() => setOutline({ ...outline, items: api.moveItem(outline.items, i, -1) })}>↑</button>
                <button className={plain} disabled={i === outline.items.length - 1} title="Xuống" onClick={() => setOutline({ ...outline, items: api.moveItem(outline.items, i, 1) })}>↓</button>
                {outline.items.length > 1 && <button className={danger} onClick={() => setOutline({ ...outline, items: outline.items.filter((_: any, j: number) => j !== i) })}>Xóa</button>}
              </>}
            </div>
          ))}
          {canEdit && <button className={plain} onClick={() => setOutline(api.addOutlineItem(outline, ruleKeys))}>+ Thêm mục</button>}
          {canEdit && edit?.outline && <button className={`${plain} ml-2`} onClick={() => save({ outline: edit.outline })}>Lưu dàn ý (nháp sẽ phải viết lại)</button>}
        </section>
      )}
      {draft && (
        <section>
          <h3 className="font-semibold mb-1">3. Bản nháp</h3>
          <input className={`${box} w-full mb-1 font-semibold`} disabled={!canEdit} value={draft.title}
            onChange={(e) => setEdit({ ...edit, draft: { ...draft, title: e.target.value } })} />
          {draft.articles.map((a: any, i: number) => (
            <div key={i} className="mb-2">
              <textarea className={`${box} w-full`} rows={3} disabled={!canEdit} value={a.text}
                onChange={(e) => setEdit({ ...edit, draft: { ...draft, articles: draft.articles.map((b: any, j: number) => j === i ? { ...b, text: e.target.value } : b) } })} />
              {a.uncited && <div className="text-red-800">Điều này thiếu trích dẫn hợp lệ (hợp đồng + luật)</div>}
              <ul className="text-stone-600">{(a.citations || []).map((c: any, k: number) => <li key={k}>{c.kind === "law" ? "Luật" : "Hợp đồng"} · {c.ref}: “{c.quote}”</li>)}</ul>
            </div>
          ))}
          {canEdit && edit?.draft && <button className={plain} onClick={() => save({ draft: edit.draft })}>Lưu nháp (phải kiểm tra lại)</button>}
        </section>
      )}
      {p.check && (
        <section className={p.check.passed ? "text-emerald-800" : "text-red-800"}>
          <h3 className="font-semibold mb-1">4. Kiểm tra</h3>
          {p.check.passed ? "Đạt: ghép phụ lục vào hợp đồng, các vi phạm đã hết và không phát sinh vi phạm mới." : (
            <ul>
              {p.check.still_failing.length > 0 && <li>Vẫn vi phạm: {p.check.still_failing.join(", ")}</li>}
              {p.check.unresolved.length > 0 && <li>Chưa xác định được: {p.check.unresolved.join(", ")}</li>}
              {p.check.new_failures.length > 0 && <li>Vi phạm mới: {p.check.new_failures.join(", ")}</li>}
              {p.check.amended_units.length === 0 && <li>Hệ thống không nhận ra điều khoản nào của hợp đồng bị sửa</li>}
              {p.check.uncited?.length > 0 && <li>Điều thiếu trích dẫn hợp lệ: {p.check.uncited.join(", ")}</li>}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}

function Alerts({ actor, run, tick, onOpen }: { actor: string; run: Run; tick: number; onOpen: (id: string) => void }) {
  const [list, setList] = useState<Alert[]>([]);
  useEffect(() => { api.alerts().then(setList).catch(() => setList([])); }, [tick]);
  return (
    <main className="p-5 space-y-2">
      {!list.length && <p className="text-xs text-stone-500">Không có cảnh báo nào đang mở.</p>}
      {list.map((a) => (
        <div key={a.alert_id} className={`flex items-center gap-3 border rounded px-3 py-2 text-xs bg-white ${a.level === "action" ? "border-red-200" : "border-amber-200"}`}>
          <span className={a.level === "action" ? "text-red-800 font-semibold" : "text-amber-800 font-semibold"}>
            {a.level === "action" ? "Cần hành động" : "Thiếu dữ kiện"}
          </span>
          <span className="flex-1">{a.message}</span>
          {a.item_id && <button className={plain} onClick={() => onOpen(a.item_id!)}>Mở</button>}
          <button className={plain} onClick={() => run("close", () => api.closeAlert(a.alert_id, actor))}>Đã xử lý</button>
        </div>
      ))}
    </main>
  );
}

function Releases({ actor, run, tick }: { actor: string; run: Run; tick: number }) {
  const [list, setList] = useState<W05Release[]>([]);
  const [reason, setReason] = useState("");
  const [result, setResult] = useState<any>(null);
  useEffect(() => { api.releases().then(setList).catch(() => setList([])); }, [tick]);
  const current = list[list.length - 1]?.release_id;
  return (
    <main className="p-5 space-y-3">
      <input className={`${box} w-96`} placeholder="Lý do rollback (bắt buộc)" value={reason} onChange={(e) => setReason(e.target.value)} />
      <table className="w-full text-xs bg-white border border-stone-200">
        <thead><tr className="text-left text-stone-500"><th className="p-2">Bản</th><th>Snapshot luật</th><th>Bộ gói</th><th>Lý do</th><th>Người</th><th>Lúc</th><th></th></tr></thead>
        <tbody>
          {[...list].reverse().map((r) => (
            <tr key={r.release_id} className="border-t border-stone-100">
              <td className="p-2 font-medium">{r.release_id}{r.release_id === current && " (hiện hành)"}</td>
              <td>{r.legal_snapshot_id}</td>
              <td>{r.pack_set_id} · {Object.entries(r.packs).map(([k, v]) => `${k}@${v}`).join(" ")}</td>
              <td>{r.reason}
                {r.notes?.verification && (
                  <div className={r.notes.verification.passed ? "text-emerald-700" : "text-red-700 font-semibold"}>
                    {r.notes.verification.passed
                      ? `Kiểm truy xuất: khớp ${r.notes.verification.checked} câu`
                      : `ROLLBACK CHƯA ĐẠT: lệch ${r.notes.verification.diff.length}/${r.notes.verification.checked} câu (${r.notes.verification.diff.map((d) => d.probe).join(", ")})`}
                  </div>)}
                {r.notes?.after_release && !r.notes.after_release.ok && (
                  <div className="text-red-700 font-semibold">
                    Nối chuỗi sau phát hành lỗi: {r.notes.after_release.error}
                    {r.release_id === current && (
                      <button className={`${plain} ml-2`} onClick={() => run("reprocess", () => api.reprocess(r.release_id, actor))}>Chạy lại nối chuỗi</button>)}
                  </div>)}
                {r.notes?.graph && (
                  <div className={["published", "up_to_date"].includes(r.notes.graph.status) ? "text-stone-500" : "text-amber-700"}>
                    Đồ thị luật {r.notes.graph.build_id}: {r.notes.graph.status}{r.notes.graph.error ? ` (${r.notes.graph.error})` : ""}
                  </div>)}
                {r.audit?.map((a, i) => (
                  <div key={i} className="text-stone-500">{a.action} bởi {a.actor} lúc {new Date(a.at).toLocaleString("vi-VN")}{a.reason && `: ${a.reason}`}</div>
                ))}
              </td><td>{r.actor}</td><td>{new Date(r.created_at).toLocaleString("vi-VN")}</td>
              <td>{r.release_id !== current && (
                <button className={plain} disabled={!reason.trim()}
                  onClick={() => run("rollback", async () => setResult(await api.rollback(r.release_id, actor, reason)))}>
                  <RotateCcw size={12} className="inline mr-1" />Rollback về đây
                </button>)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {result && (
        <div className={`text-xs border rounded px-3 py-2 ${result.probes.passed ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-red-50 border-red-200 text-red-800"}`}>
          Đã tạo {result.release.release_id}. Kiểm truy xuất {result.probes.checked} câu: {result.probes.passed ? "khớp bản đích" : `lệch ${result.probes.diff.length} câu`}.
        </div>
      )}
    </main>
  );
}

function Monitor({ tick }: { tick: number }) {
  const [m, setM] = useState<any>(null);
  const [n, setN] = useState(0);
  useEffect(() => { api.monitor().then(setM).catch(() => setM(null)); }, [tick, n]);
  if (!m) return <main className="p-5 text-xs text-stone-500">Đang tải…</main>;
  const tile = (label: string, value: unknown, warn = false) => (
    <div className={`bg-white border rounded p-3 ${warn ? "border-red-300" : "border-stone-200"}`}>
      <div className="text-[11px] text-stone-500">{label}</div>
      <div className="text-lg font-semibold">{String(value ?? "—")}</div>
    </div>
  );
  return (
    <main className="p-5 space-y-3">
      <button className={plain} onClick={() => setN(n + 1)}><RefreshCw size={12} className="inline mr-1" />Làm mới</button>
      <div className="grid grid-cols-4 gap-3">
        {tile("Lần kiểm nguồn gần nhất", m.last_run ? new Date(m.last_run.started_at).toLocaleString("vi-VN") : "chưa chạy", m.late)}
        {tile("Lỗi nguồn đang mở", m.source_errors, m.source_errors > 0)}
        {tile("Cổng regression gần nhất", m.last_gate ? (m.last_gate.passed ? "Đạt" : "Chặn") : "—", m.last_gate && !m.last_gate.passed)}
        {tile("Bản phát hành", m.release.release_id)}
        {tile("Cảnh báo mở", m.alerts_open, m.alerts_open > 0)}
        {tile("Hợp đồng bị ảnh hưởng", m.impacted_contracts)}
        {tile("Điều phụ lục thiếu trích dẫn", m.uncited, m.uncited > 0)}
        {tile("Văn bản luật chờ quyết định xung đột", m.conflicts_open, m.conflicts_open > 0)}
        {tile("Lần phát hiện trùng (đã bỏ qua)", m.duplicates)}
        {tile("Lời gọi LLM · lỗi", `${m.llm.calls} · ${Object.values(m.llm.errors_by_kind).reduce((a: number, b: any) => a + b, 0)}`)}
      </div>
      {m.impact && (
        <div className="text-xs bg-white border border-stone-200 rounded p-3 space-y-1">
          <div className="font-semibold">Lần tính ảnh hưởng gần nhất ({m.impact.release}, {m.impact.changes} thay đổi luật)</div>
          <div className={m.impact.unchecked.length ? "text-amber-800" : "text-stone-600"}>
            Hợp đồng chưa từng soát (không xét được, cần Kiểm tra concept trước): {m.impact.unchecked.join(", ") || "không có"}
          </div>
          <div className="text-stone-600">Hợp đồng đã hết hạn trước ngày luật mới có hiệu lực (bỏ qua): {m.impact.expired.join(", ") || "không có"}</div>
        </div>
      )}
      <table className="text-xs bg-white border border-stone-200">
        <thead><tr className="text-left text-stone-500"><th className="p-2">Hàng chờ</th><th className="p-2">Số mục</th><th className="p-2">Mục lâu nhất (giờ)</th></tr></thead>
        <tbody>{Object.entries(m.queue).map(([k, q]: any) => (
          <tr key={k} className="border-t border-stone-100"><td className="p-2">{api.KIND_LABEL[k as Kind] || k}</td><td className="p-2 text-right">{q.count}</td><td className="p-2 text-right">{q.oldest_hours ?? "—"}</td></tr>
        ))}</tbody>
      </table>
      <div className="text-xs text-stone-600">LLM: độ trễ trung vị {m.llm.latency_p50 ?? "—"} s · ký tự vào/ra {m.llm.chars_in}/{m.llm.chars_out}
        {Object.keys(m.llm.errors_by_kind).length > 0 && ` · lỗi: ${Object.entries(m.llm.errors_by_kind).map(([k, v]) => `${k} ${v}`).join(", ")}`}</div>
    </main>
  );
}
