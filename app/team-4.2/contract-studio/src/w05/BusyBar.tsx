// Dải "đang chạy" dưới header: việc server đang làm, thời gian thường gặp, số giây đã chạy (bước duyệt có thể ~3 phút).
import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { BUSY_HINT } from "../live/w05";

export type Busy = { label: string; started: number } | null;

export function BusyBar({ busy }: { busy: Busy }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!busy) return;
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [busy]);
  if (!busy) return null;
  const hint = BUSY_HINT[busy.label] ?? { doing: "Đang xử lý", typical: "" };
  const sec = Math.max(0, Math.round((now - busy.started) / 1000));
  return (
    <div className="border-b border-neutral-200 bg-white">
      <div className="max-w-[1360px] mx-auto px-6 py-2 flex items-center gap-2 text-[12.5px] text-[#525252]">
        <Loader2 size={14} className="animate-spin text-[#0d0d0d]" />
        <span className="text-[#0d0d0d]">{hint.doing}</span>
        {hint.typical && <span>· thường {hint.typical}</span>}
        <span className="ml-auto tabular-nums">{sec} s</span>
      </div>
    </div>
  );
}
