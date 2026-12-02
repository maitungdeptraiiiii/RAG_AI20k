// Dải nhỏ trên cùng: tên người đăng nhập, Đăng xuất và (với User) chuông báo luật mới ảnh hưởng hợp đồng của mình.
import { useEffect, useState } from "react";
import { Bell } from "lucide-react";
import { logoutAndLeave } from "../live/auth";
import type { Me } from "../live/auth";
import { alerts as fetchAlerts } from "../live/w05";
import type { Alert } from "../live/w05";

function AlertBell() {
  const [list, setList] = useState<Alert[]>([]);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let live = true;
    const load = () => fetchAlerts().then((l) => live && setList(l)).catch(() => live && setList([]));
    load();
    const t = window.setInterval(load, 60000);
    return () => { live = false; window.clearInterval(t); };
  }, []);
  return (
    <div className="relative">
      <button className="relative p-1 hover:text-stone-900" aria-label={`Thông báo luật mới (${list.length})`} onClick={() => setOpen((o) => !o)}>
        <Bell size={14} />
        {list.length > 0 && <span className="absolute -top-0.5 -right-0.5 min-w-3.5 h-3.5 px-1 rounded-full bg-red-600 text-white text-[9px] leading-[14px] text-center">{list.length}</span>}
      </button>
      {open && (
        <div className="absolute right-0 top-7 z-50 w-80 max-h-80 overflow-auto bg-white border border-stone-200 rounded shadow-lg text-left">
          <div className="px-3 py-2 border-b border-stone-200 font-medium text-stone-800">Luật mới ảnh hưởng hợp đồng của bạn</div>
          {list.length === 0 ? (
            <p className="px-3 py-3 text-stone-500">Chưa có thông báo nào.</p>
          ) : (
            <ul className="divide-y divide-stone-100">
              {list.map((a) => (
                <li key={a.alert_id} className="px-3 py-2">
                  <span className={a.level === "action" ? "text-red-700" : "text-amber-700"}>{a.level === "action" ? "Cần hành động" : "Thiếu dữ kiện"}</span>
                  <p className="text-stone-700">{a.message}</p>
                  <p className="text-[10px] text-stone-400">{a.created_at.slice(0, 16).replace("T", " ")}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export function UserBar({ me }: { me: Me }) {
  return (
    <div className="h-8 px-6 flex items-center justify-end gap-3 text-xs text-stone-600 bg-white border-b border-stone-200">
      {me.role === "user" && <AlertBell />}
      <span title={me.role === "admin" ? "Quản trị viên" : "Người dùng"}>{me.username}</span>
      <span className={`px-1.5 rounded text-[10px] ${me.role === "admin" ? "bg-[#1E3A5F] text-white" : "bg-stone-200 text-stone-700"}`}>{me.role === "admin" ? "Admin" : "User"}</span>
      {me.role === "admin" && <a className="underline hover:text-stone-900" href="/admin">Trang quản trị</a>}
      <button className="underline hover:text-stone-900" onClick={() => logoutAndLeave()}>Đăng xuất</button>
    </div>
  );
}
