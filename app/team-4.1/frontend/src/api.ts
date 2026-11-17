export type DocumentInfo = {
  doc_id: string; title: string; doc_type: string; model: string | null;
  model_year: number | null; format: string; source_uri: string;
  available: boolean; file_url: string | null;
};
export type Vehicle = { model: string; group: string; aliases: string[]; documents: DocumentInfo[] };
export type Catalog = { vehicles: Vehicle[]; shared_documents: DocumentInfo[]; warnings: string[] };
export type Citation = {
  marker: number; title: string; source_uri: string; quote: string;
  page_start?: number | null; section_path?: string[]; locator?: string | null;
};
export type Figure = {
  label: string; figure_id: string; doc_id: string; callout: string; callout_text: string;
  pdf_page: number | null; section_id: string | null; image_url: string;
};
export type VehicleImage = { image_url: string; context: 'color' | 'exterior' | 'interior'; vehicle: string; caption: string; color_group?: 'basic' | 'advanced' | null; hex?: string | null; surcharge_vnd?: number | null; source_uri: string; cited_ref: string };
export type ChatAnswer = {
  answer: string; behavior: 'answer' | 'clarify' | 'abstain'; citations: Citation[];
  figures: Figure[]; vehicle_images?: VehicleImage[]; locations?: LocationCard[]; needs_user_location?: boolean; user_location_accuracy_m?: number | null;
  request_id: string; prompt_version: string; latency_ms: number;
};
export type UserLocation = { lat: number; lng: number; accuracy_m?: number };
export type LocationKind = 'showroom' | 'workshop' | 'charging' | 'battery_swap';
export type LocationCard = {
  kind: LocationKind; name: string; address: string | null; distance_km: number;
  distance_basis: 'user_location' | 'area' | 'province'; hours?: Record<string, unknown> | null;
  hotline?: string | null; service_hotline?: string | null; charging_status?: string | null;
  maps_url?: string | null; source_url: string; data_as_of: string; ref: string;
};
export type History = { role: 'user' | 'assistant'; content: string };
export type Check = { code: string; severity: 'error' | 'warning' | 'info'; message: string; version_key: string | null };
export type Line = { line_key: string; line_name: string };
export type AdminVehicleSummary = { model: string; group: string; aliases: string[]; lines: Line[]; counts: Record<string, number>; lowest_current_price_vnd: number | null; issues: Record<string, number> };
type SourceFields = { source_locator: string; source_quote: string; from_image: boolean };
export type AdminPrice = SourceFields & { list_price_vnd: number; vat_included: boolean | null; valid_from: string; valid_to: string | null; condition: string; choice_group: string | null; is_current: boolean };
export type AdminVersion = SourceFields & { version_key: string; version_name: string; line_key: string | null; line_name: string | null; prices: AdminPrice[] };
export type AdminColor = SourceFields & { line_key: string | null; color_group: 'basic' | 'advanced'; color_name: string | null; hex: string | null; swatch_uri: string | null; image_uri: string | null; surcharge_vnd: number | null };
export type AdminPromotion = SourceFields & { line_key: string | null; title: string; benefit_type: string; percent: string | null; amount_vnd: number | null; up_to: boolean; eligibility: string; valid_from: string; valid_to: string | null; is_current: boolean };
export type AdminVehicleDetail = { snapshot_id: string; today: string; vehicle: { model: string; group: string; aliases: string[] }; lines: Line[]; versions: AdminVersion[]; specs: Record<string, unknown>[]; warranty_rules: Record<string, unknown>[]; warranty_exclusions: Record<string, unknown>[]; maintenance_items: Record<string, unknown>[]; colors: AdminColor[]; promotions: AdminPromotion[]; vehicle_sections: AdminSection[]; checks: Check[] };
export type AdminSection = SourceFields & { line_key: string | null; section: 'overview' | 'exterior' | 'interior' | 'safety' | 'performance'; seq: number; text: string };

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 120_000);
  try {
    const response = await fetch(`/api/v1${path}`, { ...options, signal: controller.signal });
    const body = await response.json().catch(() => null);
    if (!response.ok) throw new Error(body?.error?.message || body?.detail || `API trả lỗi ${response.status}`);
    if (!body) throw new Error('API không trả dữ liệu JSON. Kiểm tra backend và proxy /api.');
    return body as T;
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw new Error('Yêu cầu quá thời gian chờ. Vui lòng thử lại.');
    throw error instanceof Error ? error : new Error('Không kết nối được backend.');
  } finally { window.clearTimeout(timeout); }
}
export const getCatalog = () => request<Catalog>('/catalog/vehicles');
export const getAdminVehicles = () => request<{ snapshot_id: string; activated_at: string; today: string; vehicles: AdminVehicleSummary[] }>('/admin/vehicles');
export const getAdminVehicle = (model: string) => request<AdminVehicleDetail>(`/admin/vehicles/${encodeURIComponent(model)}`);
// Agent v7 (POST /agent/chat): mẫu xe chỉ lấy từ lời người dùng, nên mẫu chọn ở UI được
// gửi như một lượt hội thoại đầu "Xe của tôi là …" (giống eval), không qua filter.
export function ask(question: string, history: History[], model: string, sessionId: string, userLocation?: UserLocation) {
  const prior = history.slice(-10);
  const turns: History[] = model
    ? [{ role: 'user', content: `Xe của tôi là ${model}.` }, { role: 'assistant', content: `Vâng, tôi sẽ trả lời theo ${model}.` }, ...prior]
    : prior;
  return request<ChatAnswer>('/agent/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
    question, history: turns.map(t => ({ ...t, content: t.content.slice(0, 4000) })), session_id: sessionId,
    ...(userLocation ? { user_location: userLocation } : {}),
  }) });
}
export function safeUrl(value: string | null): string | undefined {
  if (!value) return undefined;
  if (value.startsWith('/api/v1/catalog/documents/') || value.startsWith('/api/v1/figures/image?') || /^\/api\/v1\/vehicle-images\/[0-9a-f]{64}$/.test(value)) return value;
  try { const url = new URL(value); if (['https:', 'http:'].includes(url.protocol)) return url.href; } catch { /* non-web source */ }
  return undefined;
}
