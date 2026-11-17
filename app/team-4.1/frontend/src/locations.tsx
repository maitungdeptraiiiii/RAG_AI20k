import { useState } from 'react';
import { Clock, MapPin, Navigation, Phone } from 'lucide-react';
import { safeUrl, type LocationCard, type LocationKind, type UserLocation } from './api';

// Thẻ địa điểm (showroom, xưởng, trạm sạc, đổi pin) do find_location trả, và nút chia sẻ vị trí
// khi tool cần "gần tôi". Vị trí chỉ gửi kèm lượt hỏi lại, không lưu.
const KIND_LABEL: Record<LocationKind, string> = { showroom: 'Showroom', workshop: 'Xưởng dịch vụ', charging: 'Trạm sạc', battery_swap: 'Trạm đổi pin' };
const HOURS_LABEL: Record<string, string> = { sales: 'Bán hàng', service: 'Dịch vụ' };
const STATUS_LABEL: Record<string, string> = { ACTIVE: 'Đang hoạt động', BUSY: 'Đang bận', INACTIVE: 'Ngừng hoạt động', OUTOFSERVICE: 'Hỏng', UNAVAILABLE: 'Không khả dụng' };
const km = (value: number) => `${value.toLocaleString('vi-VN', { maximumFractionDigits: 1 })} km`;

function hoursText(hours: LocationCard['hours']) {
  if (!hours) return '';
  return Object.entries(hours).flatMap(([key, value]) => {
    const slot = value as { open?: unknown; close?: unknown } | null;
    if (!slot || typeof slot !== 'object' || typeof slot.open !== 'string' || typeof slot.close !== 'string') return [];
    return [`${HOURS_LABEL[key] ?? key} ${slot.open}–${slot.close}`];
  }).join(' · ');
}
const telHref = (phone: string) => { const digits = phone.replace(/[^\d+]/g, ''); return digits.length >= 8 ? `tel:${digits}` : undefined; };

function Card({ item }: { item: LocationCard }) {
  const hours = hoursText(item.hours);
  const phones = [...new Set([item.hotline, item.service_hotline].filter((p): p is string => !!p))];
  const maps = item.maps_url?.startsWith('https://www.google.com/maps/') ? safeUrl(item.maps_url) : undefined;
  const status = item.charging_status;
  return <article className="loc-card">
    <header><strong>{item.name}</strong><span className="loc-distance" title="Đường chim bay">{km(item.distance_km)}</span></header>
    {item.address && <p className="loc-line"><MapPin size={14} />{item.address}</p>}
    {hours && <p className="loc-line"><Clock size={14} />{hours}</p>}
    {phones.map(phone => { const href = telHref(phone); return <p className="loc-line" key={phone}><Phone size={14} />{href ? <a href={href}>{phone}</a> : phone}</p>; })}
    <footer>
      {status && <span className={`loc-status ${status === 'ACTIVE' ? 'is-ok' : status === 'BUSY' ? 'is-busy' : 'is-off'}`}>{STATUS_LABEL[status] ?? status}</span>}
      {maps && <a className="loc-directions" href={maps} target="_blank" rel="noreferrer"><Navigation size={14} /> Chỉ đường</a>}
    </footer>
  </article>;
}

export function LocationCards({ locations, accuracyM }: { locations?: LocationCard[]; accuracyM?: number }) {
  if (!locations?.length) return null;
  const byKind = new Map<LocationKind, LocationCard[]>();
  for (const item of locations) byKind.set(item.kind, [...(byKind.get(item.kind) ?? []), item]);
  const basis = locations[0].distance_basis;
  const asOf = new Date(locations[0].data_as_of).toLocaleDateString('vi-VN');
  return <div className="loc">
    {[...byKind].map(([kind, items]) => <section key={kind}>
      <h4 className="vimg-heading">{KIND_LABEL[kind]} ({items.length})</h4>
      <div className="loc-grid">{items.map(item => <Card item={item} key={item.ref} />)}</div>
    </section>)}
    {basis === 'user_location' && accuracyM != null && accuracyM > 1000 && <p className="loc-warn">Trình duyệt chỉ xác định vị trí trong khoảng {km(accuracyM / 1000)} (máy không có GPS thường định vị theo mạng), nên kết quả có thể lệch khu vực. Hãy nhập khu vực, vd. "Gia Lâm, Hà Nội", để tìm chính xác hơn.</p>}
    <p className="vimg-note">Khoảng cách theo đường chim bay, {basis === 'user_location' ? `tính từ vị trí bạn chia sẻ${accuracyM != null ? ` (sai số ~${km(accuracyM / 1000)})` : ''}` : 'ước lượng từ khu vực bạn nêu'}. Dữ liệu ngày {asOf}; nên gọi trước khi đến.</p>
  </div>;
}

function currentPosition(): Promise<UserLocation> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) { reject(new Error('Trình duyệt không hỗ trợ định vị.')); return; }
    navigator.geolocation.getCurrentPosition(
      position => resolve({ lat: position.coords.latitude, lng: position.coords.longitude, accuracy_m: position.coords.accuracy }),
      error => reject(new Error(error.code === error.PERMISSION_DENIED ? 'Bạn chưa cho phép truy cập vị trí. Hãy nhập khu vực, vd. "Cầu Giấy, Hà Nội".' : 'Không lấy được vị trí. Hãy thử lại hoặc nhập khu vực.')),
      // Chính xác nhất có thể, không dùng vị trí cũ; máy không GPS vẫn chỉ định vị theo mạng
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 },
    );
  });
}

export function ShareLocation({ onLocation, disabled }: { onLocation: (location: UserLocation) => void; disabled?: boolean }) {
  const [state, setState] = useState<{ busy: boolean; error: string }>({ busy: false, error: '' });
  async function share() {
    setState({ busy: true, error: '' });
    try { onLocation(await currentPosition()); setState({ busy: false, error: '' }); }
    catch (reason) { setState({ busy: false, error: reason instanceof Error ? reason.message : 'Không lấy được vị trí.' }); }
  }
  return <div className="loc-share">
    <button type="button" onClick={share} disabled={disabled || state.busy}><Navigation size={15} /> {state.busy ? 'Đang lấy vị trí…' : 'Dùng vị trí hiện tại'}</button>
    <small>{state.error || 'Vị trí chỉ dùng cho lượt tìm này, không lưu lại.'}</small>
  </div>;
}
