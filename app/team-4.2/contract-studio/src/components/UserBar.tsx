// Dải nhỏ trên cùng: tên người đăng nhập và nút Đăng xuất (dùng cho trang Contract Studio).
import { logoutAndLeave } from "../live/auth";
import type { Me } from "../live/auth";

export function UserBar({ me }: { me: Me }) {
  return (
    <div className="h-8 px-6 flex items-center justify-end gap-3 text-xs text-stone-600 bg-white border-b border-stone-200">
      <span title={me.role === "admin" ? "Quản trị viên" : "Người dùng"}>{me.username}</span>
      <button className="underline hover:text-stone-900" onClick={() => logoutAndLeave()}>Đăng xuất</button>
    </div>
  );
}
