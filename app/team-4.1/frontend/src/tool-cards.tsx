import { safeUrl, type ToolOutput, type ToolSourceRef } from './api';

// Thẻ dựng từ kết quả tool do code tính (tool_outputs), không parse từ chữ của LLM: phí lăn bánh.
// So sánh xe và trả góp để LLM viết trong câu trả lời (không có thẻ riêng). Dòng có `ref` gắn link nguồn tra trong map `sources` của chính output.
type Row = Record<string, any>;
const FEE_LABEL: Record<string, string> = {
  registration_tax: 'Lệ phí trước bạ', plate_fee: 'Phí biển số', road_maintenance_fee_1y: 'Phí bảo trì đường bộ (1 năm)',
  compulsory_insurance_1y: 'Bảo hiểm TNDS bắt buộc (1 năm)', inspection_fee: 'Giá dịch vụ đăng kiểm (cấp giấy, tem)',
  inspection_certificate_fee: 'Lệ phí giấy chứng nhận kiểm định', vat: 'Thuế VAT',
};
// Decimal từ backend có thể về dạng chuỗi
const num = (v: unknown) => typeof v === 'number' ? v : typeof v === 'string' && v.trim() !== '' && !Number.isNaN(Number(v)) ? Number(v) : null;
const fmt = (v: unknown) => { const n = num(v); return n == null ? '—' : n.toLocaleString('vi-VN', { maximumFractionDigits: 2 }); };
const money = (v: unknown) => num(v) == null ? '—' : `${fmt(v)} đ`;

function Source({ refId, sources }: { refId?: string | null; sources?: Record<string, ToolSourceRef> }) {
  const source = refId ? sources?.[refId] : undefined;
  const href = safeUrl(source?.source_uri ?? null);
  if (!source || !href) return null;
  return <a className="tool-source" href={href} target="_blank" rel="noreferrer" title={source.title}>nguồn ↗</a>;
}

function Card({ title, output, children }: { title: string; output: ToolOutput; children: React.ReactNode }) {
  const assumptions: string[] = output.result.assumptions ?? [];
  return <section className="tool-card"><h3>{title}</h3>{children}
    {assumptions.length > 0 && <p className="tool-muted">Giả định: {assumptions.join(' · ')}</p>}
    {output.warnings.map(warning => <p className="tool-muted" key={warning}>⚠ {warning}</p>)}
  </section>;
}

function vehicleName(vehicle: Row) {
  return [vehicle.line_name || vehicle.model, vehicle.version_name].filter(Boolean).join(' · ');
}

export function OnRoadCostTable({ output }: { output: ToolOutput }) {
  const result = output.result; const vehicle: Row = result.vehicle ?? {}; const items: Row[] = result.items ?? [];
  const notIncluded: string[] = result.not_included ?? [];
  return <Card title={`Chi phí lăn bánh · ${vehicleName(vehicle)}${result.province ? ` · ${result.province}` : ''}`} output={output}>
    <div className="md-table-wrap"><table className="md-table"><tbody>
      <tr><th>Giá xe niêm yết</th><td>{money(vehicle.list_price_vnd)} <Source refId={vehicle.price_ref} sources={output.sources} /></td></tr>
      {num(vehicle.color_surcharge_vnd) ? <tr><th>Phụ phí màu</th><td>{money(vehicle.color_surcharge_vnd)} <Source refId={vehicle.color_surcharge_ref} sources={output.sources} /></td></tr> : null}
      {items.map(item => <tr key={item.fee_type}><th>{FEE_LABEL[item.fee_type] ?? item.fee_type}</th><td>{money(item.amount_vnd)} <Source refId={item.ref} sources={output.sources} /></td></tr>)}
      {notIncluded.map(fee => <tr key={fee} className="tool-missing"><th>{FEE_LABEL[fee] ?? fee}</th><td>Chưa có nguồn, chưa tính</td></tr>)}
      <tr className="tool-total"><th>{result.complete ? 'Tổng' : 'Tổng đã biết'}</th><td>{money(result.total_known_vnd)}</td></tr>
    </tbody></table></div>
  </Card>;
}

export function ToolCards({ outputs }: { outputs?: ToolOutput[] }) {
  const cards = (outputs ?? []).map(output => {
    const key = output.call_id;
    if (output.tool === 'estimate_on_road_cost') return <OnRoadCostTable key={key} output={output} />;
    return null;
  }).filter(Boolean);
  return cards.length ? <div className="tool-cards">{cards}</div> : null;
}
