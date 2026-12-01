// Phiên đăng nhập phía giao diện: ai đang đăng nhập, đăng xuất, khóa localStorage theo người dùng.
export type Me = { username: string; role: "admin" | "user" };

/** Người đang đăng nhập; `null` khi chưa đăng nhập (401). Lỗi khác (mạng, 5xx) được ném lên, không coi là "chưa đăng nhập". */
export async function fetchMe(): Promise<Me | null> {
  const response = await fetch("/api/auth/me");
  if (response.status === 401) return null;
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const data = await response.json();
  return { username: data.username, role: data.role };
}

export async function logout(): Promise<void> {
  await fetch("/api/auth/logout", { method: "POST" });
}

/** Khóa localStorage riêng từng người dùng, để hai tài khoản dùng chung trình duyệt không thấy dữ liệu của nhau. */
export function storageKey(base: string, username: string): string {
  return `${base}:${username}`;
}

/** Địa chỉ trang đăng nhập, quay lại đúng trang đang mở sau khi đăng nhập. */
export function loginUrl(pathname: string, search: string): string {
  return "/login?next=" + encodeURIComponent(pathname + search);
}

export function goToLogin(): void {
  window.location.assign(loginUrl(window.location.pathname, window.location.search));
}

export async function logoutAndLeave(): Promise<void> {
  try {
    await logout();
  } finally {
    window.location.assign("/login");
  }
}
