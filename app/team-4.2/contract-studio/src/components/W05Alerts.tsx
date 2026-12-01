// Dải cảnh báo W05 (luật đổi làm hợp đồng vi phạm / thiếu dữ kiện). Có `contractId`: chỉ cảnh báo của hợp đồng đó
// (đặt trên trang soát hợp đồng); không có: tóm tắt mọi cảnh báo mở (đầu trang W05). Server chưa bật W05 -> ẩn.
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { alertSummary, alerts as fetchAlerts } from "../live/w05";
import type { Alert } from "../live/w05";

// Với User: chỉ đọc cảnh báo của hợp đồng mình, không có liên kết sang trang Admin (/thay-doi-luat).
export function W05Alerts({ contractId, refresh = 0, onOpen, role = "user" }: { contractId?: string; refresh?: number; onOpen?: () => void; role?: "admin" | "user" }) {
  const [list, setList] = useState<Alert[]>([]);
  useEffect(() => {
    let live = true;
    fetchAlerts(contractId).then((l) => live && setList(l)).catch(() => live && setList([]));
    return () => { live = false; };
  }, [contractId, refresh]);
  if (!list.length) return null;
  const urgent = list.some((a) => a.level === "action");
  const cls = urgent ? "bg-red-50 border-red-200 text-red-900" : "bg-amber-50 border-amber-200 text-amber-900";
  const open = onOpen ?? (() => { window.location.href = "/thay-doi-luat"; });
  return (
    <div className={`mx-5 mt-3 border rounded px-3 py-2 text-xs flex items-start gap-2 ${cls}`}>
      <AlertTriangle size={14} className="mt-0.5 shrink-0" />
      <div className="flex-1">
        {contractId ? (
          <ul className="space-y-0.5">{list.map((a) => <li key={a.alert_id}>{a.message}</li>)}</ul>
        ) : (
          <span>Luật mới: {alertSummary(list)}</span>
        )}
      </div>
      {role === "admin" && (
        <button className="underline shrink-0" onClick={open}>{contractId ? "Xem ở trang Thay đổi luật" : "Xem cảnh báo"}</button>
      )}
    </div>
  );
}
