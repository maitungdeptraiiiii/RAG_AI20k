// Trang "Thay đổi luật" (/thay-doi-luat, W05): trình bày demo luật mới → hợp đồng bị ảnh hưởng → phụ lục. Vào từ menu
// trang chính; tông theo ui/review.html. Hàng chờ duyệt (văn bản luật, đề xuất gói luật, ảnh hưởng, phụ lục), cảnh báo,
// bảng hợp đồng bị ảnh hưởng, bản phát hành + rollback, monitor; thanh kịch bản 9 bước. Mọi thao tác ghi người thực
// hiện; từ chối và rollback bắt buộc có lý do.
import { useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, ArrowLeft, Download, MoreHorizontal, RefreshCw, RotateCcw, X } from "lucide-react";
import * as api from "./live/w05";
import { fetchMe, goToLogin, logoutAndLeave } from "./live/auth";
import type { Action, Alert, AuditRow, DemoStep, DemoTab, Kind, W05Item, W05Release } from "./live/w05";
import { BusyBar } from "./w05/BusyBar";
import type { Busy } from "./w05/BusyBar";
import { DemoRail, actionLabel } from "./w05/DemoRail";
import { ImpactTable } from "./w05/ImpactTable";
import { Badge, box, card, chip, danger, plain, primary, tabCls, vnd } from "./w05/ui";

const KINDS: Kind[] = ["law_change", "pack_change", "impact", "amendment", "source_error"];
const TABS: { id: DemoTab; label: string }[] = [
  { id: "queue", label: "Chờ duyệt" },
  { id: "alerts", label: "Cảnh báo" },
  { id: "impacts", label: "Hợp đồng bị ảnh hưởng" },
  { id: "releases", label: "Bản phát hành" },
  { id: "monitor", label: "Monitor" },
];
const OFF = "W05 chưa bật";

type Run = (label: string, fn: () => Promise<unknown>) => Promise<void>;

export default function ChangeDesk() {
  const [tab, setTab] = useState<DemoTab>("queue");
  const [actor, setActor] = useState("");
  const [role, setRole] = useState<"admin" | "user">("admin");
  const [items, setItems] = useState<W05Item[]>([]);
  const [rels, setRels] = useState<W05Release[]>([]);
  const [alertCount, setAlertCount] = useState(0);
  const [packBlocked, setPackBlocked] = useState(false);
  const [kind, setKind] = useState<Kind | "">("");
  const [showAll, setShowAll] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [off, setOff] = useState(false);
  const [busy, setBusy] = useState<Busy>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    // Tên người thực hiện lấy từ phiên đăng nhập; chưa đăng nhập thì về trang đăng nhập.
    fetchMe().then((me) => (me ? (setActor(me.username), setRole(me.role)) : goToLogin())).catch(() => setError("Không xác định được người đăng nhập"));
  }, []);
  useEffect(() => {
    let live = true;
    Promise.all([api.listItems(), api.releases(), api.alerts()])
      .then(async ([its, rs, al]) => {
        const packs = its.filter((i) => i.kind === "pack_change");
        const audits = await Promise.all(packs.map((p) => api.getItem(p.item_id).then((d) => d.audit).catch(() => [])));
        if (!live) return;
        setItems(its);
        setRels(rs);
        setAlertCount(al.length);
        setPackBlocked(audits.some((a) => a.some((r) => r.to_state === "blocked")));
        setOff(false);
      })
      .catch((e) => live && (String(e.message).includes(OFF) ? setOff(true) : setError(e.message)));
    return () => { live = false; };
  }, [tick]);

  const steps = useMemo(() => api.demoSteps(items, rels, packBlocked), [items, rels, packBlocked]);
  const next = api.nextStep(steps);
  const shown = useMemo(
    () => items.filter((i) => (!kind || i.kind === kind) && (showAll || api.waiting(i))).reverse(),
    [items, kind, showAll],
  );

  const run: Run = async (label, fn) => {
    if (busy) return;
    if (!actor.trim()) {
      setError("Chưa xác định được người đăng nhập, hãy tải lại trang");
      return;
    }
    setBusy({ label, started: Date.now() });
    try {
      await fn();
      setError("");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
      setTick((t) => t + 1);
    }
  };

  function open(itemId: string) {
    const it = items.find((i) => i.item_id === itemId);
    setTab("queue");
    setKind("");
    if (it && !api.waiting(it)) setShowAll(true);
    setSelected(itemId);
  }

  function go(s: DemoStep) {
    if (s.target.action && !s.done) {
      const replay = s.target.action === "replay" ? true : "conflict";
      run(s.target.action, () => api.detect(actor, replay));
      return;
    }
    if (s.target.itemId) open(s.target.itemId);
    else setTab(s.target.tab);
  }

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 bg-white/95 backdrop-blur border-b border-neutral-200">
        <div className="max-w-[1360px] mx-auto px-6 h-14 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <a href="/admin" className="flex items-center gap-1.5 text-[13px] text-neutral-600 hover:text-black rounded-lg px-2 py-1 hover:bg-neutral-100 shrink-0">
              <ArrowLeft size={16} /> <span>Quay lại quản trị</span>
            </a>
            <h1 className="text-[15px] font-semibold truncate">Thay đổi luật · luật mới → hợp đồng → phụ lục</h1>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <span className="text-[13px] text-neutral-600" title="Người thực hiện thao tác">{actor}</span>
            <button className={plain} onClick={() => logoutAndLeave()}>Đăng xuất</button>
            <button className={plain} disabled={!!busy || off} onClick={() => run("replay", () => api.detect(actor, true))}>
              Phát lại NĐ 293 (demo)
            </button>
            <button className={plain} disabled={!!busy || off} onClick={() => run("conflict", () => api.detect(actor, "conflict"))}>
              Nạp 2 văn bản xung đột (demo)
            </button>
            <details className="relative">
              <summary className={`${plain} list-none cursor-pointer [&::-webkit-details-marker]:hidden`}>
                <MoreHorizontal size={14} /> Thêm
              </summary>
              <div className="absolute right-0 mt-1 w-64 bg-white border border-[#e5e5e5] rounded-xl shadow-lg p-1 z-30">
                <button className="w-full text-left px-3 py-2 rounded-lg text-[12.5px] hover:bg-neutral-100 disabled:opacity-40"
                  disabled={!!busy || off}
                  onClick={(e) => {
                    (e.currentTarget.closest("details") as HTMLDetailsElement).open = false;
                    run("detect", () => api.detect(actor, false));
                  }}>
                  Kiểm nguồn vbpl.vn (dữ liệu thật)
                  <span className="block text-[11px] text-[#737373]">Tải văn bản mới trên mạng — không dùng khi trình bày kịch bản demo</span>
                </button>
              </div>
            </details>
          </div>
        </div>
      </header>
      <BusyBar busy={busy} />

      <div className="max-w-[1360px] mx-auto px-6 py-5 space-y-4">
        {error && (
          <div className="flex items-start gap-2 text-[13px] text-[#b42318] bg-red-50 border border-red-200 rounded-xl px-3 py-2">
            <AlertCircle size={15} className="mt-0.5 shrink-0" /> <span className="flex-1">{error}</span>
            <button onClick={() => setError("")} title="Đóng" className="shrink-0 hover:text-black"><X size={14} /></button>
          </div>
        )}

        {off ? (
          <section className={`${card} p-6`}>
            <h2 className="text-[14px] font-semibold">Server chưa bật phần Thay đổi luật (W05)</h2>
            <p className="text-[13px] text-[#525252] mt-1">
              Chạy server với <code>W05_ENABLED=1</code> và các biến <code>W05_DIR</code>, <code>W05_LEGAL_DIR</code>,{" "}
              <code>W05_CONTRACTS_DIR</code> trỏ tới dữ liệu demo (dựng bằng <code>scripts/w05_demo_setup.py</code>) — xem
              docs/W05_VAN_HANH.md. Bản Docker đã bật sẵn.
            </p>
          </section>
        ) : (
          <>
            <DemoRail steps={steps} busy={!!busy} onGo={go} />

            <nav className="flex gap-1">
              {TABS.map((t) => (
                <button key={t.id} onClick={() => setTab(t.id)} className={tabCls(tab === t.id)}>
                  {t.label}
                  {t.id === "alerts" && alertCount > 0 && (
                    <span className={`ml-1.5 inline-block rounded-full px-1.5 text-[10.5px] ${tab === t.id ? "bg-white text-[#b42318]" : "bg-red-50 text-[#b42318]"}`}>{alertCount}</span>
                  )}
                </button>
              ))}
            </nav>

            {tab === "queue" && (
              <main className="grid grid-cols-[360px_1fr] gap-4 items-start">
                <section className={`${card} p-3`}>
                  <div className="flex flex-wrap gap-1 mb-2">
                    <button className={tabCls(kind === "")} onClick={() => setKind("")}>Tất cả</button>
                    {KINDS.map((k) => (
                      <button key={k} className={tabCls(kind === k)} onClick={() => setKind(k)}>{api.KIND_LABEL[k]}</button>
                    ))}
                  </div>
                  <label className="flex items-center gap-1.5 text-[12px] text-[#525252] mb-2 px-1">
                    <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Hiện cả mục đã xử lý
                  </label>
                  <ul className="space-y-0.5 max-h-[60vh] overflow-y-auto">
                    {shown.map((i) => (
                      <li key={i.item_id}>
                        <button onClick={() => setSelected(i.item_id)}
                          className={`w-full text-left rounded-xl px-2.5 py-2 hover:bg-neutral-50 ${selected === i.item_id ? "bg-[#f0f0f1]" : ""}`}>
                          <div className="flex items-start justify-between gap-2">
                            <span className="text-[13px] leading-snug line-clamp-2">{i.title}</span>
                            <Badge state={i.state} />
                          </div>
                          <div className="flex items-center gap-1.5 mt-1">
                            <span className={chip}>{api.KIND_LABEL[i.kind]}</span>
                            {api.isDemoDoc(i) && <span className={`${chip} text-[#8a5a00] border-amber-200`}>Văn bản giả lập</span>}
                            <span className="text-[11px] text-[#a3a3a3]">{i.item_id}</span>
                          </div>
                        </button>
                      </li>
                    ))}
                    {!shown.length && <li className="text-[13px] text-[#525252] px-2 py-4">Không có mục nào đang chờ.</li>}
                  </ul>
                </section>
                <section>
                  {selected ? (
                    <Detail key={selected} id={selected} actor={actor} role={role} tick={tick} run={run} busy={!!busy} />
                  ) : (
                    <div className={`${card} p-8 text-center`}>
                      <p className="text-[14px] font-medium">Chọn một mục ở bên trái để xem và duyệt</p>
                      {next && (
                        <>
                          <p className="text-[13px] text-[#525252] mt-1.5 max-w-xl mx-auto">Bước tiếp theo — {next.label}: {next.hint}</p>
                          <button className={`${primary} mt-4`} disabled={!!busy} onClick={() => go(next)}>{actionLabel(next)}</button>
                        </>
                      )}
                    </div>
                  )}
                </section>
              </main>
            )}
            {tab === "alerts" && <Alerts actor={actor} run={run} tick={tick} onOpen={open} />}
            {tab === "impacts" && (
              <ImpactTable items={items} showAll={showAll} setShowAll={setShowAll} busy={!!busy} onOpen={open}
                onAnswer={(id, answers) => run("answer", () => api.answer(id, actor, answers))} />
            )}
            {tab === "releases" && <Releases actor={actor} run={run} tick={tick} busy={!!busy} />}
            {tab === "monitor" && <Monitor tick={tick} />}
          </>
        )}
      </div>
    </div>
  );
}

function Detail({ id, actor, role, tick, run, busy }: { id: string; actor: string; role: "admin" | "user"; tick: number; run: Run; busy: boolean }) {
  const [data, setData] = useState<{ item: W05Item; audit: AuditRow[] } | null>(null);
  const [note, setNote] = useState("");
  const [draftEdit, setDraftEdit] = useState<any>(null);
  const seen = useRef<W05Item | null>(null);
  useEffect(() => {
    api.getItem(id).then((d) => {
      if (api.serverChanged(seen.current, d.item)) setDraftEdit(null);
      seen.current = d.item;
      setData(d);
    }).catch(() => {});                       // tải lại lỗi: giữ bản đang hiện (và phần đang sửa)
  }, [id, tick]);
  if (!data) return null;
  const { item, audit } = data;
  const acts = api.allowedActions(item, role);
  const can = (a: Action) => acts.includes(a);
  const v = item.content_version;
  const save = (body: Record<string, unknown>) =>
    run("edit", () => api.editItem(item.item_id, { actor, expected_version: v, ...body }));
  const approve = async () => {
    if (item.kind !== "law_change") return api.approve(item.item_id, actor, note);
    // gửi digest của bản đang hiển thị; server trả mục còn `held` nếu nội dung đã khác
    const still = api.heldMessage(await api.approve(item.item_id, actor, note, api.approveDigest(item), v));
    if (still) throw new Error(still);
  };

  return (
    <div className={`${card} p-5 space-y-4`}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className={chip}>{api.KIND_LABEL[item.kind]}</span>
            {api.isDemoDoc(item) && <span className={`${chip} text-[#8a5a00] border-amber-200`}>Văn bản giả lập</span>}
            <span className="text-[11px] text-[#a3a3a3]">
              {item.item_id} · phiên bản nội dung {v}{item.release_id && ` · bản phát hành ${item.release_id}`}
            </span>
          </div>
          <h2 className="text-[15px] font-semibold mt-1.5">{item.title}</h2>
        </div>
        <Badge state={item.state} />
      </div>

      {item.kind === "law_change" && <LawChange item={item} canEdit={can("edit")} save={save} />}
      {item.kind === "source_error" && <p className="text-[13px] text-[#b42318]">{item.payload.reason}</p>}
      {item.kind === "pack_change" && <PackChange item={item} canEdit={can("edit")} save={save} />}
      {item.kind === "impact" && (
        <Impact item={item} canAnswer={can("answer")} busy={busy}
          onAnswer={(a) => run("answer", () => api.answer(item.item_id, actor, a))} />
      )}
      {item.kind === "amendment" && (
        <Amendment item={item} canEdit={can("edit")} save={save} edit={draftEdit} setEdit={setDraftEdit} />
      )}

      {acts.length > 0 && (
        <div className="border-t border-neutral-200 pt-4 space-y-2">
          {(can("approve") || can("reject")) && (
            <textarea className={`${box} w-full`} rows={2} placeholder="Ghi chú duyệt / lý do từ chối (bắt buộc)"
              value={note} onChange={(e) => setNote(e.target.value)} />
          )}
          <div className="flex flex-wrap gap-2">
            {can("outline") && <button className={primary} disabled={busy} onClick={() => run("outline", () => api.step(item.item_id, "outline", actor))}>AI lập dàn ý</button>}
            {can("draft") && <button className={primary} disabled={busy} onClick={() => run("draft", () => api.step(item.item_id, "draft", actor))}>AI viết nháp theo dàn ý</button>}
            {can("check") && <button className={primary} disabled={busy} onClick={() => run("check", () => api.step(item.item_id, "check", actor))}>Kiểm tra (ghép phụ lục, chạy lại luật)</button>}
            {can("approve") && <button className={primary} disabled={busy || !note.trim()} onClick={() => run(`approve:${item.kind}`, approve)}>
              {item.kind === "law_change" && !item.payload.digest ? "Phân tích lại" : "Duyệt"}</button>}
            {can("reject") && <button className={danger} disabled={busy || !note.trim()} onClick={() => run("reject", () => api.reject(item.item_id, actor, note))}>{item.kind === "source_error" ? "Bỏ qua" : "Từ chối"}</button>}
            {can("publish") && <button className={primary} disabled={busy} onClick={() => run("publish", () => api.publish(item.item_id, actor))}>Xuất bản</button>}
            {can("download") && (
              <a className={plain} href={api.downloadUrl(item.item_id)}><Download size={13} /> Tải phụ lục</a>
            )}
          </div>
        </div>
      )}

      <details className="text-[12.5px]">
        <summary className="cursor-pointer text-[#525252]">Lịch sử ({audit.length})</summary>
        <ol className="mt-2 space-y-1.5">
          {audit.map((a, i) => (
            <li key={i} className="border-l-2 border-neutral-200 pl-2.5">
              <span className="text-[#737373]">{new Date(a.at).toLocaleString("vi-VN")}</span> · <b>{a.actor}</b> · {a.action}
              {" "}({a.from_state ? api.STATE_LABEL[a.from_state] || a.from_state : "∅"} → {api.STATE_LABEL[a.to_state] || a.to_state}) · v{a.content_version}
              {a.reason && <div className="text-neutral-700">Lý do: {a.reason}</div>}
              {a.diff && <div className="text-[#737373]">Đổi: {Object.keys(a.diff).join(", ")}</div>}
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
}

const DIFF_CLS: Record<string, string> = {
  file: "text-[#737373] font-semibold", hunk: "text-sky-700", add: "bg-green-50 text-[#006300]",
  del: "bg-red-50 text-[#b42318]", ctx: "text-neutral-600",
};

function YamlDiff({ text }: { text: string }) {
  if (!text) return null;
  return (
    <pre className="text-[11.5px] border border-neutral-200 rounded-xl bg-white overflow-x-auto mt-1 py-1">
      {text.split("\n").map((l, i) => <div key={i} className={`px-2 ${DIFF_CLS[api.diffLineKind(l)]}`}>{l || " "}</div>)}
    </pre>
  );
}

function ArticleDiffView({ diff }: { diff: any }) {
  return (
    <div className="space-y-2">
      <div className="text-[#8a5a00]">Văn bản đã có trong kho nhưng text đổi: {diff.changed.length} Điều đổi, thêm {diff.added.length}{diff.added.length ? ` (${diff.added.join(", ")})` : ""}, bớt {diff.removed.length}{diff.removed.length ? ` (${diff.removed.join(", ")})` : ""}.</div>
      {diff.changed.map((c: any) => (
        <div key={c.article} className="border border-neutral-200 rounded-xl p-3 bg-white leading-relaxed">
          <div className="font-semibold mb-1">Điều {c.article}</div>
          {c.ops.map(([tag, text]: [string, string], i: number) =>
            tag === "equal" ? <span key={i}>{text} </span>
              : tag === "delete" ? <del key={i} className="bg-red-100 text-[#b42318]">{text} </del>
                : <ins key={i} className="bg-green-100 text-[#006300] no-underline">{text} </ins>)}
        </div>
      ))}
    </div>
  );
}

const label = "text-[11.5px] text-[#737373]";

function LawChange({ item, canEdit, save }: { item: W05Item; canEdit: boolean; save: (b: any) => void }) {
  const p = item.payload;
  const edits = p.edits || {};
  const [eff, setEff] = useState(edits.effective_from || p.document.vbpl_effective_from || "");
  const [title, setTitle] = useState(edits.title || p.document.title || "");
  const [issued, setIssued] = useState(edits.issued_on || p.document.issued_on || "");
  const [decisions, setDecisions] = useState<Record<string, string>>(edits.op_decisions || {});
  const needs = (op: any) => op.review_status === "pending" || op.conflicted;
  return (
    <div className="space-y-3 text-[13px]">
      <div className="grid grid-cols-2 gap-3">
        <div><div className={label}>Văn bản</div>{p.document.document_key}</div>
        <div><div className={label}>Liên quan văn bản đang theo dõi</div>{(p.watched_targets || []).join(", ") || "—"}</div>
        <label className="col-span-2 block"><div className={label}>Tên</div>
          <input className={`${box} w-full`} value={title} disabled={!canEdit} onChange={(e) => setTitle(e.target.value)} /></label>
        <label className="block"><div className={label}>Ban hành</div>
          <input className={box} type="date" value={issued} disabled={!canEdit} onChange={(e) => setIssued(e.target.value)} /></label>
        <label className="block"><div className={label}>Hiệu lực</div>
          <input className={box} type="date" value={eff} disabled={!canEdit} onChange={(e) => setEff(e.target.value)} /></label>
      </div>
      {(p.relations || []).map((r: any, i: number) => (
        <div key={i} className="text-neutral-700">Quan hệ: {r.relation} → {r.target_key} <span className="text-[#737373]">({r.evidence})</span></div>
      ))}
      {p.text_changed && <ArticleDiffView diff={p.text_changed} />}
      {p.op_preview?.length > 0 && (
        <table className="w-full border-collapse text-[12.5px]">
          <thead><tr className="text-left text-[#737373] border-b border-neutral-200"><th className="py-1.5 font-normal">Thao tác</th><th className="font-normal">Đích</th><th className="font-normal">Trạng thái</th><th className="font-normal">Quyết định</th></tr></thead>
          <tbody>
            {p.op_preview.map((op: any) => (
              <tr key={op.operation_id} className="border-b border-neutral-100 align-top">
                <td className="py-1.5">{op.type}</td>
                <td>{op.target || "—"}</td>
                <td>{op.review_status}{op.conflicted && <span className="text-[#b42318] font-medium"> · xung đột</span>}
                  {op.reasons?.length > 0 && <div className="text-[#737373]">{op.reasons.join(", ")}</div>}</td>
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
      {p.gate_report && <div className="text-[#525252]">Báo cáo cổng: <code>{p.gate_report}</code></div>}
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
    <div className="space-y-3 text-[13px]">
      <div>Giá trị luật <b>{p.law_value}</b> của <code className="text-[12px]">{p.rule_key}</code> · nguồn {p.doc_key} · hiệu lực văn bản {p.effective_from || "—"}</div>
      <div className="flex items-center gap-2 flex-wrap">Kỳ mới áp dụng từ
        <input className={box} type="date" disabled={!canEdit} value={prop.valid_from || ""} onChange={(e) => setProp({ ...prop, valid_from: e.target.value })} />
        <span className="text-[#737373]">(kỳ đang dùng từ {p.current.valid_from}, nguồn {p.current.source})</span>
      </div>
      <table className="w-full border-collapse text-[12.5px]">
        <thead><tr className="text-left text-[#737373] border-b border-neutral-200"><th className="py-1.5 font-normal">Khóa</th><th className="font-normal">Kỳ đang dùng</th><th className="font-normal">Đề xuất</th><th className="font-normal">Câu trích trong văn bản</th></tr></thead>
        <tbody>
          {keys.map((k) => (
            <tr key={k} className="border-b border-neutral-100 align-top">
              <td className="py-1.5 font-medium">{k}</td>
              <td>{vnd(p.current.values[k])}</td>
              <td><input className={`${box} w-32`} disabled={!canEdit} value={prop.values?.[k] ?? ""}
                onChange={(e) => setProp({ ...prop, values: { ...prop.values, [k]: Number(e.target.value.replace(/\D/g, "")) || e.target.value } })} /></td>
              <td><textarea className={`${box} w-full`} rows={2} disabled={!canEdit} value={prop.quotes?.[k] ?? ""}
                onChange={(e) => setProp({ ...prop, quotes: { ...prop.quotes, [k]: e.target.value } })} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      {p.yaml_diff && (
        <details open>
          <summary className="cursor-pointer text-[#525252]">Thay đổi sẽ ghi vào gói luật (diff YAML)</summary>
          <YamlDiff text={p.yaml_diff} />
        </details>
      )}
      {p.gate_preview && (
        <div className={p.gate_preview.passed ? "text-[#006300]" : "text-[#b42318] font-medium"}>
          Chạy thử cổng rule: {p.gate_preview.passed ? `đạt (${p.gate_preview.changed} kết quả đổi, đều trong phạm vi được phép)` : "sẽ CHẶN khi duyệt"}
        </div>)}
      {(p.errors || []).map((e: string, i: number) => <div key={i} className="text-[#b42318]">Lỗi tự kiểm: {e}</div>)}
      {(p.warnings || []).map((w: string, i: number) => <div key={i} className="text-[#8a5a00]">Cảnh báo: {w}</div>)}
      {canEdit && <button className={plain} onClick={() => save({ proposal: prop })}>Lưu và tự kiểm lại</button>}
    </div>
  );
}

function Impact({ item, canAnswer, busy, onAnswer }: { item: W05Item; canAnswer: boolean; busy: boolean; onAnswer: (a: Record<string, unknown>) => void }) {
  const p = item.payload;
  const [answers, setAnswers] = useState<Record<string, string>>({});
  return (
    <div className="space-y-2 text-[13px]">
      <div>Hợp đồng <b>{item.contract_id}</b> · soát tại ngày {p.check_day}{p.term_unknown && <span className="text-[#8a5a00]"> · không đọc được thời hạn</span>}</div>
      <ul className="space-y-1">
        {(p.touches || []).map((t: any, i: number) => (
          <li key={i} className="text-neutral-700">{t.rule_key} — khớp qua {t.via === "anchor" ? "điều luật neo" : "nguồn giá trị luật"} ({t.change.source_key})</li>
        ))}
      </ul>
      {(p.diff || []).map((d: any) => (
        <div key={d.rule_key} className="border border-neutral-200 rounded-xl px-3 py-2">
          <b>{d.rule_key}</b>: {d.before ? api.OUTCOME_LABEL[d.before] ?? d.before : "—"} → <b>{d.after ? api.OUTCOME_LABEL[d.after] ?? d.after : "—"}</b>
          {d.law_after && <span className="text-[#525252]"> · ngưỡng mới {Object.values(d.law_after).map((x: any) => vnd(x?.value)).join(", ")}</span>}
        </div>
      ))}
      {canAnswer && (p.questions || []).map((q: any) => (
        <label key={q.fact} className="flex items-center gap-2">
          <span>{q.question || q.label || q.fact}</span>
          <input className={box} value={answers[q.fact] || ""} onChange={(e) => setAnswers({ ...answers, [q.fact]: e.target.value })} />
        </label>
      ))}
      {canAnswer && <button className={plain} disabled={busy} onClick={() => onAnswer(answers)}>Trả lời và soát lại</button>}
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
  const h3 = "text-[13px] font-semibold mb-1.5";
  return (
    <div className="space-y-5 text-[13px]">
      <div className="bg-amber-50 border border-amber-200 text-[#8a5a00] rounded-xl px-3 py-2">{p.label}</div>
      <section>
        <h3 className={h3}>1. Brief — điểm cần sửa</h3>
        {brief.points.map((pt: any) => (
          <div key={pt.rule_key} className="border border-neutral-200 rounded-xl p-3 mb-1.5 space-y-0.5">
            <div className="flex items-center gap-2"><b>{pt.label}</b> <code className="text-[11.5px] text-[#737373]">{pt.rule_key}</code>
              {canEdit && brief.points.length > 1 && (
                <button className={`${danger} ml-auto`} title="Không sửa điểm này trong phụ lục"
                  onClick={() => setEdit({ ...edit, brief: api.withoutPoint(brief, pt.rule_key) })}>Bỏ điểm</button>)}
            </div>
            <div>Hợp đồng: {Object.entries(pt.contract_facts || {}).map(([k, f]: any) => `${k} = ${vnd(f?.value)}`).join("; ") || "—"}</div>
            {pt.law_values_old && Object.keys(pt.law_values_old).length > 0 && (
              <div>Luật cũ: {Object.entries(pt.law_values_old).map(([k, f]: any) => `${k} = ${vnd(f?.value)}`).join("; ")}</div>)}
            <div>Luật mới: {Object.entries(pt.law_values || {}).map(([k, f]: any) => `${k} = ${vnd(f?.value)}`).join("; ")} ({pt.law_source})</div>
            <div className="grid grid-cols-2 gap-2 pt-1">
              {pt.law_quote_old && <details><summary className="cursor-pointer text-[#525252]">Luật cũ: {pt.law_quote_old.pid}</summary><pre className="whitespace-pre-wrap text-[11.5px] bg-red-50 rounded-lg p-2 mt-1">{pt.law_quote_old.text}</pre></details>}
              {pt.law_quote && <details><summary className="cursor-pointer text-[#525252]">Luật mới: {pt.law_quote.pid}</summary><pre className="whitespace-pre-wrap text-[11.5px] bg-green-50 rounded-lg p-2 mt-1">{pt.law_quote.text}</pre></details>}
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
          <h3 className={h3}>2. Dàn ý</h3>
          {outline.items.map((x: any, i: number) => (
            <div key={i} className="flex gap-2 mb-1.5 items-center">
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
          <h3 className={h3}>3. Bản nháp</h3>
          <input className={`${box} w-full mb-1.5 font-semibold`} disabled={!canEdit} value={draft.title}
            onChange={(e) => setEdit({ ...edit, draft: { ...draft, title: e.target.value } })} />
          {draft.articles.map((a: any, i: number) => (
            <div key={i} className="mb-2">
              <textarea className={`${box} w-full`} rows={3} disabled={!canEdit} value={a.text}
                onChange={(e) => setEdit({ ...edit, draft: { ...draft, articles: draft.articles.map((b: any, j: number) => j === i ? { ...b, text: e.target.value } : b) } })} />
              {a.uncited && <div className="text-[#b42318]">Điều này thiếu trích dẫn hợp lệ (hợp đồng + luật)</div>}
              <ul className="text-[#525252] text-[12.5px] mt-1 space-y-0.5">{(a.citations || []).map((c: any, k: number) => <li key={k}>{c.kind === "law" ? "Luật" : "Hợp đồng"} · {c.ref}: “{c.quote}”</li>)}</ul>
            </div>
          ))}
          {canEdit && edit?.draft && <button className={plain} onClick={() => save({ draft: edit.draft })}>Lưu nháp (phải kiểm tra lại)</button>}
        </section>
      )}
      {p.check && (
        <section className={`rounded-xl border px-3 py-2 ${p.check.passed ? "bg-green-50 border-green-200 text-[#006300]" : "bg-red-50 border-red-200 text-[#b42318]"}`}>
          <h3 className={h3}>4. Kiểm tra</h3>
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
    <main className={`${card} p-4 space-y-2`}>
      {!list.length && <p className="text-[13px] text-[#525252] py-4 text-center">Không có cảnh báo nào đang mở.</p>}
      {list.map((a) => (
        <div key={a.alert_id} className={`flex items-center gap-3 border rounded-xl px-3 py-2.5 text-[13px] ${a.level === "action" ? "border-red-200 bg-red-50/40" : "border-amber-200 bg-amber-50/40"}`}>
          <span className={`shrink-0 font-medium ${a.level === "action" ? "text-[#b42318]" : "text-[#8a5a00]"}`}>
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

function Releases({ actor, run, tick, busy }: { actor: string; run: Run; tick: number; busy: boolean }) {
  const [list, setList] = useState<W05Release[]>([]);
  const [reason, setReason] = useState("");
  const [result, setResult] = useState<any>(null);
  useEffect(() => { api.releases().then(setList).catch(() => setList([])); }, [tick]);
  const current = list[list.length - 1]?.release_id;
  return (
    <main className="space-y-3">
      <div className="flex items-center gap-2">
        <input className={`${box} w-[28rem]`} placeholder="Lý do rollback (bắt buộc)" value={reason} onChange={(e) => setReason(e.target.value)} />
        <span className="text-[12px] text-[#737373]">Rollback tạo bản phát hành mới mang nội dung bản đích, rồi kiểm lại 22 câu truy xuất.</span>
      </div>
      {result && (
        <div className={`text-[13px] border rounded-xl px-3 py-2 ${result.probes.passed ? "bg-green-50 border-green-200 text-[#006300]" : "bg-red-50 border-red-200 text-[#b42318]"}`}>
          Đã tạo {result.release.release_id}. Kiểm truy xuất {result.probes.checked} câu: {result.probes.passed ? "khớp bản đích" : `lệch ${result.probes.diff.length} câu`}.
        </div>
      )}
      <div className={`${card} overflow-hidden`}>
        <table className="w-full text-[12.5px]">
          <thead><tr className="text-left text-[#737373] border-b border-neutral-200"><th className="p-3 font-normal">Bản</th><th className="font-normal">Snapshot luật</th><th className="font-normal">Bộ gói</th><th className="font-normal">Lý do</th><th className="font-normal">Người</th><th className="font-normal">Lúc</th><th></th></tr></thead>
          <tbody>
            {[...list].reverse().map((r) => (
              <tr key={r.release_id} className="border-b border-neutral-100 align-top">
                <td className="p-3 font-medium whitespace-nowrap">{r.release_id}{r.release_id === current && <span className={`${chip} ml-1.5 text-[#006300] border-green-200`}>hiện hành</span>}</td>
                <td className="py-3 pr-3">{r.legal_snapshot_id}</td>
                <td className="py-3 pr-3">{r.pack_set_id}<div className="text-[#737373]">{Object.entries(r.packs).map(([k, v]) => `${k}@${v}`).join(" ")}</div></td>
                <td className="py-3 pr-3">{r.reason}
                  {r.notes?.verification && (
                    <div className={r.notes.verification.passed ? "text-[#006300]" : "text-[#b42318] font-semibold"}>
                      {r.notes.verification.passed
                        ? `Kiểm truy xuất: khớp ${r.notes.verification.checked} câu`
                        : `ROLLBACK CHƯA ĐẠT: lệch ${r.notes.verification.diff.length}/${r.notes.verification.checked} câu (${r.notes.verification.diff.map((d) => d.probe).join(", ")})`}
                    </div>)}
                  {r.notes?.after_release && !r.notes.after_release.ok && (
                    <div className="text-[#b42318] font-semibold">
                      Nối chuỗi sau phát hành lỗi: {r.notes.after_release.error}
                      {r.release_id === current && (
                        <button className={`${plain} ml-2`} disabled={busy} onClick={() => run("reprocess", () => api.reprocess(r.release_id, actor))}>Chạy lại nối chuỗi</button>)}
                    </div>)}
                  {r.notes?.graph && (
                    <div className={["published", "up_to_date"].includes(r.notes.graph.status) ? "text-[#737373]" : "text-[#8a5a00]"}>
                      Đồ thị luật {r.notes.graph.build_id}: {r.notes.graph.status}{r.notes.graph.error ? ` (${r.notes.graph.error})` : ""}
                    </div>)}
                  {r.audit?.map((a, i) => (
                    <div key={i} className="text-[#737373]">{a.action} bởi {a.actor} lúc {new Date(a.at).toLocaleString("vi-VN")}{a.reason && `: ${a.reason}`}</div>
                  ))}
                </td>
                <td className="py-3 pr-3">{r.actor}</td>
                <td className="py-3 pr-3 whitespace-nowrap">{new Date(r.created_at).toLocaleString("vi-VN")}</td>
                <td className="py-3 pr-3">{r.release_id !== current && (
                  <button className={plain} disabled={busy || !reason.trim()}
                    onClick={() => run("rollback", async () => setResult(await api.rollback(r.release_id, actor, reason)))}>
                    <RotateCcw size={13} /> Rollback về đây
                  </button>)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </main>
  );
}

function Monitor({ tick }: { tick: number }) {
  const [m, setM] = useState<any>(null);
  const [n, setN] = useState(0);
  useEffect(() => { api.monitor().then(setM).catch(() => setM(null)); }, [tick, n]);
  if (!m) return <main className="text-[13px] text-[#525252]">Đang tải…</main>;
  const tile = (title: string, value: unknown, warn = false) => (
    <div className={`${card} p-4 ${warn ? "!border-red-200" : ""}`}>
      <div className="text-[11.5px] text-[#737373]">{title}</div>
      <div className={`text-[20px] font-semibold mt-0.5 ${warn ? "text-[#b42318]" : ""}`}>{String(value ?? "—")}</div>
    </div>
  );
  return (
    <main className="space-y-3">
      <button className={plain} onClick={() => setN(n + 1)}><RefreshCw size={13} /> Làm mới</button>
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
        <div className={`${card} text-[13px] p-4 space-y-1`}>
          <div className="font-semibold">Lần tính ảnh hưởng gần nhất ({m.impact.release}, {m.impact.changes} thay đổi luật)</div>
          <div className={m.impact.unchecked.length ? "text-[#8a5a00]" : "text-[#525252]"}>
            Hợp đồng chưa từng soát (không xét được, cần Kiểm tra concept trước): {m.impact.unchecked.join(", ") || "không có"}
          </div>
          <div className="text-[#525252]">Hợp đồng đã hết hạn trước ngày luật mới có hiệu lực (bỏ qua): {m.impact.expired.join(", ") || "không có"}</div>
        </div>
      )}
      <div className={`${card} overflow-hidden inline-block`}>
        <table className="text-[12.5px]">
          <thead><tr className="text-left text-[#737373] border-b border-neutral-200"><th className="p-3 font-normal">Hàng chờ</th><th className="p-3 font-normal">Số mục</th><th className="p-3 font-normal">Mục lâu nhất (giờ)</th></tr></thead>
          <tbody>{Object.entries(m.queue).map(([k, q]: any) => (
            <tr key={k} className="border-b border-neutral-100"><td className="p-3">{api.KIND_LABEL[k as Kind] || k}</td><td className="p-3 text-right">{q.count}</td><td className="p-3 text-right">{q.oldest_hours ?? "—"}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <div className="text-[12.5px] text-[#525252]">LLM: độ trễ trung vị {m.llm.latency_p50 ?? "—"} s · ký tự vào/ra {m.llm.chars_in}/{m.llm.chars_out}
        {Object.keys(m.llm.errors_by_kind).length > 0 && ` · lỗi: ${Object.entries(m.llm.errors_by_kind).map(([k, v]) => `${k} ${v}`).join(", ")}`}</div>
    </main>
  );
}
