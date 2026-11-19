# Dữ liệu Team 4.1: quy mô và cách lưu trữ

Đo ngày 2026-11-19 trên máy phát triển: thư mục `data/team-4.1/` và Postgres local `carassist`, đọc bằng truy vấn chỉ đọc. Mọi con số dưới đây là số đo, không lấy từ thiết kế. Thiết kế đích (cuối tuần 5) ở [DATA-MODEL](design/DATA-MODEL.md).

## 1. Tóm tắt

| | Số lượng | Dung lượng |
|---|---:|---:|
| Tài liệu trong snapshot đang phục vụ | 57 | — |
| Chunk đang phục vụ (config `03375488`) | 15.015 | — |
| Chunk trong DB, tính cả bản cũ | 44.671 | 44 MB + 368 MB vector |
| Hình đã tách từ tài liệu | 2.909 | 316 MB PNG |
| Địa điểm (showroom, xưởng, trạm sạc, trạm đổi pin) | 70.269 dòng | 146 MB |
| Dòng dữ kiện cho tool (giá, thông số, màu, khuyến mãi, phí) | 1.116 | < 2 MB |
| File nguồn gốc (`raw/`) | 1.182 file | 685 MB |
| File trung gian (`processed/`) | ~7.500 file | 876 MB |
| Database | 26 bảng | 599 MB |

## 2. Dữ liệu đi qua bốn chặng

```mermaid
flowchart LR
  M["① Manifest<br/>data/team-4.1/manifest/*.yaml<br/>30 file, khai báo nguồn"] --> R["② Raw<br/>data/team-4.1/raw/<br/>file tải về, giữ nguyên, có checksum"]
  R --> P["③ Processed<br/>data/team-4.1/processed/<br/>parse, hình, file chờ ingest"]
  P --> DB[("④ Postgres")]
  DB --> D["Văn bản<br/>documents · chunks · chunk_embeddings · figures"]
  DB --> F["Dữ kiện có cấu trúc<br/>fact_batches · prices · specs · colors · promotions · fee_rules …"]
  DB --> L["Địa điểm<br/>locations"]
  DB --> S["Phát hành<br/>snapshots · snapshot_documents"]
  DB --> O["Vận hành<br/>traces · feedback · review_items · audit_log"]
  D --> T1["search_docs"]
  F --> T2["get_vehicle_info · filter_vehicles<br/>estimate_on_road_cost · estimate_installment"]
  L --> T3["find_location"]
```

| Chặng | Ở đâu | Quy tắc |
|---|---|---|
| ① Manifest | `data/team-4.1/manifest/*.yaml` | Mỗi nguồn một dòng: `doc_id`, URL, loại tài liệu, mẫu xe, checksum, ngày thu thập |
| ② Raw | `data/team-4.1/raw/<loại>/` | Giữ nguyên file tải về; không sửa tay |
| ③ Processed | `data/team-4.1/processed/` | Sinh lại được từ raw bằng script; không commit |
| ④ Postgres | DB `carassist` (local) hoặc Supabase team | Nguồn duy nhất mà API đọc lúc chạy |

## 3. Từng nhóm dữ liệu

### 3.1 Nguồn gốc (`raw/`)

| Thư mục | File | Dung lượng | Nội dung |
|---|---:|---:|---|
| `raw/manuals/` | 610 | 285 MB | HDSD: HTML qua API, PDF, ảnh |
| `raw/vinfastvn/` | 530 | 300 MB | Trang đại lý vinfastvn.vn: HTML + metadata + ảnh |
| `raw/warranty/` | 23 | 24 MB | Sổ bảo hành PDF |
| `raw/vinfast_locators/` | 2 | 72 MB | Dữ liệu locator VinFast (JSON) |
| `raw/fees/` | 6 | 5,6 MB | 6 văn bản nhà nước về phí lăn bánh |
| `raw/specs/` | 11 | 0,1 MB | Thông số trích từ HDSD (YAML, chờ duyệt) |
| Brochure | 0 | — | 9 brochure có trong manifest nhưng chưa tải về máy |

OCR của 3 cuốn HDSD 2019 nằm trong `app/team-4.1/resources/ocr/` (540 trang, có trong Git), chưa nằm trong DB đang phục vụ.

### 3.2 Văn bản cho tìm kiếm (`search_docs`)

| Bảng | Dòng | Ghi chú |
|---|---:|---|
| `documents` | 57 | 21 bảo hành, 15 trang xe vinfastvn, 13 HDSD, 6 văn bản phí, 2 chính sách dịch vụ |
| `chunks` (đang phục vụ) | 15.015 | HDSD 13.604, bảo hành 846, trang xe vinfastvn 535, chính sách dịch vụ 30 |
| `chunk_embeddings` | 44.671 | `text-embedding-3-small`, pgvector |
| `figures` | 2.909 | Hình kèm `section_id`; file PNG ở `processed/figures/` |

### 3.3 Dữ kiện cho tool

Mỗi lần nạp tạo một `fact_batches` (113 batch). Mỗi dòng dữ kiện có `doc_id`, `source_locator`, `source_quote`, nên truy ngược được về tài liệu và vị trí.

| Bảng | Dòng | Nguồn hiện tại | Tool dùng |
|---|---:|---|---|
| `vehicle_versions` | 92 (14 mẫu) | vinfastvn | mọi tool xe |
| `prices` | 92 | **vinfastvn** | `get_vehicle_info`, lăn bánh, trả góp |
| `specs` | 380 (11 mẫu) | HDSD | `get_vehicle_info`, `filter_vehicles` |
| `colors` | 294 | vinfastvn | `get_vehicle_info`, lăn bánh |
| `promotions` | 318 | văn bản khuyến mãi | `get_vehicle_info` |
| `fee_rules` | 32 | 6 văn bản nhà nước | `estimate_on_road_cost` |
| `vehicle_sections`, `vehicle_images` | 826, 167 | vinfastvn | mô tả, ảnh xe |
| `warranty_rules`, `warranty_exclusions`, `maintenance_items` | **0** | — | `check_warranty`, `maintenance_schedule` (chưa chạy được) |

### 3.4 Địa điểm, phát hành, vận hành

| Bảng | Dòng | Ghi chú |
|---|---:|---|
| `locations` | 70.269 | Một nguồn (`vinfast_locator`), có tọa độ và giờ mở cửa |
| `snapshots` | 10 (1 active) | Mỗi snapshot chốt danh sách tài liệu, chunk config và model embedding |
| `snapshot_documents` | 486 | 57 tài liệu thuộc snapshot active |
| `traces` | 461 | Mỗi request `/agent/chat` và MCP, đã mask PII |
| `feedback`, `review_items`, `review_revisions` | 0 | Có bảng, chưa có dữ liệu |
| `audit_log` | 10 | |

## 4. Vấn đề hiện tại

| # | Vấn đề | Số đo | Hệ quả |
|---|---|---|---|
| 1 | Ba bộ chunk cùng nằm trong DB, chỉ một bộ được dùng | 29.656/44.671 chunk (66%) thuộc config `2b6fa32c`, `211ee764` đã ngừng phục vụ | ~245 MB vector thừa; dễ đo nhầm index (tuần 3 đã gặp: đo `2b6fa32c`, phục vụ `03375488`) |
| 2 | Giá và danh mục phiên bản lấy từ trang đại lý | 92/92 dòng `prices` từ vinfastvn; 15 trang vinfastvn vẫn nằm trong corpus tìm kiếm | Ngược ADR 0004; giá sai sẽ đến tay người dùng (failure q-price-129 tuần 2) |
| 3 | Manifest phân tán, trùng | 30 file YAML, 185 khai báo `doc_id`, 87 `doc_id` khai báo ở hơn một file | Không biết nguồn nào là chuẩn; mỗi người sửa một file |
| 4 | Snapshot chép lại toàn bộ chunk | Mỗi snapshot có `chunks_payload` ~3 MB; 9/10 đã `retired` | 25 MB lặp lại; khó biết snapshot khác nhau ở đâu |
| 5 | Bảng có nhưng rỗng | `warranty_rules`, `maintenance_items`, `review_items` = 0 | Hai tool bảo hành và luồng duyệt chưa chạy được |
| 6 | Dữ liệu nằm ngoài DB phục vụ | OCR 3 cuốn (1.302 chunk) ở schema thử; 9 brochure chưa tải | Không tìm được trong `/agent/chat` |
| 7 | Số địa điểm chưa giải thích được | Slide tuần 2 ghi 18.078 địa điểm; DB có 70.269 dòng | Cần đối chiếu cách đếm trước khi trình bày |

## 5. Hướng dọn (chưa làm, chờ duyệt)

| Việc | Kết quả mong muốn | Owner đề xuất |
|---|---|---|
| Xóa chunk và vector của config đã ngừng phục vụ (sau khi xác nhận không eval nào còn dùng) | DB chỉ còn một bộ chunk khớp snapshot active | Cuong |
| Gộp manifest về sổ đăng ký tài liệu (PR #51): mỗi `doc_id` một dòng, có trạng thái | 0 `doc_id` trùng | Cuong |
| Thay giá và thông số từ vinfastvn bằng nguồn chính thức (brochure, nguồn giá chờ chốt) | `prices`, `specs` không còn dòng từ vinfastvn | Duong |
| Snapshot lưu danh sách ID thay vì chép nội dung chunk | Snapshot mới không chép payload | Cuong |
| Nạp `warranty_rules`, `maintenance_items` | Hai tool bảo hành có dữ liệu | Huy |
| Phát hành OCR 3 cuốn và brochure vào snapshot phục vụ | Có trong `documents` của snapshot active | Huy, Duong |
| Đối chiếu cách đếm địa điểm | Một con số giải thích được theo từng loại | Minh |
| Script in lại bảng mục 1 và mục 3 | Số liệu trang này tự sinh, không gõ tay | Minh |
