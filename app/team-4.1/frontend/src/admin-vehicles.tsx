import { useEffect, useMemo, useRef, useState } from 'react';
import { getAdminVehicle, getAdminVehicles, safeUrl, type AdminColor, type AdminPrice, type AdminPromotion, type AdminVersion, type AdminSection, type AdminVehicleDetail, type AdminVehicleSummary, type Check } from './api';

type Overview = { snapshot_id: string; activated_at: string; today: string; vehicles: AdminVehicleSummary[] };
type Tab = 'prices' | 'colors' | 'promotions' | 'sections' | 'checks' | 'other';
const ALL = '__all__';
const sectionLabel: Record<AdminSection['section'], string> = { exterior: 'Ngoại thất', interior: 'Nội thất', safety: 'An toàn', performance: 'Vận hành', overview: 'Tổng quan' };

// Giống name_key ở backend: chữ thường, đ → d, bỏ dấu, bỏ ký tự không phải chữ/số.
const normalize = (s: string) => s.toLocaleLowerCase().normalize('NFD').replace(/đ/g, 'd').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9]/g, '');
const vnd = (value: number | null) => value === null ? '—' : `${value.toLocaleString('vi-VN')} ₫`;
const day = (value: string | null) => value ? value.split('-').reverse().join('/') : null;
const severityLabel: Record<Check['severity'], string> = { error: '✖ Lỗi', warning: '⚠ Cảnh báo', info: 'ⓘ Ghi chú' };
const benefitLabel: Record<string, string> = { discount_percent: 'Giảm %', discount_vnd: 'Giảm tiền', fee_waiver: 'Miễn thuế/phí', free_service: 'Dịch vụ miễn phí', gift: 'Quà tặng', other: 'Chưa phân loại' };

const STATUS = {
  all: { label: 'Tất cả', test: () => true },
  has_data: { label: 'Có dữ liệu', test: (v: AdminVehicleSummary) => v.counts.vehicle_versions > 0 },
  empty: { label: 'Chưa có dữ liệu', test: (v: AdminVehicleSummary) => v.counts.vehicle_versions === 0 },
  no_price: { label: 'Thiếu giá', test: (v: AdminVehicleSummary) => v.counts.prices === 0 },
  no_color: { label: 'Thiếu màu', test: (v: AdminVehicleSummary) => v.counts.colors === 0 },
  no_promo: { label: 'Thiếu khuyến mại', test: (v: AdminVehicleSummary) => v.counts.promotions === 0 },
  error: { label: 'Có lỗi', test: (v: AdminVehicleSummary) => v.issues.error > 0 },
} as const;
type Status = keyof typeof STATUS;
type Sort = 'name' | 'price' | 'issues';

function Source({ row }: { row: { source_locator: string; source_quote: string; from_image: boolean } }) {
  const url = safeUrl(row.source_locator);
  return <details><summary className="text-button">Nguồn{row.from_image ? ' · từ ảnh' : ''}</summary><small>{row.source_quote}</small>{url && <div><a href={url} target="_blank" rel="noreferrer">Mở trang ↗</a></div>}</details>;
}

function Swatch({ color }: { color: AdminColor }) {
  const style = color.hex ? { background: color.hex } : color.swatch_uri ? { backgroundImage: `url(${safeUrl(color.swatch_uri)})`, backgroundSize: 'cover' } : {};
  return <span className="admin-swatch" style={style} aria-hidden="true" />;
}

function Prices({ data }: { data: AdminVehicleDetail }) {
  const [currentOnly, setCurrentOnly] = useState(true);
  const rows = data.versions.flatMap<{ v: AdminVersion; p: AdminPrice | null }>(v => v.prices.length ? v.prices.filter(p => !currentOnly || p.is_current).map(p => ({ v, p })) : [{ v, p: null }]);
  return <>
    <label className="admin-check"><input type="checkbox" checked={currentOnly} onChange={e => setCurrentOnly(e.target.checked)} /> Chỉ giá đang hiệu lực</label>
    <div className="comparison-table"><table>
      <thead><tr><th>Đời xe</th><th>Phiên bản</th><th>Giá niêm yết</th><th>VAT</th><th>Hiệu lực</th><th>Nguồn</th></tr></thead>
      <tbody>{rows.map(({ v, p }, i) => <tr key={i} className={p && !p.is_current ? 'admin-muted' : undefined}>
        <td>{v.line_name ?? '—'}</td>
        <td><strong>{v.version_name}</strong><br /><small>{v.version_key}</small></td>
        <td>{p ? vnd(p.list_price_vnd) : <span className="admin-bad">Chưa có giá</span>}</td>
        <td>{p ? p.vat_included === null ? 'Chưa rõ' : p.vat_included ? 'Đã gồm' : 'Chưa gồm' : '—'}</td>
        <td>{p ? `${day(p.valid_from)} → ${day(p.valid_to) ?? 'không thời hạn'}${p.is_current ? '' : ' (hết hiệu lực)'}` : '—'}</td>
        <td>{p ? <Source row={p} /> : <Source row={v} />}</td>
      </tr>)}</tbody>
    </table></div>
    {!rows.length && <p className="empty-state">Không có giá phù hợp bộ lọc.</p>}
  </>;
}

function Colors({ colors, lineName }: { colors: AdminColor[]; lineName?: (key: string | null) => string }) {
  if (!colors.length) return <p className="empty-state">Chưa có dữ liệu màu.</p>;
  if (!lineName) return <ColorGroups colors={colors} />;
  return <>{[...new Set(colors.map(c => c.line_key))].map(line => <section key={line ?? ''}><h3>{lineName(line)}</h3><ColorGroups colors={colors.filter(c => c.line_key === line)} /></section>)}</>;
}

function ColorGroups({ colors }: { colors: AdminColor[] }) {
  const groups: [AdminColor['color_group'], string][] = [['basic', 'Màu cơ bản'], ['advanced', 'Màu nâng cao']];
  return <>{groups.map(([group, label]) => {
    const items = colors.filter(c => c.color_group === group);
    if (!items.length) return null;
    const surcharge = items.find(c => c.surcharge_vnd)?.surcharge_vnd ?? null;
    return <section key={group}><h4>{label} ({items.length}){surcharge ? ` · phụ phí ${vnd(surcharge)}` : ''}</h4>
      <div className="admin-colors">{items.map((c, i) => <figure key={i} className="admin-color">
        {c.image_uri && safeUrl(c.image_uri) ? <img src={safeUrl(c.image_uri)} alt={`${label} ${c.hex ?? i + 1}`} loading="lazy" /> : <div className="admin-noimg">Không có ảnh</div>}
        <figcaption><Swatch color={c} /> {c.color_name ?? <span className="admin-dim">{c.hex ?? 'Chưa có tên'}</span>}</figcaption>
        <Source row={c} />
      </figure>)}</div>
    </section>;
  })}</>;
}

function Promotions({ promotions, lineName }: { promotions: AdminPromotion[]; lineName?: (key: string | null) => string }) {
  const [type, setType] = useState('all');
  const types = [...new Set(promotions.map(p => p.benefit_type))];
  const rows = promotions.filter(p => type === 'all' || p.benefit_type === type);
  return <>
    {promotions.some(p => p.valid_to === null) && <p className="needs-status">⚠ Nguồn không ghi hạn kết thúc: có thể là ưu đãi dài hạn. Cần xác nhận với đại lý trước khi báo khách.</p>}
    <div className="filter-tabs">{['all', ...types].map(t => <button key={t} aria-pressed={type === t} onClick={() => setType(t)}>{t === 'all' ? 'Tất cả' : benefitLabel[t] ?? t}</button>)}</div>
    <div className="comparison-table"><table>
      <thead><tr>{lineName && <th>Đời xe</th>}<th>Ưu đãi</th><th>Loại</th><th>Mức</th><th>Đối tượng</th><th>Hiệu lực</th><th>Nguồn</th></tr></thead>
      <tbody>{rows.map((p, i) => <tr key={i}>
        {lineName && <td>{lineName(p.line_key)}</td>}<td>{p.title}</td><td>{benefitLabel[p.benefit_type] ?? p.benefit_type}</td>
        <td>{p.percent !== null ? `${p.up_to ? 'tới ' : ''}${Number(p.percent)}%` : p.amount_vnd !== null ? `${p.up_to ? 'tới ' : ''}${vnd(p.amount_vnd)}` : '—'}</td>
        <td>{p.eligibility || 'Mọi khách hàng'}</td>
        <td>{day(p.valid_from)} → {day(p.valid_to) ?? <span className="admin-warn">không ghi hạn</span>}</td>
        <td><Source row={p} /></td>
      </tr>)}</tbody>
    </table></div>
    {!promotions.length && <p className="empty-state">Chưa có dữ liệu khuyến mại.</p>}
  </>;
}

function Sections({ rows, lineName }: { rows: AdminSection[]; lineName: (key: string | null) => string }) {
  const present = (Object.keys(sectionLabel) as AdminSection['section'][]).filter(k => rows.some(r => r.section === k));
  const [section, setSection] = useState<AdminSection['section'] | undefined>(present[0]);
  const active = section && present.includes(section) ? section : present[0];
  if (!rows.length) return <p className="empty-state">Chưa có mô tả nội/ngoại thất.</p>;
  const lines = [...new Set(rows.map(r => r.line_key))];
  return <>
    <p className="needs-status">Mô tả nguyên văn theo trang đại lý; trang bị có thể khác theo phiên bản.</p>
    <div className="filter-tabs">{present.map(k => <button key={k} aria-pressed={active === k} onClick={() => setSection(k)}>{sectionLabel[k]} ({rows.filter(r => r.section === k).length})</button>)}</div>
    {lines.map(line => <section key={line ?? ''}>{lines.length > 1 && <h3>{lineName(line)}</h3>}
      {rows.filter(r => r.line_key === line && r.section === active).sort((a, b) => a.seq - b.seq).map(r => <div key={r.seq} className="admin-paragraph">
        {r.text.includes(' | ') ? <div className="comparison-table"><table><tbody>{r.text.split('\n').map((row, i) => <tr key={i}>{row.split(' | ').map((cell, j) => i === 0 ? <th key={j}>{cell}</th> : <td key={j}>{cell}</td>)}</tr>)}</tbody></table></div> : <p>{r.text}</p>}
        <Source row={r} />
      </div>)}
    </section>)}
  </>;
}

function Checks({ checks }: { checks: Check[] }) {
  const [severity, setSeverity] = useState<'all' | Check['severity']>('all');
  const rows = checks.filter(c => severity === 'all' || c.severity === severity);
  return <>
    <div className="filter-tabs">{(['all', 'error', 'warning', 'info'] as const).map(s => <button key={s} aria-pressed={severity === s} onClick={() => setSeverity(s)}>{s === 'all' ? `Tất cả (${checks.length})` : `${severityLabel[s]} (${checks.filter(c => c.severity === s).length})`}</button>)}</div>
    <ul className="admin-checks">{rows.map((c, i) => <li key={i} className={`admin-${c.severity}`}><strong>{severityLabel[c.severity]}</strong> {c.message}{c.version_key ? ` · ${c.version_key}` : ''}</li>)}</ul>
    {!rows.length && <p className="empty-state">Không có mục nào.</p>}
  </>;
}

function Other({ data }: { data: AdminVehicleDetail }) {
  const groups: [string, Record<string, unknown>[]][] = [['Thông số', data.specs], ['Quy định bảo hành', data.warranty_rules], ['Loại trừ bảo hành', data.warranty_exclusions], ['Bảo dưỡng', data.maintenance_items]];
  return <>{groups.map(([label, rows]) => <section key={label}><h3>{label} ({rows.length})</h3>
    {rows.length ? <div className="comparison-table"><table><tbody>{rows.map((row, i) => <tr key={i}>{Object.entries(row).map(([k, v]) => <td key={k}><strong>{k}</strong>: {v === null || v === undefined ? '—' : String(v)}</td>)}</tr>)}</tbody></table></div> : <p className="subtle-note">Chưa có dữ liệu.</p>}
  </section>)}</>;
}

function Detail({ data: full, onClose }: { data: AdminVehicleDetail; onClose: () => void }) {
  const [tab, setTab] = useState<Tab>('prices');
  const [line, setLine] = useState(ALL);
  // Lọc theo đời xe; dòng không gắn đời (line_key null) áp dụng cho mọi đời nên luôn giữ.
  const keep = (row: { line_key: string | null }) => line === ALL || row.line_key === null || row.line_key === line;
  const data = { ...full, versions: full.versions.filter(keep), colors: full.colors.filter(keep), promotions: full.promotions.filter(keep), vehicle_sections: full.vehicle_sections.filter(keep) };
  const lineName = (key: string | null) => full.lines.find(l => l.line_key === key)?.line_name ?? 'Chung cho mọi đời';
  const multi = full.lines.length > 1 && line === ALL;
  const errors = data.checks.filter(c => c.severity !== 'info').length;
  const tabs: [Tab, string][] = [['prices', `Phiên bản & giá (${data.versions.length})`], ['colors', `Màu (${data.colors.length})`], ['promotions', `Khuyến mại (${data.promotions.length})`], ['sections', `Nội/ngoại thất (${data.vehicle_sections.length})`], ['checks', `Kiểm tra (${errors})`], ['other', 'Thông số / bảo hành / bảo dưỡng']];
  return <section className="document-panel" aria-label={`Chi tiết ${data.vehicle.model}`}>
    <div className="section-heading"><div><h2>{data.vehicle.model} · {data.vehicle.group}</h2>{data.vehicle.aliases.length > 0 && <small>Tên khác: {data.vehicle.aliases.join(', ')}</small>}</div><button className="secondary-button" onClick={onClose}>Đóng</button></div>
    {full.lines.length > 1 && <div className="catalog-controls"><label>Đời xe<select value={line} onChange={e => setLine(e.target.value)}><option value={ALL}>Tất cả đời ({full.lines.length})</option>{full.lines.map(l => <option key={l.line_key} value={l.line_key}>{l.line_name}</option>)}</select></label></div>}
    <div className="filter-tabs" role="tablist">{tabs.map(([id, label]) => <button key={id} role="tab" aria-pressed={tab === id} aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>)}</div>
    {tab === 'prices' && <Prices data={data} />}
    {tab === 'colors' && <Colors colors={data.colors} lineName={multi ? lineName : undefined} />}
    {tab === 'promotions' && <Promotions promotions={data.promotions} lineName={multi ? lineName : undefined} />}
    {tab === 'sections' && <Sections rows={data.vehicle_sections} lineName={lineName} />}
    {tab === 'checks' && <Checks checks={data.checks} />}
    {tab === 'other' && <Other data={data} />}
  </section>;
}

export function AdminVehicles() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState('');
  const [group, setGroup] = useState('all');
  const [status, setStatus] = useState<Status>('all');
  const [sort, setSort] = useState<Sort>('name');
  const [selected, setSelected] = useState<AdminVehicleDetail | null>(null);
  const [detailError, setDetailError] = useState('');
  const latest = useRef('');
  const detailRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    setError(''); setData(null);
    getAdminVehicles().then(value => { if (active) setData(value); }).catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [attempt]);

  // Bấm nhanh nhiều xe: chỉ nhận kết quả của lần bấm cuối.
  function open(model: string) {
    latest.current = model; setDetailError('');
    getAdminVehicle(model)
      .then(value => { if (latest.current === model) { setSelected(value); window.setTimeout(() => detailRef.current?.scrollIntoView({ behavior: 'smooth' }), 0); } })
      .catch(reason => { if (latest.current === model) { setSelected(null); setDetailError(`${model}: ${reason.message}`); } });
  }

  const vehicles = useMemo(() => {
    const q = normalize(query);
    const rows = (data?.vehicles ?? []).filter(v => (group === 'all' || v.group === group) && STATUS[status].test(v) && normalize(`${v.model} ${v.aliases.join(' ')}`).includes(q));
    const price = (v: AdminVehicleSummary) => v.lowest_current_price_vnd ?? Number.MAX_SAFE_INTEGER;
    return [...rows].sort((a, b) => sort === 'price' ? price(a) - price(b) : sort === 'issues' ? (b.issues.error - a.issues.error) || (b.issues.warning - a.issues.warning) : a.model.localeCompare(b.model, 'vi'));
  }, [data, query, group, status, sort]);

  if (error) return <section className="inner-page"><h1>Quản lý thông tin xe</h1><p className="empty-state" role="alert">{error}</p><button className="secondary-button" onClick={() => setAttempt(attempt + 1)}>Thử lại</button></section>;
  if (!data) return <section className="inner-page"><p className="empty-state" role="status">Đang tải dữ liệu snapshot…</p></section>;

  const groups = [...new Set(data.vehicles.map(v => v.group))].sort();
  const filtered = query || group !== 'all' || status !== 'all';
  return <section className="inner-page">
    <span className="eyebrow">SNAPSHOT {data.snapshot_id} · KÍCH HOẠT {data.activated_at ? new Date(data.activated_at).toLocaleString('vi-VN') : '—'}</span>
    <h1>Quản lý thông tin xe</h1>
    <p className="subtle-note">Chỉ đọc bảng dữ liệu trong snapshot đang dùng. Không gồm tài liệu.</p>
    <div className="catalog-controls">
      <label>Tìm tên/alias<input value={query} onChange={e => setQuery(e.target.value)} placeholder="vd. vf5, lac hong…" /></label>
      <label>Nhóm xe<select value={group} onChange={e => setGroup(e.target.value)}><option value="all">Tất cả nhóm</option>{groups.map(g => <option key={g}>{g}</option>)}</select></label>
      <label>Tình trạng dữ liệu<select value={status} onChange={e => setStatus(e.target.value as Status)}>{Object.entries(STATUS).map(([id, s]) => <option key={id} value={id}>{s.label}</option>)}</select></label>
      <label>Sắp xếp<select value={sort} onChange={e => setSort(e.target.value as Sort)}><option value="name">Tên A→Z</option><option value="price">Giá thấp nhất</option><option value="issues">Nhiều lỗi/cảnh báo nhất</option></select></label>
    </div>
    <p className="subtle-note">{vehicles.length}/{data.vehicles.length} mẫu xe{filtered && <> · <button className="text-button" onClick={() => { setQuery(''); setGroup('all'); setStatus('all'); }}>Xóa bộ lọc</button></>}</p>
    <div className="comparison-table"><table>
      <thead><tr><th>Mẫu xe</th><th>Nhóm</th><th>Đời xe</th><th>Phiên bản</th><th>Giá thấp nhất</th><th>Màu</th><th>Khuyến mại</th><th>Kiểm tra</th></tr></thead>
      <tbody>{vehicles.map(v => <tr key={v.model} className={selected?.vehicle.model === v.model ? 'admin-selected' : undefined}>
        <td><button className="text-button" onClick={() => open(v.model)}><strong>{v.model}</strong></button>{v.aliases.length > 0 && <><br /><small>{v.aliases.join(', ')}</small></>}</td>
        <td>{v.group}</td><td>{v.lines.length ? v.lines.map(l => l.line_name).join(', ') : <span className="admin-dim">—</span>}</td><td>{v.counts.vehicle_versions || <span className="admin-dim">0</span>}</td>
        <td>{vnd(v.lowest_current_price_vnd)}</td>
        <td>{v.counts.colors || <span className="admin-dim">0</span>}</td><td>{v.counts.promotions || <span className="admin-dim">0</span>}</td>
        <td><span className={v.issues.error ? 'admin-bad' : undefined}>✖ {v.issues.error}</span> · <span className={v.issues.warning ? 'admin-warn' : undefined}>⚠ {v.issues.warning}</span> · ⓘ {v.issues.info}</td>
      </tr>)}</tbody>
    </table></div>
    {!vehicles.length && <p className="empty-state">Không có xe phù hợp với bộ lọc.</p>}
    {detailError && <p className="needs-status" role="alert">{detailError}</p>}
    <div ref={detailRef}>{selected && <Detail key={selected.vehicle.model} data={selected} onClose={() => { latest.current = ''; setSelected(null); }} />}</div>
  </section>;
}
