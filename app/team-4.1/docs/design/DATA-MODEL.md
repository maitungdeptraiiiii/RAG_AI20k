# Mô hình dữ liệu đích

[Kiến trúc](../ARCHITECTURE.md) · [Data contract v1](../DATA-CONTRACT.md) · [Agent & tools](AGENT-TOOLS.md) · [Review & cập nhật](REVIEW-AND-UPDATES.md) · [Vận hành](OPERATIONS.md) · [ERD Mermaid](DIAGRAMS.md#6-thiết-kế-database)

**Status:** `Proposed` · Ngày: 2026-11-09

**Hiện trạng nhánh tool:** migration `0006_agent_tools` đã thêm 14 bảng cho facts, batch,
snapshot, review và trace. [Sơ đồ trách nhiệm và vòng đời thực tế](../AGENT-TOOLS-IMPLEMENTATION.md#5-database-và-vòng-đời-dữ-liệu)
giải thích cách dùng bảng typed cùng payload chunk đóng băng; phần dưới vẫn là mô hình đích tuần 5.

Mô tả toàn bộ dữ liệu của hệ thống lúc cuối tuần 5. Các bảng tuần 1 giữ nguyên như [DATA-CONTRACT §3.4](../DATA-CONTRACT.md); tài liệu này mô tả phần mở rộng và cách các bảng ghép với nhau. Nguồn sự thật cuối cùng vẫn là code trong `src/domain/` và migration.

---

## 1. Tổng quan

```text
                        ┌──────────────┐
                        │  snapshots   │ đúng 1 bản is_active
                        └──────┬───────┘
                               │ 1-n
                      ┌────────▼──────────┐
                      │snapshot_documents │ (snapshot_id, doc_id)
                      └────────┬──────────┘
                               │ n-1
┌──────────┐  1-n   ┌──────────▼──────────┐   1-n   ┌─────────┐ 1-n ┌──────────────────┐
│  assets  │◄───────│      documents      │────────►│ chunks  │────►│ chunk_embeddings │
└──────────┘        │ doc_id = 1 phiên bản│         └─────────┘     └──────────────────┘
                    │ doc_family nhóm các │
                    │ phiên bản           │──1-n──► bảng có cấu trúc (mỗi dòng có doc_id)
                    └──────────┬──────────┘          vehicle_versions · prices · specs · warranty_* ·
                               │                     maintenance_items · locations
                      ┌────────▼──────────┐          (chờ nguồn: fee_rules)
                      │  source_checks    │ theo source_uri
                      └───────────────────┘

review_items 1-n review_revisions · review_items 1-n audit_log · traces (độc lập, tham chiếu snapshot_id)
alerts (độc lập)
```

Nguyên tắc:

1. **Mọi dữ liệu nghiệp vụ gắn với một `doc_id`.** Dòng giá, quy tắc bảo hành hay địa điểm đều trỏ về tài liệu nguồn đã ingest. Không có số liệu nào "trôi nổi" không truy được nguồn.
2. **Không sửa tại chỗ dữ liệu nguồn.** Phiên bản mới là `doc_id` mới. Dữ liệu cũ chỉ bị ẩn khỏi truy vấn khi không còn thuộc snapshot active.
3. **Không lưu thứ suy ra được, nhưng lưu mọi thứ nguồn ghi rõ.** "Bản hiện hành" và `effective_until` của tài liệu được tính lúc truy vấn. Ngày hết hiệu lực mà chính văn bản ghi (vd. "áp dụng đến hết 19/12/2026") là dữ kiện nguồn, được lưu trên dòng (§4).
4. **Chỉ nguồn chính thức.** Bảng có cấu trúc và chunk chỉ lấy từ kênh của hãng hoặc văn bản nhà nước. Không dùng trang đại lý / trang phân phối (vd. vinfastvn.vn).

---

## 2. Định danh

Bổ sung cho [DATA-CONTRACT §2](../DATA-CONTRACT.md):

| ID | Định dạng | Ví dụ | Ghi chú |
|---|---|---|---|
| `doc_family` | `<model>-<doc_type>-<lang>` hoặc `<scope>-<doc_type>` | `vf9-brochure-vi`, `vn-locations` | Khóa logic qua các **bản sửa của cùng một văn bản** (brochure tái bản, sổ bảo hành v1.5 → v1.6). Hai thông báo giá của hai tháng là hai văn bản khác nhau, hai family khác nhau; hiệu lực giữa chúng xử lý ở mức dòng (§4) |
| `doc_id` | `<doc_family>-<version_slug>` | `vf9-brochure-vi-2026`, `vn-locations-2529` (theo `generation` của CDN) | Mỗi phiên bản một ID. Tài liệu đã có giữ ID trong manifest; `doc_family` backfill = `doc_id` rồi gộp tay khi có bản thứ hai |
| `asset_id` | `<doc_id>#img-<page>-<n>` | `vinfast-theon-2021-manual-vi#img-034-01` | Ảnh trích từ tài liệu |
| `row_id` (bảng có cấu trúc) | `<doc_id>#<table>#<seq:05d>` | `vf9-brochure-vi-2026#specs#00001` | Tất định → citation dòng bảng ổn định |
| `review_id` | `rv-<YYYYMMDD>-<6 hex>` | `rv-20261120-a1b2c3` | Hiển thị cho người dùng ("yêu cầu #…") |
| Citation dòng bảng | `table:<table>/<row_id>` | `table:specs/vf9-brochure-vi-2026#specs#00001` | Dùng trong `Citation.chunk_id` khi bằng chứng là dòng bảng |

---

## 3. Bảng nguồn

### 3.1 `documents` — mở rộng

```sql
alter table documents
  add column doc_family     text,          -- null → backfill = doc_id
  add column source_tier    text not null default 'official'
      check (source_tier in ('official', 'synthetic', 'generated')),
  add column content_origin text not null default 'source'
      check (content_origin in ('source', 'generated', 'approved_generated')),
  add column quality_status text not null default 'pending'
      check (quality_status in ('pending', 'passed', 'failed', 'needs_review')),
  add column quality_report jsonb not null default '{}',
  add column supersedes     text references documents(doc_id),  -- chỉ để hiển thị diff
  add column ingested_at    timestamptz not null default now();
create index on documents (doc_family, effective_date);
```

| Cột | Ý nghĩa |
|---|---|
| `source_tier` | `official`: kênh của hãng (vinfastauto.com, CDN `static-cms-prod.vinfastauto.com`, locator) / văn bản nhà nước. `synthetic`: dữ liệu cài lỗi để test, không bao giờ vào snapshot dùng cho người dùng. `generated`: nội dung hệ thống sinh. Không có tầng "nguồn phụ": nguồn không chính thức không được ingest |
| `content_origin` | Phân biệt nguồn với nội dung LLM sinh; mô tả ảnh là `generated` dù nằm trong tài liệu `source` (đặt ở cấp chunk, §3.2) |
| `quality_status` | Chỉ `passed` mới được đưa vào snapshot |
| `quality_report` | Kết quả validate: số trang rỗng, lỗi đơn vị, PII đã mask (đếm, không lưu giá trị), cảnh báo near-duplicate |
| `effective_date` | Đã có. `null` = nguồn không ghi; tài liệu `null` coi như hiệu lực từ `retrieved_at` khi chọn bản hiện hành, và câu trả lời phải nói "không rõ ngày hiệu lực" |

### 3.2 `chunks` — mở rộng

```sql
alter table chunks
  add column content_origin text not null default 'source',
  add column chunk_kind     text not null default 'text'
      check (chunk_kind in ('text', 'table_summary', 'table_rows', 'image_caption')),
  add column asset_id       text references assets(asset_id),
  add column table_ref      text;      -- tên bảng có cấu trúc khi chunk_kind = table_*
```

- `table_summary`: một chunk mô tả bảng (tên bảng, cột, đơn vị, ngày hiệu lực) để `search_docs` tìm thấy bảng.
- `table_rows`: nhóm ≤20 dòng, **lặp lại header** ở mỗi chunk, giữ đơn vị và chú thích.
- `image_caption`: mô tả ảnh do LLM sinh, `content_origin = 'generated'`, trỏ `asset_id`.

### 3.3 `assets`

```sql
create table assets (
  asset_id      text primary key,
  doc_id        text not null references documents(doc_id) on delete cascade,
  page          int,
  kind          text not null check (kind in ('warning_light', 'diagram', 'infographic', 'photo')),
  storage_path  text not null,          -- data/team-4.1/raw/assets/<asset_id>.png (gitignore)
  checksum_sha256 char(64) not null,
  caption_model text,                   -- model sinh mô tả
  caption_status text not null default 'generated'
      check (caption_status in ('generated', 'approved', 'rejected'))
);
```

### 3.4 `chunk_embeddings`

Không đổi. Đổi embedding model = thêm dòng với `embedding_model` khác, không ghi đè.

---

## 4. Bảng có cấu trúc

Mỗi bảng chỉ lấy dữ liệu từ nguồn `official` (nguyên tắc 4). Bảng chưa có nguồn vẫn được thiết kế để tool có chỗ đọc, nhưng chỉ tạo migration khi đã thu thập được nguồn (quy tắc CLAUDE.md). Cột cụ thể của bảng giá và bảo hành chốt khi parse văn bản thật; DDL dưới đây là khung.

| Bảng | Nguồn | Manifest | Trạng thái |
|---|---|---|---|
| `locations` | CDN locator VinFast (`scripts/scrape_locators.py`), bản `locators-2529`, 70.116 điểm toàn quốc; lọc Hà Nội + TP.HCM | — | Có dữ liệu |
| `vehicle_versions`, `prices` | Thông báo "Chính sách Giá bán các dòng xe VinFast" hằng tháng (PDF trên vinfastauto.com) | `sales_policies.yaml` + khoảng hiệu lực đã duyệt trong `sales_policy_validity_review.yaml` | Đã có PDF (tháng 01, 02, 05, 07, 09/2026), chưa trích bảng |
| `specs` | Brochure thông số chính thức (PDF) | `brochures.yaml` | Đã có PDF cho VF 2, 3, 5, 6, 7, 8, 9, MPV 7; chưa trích bảng |
| `warranty_rules`, `warranty_exclusions` | Sổ bảo hành từng mẫu (PDF) + trang chính sách bảo hành vinfastauto.com | `warranty_books.yaml` | Đã có 17 sổ ô tô; chưa trích bảng |
| `maintenance_items` | Trang "Dịch vụ bảo dưỡng ô tô" vinfastauto.com, mỗi mẫu một bảng lịch | `raw/vinfast-*-maintenance-vi.md` | Đã có (Herio Green, Lạc Hồng 900 LX, VF e34, VF MPV 7, Fadil, LUX A/SA, President, …); chưa trích bảng |
| `fee_rules` (lệ phí trước bạ, biển số, phí đường bộ, bảo hiểm TNDS, đăng kiểm) | Văn bản nhà nước (nghị định, thông tư) | — | **Chờ nguồn** |

Cột chung cho mọi bảng dưới đây (không lặp lại trong từng DDL):

```sql
  row_id          text primary key,                         -- §2
  doc_id          text not null references documents(doc_id) on delete cascade,
  source_locator  text not null,   -- "trang 3, bảng giá, dòng 2" | "brochure trang 12" | "locator entity 28703"
  from_image      boolean not null default false  -- giá trị đọc từ ảnh / infographic, không có trong phần chữ
```

Dòng `from_image = true` chỉ được ghi sau khi Admin duyệt `review_items(kind=asset_caption)`; bảng không chứa dữ liệu chưa duyệt, nên không cần cột `verified`.

**Hiệu lực:** mặc định hiệu lực của một dòng là hiệu lực của tài liệu chứa nó (§6). Riêng `prices` có hiệu lực **trên từng dòng** vì một thông báo giá có nhiều khoảng áp dụng theo mục và theo mẫu xe, ghi rõ ngày kết thúc, và có khoảng tính theo ngày đặt cọc thay vì ngày xuất hóa đơn (xem `sales_policy_validity_review.yaml`). Gắn mỗi khoảng vào tài liệu sẽ làm mất các thông tin này.

### 4.1 `vehicle_versions`

Phiên bản xe định danh theo **tên trong thông báo giá**. Nếu nguồn ghi đời xe thì giữ trong `version_name`; chỉ thêm cột `model_year` khi nhiều nguồn cùng dùng.

```sql
create table vehicle_versions (
  <cột chung>,
  version_key  text not null,       -- slug từ tên nguồn, ổn định qua các thông báo, vd. 'vf9-eco'
  model        text not null,       -- trùng `model` trong vehicles.yaml, vd. 'VF 9'
  version_name text not null,       -- giữ nguyên chữ của nguồn
  unique (doc_id, version_key)
);
```

Hai sản phẩm khác nhau dùng chung tên mẫu (vd. brochure `vf8-brochure-vi-2026` và `vf8-new-brochure-vi-2026`) phải có `version_key` khác nhau. Không ghép được tên phiên bản giữa thông báo giá và brochure → `review_items(kind=data_conflict)`, không đoán.

### 4.2 `prices`

```sql
create table prices (
  <cột chung>,
  version_key     text not null,
  list_price_vnd  bigint not null check (list_price_vnd > 0),
  vat_included    boolean,          -- từ ghi chú của văn bản; null nếu không ghi
  valid_from      date not null,    -- từ khoảng hiệu lực đã duyệt của mục chứa dòng
  valid_to        date,             -- null = văn bản ghi "đến khi có thông báo mới" / không ghi
  date_basis      text not null     -- ngày dùng để xét hiệu lực, chép từ file validity, không đoán
      check (date_basis in ('invoice_date', 'deposit_date', 'booking_date', 'purchase_date',
                            'unspecified')),
  condition       text not null default '',  -- điều kiện kèm khoảng, chữ của nguồn
  notes           text[] not null default '{}'
);
create index on prices (version_key, valid_from);
```

- `valid_from` / `valid_to` / `date_basis` lấy từ `sales_policy_validity_review.yaml`, chỉ những khoảng có `review_status = reviewed`. Thông báo chưa duyệt xong hiệu lực thì không trích vào `prices`.
- Ánh xạ từ file validity: `end_condition = fixed_date` → `valid_to` theo ngày ghi; `until_further_notice` / `unspecified` → `valid_to` null; `source_date_malformed` → không trích, tạo `review_items(kind=data_conflict)`. Khảo sát ngày 2026-11-09: 264 khoảng trong 30 văn bản; `date_basis` có 134 `unspecified`, 87 `invoice_date`, 23 `deposit_date`, 14 `purchase_date`, 6 `booking_date`.
- `date_basis = unspecified` nghĩa là văn bản không nói tính theo ngày nào; câu trả lời phải nói rõ điều đó thay vì mặc định là ngày xuất hóa đơn.
- Khuyến mãi, ưu đãi (miễn trước bạ, giảm %, sạc miễn phí…) nằm trong thông báo "Chính sách thúc đẩy bán hàng", không lưu vào `prices` hay `fee_rules`. Chúng là văn bản, lưu thành chunk để `search_docs` trích dẫn.

**Chọn giá tại ngày `as_of`** (cài một lần trong `storage/repositories/current.py`):

1. Lấy các dòng của `version_key` thuộc tài liệu trong snapshot active, với `valid_from ≤ as_of` và (`valid_to` null hoặc `valid_to ≥ as_of`).
2. Trong các dòng có `valid_to` null, chỉ giữ dòng có `valid_from` lớn nhất (thông báo mới thay thông báo cũ không ghi ngày kết thúc).
3. Còn một dòng → giá đó. Còn nhiều dòng **cùng giá** → một giá, trích mọi nguồn. Còn nhiều dòng **khác giá** → không chọn: trả tất cả kèm khoảng và điều kiện (thường là trường hợp "khách đặt cọc trong khoảng X được chọn chính sách lúc đặt cọc").

### 4.3 `specs`

Dạng dài vì mỗi mẫu có bộ thuộc tính khác nhau và mỗi giá trị cần đơn vị riêng. Thông số có hai cấp:

- **Cấp mẫu** (`version_key` null): áp dụng mọi phiên bản, vd. kích thước, động cơ, sạc, túi khí, ADAS.
- **Cấp phiên bản**: khác nhau giữa phiên bản, vd. quãng đường, mâm, trọng lượng.

```sql
create table specs (
  <cột chung>,
  model       text not null,
  version_key text,                -- null = áp dụng mọi phiên bản của mẫu
  attribute   text not null,       -- khóa chuẩn, vd. range_km, length_mm, wheelbase_mm,
                                   -- max_power_kw, max_torque_nm, battery_kwh, airbags, adas
  test_cycle  text,                -- chu trình đo quãng đường nếu nguồn ghi (NEDC, WLTP, …)
  variant     text,                -- biến thể trong phiên bản, vd. '6_seats' / '7_seats'
  value_num   numeric,
  value_list  text[],              -- thuộc tính dạng danh sách: adas, safety, drive_modes
  value_text  text,
  unit        text,                -- đơn vị chuẩn sau quy đổi
  raw_value   text not null,       -- giữ nguyên chuỗi gốc để đối chiếu
  check (num_nonnulls(value_num, value_list, value_text) = 1)
);
```

Danh sách `attribute` hợp lệ và đơn vị chuẩn khai báo **một chỗ** trong `src/domain/structured.py`, mở rộng dần theo brochure thật.

### 4.4 Mâu thuẫn giữa các dòng

Quy tắc chung cho mọi bảng có cấu trúc:

- **Khóa so sánh:** (`model`, `version_key`, thuộc tính / `fee_type` / `component_group`, `variant`) và khoảng hiệu lực giao nhau.
- **Cùng khóa, khác giá trị**, giữa hai tài liệu cùng hiện hành hoặc trong cùng một tài liệu: dữ liệu vẫn được lưu đúng như nguồn ghi (là dữ kiện nguồn).
  - Lúc build snapshot, kiểm tra tạo `review_items(kind=data_conflict, type=value_conflict)` để Admin biết.
  - Lúc truy vấn, tool phát hiện lại bằng chính quy tắc này và trả `status = "conflict"` kèm cả hai giá trị và nguồn, không chọn và không dùng để tính ([AGENT-TOOLS §4.1](AGENT-TOOLS.md#41-hợp-đồng-chung)).
- Không có thứ tự ưu tiên ngầm giữa các nguồn chính thức (vd. "thông báo giá thắng brochure"). Admin xử lý conflict bằng cách loại một tài liệu khỏi snapshot hoặc ingest văn bản đính chính.
- Ngoại lệ duy nhất là §4.2 bước 3: nhiều giá hợp lệ do chính văn bản cho phép chọn thì không phải conflict.

### 4.5 `fee_rules` — chờ nguồn

Mọi khoản thuế phí nhà nước nằm chung một bảng, phân biệt bằng `fee_type`; khoản áp dụng toàn quốc có `region = '*'`. Cần văn bản nhà nước cho từng khoản trước khi tạo migration.

```sql
create table fee_rules (
  <cột chung>,
  fee_type   text not null check (fee_type in (
               'registration_tax',          -- lệ phí trước bạ
               'plate_fee',                 -- lệ phí cấp biển số
               'road_maintenance_fee_1y',   -- phí sử dụng đường bộ 1 năm
               'compulsory_insurance_1y',   -- bảo hiểm TNDS bắt buộc 1 năm
               'inspection_fee')),          -- phí đăng kiểm
  region     text not null,      -- mã tỉnh hoặc nhóm khu vực theo văn bản; '*' = toàn quốc
  vehicle_class text not null,   -- loại xe theo cách văn bản phân loại (số chỗ, xe điện, …)
  calc       text not null check (calc in ('rate_of_price', 'fixed_vnd')),
  rate       numeric,
  amount_vnd bigint,
  valid_from date,
  valid_to   date,               -- ưu đãi lệ phí trước bạ cho xe điện có thời hạn trong văn bản
  condition  text not null default ''
);
```

Không hardcode mức thuế phí trong code. Khi chưa có `fee_rules`, `estimate_on_road_cost` chỉ trả giá xe và danh sách khoản chưa gồm ([AGENT-TOOLS §4.4](AGENT-TOOLS.md#44-estimate_on_road_cost)).

### 4.6 `warranty_rules`, `warranty_exclusions`, `component_aliases`

Nguồn: sổ bảo hành từng mẫu (`warranty_books.yaml`), mỗi sổ là một `doc_family` theo mẫu, phiên bản theo mã sổ (vd. `SVC69000164AA v1.5`). Nhóm linh kiện, thời hạn và điều khoản loại trừ chốt theo cấu trúc sổ khi trích.

```sql
create table warranty_rules (
  <cột chung>,
  model           text not null,
  component_group text not null,   -- theo cách sổ chia nhóm
  max_months      int,
  max_km          int,
  limit_logic     text not null default 'whichever_first'
      check (limit_logic in ('whichever_first', 'months_only', 'km_only')),
  clause_ref      text not null,
  clause_text     text not null    -- trích nguyên văn, ≤600 ký tự
);

create table warranty_exclusions (
  <cột chung>,
  model           text not null,
  component_group text,            -- null = áp dụng mọi nhóm
  condition_key   text not null,
  clause_ref      text not null,
  clause_text     text not null
);

create table component_aliases (     -- cách gọi của người dùng → component_group
  alias           text primary key,
  component_group text not null
);
```

`component_aliases` do team soạn sau khi có danh sách nhóm linh kiện thật từ các sổ; commit trong `data/team-4.1/reference/component_aliases.csv`.

### 4.7 `maintenance_items`

Nguồn là bảng lịch trên trang bảo dưỡng: hàng là hạng mục, cột là mốc "15.000 km / 1 năm", "30.000 km / 2 năm"… (điều kiện nào đến trước), ô là ký hiệu `O` (kiểm tra, điều chỉnh, vệ sinh, thay nếu cần) hoặc `●` (thay thế). Lưu một dòng cho mỗi ô có ký hiệu, giữ đúng hình dạng nguồn thay vì suy ra chu kỳ.

```sql
create table maintenance_items (
  <cột chung>,
  model         text not null,
  item          text not null,     -- chữ của nguồn, vd. 'Lọc gió điều hòa'
  milestone_km  int,               -- mốc của cột; null với hạng mục chỉ ghi theo thời gian
  milestone_months int,
  action        text not null check (action in ('inspect', 'replace', 'note')),
  raw_value     text not null,     -- 'O' | '●' | chữ của ô, vd. 'Thay thế sau mỗi 2 năm'
  check (milestone_km is not null or milestone_months is not null or action = 'note')
);
create index on maintenance_items (model, milestone_km);
```

Ô có chữ tự do (vd. "Dầu phanh: thay thế sau mỗi 2 năm") lưu `action = 'note'` và trả nguyên văn kèm citation; tool không tự quy đổi thành mốc.

### 4.8 `locations`

Khớp với output của `scripts/scrape_locators.py`. Mỗi lần tải locator là một tài liệu `vn-locations-<generation>` (vd. `vn-locations-2529`).

```sql
create table locations (
  <cột chung>,
  entity_id        text not null,   -- id điểm trong nguồn
  kind             text not null check (kind in ('showroom', 'workshop', 'charging', 'battery_swap')),
  vehicle_segment  text not null check (vehicle_segment in
                     ('car', 'escooter', 'car_partner', 'bus', 'gsm', 'battery_swap')),
  name             text not null,
  address          text not null,
  city             text not null check (city in ('hanoi', 'hcmc')),  -- slug theo script
  match_basis      text not null,   -- căn cứ suy ra thành phố: 'id+geo', 'geo_over_id', 'id_only', …
  needs_review     boolean not null default false,
  lat              double precision,
  lng              double precision,
  hotline          text,
  open_time_sales  text, close_time_sales text,       -- chỉ ~1.200 điểm (showroom/xưởng) có
  open_time_service text, close_time_service text,
  access_type      text,            -- trạm sạc: 'Public' | 'Restricted'
  parking_fee      boolean,         -- trạm sạc: có thu phí gửi xe
  charging_status  text,            -- ACTIVE | BUSY | INACTIVE | UNAVAILABLE | OUTOFSERVICE — tại retrieved_at
  unique (doc_id, entity_id, kind, vehicle_segment)
);
create index on locations (kind, vehicle_segment, city);
```

Ánh xạ từ nguồn (mã `multiple_type` → `kind` + `vehicle_segment`), theo `GROUPS` trong script:

| Mã | Tên trong nguồn | `kind` | `vehicle_segment` |
|---|---|---|---|
| 2471 | Showroom Ô tô | showroom | car |
| 2472 | Showroom Xe máy điện | showroom | escooter |
| 2473 | Xưởng dịch vụ Ô tô | workshop | car |
| 2474 | (xưởng xe máy điện) | workshop | escooter |
| 2479 | Xưởng dịch vụ Ô tô - Đối Tác | workshop | car_partner |
| 2480 | (xưởng xe buýt) | workshop | bus |
| 2481 | Xưởng dịch vụ GSM | workshop | gsm |
| 2444 | Trạm sạc ô tô điện | charging | car |
| 2445 | Trạm sạc xe máy điện | charging | escooter |
| 5841 | Tủ đổi pin | battery_swap | battery_swap |

Ghi chú từ dữ liệu `locators-2529`:

- 1.024 điểm có nhiều mã (vd. showroom + xưởng cùng địa chỉ) → một dòng cho mỗi (`kind`, `vehicle_segment`), cùng `entity_id`.
- Phạm vi hiện tại chỉ Hà Nội và TP.HCM: showroom 331, xưởng 424, trạm sạc 6.519, tủ đổi pin 10.733 điểm.
- **Không có** số cổng sạc hay công suất trong nguồn; không được trả lời các thông tin này.
- `charging_status` là trạng thái lúc tải. Câu trả lời chỉ được nói "trạng thái ghi nhận lúc <retrieved_at>", không được nói "đang trống / đang hoạt động".
- Các trường nội bộ của nguồn (`store_type`, `store_model`, `dong_son`, `party_id`, `incident_data_attributes`, …) không nạp vì chưa rõ nghĩa và không có tool dùng.

---

## 5. Pipeline ingestion đích

```text
nguồn (manifest | upload | scraper | source watch)
  │
  ▼
fetch ─► parse ─► validate ─► dedup ─► mask PII ─► units ─► chunk + extract tables ─► store ─► (snapshot ứng viên)
```

| Bước | Module | Đầu ra | Khi lỗi |
|---|---|---|---|
| fetch | `fetchers/http.py` [Có] | file trong `raw/`, checksum | Dừng, không vượt chặn (robots, 403) |
| parse | `parsers/{pdf,markdown,html,table,image}.py` | `ParsedDocument` + bảng thô + ảnh | `quality_status=failed`, ghi lý do |
| validate | `validate.py` [Có] + mở rộng | `quality_report` | Lỗi cứng → `failed`; nghi vấn → `needs_review` |
| dedup | `dedup.py` | exact: dừng với `duplicate` [Có]; near: đánh dấu | Near-duplicate → `review_items(kind=data_conflict)` |
| mask PII | `pii.py` | text đã thay token | Không bao giờ để PII qua bước này |
| units | `units.py` | giá trị quy đổi + `raw_value` | Đơn vị không nhận ra → `needs_review` |
| chunk / extract | `chunkers/` + `tables/` | `chunks`, dòng bảng có cấu trúc | — |
| store | `PostgresDocumentStore.write` [Có] | 1 transaction cho document + chunks + rows + assets | Rollback toàn bộ tài liệu |

**Kiểm tra validate cho bảng:**

- Header nhận diện được và khớp danh sách cột mong đợi của loại bảng.
- Mọi ô số parse được theo locale Việt Nam (`1.500.000` = một triệu rưỡi; `1,5` = một phẩy năm). Ô mơ hồ (`1.500` không rõ đơn vị nghìn) → `needs_review`.
- Đơn vị có mặt hoặc suy ra được từ header.
- Bảng có dòng tổng → kiểm tra tổng; lệch → `needs_review`. Ghi nhớ: tổng khớp không chứng minh nguồn đúng.
- Giá trị nằm ngoài khoảng hợp lý khai báo cho `attribute` trong `structured.py` → `needs_review`, không tự sửa. Khoảng được đặt khi thêm thuộc tính, dựa trên dữ liệu thật đã thu.

**Mask PII:**

| Loại | Nhận diện | Token |
|---|---|---|
| VIN | 17 ký tự `[A-HJ-NPR-Z0-9]` | `<VIN_n>` |
| Biển số | mẫu biển số VN (`30A-123.45`, `51K12345`, …) | `<PLATE_n>` |
| Số điện thoại | `(\+84|0)[35789]\d{8}` có/không dấu cách, chấm | `<PHONE_n>` |
| Email | regex email | `<EMAIL_n>` |
| CCCD | 12 chữ số đứng riêng | `<ID_n>` |

Đếm số lượng mask vào `quality_report`; không lưu giá trị gốc ở đâu trong luồng ingestion.

**Chunking:** giữ `fixed` [Có] làm baseline; tuần 2 thêm `heading` (chia theo cấu trúc mục, gộp đoạn ngắn, cắt đoạn dài theo câu) và `table` (§3.2). Tuần 2 so sánh `fixed` vs `heading` trên cùng nguồn và câu hỏi; chunker thắng thành mặc định trong `configs/base.yaml`.

---

## 6. Snapshot và phát hành

```sql
create table snapshots (
  snapshot_id        text primary key,     -- snap-YYYYMMDD-<8 hex> tất định [Có]
  chunk_config_hash  char(8) not null,
  embedding_model    text not null,
  status             text not null default 'candidate'
      check (status in ('candidate', 'active', 'retired', 'rejected')),
  parent_snapshot_id text references snapshots(snapshot_id),
  eval_summary       jsonb,                 -- kết quả regression gate
  created_at         timestamptz not null default now(),
  activated_at       timestamptz,
  activated_by       text
);
create unique index one_active_snapshot on snapshots ((status)) where status = 'active';

create table snapshot_documents (
  snapshot_id text not null references snapshots(snapshot_id),
  doc_id      text not null references documents(doc_id),
  primary key (snapshot_id, doc_id)
);
```

**Quy tắc chọn dữ liệu cho một truy vấn** (dùng chung cho retrieval và mọi tool, cài một lần trong `storage/repositories/current.py`):

```sql
-- tài liệu hiện hành tại ngày :as_of trong snapshot active
with docs as (
  select d.*
  from documents d
  join snapshot_documents sd using (doc_id)
  join snapshots s using (snapshot_id)
  where s.status = 'active' and d.quality_status = 'passed'
),
ranked as (
  select *, row_number() over (
    partition by coalesce(doc_family, doc_id)
    order by coalesce(effective_date, retrieved_at::date) desc
  ) as rn
  from docs
  where coalesce(effective_date, retrieved_at::date) <= :as_of
)
select * from ranked where rn = 1;
```

- `as_of` mặc định là ngày hiện tại. `check_warranty` truyền **ngày mua** để áp dụng đúng chính sách lúc mua.
- `effective_until` của một bản = `effective_date` của bản kế tiếp cùng family trong cùng snapshot; tính lúc hiển thị.
- Bảng có hiệu lực mức dòng (`prices`, `fee_rules`) lọc thêm theo `valid_from` / `valid_to` sau bước chọn tài liệu (§4.2). Thông báo giá mỗi tháng là một family riêng nên luôn qua bước chọn tài liệu; dòng nào áp dụng do khoảng hiệu lực quyết định.
- BM25 build từ chunk của snapshot active, sau đó lọc theo tập `doc_id` hiện hành của `as_of`. Dense query thêm điều kiện `doc_id = any(:current_doc_ids)`.
- `content_origin = 'approved_generated'` mặc định **không** nằm trong tập bằng chứng của `search_docs` ([REVIEW §5.4](REVIEW-AND-UPDATES.md#54-xuất-bản)).

**Tại sao rollback nhất quán:** chunk, embedding và dòng bảng đều gắn `doc_id`; snapshot chỉ là danh sách `doc_id`. Đổi snapshot active là đổi đồng thời mọi thứ, không có trạng thái nửa chừng.

**Ai đổi `status`:** chỉ hàm `review.service.activate_snapshot` chuyển một snapshot sang `active` (và bản active cũ sang `retired`), trong cùng transaction với dòng `audit_log`. Worker và script chỉ tạo snapshot `candidate` ([REVIEW §2.4](REVIEW-AND-UPDATES.md#24-kích-hoạt-snapshot)). Ngoại lệ: migration `0006_snapshots` tạo snapshot active đầu tiên từ dữ liệu hiện có.

---

## 7. Bảng vận hành

### 7.1 `review_items` và `review_revisions`

```sql
create table review_items (
  review_id     text primary key,
  kind          text not null check (kind in (
                  'warranty_request', 'test_drive_request', 'source_update',
                  'data_conflict', 'generated_content', 'asset_caption')),
  state         text not null check (state in (
                  'draft', 'in_review', 'approved', 'rejected', 'published', 'cancelled')),
  title         text not null,
  current_rev   int not null default 1,
  contact       jsonb,          -- chỉ với *_request: tên/SĐT thật; không bao giờ đưa vào prompt/trace
  created_by    text not null,  -- 'user:<session>' | 'worker' | 'admin:<tên>'
  trace_id      uuid,
  snapshot_id   text references snapshots(snapshot_id),
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  version       int not null default 1   -- optimistic lock
);

create table review_revisions (
  review_id  text not null references review_items(review_id),
  rev        int not null,
  payload    jsonb not null,    -- nội dung theo kind (xem REVIEW-AND-UPDATES §2.2)
  evidence   jsonb not null default '[]',   -- citation
  edited_by  text not null,
  edited_at  timestamptz not null default now(),
  primary key (review_id, rev)
);
```

Mỗi lần sửa tạo `rev` mới, không ghi đè. `approved` luôn gắn với một `rev` cụ thể (ghi trong `audit_log`); sửa sau khi duyệt tạo `rev` mới và đưa item về `in_review`.

### 7.2 `audit_log`

```sql
create table audit_log (
  id          bigserial primary key,
  at          timestamptz not null default now(),
  actor       text not null,       -- 'admin:<tên>' (từ API key) | 'worker'
  action      text not null,       -- 'submit', 'approve', 'reject', 'edit', 'publish',
                                   -- 'activate_snapshot', 'rollback', 'cancel'
  target_type text not null,       -- 'review_item' | 'snapshot'
  target_id   text not null,
  from_state  text, to_state text,
  rev         int,
  diff        jsonb,               -- tóm tắt thay đổi
  reason      text not null default ''
);
```

Chỉ `insert`. Không có route hay code nào `update` / `delete` bảng này. Reject và rollback bắt buộc có `reason`.

### 7.3 `traces`

```sql
create table traces (
  trace_id       uuid primary key,
  at             timestamptz not null default now(),
  origin         text not null check (origin in ('chat', 'eval_baseline', 'content')),
  question_masked text not null,
  steps          jsonb not null,   -- xem AGENT-TOOLS §5
  behavior       text not null,
  stop_reason    text not null,    -- 'final', 'max_steps', 'timeout', 'budget', 'loop', 'error'
  snapshot_id    text,
  prompt_version text, llm_model text,
  input_tokens   int, output_tokens int,
  cost_usd       numeric(10,5),
  latency_ms     int,
  eval_run_id    text              -- có giá trị khi trace sinh ra từ eval
);
create index on traces (at);
```

### 7.4 `source_checks` và `alerts`

```sql
create table source_checks (
  source_uri     text primary key,
  doc_family     text not null,
  check_every    interval not null,    -- giá: 1 ngày; chính sách: 7 ngày; manual: 30 ngày
  last_checked_at timestamptz,
  last_changed_at timestamptz,
  etag           text, last_modified text,
  last_checksum  char(64),
  last_status    text                  -- 'unchanged', 'changed', 'failed', 'blocked'
);

create table alerts (
  id         bigserial primary key,
  rule       text not null,
  dedup_key  text not null,
  severity   text not null check (severity in ('info', 'warn', 'critical')),
  message    text not null,
  first_at   timestamptz not null default now(),
  last_at    timestamptz not null default now(),
  count      int not null default 1,
  resolved_at timestamptz
);
create unique index open_alert on alerts (dedup_key) where resolved_at is null;
```

---

## 8. Thứ tự migration

| Tuần | Migration | Nội dung |
|---|---|---|
| 1 [Có] | `0001`, `ingestion_v2_sections`, `0002` | `documents`, `chunks` (+ `section_id`), `chunk_embeddings` |
| 2 | `0003_document_versions` | Cột §3.1, §3.2; backfill `doc_family = doc_id`, `quality_status = 'passed'` cho dữ liệu cũ |
| 2 | `0004_assets` | `assets` |
| 2 | `0005_structured_tables` | §4: `vehicle_versions`, `prices`, `specs`, `locations` |
| 2–3 | `00xx_warranty_maintenance` | §4.6–4.7: `warranty_rules`, `warranty_exclusions`, `component_aliases`, `maintenance_items`; tạo khi bộ trích bảng tương ứng có code |
| Khi có nguồn | `00xx_fee_rules` | §4.5, chỉ tạo khi đã thu thập văn bản nhà nước |
| 2 | `0006_snapshots` | `snapshots`, `snapshot_documents`; tạo snapshot active từ dữ liệu hiện có |
| 4 | `0007_review_audit` | `review_items`, `review_revisions`, `audit_log` |
| 4 | `0008_traces` | `traces` |
| 5 | `0009_source_checks_alerts` | `source_checks`, `alerts` |

Migration đã merge là bất biến; sửa bằng migration mới. Mỗi migration có `downgrade` chạy được trên Postgres local.

---

## 9. Lưu trữ file

| Đường dẫn | Nội dung | Commit? |
|---|---|---|
| `data/team-4.1/manifest/*.yaml` | Danh sách nguồn theo loại (`sources`, `manuals`, `brochures`, `sales_policies`, `warranty_books`, …), `vehicles.yaml` (mẫu → nhóm xe), khoảng hiệu lực đã duyệt | Có |
| `data/team-4.1/reference/` | Dữ liệu team soạn: `component_aliases.csv`, khóa `attribute` mẫu | Có |
| `data/team-4.1/synthetic/` | 20–30 tài liệu nhỏ có lỗi cài sẵn + file nhãn lỗi | Có (không có PII thật) |
| `data/team-4.1/raw/` | Tài liệu gốc, ảnh, output scraper | Không |
| `data/team-4.1/processed/` | Export snapshot JSONL | Không |
| `evals/team-4.1/` | Dataset, run file, kết quả | Có |
