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
export type ChatAnswer = {
  answer: string; behavior: 'answer' | 'clarify' | 'abstain'; citations: Citation[];
  figures: Figure[]; request_id: string; prompt_version: string; latency_ms: number;
};
export type History = { role: 'user' | 'assistant'; content: string };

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
// Agent v7 (POST /agent/chat): mẫu xe chỉ lấy từ lời người dùng, nên mẫu chọn ở UI được
// gửi như một lượt hội thoại đầu "Xe của tôi là …" (giống eval), không qua filter.
export function ask(question: string, history: History[], model: string, sessionId: string) {
  const prior = history.slice(-10);
  const turns: History[] = model
    ? [{ role: 'user', content: `Xe của tôi là ${model}.` }, { role: 'assistant', content: `Vâng, tôi sẽ trả lời theo ${model}.` }, ...prior]
    : prior;
  return request<ChatAnswer>('/agent/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
    question, history: turns.map(t => ({ ...t, content: t.content.slice(0, 4000) })), session_id: sessionId,
  }) });
}
export function safeUrl(value: string | null): string | undefined {
  if (!value) return undefined;
  if (value.startsWith('/api/v1/catalog/documents/') || value.startsWith('/api/v1/figures/image?')) return value;
  try { const url = new URL(value); if (['https:', 'http:'].includes(url.protocol)) return url.href; } catch { /* non-web source */ }
  return undefined;
}
