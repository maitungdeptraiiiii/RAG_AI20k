// Thanh kịch bản demo: 7 bước (phía luật) tính từ trạng thái server (live/w05 demoSteps), bước kế tiếp nổi bật + gợi ý + nút.
import { Check } from "lucide-react";
import { nextStep } from "../live/w05";
import type { DemoStep } from "../live/w05";
import { card, primary } from "./ui";

export const actionLabel = (s: DemoStep) =>
  s.done || !s.target.action ? "Mở" : s.target.action === "replay" ? "Phát lại NĐ 293 (demo)" : "Nạp 2 văn bản xung đột (demo)";

export function DemoRail({ steps, busy, onGo }: { steps: DemoStep[]; busy: boolean; onGo: (s: DemoStep) => void }) {
  const next = nextStep(steps);
  return (
    <section className={`${card} px-5 py-4`}>
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-[13px] font-semibold">Kịch bản demo</h2>
        <span className="text-[11.5px] text-[#525252]">{steps.filter((s) => s.done).length}/{steps.length} bước đã xong</span>
      </div>
      <ol className="grid grid-cols-9">
        {steps.map((s, i) => {
          const isNext = next?.id === s.id;
          const dot = s.done
            ? "bg-[#0d0d0d] text-white border-[#0d0d0d]"
            : s.skipped
              ? "border-dashed border-neutral-400 text-neutral-400 bg-white"
              : isNext
                ? "border-[#0d0d0d] text-[#0d0d0d] bg-white ring-4 ring-neutral-100"
                : "border-neutral-300 text-neutral-400 bg-white";
          return (
            <li key={s.id}>
              <button onClick={() => onGo(s)} disabled={busy} title={s.hint}
                className="w-full flex flex-col items-center gap-1.5 text-center group disabled:cursor-not-allowed">
                <span className="flex items-center w-full">
                  <span className={`h-px flex-1 ${i === 0 ? "invisible" : "bg-neutral-200"}`} />
                  <span className={`w-7 h-7 rounded-full border flex items-center justify-center text-[12px] ${dot}`}>
                    {s.done ? <Check size={14} /> : s.id}
                  </span>
                  <span className={`h-px flex-1 ${i === steps.length - 1 ? "invisible" : "bg-neutral-200"}`} />
                </span>
                <span className={`text-[11.5px] leading-tight px-1 ${isNext ? "text-[#0d0d0d] font-medium" : "text-[#525252]"} group-hover:text-[#0d0d0d]`}>
                  {s.label}
                  {s.skipped && <span className="block text-neutral-400 font-normal">đã bỏ qua</span>}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
      <div className="mt-4 pt-3 border-t border-neutral-100 flex items-center gap-3 text-[13px]">
        {next ? (
          <>
            <span className="text-[#525252] shrink-0">Bước {next.id} · {next.label}</span>
            <span className="flex-1 min-w-0">{next.hint}</span>
            <button className={`${primary} shrink-0`} disabled={busy} onClick={() => onGo(next)}>{actionLabel(next)}</button>
          </>
        ) : (
          <span className="text-[#006300]">Đã đi hết các bước kịch bản demo.</span>
        )}
      </div>
    </section>
  );
}
