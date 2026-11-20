import { useEffect, useState } from 'react';
import { ArrowRight, CarFront, FileText } from 'lucide-react';
import { getCatalog, safeUrl, type Catalog, type DocumentInfo } from './api';

const labels: Record<string, string> = { manual: 'Hướng dẫn sử dụng', spec_sheet: 'Brochure', warranty_policy: 'Bảo hành', sales_policy: 'Chính sách bán hàng' };

function Documents({ documents }: { documents: DocumentInfo[] }) {
  if (!documents.length) return <p className="subtle-note">Chưa có tài liệu liên kết với mẫu xe này.</p>;
  return <ul className="document-list">{documents.map(doc => <li key={doc.doc_id}>
    <FileText size={17} /><div><strong>{doc.title}</strong><small>{labels[doc.doc_type] || doc.doc_type} · {doc.format.toUpperCase()}{doc.model_year ? ` · ${doc.model_year}` : ''} · {doc.available ? 'Có file local' : 'Chưa có file local'}</small><div className="document-links">{safeUrl(doc.file_url) && <a href={safeUrl(doc.file_url)} target="_blank" rel="noreferrer">Mở tài liệu</a>}{safeUrl(doc.source_uri) && <a href={safeUrl(doc.source_uri)} target="_blank" rel="noreferrer">Nguồn gốc ↗</a>}</div></div>
  </li>)}</ul>;
}

export function CatalogView({ compare, onConsult }: { compare: boolean; onConsult: (model: string) => void }) {
  const [data, setData] = useState<Catalog | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [group, setGroup] = useState('all');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [detail, setDetail] = useState('');
  useEffect(() => {
    let active = true;
    setError(''); setData(null);
    getCatalog().then(value => { if (active) setData(value); }).catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [attempt]);
  if (error) return <div className="empty-state" role="alert"><h2>Chưa tải được danh mục xe</h2><p>{error}</p><p>Kiểm tra FastAPI đang chạy ở cổng 8000.</p><button className="secondary-button" onClick={() => setAttempt(attempt + 1)}>Thử lại</button></div>;
  if (!data) return <p role="status" className="empty-state">Đang tải danh mục từ backend…</p>;
  const groups = [...new Set(data.vehicles.map(vehicle => vehicle.group))];
  const filtered = data.vehicles.filter(vehicle => (group === 'all' || vehicle.group === group) && [vehicle.model, ...vehicle.aliases].some(name => name.toLowerCase().includes(query.toLowerCase())));
  const vehicle = data.vehicles.find(item => item.model === detail);
  return <>
    <div className="catalog-controls"><label>Tìm xe<input value={query} onChange={event => setQuery(event.target.value)} placeholder="Tên xe hoặc tên viết tắt…" /></label><label>Nhóm xe<select value={group} onChange={event => setGroup(event.target.value)}><option value="all">Tất cả nhóm</option>{groups.map(value => <option key={value}>{value}</option>)}</select></label></div>
    <p className="subtle-note">{filtered.length}/{data.vehicles.length} mẫu trong danh mục · Không xác nhận xe đang bán hoặc còn hàng.</p>
    {compare && <p className="needs-status">Chọn tối đa 3 xe. Hiện so sánh nhóm xe và độ phủ tài liệu; giá và thông số kỹ thuật chưa được kết nối với dữ liệu đã duyệt.</p>}
    <div className="vehicle-grid">{filtered.map(item => <article className="vehicle-card" key={item.model}><div className="vehicle-placeholder"><CarFront size={57} strokeWidth={1} /><span>{item.group}</span></div><h2>{item.model}</h2><p>{item.documents.filter(doc => doc.available).length}/{item.documents.length} tài liệu có file local</p><small>Giá và thông số: chưa có dữ liệu được kết nối</small><div className="vehicle-buttons"><button className="secondary-button" onClick={() => setDetail(item.model)}>Xem tài liệu</button>{compare ? <label className="compare-check"><input type="checkbox" checked={selected.includes(item.model)} disabled={selected.length >= 3 && !selected.includes(item.model)} onChange={event => setSelected(event.target.checked ? [...selected, item.model] : selected.filter(model => model !== item.model))} /> So sánh</label> : <button className="text-button" onClick={() => onConsult(item.model)}>Hỏi về xe <ArrowRight size={14} /></button>}</div></article>)}</div>
    {!filtered.length && <p className="empty-state">Không có xe phù hợp với bộ lọc.</p>}
    {compare && selected.length > 0 && <div className="comparison-table"><table><caption>So sánh dữ liệu hiện có</caption><thead><tr><th>Tiêu chí</th>{selected.map(model => <th key={model}>{model}<button className="text-button" onClick={() => setSelected(selected.filter(value => value !== model))}>Bỏ chọn</button></th>)}</tr></thead><tbody>{['group', 'manual', 'spec_sheet', 'warranty_policy', 'price'].map(kind => <tr key={kind}><th>{kind === 'group' ? 'Nhóm xe' : kind === 'price' ? 'Giá / thông số' : labels[kind]}</th>{selected.map(model => { const item = data.vehicles.find(v => v.model === model)!; return <td key={model}>{kind === 'group' ? item.group : kind === 'price' ? 'Chưa kết nối' : `${item.documents.filter(doc => doc.doc_type === kind && doc.available).length} file local`}</td>; })}</tr>)}</tbody></table></div>}
    {vehicle && <section className="document-panel"><div className="section-heading"><h2>Tài liệu · {vehicle.model}</h2><button className="secondary-button" onClick={() => setDetail('')}>Đóng</button></div><Documents documents={vehicle.documents} /><button className="primary-button" onClick={() => onConsult(vehicle.model)}>Hỏi trợ lý về {vehicle.model} <ArrowRight size={16} /></button></section>}
    <details className="document-panel"><summary>Tài liệu chung / chưa ánh xạ mẫu xe ({data.shared_documents.length})</summary><p className="subtle-note">Chính sách có thể áp dụng nhiều xe. Tài liệu chưa ánh xạ không được tự gán cho xe cụ thể.</p><Documents documents={data.shared_documents} /></details>
    {data.warnings.map(warning => <p className="subtle-note" key={warning}>{warning}</p>)}
  </>;
}
