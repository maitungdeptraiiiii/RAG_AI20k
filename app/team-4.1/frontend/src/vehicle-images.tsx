import { useState, type KeyboardEvent } from 'react';
import { safeUrl, type VehicleImage } from './api';

// Ảnh xe gắn theo nguồn được trích. Màu: bộ chọn màu (ảnh lớn + chấm màu) cho từng đời xe;
// ngoại/nội thất: lưới ảnh. Không đặt tên màu (nguồn chỉ có mã hex hoặc ảnh mẫu).
const vnd = (value: number) => `${Math.round(value / 1_000_000).toLocaleString('vi-VN')} triệu`;
const isAdvanced = (image: VehicleImage) => image.color_group === 'advanced';
const groupLabel = (image: VehicleImage) => isAdvanced(image)
  ? `Màu nâng cao${image.surcharge_vnd ? ` · +${vnd(image.surcharge_vnd)}` : ''}`
  : 'Màu cơ bản';

function ColorPicker({ vehicle, colors }: { vehicle: string; colors: VehicleImage[] }) {
  const [index, setIndex] = useState(0);
  const current = colors[index];
  const basic = colors.filter(c => !isAdvanced(c));
  const advanced = colors.filter(isAdvanced);
  const surcharge = advanced.find(c => c.surcharge_vnd)?.surcharge_vnd;
  const groups: [string, string, VehicleImage[]][] = [
    ['basic', `Màu cơ bản (${basic.length})`, basic],
    ['advanced', `Màu nâng cao (${advanced.length})${surcharge ? ` · +${vnd(surcharge)}` : ''}`, advanced],
  ];
  function onKey(event: KeyboardEvent) {
    const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const next = (index + step + colors.length) % colors.length;
    setIndex(next);
    (event.currentTarget.querySelectorAll('button')[next] as HTMLButtonElement | undefined)?.focus();
  }
  return <section className="vimg-picker" aria-label={`Màu sắc ${vehicle}`}>
    <a className="vimg-stage" href={safeUrl(current.image_url)} target="_blank" rel="noreferrer" title="Mở ảnh lớn">
      <span className={`vimg-badge ${isAdvanced(current) ? 'is-advanced' : 'is-basic'}`}>{groupLabel(current)}</span>
      <img src={safeUrl(current.image_url)} alt={`${vehicle}, ${groupLabel(current).toLowerCase()}, màu ${index + 1}`} />
    </a>
    <div className="vimg-status" aria-live="polite">{vehicle} · màu {index + 1}/{colors.length}</div>
    <div className="vimg-swatches" role="group" aria-label="Chọn màu" onKeyDown={onKey}>
      {groups.filter(([, , items]) => items.length).map(([kind, label, items]) => <div className={`vimg-swatch-group is-${kind}`} key={kind}>
        <span className="vimg-group-label">{label}</span>
        <div>{items.map(color => {
          const i = colors.indexOf(color);
          return <button type="button" key={color.image_url} className={`vimg-swatch ${isAdvanced(color) ? 'is-advanced' : ''}`} aria-pressed={i === index}
            aria-label={`${groupLabel(color)}, màu ${i + 1}`} title={groupLabel(color)} onClick={() => setIndex(i)}
            style={color.hex ? { background: color.hex } : undefined}>
            {!color.hex && <img src={safeUrl(color.image_url)} alt="" />}
          </button>;
        })}</div>
      </div>)}
    </div>
  </section>;
}

export function VehicleImages({ images }: { images?: VehicleImage[] }) {
  if (!images?.length) return null;
  // Gom theo xe (đời xe), giữ thứ tự xuất hiện: mỗi xe một khối có tên rõ ràng.
  const byVehicle = new Map<string, VehicleImage[]>();
  for (const image of images) byVehicle.set(image.vehicle, [...(byVehicle.get(image.vehicle) ?? []), image]);
  return <div className="vimg">
    {[...byVehicle].map(([vehicle, items]) => {
      const colors = items.filter(i => i.context === 'color');
      const gallery: [string, VehicleImage[]][] = [
        ['Ngoại thất', items.filter(i => i.context === 'exterior')],
        ['Nội thất', items.filter(i => i.context === 'interior')],
      ];
      return <section className="vimg-vehicle" key={vehicle} aria-label={`Ảnh ${vehicle}`}>
        {!!colors.length && <div>
          <h4 className="vimg-heading">Màu sắc · {vehicle}</h4>
          <ColorPicker vehicle={vehicle} colors={colors} />
        </div>}
        {gallery.filter(([, group]) => group.length).map(([label, group]) => <div key={label}>
          <h4 className="vimg-heading">{label} · {vehicle}</h4>
          <div className="vimg-grid">{group.map(image => <a key={image.image_url} href={safeUrl(image.image_url)} target="_blank" rel="noreferrer" title={`${label} ${vehicle}`}>
            <img src={safeUrl(image.image_url)} alt={`${label} ${vehicle}`} loading="lazy" />
          </a>)}</div>
        </div>)}
        <p className="vimg-note">Ảnh chung của {vehicle} từ trang đại lý, không riêng phiên bản nào; màu thực tế có thể khác.</p>
      </section>;
    })}
  </div>;
}
