# Hướng dẫn xây trang "Quản lý thông tin xe" (React)

Trang nội bộ để **xem và kiểm tra** dữ liệu nghiệp vụ của từng mẫu xe, có bộ lọc.
Tài liệu này mô tả phạm vi, API cần thêm, cấu trúc trang và cách kiểm thử.

## 1. Phạm vi

| Có làm | Không làm |
|---|---|
| Đọc **bảng nghiệp vụ trong DB** của snapshot đang `active` | Đọc chunk, file PDF/HTML, `documents`, `snapshots.chunks_payload` |
| Danh sách xe + trang chi tiết từng xe | Danh sách tài liệu của xe (đã có ở trang "Khám phá xe") |
| Bộ lọc ở danh sách và ở từng bảng chi tiết | Thêm/sửa/xóa số liệu, nhập bundle, tạo/kích hoạt snapshot |
| Mục "Kiểm tra": cảnh báo dữ liệu thiếu, mâu thuẫn | Thêm thư viện frontend mới (bảng, router, state…) |

Lý do chỉ đọc: số liệu đi vào hệ thống qua `ReviewedBundle` → `fact_batches` → snapshot
(xem [DATA-CONTRACT.md](DATA-CONTRACT.md)). Sửa thẳng vào bảng sẽ làm dòng dữ liệu mất nguồn
và không còn khớp với snapshot mà agent đang dùng.

## 2. Dữ liệu dùng cho trang

Thông tin xe = mọi bảng có liên kết tới mẫu xe, trong snapshot `active`:

| Bảng (migration `0006_agent_tools`) | Liên kết tới xe | Hiển thị ở |
|---|---|---|
| `snapshots.catalog` (JSONB) | `model`, `group`, `aliases` | Danh sách + đầu trang chi tiết |
| `vehicle_versions` | cột `model` | Thẻ "Phiên bản & giá" |
| `prices` | **không có cột `model`**: nối qua `version_key` → `vehicle_versions.model` | Thẻ "Phiên bản & giá" |
| `specs` | cột `model` (+ `version_key` có thể `NULL` = áp dụng cho cả mẫu) | Thẻ "Thông số" |
| `warranty_rules` | cột `model` | Thẻ "Bảo hành" |
| `warranty_exclusions` | cột `model` | Thẻ "Bảo hành" |
| `maintenance_items` | cột `model` | Thẻ "Bảo dưỡng" |
| `colors` (migration `0009`) | cột `model` (+ `version_key` có thể `NULL`) | Mục "Màu". Nguồn vinfastvn không có tên màu: `color_name` để `NULL`, chỉ có `hex`/`swatch_uri` và phụ phí nhóm nâng cao |
| `promotions` (migration `0009`) | cột `model` (+ `version_key` có thể `NULL`) | Mục "Khuyến mại". `valid_to = NULL` = nguồn không ghi hạn kết thúc, có thể là ưu đãi dài hạn; hiện cảnh báo |

**Không đưa vào:** `fee_rules` (phí lăn bánh). Bảng này gắn với `vehicle_class` và `region`,
không gắn với mẫu xe, nên không thuộc "thông tin liên kết đến xe".

**Cột trả về:** giữ các cột nghiệp vụ, cùng `source_locator`, `source_quote` và `from_image`.
Ba cột này nằm trong chính bảng, dùng để người kiểm tra đối chiếu số liệu, không phải nội dung
tài liệu. **Bỏ** `doc_id`, `batch_id` và `row_id` khỏi response; trang không cần các cột này.

Cách xác định "dữ liệu đang dùng" phải giống agent: lấy snapshot `status = 'active'`, rồi lấy
các dòng có `batch_id` thuộc `snapshot_documents` của snapshot đó (giống
`ToolDataStore.dataset`, [tool_data.py](../src/storage/repositories/tool_data.py)). Không đọc
"batch mới nhất", vì batch mới có thể chưa được phát hành.

## 3. Backend

### 3.1 Hàm đọc trong repository

Thêm vào `ToolDataStore` ([tool_data.py](../src/storage/repositories/tool_data.py)).
**Không** gọi lại `dataset()`: hàm đó tải cả `chunks_payload` (nội dung tài liệu), vừa nặng vừa
nằm ngoài phạm vi.

```python
VEHICLE_FACTS = (
    "vehicle_versions", "prices", "specs",
    "warranty_rules", "warranty_exclusions", "maintenance_items",
)

def vehicle_facts(self, snapshot_id: str | None = None) -> dict | None:
    """Bảng nghiệp vụ của một snapshot (mặc định: active). Không đọc chunk/tài liệu."""
    with self.sessions.begin() as session:
        session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        session.execute(select(func.set_config("statement_timeout", "10000", True)))
        s = tm.snapshots.c
        query = select(s.snapshot_id, s.activated_at, s.catalog)
        query = query.where(s.snapshot_id == snapshot_id) if snapshot_id else query.where(s.status == "active")
        snapshot = session.execute(query).mappings().one_or_none()
        if snapshot is None:
            return None
        batches = select(tm.snapshot_documents.c.batch_id).where(
            tm.snapshot_documents.c.snapshot_id == snapshot["snapshot_id"]
        )
        facts = {}
        for kind in VEHICLE_FACTS:
            table = tm.FACT_TABLES[kind]
            facts[kind] = [
                dict(row)
                for row in session.execute(select(table).where(table.c.batch_id.in_(batches))).mappings()
            ]
        return {"snapshot": dict(snapshot), "facts": facts}
```

Lưu ý:
- Đọc bằng một transaction `REPEATABLE READ` để các bảng cùng nhìn một thời điểm.
- `FakeToolRuntime` ([fakes.py](../src/api/fakes.py)) dùng `self.store = self`, nên cần thêm
  `def vehicle_facts(self, snapshot_id=None): return None`. Với `USE_FAKES=1`, trang sẽ hiện
  trạng thái "chưa có snapshot".

### 3.2 Gom dữ liệu và kiểm tra: hàm thuần

Tạo `src/review/vehicle_admin.py`. Hàm không đụng DB, nhận `catalog`, `facts` và `today`,
nên test unit được dễ dàng.

```python
def overview(catalog: list[dict], facts: dict, today: date) -> list[dict]: ...
def detail(model: str, catalog: list[dict], facts: dict, today: date) -> dict | None: ...
def checks(model: str, facts: dict, today: date) -> list[dict]: ...
```

Quy tắc chung:
- Lọc theo mẫu xe bằng giá trị `model` đúng như trong catalog. Không so khớp mờ theo tên,
  để số liệu của xe này không lẫn sang xe khác.
- Giá: lấy tập `version_key` của xe từ `vehicle_versions`, rồi lọc `prices` theo tập đó.
- "Giá đang hiệu lực" = `valid_from <= today` và (`valid_to IS NULL` hoặc `valid_to >= today`).
- Lấy `today` theo giờ Việt Nam ở route, rồi truyền vào hàm; không gọi `date.today()` bên trong.

**Các kiểm tra** (mỗi mục trả về `{code, severity, message, version_key?}`):

| `code` | Mức | Điều kiện |
|---|---|---|
| `missing_versions` / `missing_prices` / `missing_specs` / `missing_warranty` / `missing_maintenance` | warning | Xe không có dòng nào ở bảng tương ứng |
| `version_without_price` | error | Phiên bản không có dòng giá nào |
| `version_without_current_price` | warning | Phiên bản có giá nhưng không có giá đang hiệu lực |
| `price_overlap` | error | ≥ 2 giá cùng hiệu lực hôm nay, trùng `version_key` + `choice_group` + `condition` |
| `vat_unknown` | info | Giá có `vat_included = NULL` |
| `spec_conflict` | error | Cùng `version_key` + `attribute` + `variant` + `test_cycle` nhưng `raw_value` khác nhau |
| `from_image` | info | Dòng đọc từ ảnh (`from_image = true`): cần soát lại bằng mắt |

### 3.3 Route

Tạo `src/api/routes/vehicles.py`, rồi đăng ký trong `create_app()`
([main.py](../src/api/main.py)), cạnh `tools`. Cả router dùng chung `admin_actor`
(header `X-API-Key`, cấu hình qua `ADMIN_API_KEYS`).

```python
router = APIRouter(prefix="/admin/vehicles", dependencies=[Depends(admin_actor)])

@router.get("")
def list_vehicles(svc: Svc, snapshot_id: str | None = None): ...

@router.get("/{model}")
def vehicle(model: str, svc: Svc, snapshot_id: str | None = None): ...
```

- Không có snapshot → `404` với `detail="Chưa có snapshot active"`.
- `model` không có trong `snapshot.catalog` → `404`.
- Bắt `SQLAlchemyError` và trả lỗi chung, không lộ connection string (theo pattern hiện có).

**`GET /api/v1/admin/vehicles`**

```json
{
  "snapshot_id": "tool-snap-…", "activated_at": "2026-11-10T08:00:00Z", "today": "2026-11-16",
  "vehicles": [{
    "model": "VF 5", "group": "SUV", "aliases": ["VF5"],
    "counts": {"vehicle_versions": 2, "prices": 3, "specs": 41, "warranty_rules": 6,
               "warranty_exclusions": 9, "maintenance_items": 18},
    "lowest_current_price_vnd": 458000000,
    "issues": {"error": 0, "warning": 1, "info": 3}
  }]
}
```

**`GET /api/v1/admin/vehicles/{model}`** (client gửi `model` qua `encodeURIComponent`,
vì tên xe có dấu cách và dấu tiếng Việt, ví dụ `Lạc Hồng 900 LX`)

```json
{
  "snapshot_id": "tool-snap-…", "today": "2026-11-16",
  "vehicle": {"model": "VF 5", "group": "SUV", "aliases": ["VF5"]},
  "versions": [{"version_key": "vf5-plus", "version_name": "VF 5 Plus", "aliases": [],
                "source_locator": "…", "source_quote": "…", "from_image": false,
                "prices": [{"list_price_vnd": 458000000, "vat_included": true,
                            "valid_from": "2026-10-01", "valid_to": null, "date_basis": "unspecified",
                            "condition": "", "choice_group": null, "is_current": true,
                            "source_locator": "…", "source_quote": "…", "from_image": false}]}],
  "specs": [], "warranty_rules": [], "warranty_exclusions": [], "maintenance_items": [],
  "checks": [{"code": "vat_unknown", "severity": "info", "message": "…", "version_key": "vf5-plus"}]
}
```

`value_num` là `NUMERIC`, nên FastAPI trả về dạng chuỗi số. Frontend hiển thị `raw_value`
kèm `unit`, không tự tính lại số.

## 4. Frontend

### 4.1 File

| File | Việc |
|---|---|
| `frontend/src/api.ts` | Thêm type `AdminVehicleSummary`, `AdminVehicleDetail`, `Check`; thêm `getAdminVehicles(key)` và `getAdminVehicle(model, key)`. Dùng lại `request()` sẵn có, truyền `headers: {'X-API-Key': key}` |
| `frontend/src/admin-vehicles.tsx` (mới) | Toàn bộ trang: ô nhập key, danh sách, chi tiết |
| `frontend/src/website.tsx` | Thêm `'admin'` vào `Page`. `currentPage()` nhận hash `admin`, nhưng **không** thêm vào `links`: trang ẩn khỏi menu công khai, vào bằng `/#admin` |
| `frontend/src/styles.css` | Chỉ thêm vài class nếu thật cần; ưu tiên dùng lại `catalog-controls`, `filter-tabs`, `comparison-table`, `md-table-wrap`, `document-panel`, `section-heading`, `empty-state`, `subtle-note`, `needs-status`, `secondary-button`, `text-button` |

Không thêm `react-router` hay thư viện bảng; dữ liệu nhỏ (khoảng 23 mẫu xe), `useState` và
`useMemo` là đủ.

### 4.2 Admin key

- Người dùng nhập key vào một ô `type="password"`. Lưu bằng `sessionStorage` trong `try/catch`;
  không đọc được thì chỉ giữ trong state.
- **Không** đưa key vào biến `VITE_*` hay vào code: mọi thứ trong bundle đều công khai.
- API trả `403` → xóa key đã lưu và hiện lại ô nhập.

### 4.3 Bố cục

```
┌ Quản lý thông tin xe ─────────── snapshot tool-snap-…  · kích hoạt 10/11/2026 ┐
│ [Tìm tên/alias…] [Nhóm xe ▾] [Tình trạng ▾] [Sắp xếp ▾]       18/23 mẫu xe     │
│ ┌──────────┬───────┬──────────┬────────┬──────────┬────────┬──────────────┐   │
│ │ Mẫu xe   │ Nhóm  │ Phiên bản│ Giá HL │ Thông số │ BH/BD  │ Kiểm tra     │   │
│ │ VF 5     │ SUV   │ 2        │ 458 tr │ 41       │ 6 / 18 │ ⚠1  ⓘ3       │ → │
│ └──────────┴───────┴──────────┴────────┴──────────┴────────┴──────────────┘   │
└───────────────────────────────────────────────────────────────────────────────┘

Bấm một dòng → khung chi tiết (cùng trang, có nút "Đóng"):
  VF 5 · SUV · alias: VF5
  [Phiên bản & giá] [Thông số] [Bảo hành] [Bảo dưỡng] [Kiểm tra (4)]
  Bộ lọc riêng của thẻ đang mở
  Bảng dữ liệu; mỗi dòng có nút "Nguồn" mở source_locator + source_quote
```

Tải chi tiết khi bấm vào xe (gọi API thứ hai), không tải hết từ đầu.

### 4.4 Bộ lọc

Lọc ở client trên dữ liệu đã tải. Ô tìm kiếm chuẩn hóa giống `name_key` ở backend: chữ
thường, `đ` → `d`, bỏ dấu (`normalize('NFD')` rồi bỏ ký tự dấu), bỏ ký tự không phải chữ/số.
Nhờ vậy gõ `lac hong` hay `vf5` đều khớp.

**Danh sách xe**

| Bộ lọc | Giá trị |
|---|---|
| Tìm kiếm | Khớp `model` hoặc một `alias` |
| Nhóm xe | Tất cả / các `group` có trong catalog (CUV, SEDAN, SUV, MINICAR, E-BUS, MPV, VAN, PICKUP) |
| Tình trạng dữ liệu | Tất cả / Có lỗi / Có cảnh báo / Thiếu giá / Thiếu thông số / Thiếu bảo hành / Thiếu bảo dưỡng / Đủ dữ liệu |
| Sắp xếp | Tên A→Z / Giá hiệu lực thấp nhất / Nhiều lỗi nhất |

**Trong trang chi tiết** (mỗi thẻ một bộ lọc riêng):

| Thẻ | Bộ lọc |
|---|---|
| Phiên bản & giá | Phiên bản; "Chỉ giá đang hiệu lực" (mặc định bật); "Chỉ dòng chưa rõ VAT" |
| Thông số | Phiên bản (gồm "Chung cho mẫu xe" = `version_key` null); tìm theo `attribute`/`raw_value`; "Chỉ dòng đọc từ ảnh" |
| Bảo hành | Tìm theo `component_group`/`alias`/`condition_key`; tách 2 bảng: quy định và loại trừ |
| Bảo dưỡng | `action` (inspect / replace / note); mốc km tối đa; mốc tháng tối đa |
| Kiểm tra | Mức độ (error / warning / info); phiên bản |

Hiện số dòng "đang hiện / tổng" dưới mỗi bảng, và nút "Xóa bộ lọc".

### 4.5 Hiển thị

- Tiền: `Intl.NumberFormat('vi-VN')` + " ₫"; ghi rõ "đã gồm VAT" / "chưa gồm VAT" / "chưa rõ VAT".
- Ngày: `dd/mm/yyyy`; `valid_to = null` → "không thời hạn".
- Giá hết hiệu lực khi bật "xem tất cả": làm mờ dòng và gắn nhãn "hết hiệu lực".
- Thông số: `raw_value` + `unit`; `value_list` nối bằng dấu phẩy.
- Bảo hành: hiển thị theo `limit_logic`, ví dụ "8 năm hoặc 160.000 km, tùy điều kiện nào đến
  trước".
- Dòng `from_image = true`: thêm nhãn "từ ảnh".
- Đủ 4 trạng thái: đang tải / lỗi kèm nút "Thử lại" / rỗng ("Chưa có snapshot active") / có dữ
  liệu. Làm theo pattern của [catalog-view.tsx](../frontend/src/catalog-view.tsx).
- Bảng rộng đặt trong `md-table-wrap` để cuộn ngang trên điện thoại.

## 5. Kiểm thử

**Unit** (không cần DB):
- `tests/unit/test_vehicle_admin.py`: dựng `catalog` + `facts` bằng tay, rồi kiểm:
  - giá chỉ thuộc đúng xe qua `version_key`; hai xe có tên gần giống nhau không lẫn số liệu;
  - `is_current` đúng ở các mốc `valid_from`/`valid_to`;
  - mỗi `code` kiểm tra ở mục 3.2 có ít nhất một ca bật và một ca không bật;
  - `detail()` của model không có trong catalog trả `None`.
- Route: thiếu hoặc sai `X-API-Key` → `403`; `USE_FAKES=1` → `404` "Chưa có snapshot active".

**Integration** (`tests/integration/`): import bundle → tạo snapshot → kích hoạt → gọi
`vehicle_facts()`. Kiểm hai điều: batch chưa nằm trong snapshot active không xuất hiện;
response không có `chunks_payload`. Chạy với `DATABASE_URL` trỏ **kết nối trực tiếp**, không
dùng pooler của Supabase: pooler bỏ qua `search_path`, test sẽ ghi và xóa bảng ở schema
`public`.

**Frontend:** `npm run build` (gồm `tsc`). Kiểm tay ở `npm run dev` → `/#admin`: nhập key sai,
key đúng, từng bộ lọc, màn hình hẹp 375px.

**Trước khi xong** (từ `app/team-4.1`): `ruff check .` và `python -m pytest tests/unit -q`.

## 6. Tiêu chí hoàn thành

- [ ] Hai endpoint `/api/v1/admin/vehicles` và `/api/v1/admin/vehicles/{model}` chạy được và cần admin key.
- [ ] Chỉ đọc 6 bảng nghiệp vụ của snapshot active, cùng `catalog`; không đọc chunk hay tài liệu.
- [ ] Trang `/#admin`: danh sách, chi tiết 5 thẻ, đủ các bộ lọc ở mục 4.4.
- [ ] Không có nút hay endpoint ghi dữ liệu.
- [ ] Unit test và ruff đều qua; `npm run build` qua.
