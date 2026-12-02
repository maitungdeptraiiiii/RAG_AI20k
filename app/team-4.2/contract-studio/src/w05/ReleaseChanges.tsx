// "Bản phát hành này thay đổi gì": văn bản luật mới (nguồn vbpl.vn), quan hệ thay thế / sửa đổi, điều khoản thêm / sửa /
// bỏ, thao tác sửa đổi, kết quả các cổng; bản cập nhật gói: giá trị luật cũ -> mới. Hợp đồng chỉ có con số tổng.
import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { releaseChanges } from "../live/w05";
import type { ReleaseChanges as RC } from "../live/w05";
import { vnd } from "./ui";

const day = (s: string | null | undefined) => (s ? s.slice(0, 10).split("-").reverse().join("/") : "—");
const KIND: Record<string, string> = {
  bootstrap: "Bản khởi tạo", law: "Cập nhật văn bản luật", pack: "Cập nhật giá trị luật trong gói",
  rollback: "Rollback", other: "Khác",
};
const PROV_CLS: Record<string, string> = { added: "text-[#006300]", changed: "text-[#8a5a00]", removed: "text-[#b42318]" };

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h4 className="text-[11px] uppercase tracking-wide text-[#737373] font-semibold mb-1.5">{title}</h4>
      {children}
    </section>
  );
}

export function ReleaseChanges({ releaseId }: { releaseId: string }) {
  const [data, setData] = useState<RC | null>(null);
  const [error, setError] = useState("");
  const [all, setAll] = useState(false);
  useEffect(() => {
    let live = true;
    releaseChanges(releaseId).then((d) => live && setData(d)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [releaseId]);
  if (error) return <div className="text-[12.5px] text-[#b42318]">Không tải được: {error}</div>;
  if (!data) return <div className="text-[12.5px] text-[#737373]">Đang tải…</div>;
  const { law, pack } = data;
  return (
    <div className="space-y-4 text-[12.5px] bg-neutral-50 border border-neutral-200 rounded-xl p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-[13px]">{KIND[data.kind] || data.kind}</span>
        <span className="text-[#737373]">
          {data.parent ? <>so với {data.parent.release_id}</> : "bản đầu tiên"}
          {data.rolled_back_to && <> · quay về nội dung {data.rolled_back_to}</>}
          {data.legal_changed ? " · kho luật đổi" : data.parent ? " · kho luật giữ nguyên" : ""}
        </span>
        {data.contracts_affected !== null && (
          <span className="ml-auto border border-neutral-300 rounded-full px-2 py-0.5 bg-white">
            {data.contracts_affected} hợp đồng chịu ảnh hưởng (chủ hợp đồng được báo)
          </span>
        )}
      </div>

      {law && (
        <>
          <Section title="Văn bản mới">
            <div className="font-medium text-[13px]">{law.title}</div>
            <div className="text-[#525252]">
              {law.doc_type} {law.doc_number}{law.issuer && ` · ${law.issuer}`} · ban hành {day(law.issued_on)} · hiệu lực {day(law.effective_from)}
              {law.eff_status && ` · ${law.eff_status}`}
            </div>
            <div className="mt-1 text-[#525252]">
              Nguồn: <b>{law.source.name}</b>
              {law.source.verified && <span className="text-[#006300]"> · đã kiểm văn bản nguồn</span>}
              {law.source.fetched_at && <> · tải lúc {new Date(law.source.fetched_at).toLocaleString("vi-VN")}</>}
              {law.source.url && (
                <a className="ml-2 inline-flex items-center gap-1 underline" href={law.source.url} target="_blank" rel="noopener noreferrer">
                  Xem trên vbpl.vn <ExternalLink size={11} />
                </a>
              )}
            </div>
          </Section>
          {(law.relations.length > 0 || law.operations.length > 0) && (
            <Section title="Tác động lên văn bản đang có">
              <ul className="space-y-1">
                {law.relations.map((r, i) => (
                  <li key={`r${i}`}><b>{r.label}</b> {r.target_title}{r.evidence && <span className="text-[#737373]"> — “{r.evidence}”</span>}</li>
                ))}
                {law.operations.map((o, i) => (
                  <li key={`o${i}`}>{o.provision} · {o.target_title || o.target_key}: <b>{o.label}</b> từ {day(o.effective_from)}</li>
                ))}
              </ul>
            </Section>
          )}
          <Section title={`Điều khoản trong kho luật: ${law.provisions.added} thêm · ${law.provisions.changed} sửa · ${law.provisions.removed} bỏ`}>
            <ul className="grid grid-cols-2 lg:grid-cols-3 gap-x-4 gap-y-0.5">
              {(all ? law.provisions.items : law.provisions.items.slice(0, 12)).map((p) => (
                <li key={p.provision_id} className="truncate" title={p.provision_id}>
                  <span className={PROV_CLS[p.kind] || ""}>{p.kind_label}</span> {p.label}
                  {p.valid_from && <span className="text-[#737373]"> · từ {day(p.valid_from)}</span>}
                </li>
              ))}
            </ul>
            {law.provisions.items.length > 12 && (
              <button className="mt-1 underline text-[#525252]" onClick={() => setAll((a) => !a)}>
                {all ? "Thu gọn" : `Xem cả ${law.provisions.items.length} mục`}
              </button>
            )}
          </Section>
          {law.gates.length > 0 && (
            <Section title="Các cổng tự động">
              <ul className="space-y-0.5">
                {law.gates.map((g) => (
                  <li key={g.gate}><span className={g.ok ? "text-[#006300]" : "text-[#b42318]"}>{g.ok ? "✓" : "✗"}</span> {g.reason}</li>
                ))}
              </ul>
            </Section>
          )}
        </>
      )}

      {pack && (
        <Section title={`Gói ${pack.pack_id}: ${pack.concept_label}`}>
          <div className="text-[#525252] mb-1.5">
            Giá trị “{pack.law_value}” mới từ {day(pack.effective_from)} theo {pack.source_key}
            {pack.auto && <> · {pack.label || "tự động áp dụng"}</>}
          </div>
          <table className="text-[12.5px] bg-white border border-neutral-200 rounded-lg overflow-hidden">
            <thead><tr className="text-[#737373]"><th className="px-3 py-1 text-left font-normal">Mục</th><th className="px-3 py-1 text-right font-normal">Trước (từ {day(pack.before_from)})</th><th className="px-3 py-1 text-right font-normal">Mới (từ {day(pack.effective_from)})</th></tr></thead>
            <tbody>
              {Object.keys({ ...(pack.values_before || {}), ...(pack.values_after || {}) }).map((k) => (
                <tr key={k} className="border-t border-neutral-100">
                  <td className="px-3 py-1">{k}</td>
                  <td className="px-3 py-1 text-right text-[#737373]">{vnd(pack.values_before?.[k])}</td>
                  <td className="px-3 py-1 text-right font-semibold">{vnd(pack.values_after?.[k])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}

      {data.packs_changed.length > 0 && (
        <Section title="Phiên bản gói luật">
          {data.packs_changed.map((p) => <div key={p.pack_id}>{p.pack_id}: {p.from ?? "—"} → <b>{p.to}</b></div>)}
        </Section>
      )}
      {data.kind === "bootstrap" && <div className="text-[#525252]">Bản phát hành đầu tiên: kho luật và bộ gói ban đầu.</div>}
    </div>
  );
}
