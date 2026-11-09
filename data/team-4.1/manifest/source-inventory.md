# Phân loại tài liệu nguồn và cách xử lý

Cập nhật 2026-11-06. File gốc nằm ở `data/team-4.1/raw/` (git bỏ qua). Danh mục xe và nhóm: [vehicles.yaml](vehicles.yaml).

Trạng thái: **Đã ingest** là đã có chunk và vector trong DB local. **Sẵn sàng** là đã có file sạch, chờ ingest. **Chờ OCR** là chưa đọc được chữ. **Chưa có** là chưa có tài liệu.

## 1. Loại tài liệu

| Loại | `doc_type` | Số file | Phạm vi | Trạng thái chung |
|---|---|---:|---|---|
| Hướng dẫn sử dụng | `manual` | 19 cuốn cần có | Theo xe | 3 đã ingest, 7 sẵn sàng, 3 chờ OCR |
| Sổ bảo hành | `warranty_policy` | 17 | Theo xe | Đã ingest |
| Chính sách bảo hành chung | `warranty_policy` | 1 | Mọi ô tô | Sẵn sàng |
| Lịch bảo dưỡng | `maintenance_schedule` | 8 file chữ, 10 xe chỉ có ảnh | Theo xe | Sẵn sàng một phần |
| Dịch vụ bảo dưỡng, sửa chữa, cứu hộ | Đề xuất `service_policy` | 3 | Mọi ô tô | Sẵn sàng, cần chốt `doc_type` |
| Hướng dẫn ứng phó khẩn cấp | Đề xuất `emergency_guide` | 9 | Theo xe | Sẵn sàng, **chờ quyết định phạm vi dùng** |

## 2. Cách xử lý theo dạng nguồn

| Case | Dạng nguồn | Nhận biết | Cách xử lý | Rủi ro chính |
|---|---|---|---|---|
| A | HTML qua API `omapi` | API trả `html` theo mục | `scripts.fetch_om`, gộp `.html`, `OmHtmlParser`, chunker `structured` | Icon thành `[biểu tượng]`; ảnh chưa có |
| B | PDF có chữ thật | Trung vị từ mỗi trang cao, parser đối chiếu không thiếu | `StructuredPDFParser`, chunker `structured`; hình qua VLM | Header/footer khác nhau giữa các file |
| C | PDF mất chữ | Trung vị dưới 30 từ mỗi trang, chữ thành nét vẽ hoặc ảnh | Render trang, OCR, đối chiếu mẫu, kiểm tra tay trang số liệu | Đọc sai nhưng câu vẫn trôi chảy (`xuống/xưởng`) |
| D | Trang web chặn truy cập tự động | Lỗi 403 từ Cloudflare | Chủ dự án lưu HTML từ trình duyệt, chuyển sang Markdown | Có giá trị tại một thời điểm; cần ghi ngày lưu |
| E | Bảng có cấu trúc | Lịch theo mốc km, `○`, `●` | Dựng lại lưới, Markdown theo xe; dự kiến đưa vào bảng SQL | Lệch cột nếu bỏ qua ô gộp |
| F | Lịch dạng ảnh | Popup chỉ có một ảnh | Ưu tiên mục lịch trong sách HTML; nếu không có, đọc ảnh và kiểm tra tay | Sai ký hiệu trong ô nhỏ |

## 3. Tài liệu theo từng xe

| Xe | Nhóm | Đời | Hướng dẫn | Bảo hành | Lịch bảo dưỡng | Ứng phó khẩn cấp |
|---|---|---|---|---|---|---|
| VF 2 | MINICAR | 2026 | A, chưa tải (42 mục) | **Chưa có** | **Chưa có** | **Chưa có** |
| VF 3 | MINICAR | 2026 | A, **đã ingest** | Đã ingest | Ảnh | Sẵn sàng |
| VF 5 | SUV | 2026 | A, chưa tải (51 mục) | Đã ingest | Ảnh | Sẵn sàng |
| VF 6 | SUV | 2026 | A, **đã ingest** | Đã ingest | Ảnh | Sẵn sàng |
| VF 7 | SUV | 2026 | A, chưa tải (59 mục) | Đã ingest | Ảnh | Sẵn sàng |
| VF 8 | SUV | 2026 | A, chưa tải (56 mục) | Đã ingest | Ảnh | Sẵn sàng |
| VF 9 | SUV | 2026 | A, chưa tải (61 mục) | Đã ingest | Ảnh | Sẵn sàng |
| VF e34 | SUV | 2024 | A, sẵn sàng | **Chưa có** (chỉ có ở trang chung) | Bảng chữ | Sẵn sàng |
| Lạc Hồng 900 LX | SUV | 2026 | A, chưa tải (50 mục) | Đã ingest | Bảng chữ | **Chưa có** |
| Minio Green | MINICAR | 2026 | A, sẵn sàng | Đã ingest | Ảnh | Sẵn sàng |
| Herio Green | SUV | 2026 | A, sẵn sàng | Đã ingest | Bảng chữ | **Chưa có** |
| Nerio Green | SUV | 2026 | A, sẵn sàng | Đã ingest | Ảnh | **Chưa có** |
| Limo Green | MPV | 2026 | A, sẵn sàng (47/48 mục) | Đã ingest | Ảnh | Sẵn sàng |
| VF MPV 7 | MPV | 2026 | A, sẵn sàng | Đã ingest | Bảng chữ, **cần xác minh** | **Chưa có** |
| VF EC VAN | VAN | 2026 | A, sẵn sàng | Đã ingest | Ảnh | **Chưa có** |
| Fadil | CUV | 2019 | C, OCR 154/214 trang | Đã ingest | Bảng chữ | **Chưa có** |
| LUX A2.0 | SEDAN | 2019 | C, chờ OCR (108 trang) | Đã ingest | Bảng chữ | **Chưa có** |
| LUX SA 2.0 | SUV | 2019 | C, chờ OCR (218 trang) | Đã ingest | Bảng chữ | **Chưa có** |
| President V8 | SUV | 2020 | B, sẵn sàng (184 trang) | Đã ingest | Bảng chữ | **Chưa có** |

Theon là xe máy điện, không thuộc danh mục ô tô: hướng dẫn đã ingest (case B).

## 4. Tài liệu chung

| File | Nội dung | Xử lý |
|---|---|---|
| `vinfast-warranty-policy-vi.md` | Chính sách bảo hành chung | `model: null`. Câu hỏi về xe cụ thể ưu tiên sổ của xe đó; hai nguồn khác nhau thì nêu cả hai |
| `vinfast-repair-service-vi.md` | Dịch vụ sửa chữa | `model: null`. Không có số ngày cam kết và bảng giá, không được suy đoán |
| `vinfast-maintenance-service-vi.md` | Dịch vụ bảo dưỡng | `model: null`, kèm link ảnh lịch 10 xe |
| `vinfast-rescue-service-vi.md` | Cứu hộ và eCall | `model: null`. Thời gian eCall là lúc bắt đầu di chuyển, không phải lúc tới nơi |

## 5. Quy tắc riêng cho từng loại

**Hướng dẫn ứng phó khẩn cấp (9 file `*-emergency-vi.md`).** Chính tài liệu ghi: dành cho lực lượng cứu hộ đã được đào tạo và "không nhằm hướng dẫn cho khách hàng, cũng như các xưởng dịch vụ VinFast". Vì vậy:

- Không đưa vào index trả lời khách hàng khi chưa có quyết định của chủ dự án.
- Nếu dùng, phải lọc theo vai trò người hỏi, không để lẫn với tài liệu khách hàng.
- Với tình huống nguy hiểm, câu trả lời cho khách hàng chỉ dùng tài liệu dành cho khách hàng (sách hướng dẫn, trang cứu hộ, tổng đài 1900 23 23 89). Nội dung hướng dẫn cần được chủ dự án duyệt trước.

**Sổ bảo hành và chính sách.** Xe mua trước ngày hiệu lực áp dụng chính sách tại thời điểm mua, nên câu trả lời phải nêu rõ nguồn và có thể cần hỏi ngày mua.

**Lịch bảo dưỡng.** `model` bắt buộc khi tra. Không suy ra lịch vượt mốc lớn nhất trong bảng, trừ khi bảng ghi quy tắc lặp. VF MPV 7 giữ `draft` đến khi xác minh, vì bảng gốc đề tiêu đề Limo Green.

**Metadata chung.** Không điền `effective_date` bằng ngày thu thập. Chưa rõ đời xe thì để `model_year: null`.

## 6. Việc còn thiếu

| Việc | Người thực hiện |
|---|---|
| Xác nhận `VF 8 The All New` với `VF 8 Thế hệ mới` có phải một xe, nhóm nào | Chủ dự án |
| Xác nhận thêm `VF Wild` (PICKUP) và `EBus` (E-BUS) vào danh mục | Chủ dự án |
| Quyết định phạm vi dùng hướng dẫn ứng phó khẩn cấp | Chủ dự án |
| Chốt `doc_type` mới: `service_policy`, `emergency_guide` | Chủ dự án |
| Link sổ bảo hành VF 2, VF e34 | Chủ dự án |
| Tải hướng dẫn 6 xe case A còn lại | Claude, sau khi được đồng ý |
| Ingest đợt tài liệu đã sẵn sàng | Claude, sau khi được đồng ý |
| Chọn công cụ OCR cho Fadil, LUX A2.0, LUX SA 2.0 | Chủ dự án |
