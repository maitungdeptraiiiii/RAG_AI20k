// Dải nhỏ trên cùng: tên người đăng nhập, Đăng xuất và (với User) chuông báo hợp đồng bị luật mới ảnh hưởng.
import { useEffect, useState } from "react";
import { AlertTriangle, Bell } from "lucide-react";
import { logoutAndLeave } from "../live/auth";
import type { Me } from "../live/auth";
import { myImpacts } from "../live/w05";
import type { MyImpact } from "../live/w05";

/** Danh sách hợp đồng bị ảnh hưởng của người đăng nhập, tải lại mỗi phút; lỗi (W05 chưa bật) -> rỗng. */
function useMyImpacts(): MyImpact[] {
  const [list, setList] = useState<MyImpact[]>([]);
  useEffect(() => {
    let live = true;
    const load = () => myImpacts().then((l) => live && setList(l)).catch(() => live && setList([]));
    load();
    const t = window.setInterval(load, 60000);
    return () => { live = false; window.clearInterval(t); };
  }, []);
  return list;
}

const goInbox = () => { window.location.hash = "#anh-huong"; };

function ImpactBell() {
  const list = useMyImpacts();
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      <button className="relative p-1 hover:text-stone-900" aria-label={`Luật mới ảnh hưởng hợp đồng (${list.length})`} onClick={() => setOpen((o) => !o)}>
        <Bell size={14} />
        {list.length > 0 && <span className="absolute -top-0.5 -right-0.5 min-w-3.5 h-3.5 px-1 rounded-full bg-red-600 text-white text-[9px] leading-[14px] text-center">{list.length}</span>}
      </button>
      {open && (
        <div className="absolute right-0 top-7 z-50 w-80 max-h-96 overflow-auto bg-white border border-stone-200 rounded shadow-lg text-left">
          <div className="px-3 py-2 border-b border-stone-200 font-medium text-stone-800">Luật mới ảnh hưởng hợp đồng của bạn</div>
          {list.length === 0 ? (
            <p className="px-3 py-3 text-stone-500">Chưa có hợp đồng nào bị ảnh hưởng.</p>
          ) : (
            <ul className="divide-y divide-stone-100">
              {list.map((it) => (
                <li key={it.item_id} className="px-3 py-2">
                  <div className="font-medium text-stone-800 truncate">{it.filename}</div>
                  <div className={it.state === "action_needed" ? "text-red-700" : it.state === "missing_facts" ? "text-amber-700" : "text-stone-500"}>{it.status_label}</div>
                  <div className="text-stone-600 truncate">{it.concepts.map((c) => c.label).join(" · ")}</div>
                </li>
              ))}
            </ul>
          )}
          <button className="w-full px-3 py-2 border-t border-stone-200 text-[#1E3A5F] hover:bg-stone-50 text-left" onClick={() => { setOpen(false); goInbox(); }}>
            Xem chi tiết →
          </button>
        </div>
      )}
    </div>
  );
}

/** Dải cảnh báo đầu trang Contract Studio của User khi có hợp đồng bị luật mới ảnh hưởng. */
export function ImpactBanner() {
  const list = useMyImpacts();
  if (!list.length) return null;
  const urgent = list.filter((i) => i.state === "action_needed").length;
  return (
    <div className={`px-6 py-2 text-xs flex items-center gap-2 border-b ${urgent ? "bg-red-50 border-red-200 text-red-900" : "bg-amber-50 border-amber-200 text-amber-900"}`}>
      <AlertTriangle size={14} className="shrink-0" />
      <span className="flex-1">
        Luật mới ảnh hưởng {list.length} hợp đồng của bạn{urgent ? `, ${urgent} hợp đồng cần sửa` : ""}.
      </span>
      <button className="underline font-medium" onClick={goInbox}>Xem hợp đồng bị ảnh hưởng</button>
    </div>
  );
}

export function UserBar({ me }: { me: Me }) {
  return (
    <div className="h-8 px-6 flex items-center justify-end gap-3 text-xs text-stone-600 bg-white border-b border-stone-200">
      {me.role === "user" && <ImpactBell />}
      <span title={me.role === "admin" ? "Quản trị viên" : "Người dùng"}>{me.username}</span>
      <span className={`px-1.5 rounded text-[10px] ${me.role === "admin" ? "bg-[#1E3A5F] text-white" : "bg-stone-200 text-stone-700"}`}>{me.role === "admin" ? "Admin" : "User"}</span>
      {me.role === "admin" && <a className="underline hover:text-stone-900" href="/admin">Trang quản trị</a>}
      <button className="underline hover:text-stone-900" onClick={() => logoutAndLeave()}>Đăng xuất</button>
    </div>
  );
}
