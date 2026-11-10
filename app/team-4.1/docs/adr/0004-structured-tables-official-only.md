# ADR 0004: Bảng có cấu trúc chỉ từ nguồn chính thức, mâu thuẫn được báo ra

- Ngày: 2026-11-09
- Status: Accepted (thiết kế; code ở tuần 2)
- Owner và reviewer: chủ dự án (Dung34); reviewer: chưa điền

## Context

Mục tiêu 2 của [ARCHITECTURE](../ARCHITECTURE.md): giá, thông số, điều kiện bảo hành, mốc bảo dưỡng phải được tính bằng code từ dữ liệu có cấu trúc, không để LLM tự nghĩ ra. Câu hỏi đặt ra là lấy dữ liệu đó từ đâu và xử lý thế nào khi các nguồn ghi khác nhau.

Thiết kế ban đầu dùng trang phân phối vinfastvn.vn (tầng `secondary`) cho giá, thông số và phí. Riêng trang VF 9 đã có mâu thuẫn nội bộ:
- giá ở tiêu đề khác bảng giá;
- pin ghi 92 kWh ở một chỗ, 123 kWh ở chỗ khác;
- bảo hành ghi 7 năm / 160.000 km ở một chỗ, 10 năm / 200.000 km ở chỗ khác.

Trong khi đó nguồn chính thức đã được thu thập:

| Nguồn | Manifest |
|---|---|
| Thông báo giá hằng tháng | `sales_policies.yaml` |
| Brochure | `brochures.yaml` |
| 17 sổ bảo hành ô tô | `warranty_books.yaml` |
| Lịch bảo dưỡng trên vinfastauto.com | — |

## Alternatives and trade-offs

| Lựa chọn | Ưu | Nhược |
|---|---|---|
| Dùng cả nguồn phụ, gắn cảnh báo "nguồn phụ" | Nhiều dữ liệu hơn | Số sai vẫn đến tay người dùng; tool phải biết ưu tiên nguồn; `search_docs` vẫn trích được giá sai |
| Nguồn chính thức, tự chọn một bên khi mâu thuẫn (vd. "thông báo giá thắng brochure") | Luôn có một con số | Quy tắc ưu tiên ngầm, dễ sai im lặng |
| **Chỉ nguồn chính thức; mâu thuẫn được lưu, báo Admin và trả cả hai** | Không có số liệu không truy được về kênh của hãng; không có lựa chọn ngầm | Có câu hỏi phải trả "các văn bản ghi khác nhau"; thuế phí chờ văn bản nhà nước |

## Decision and evidence

1. `source_tier` ∈ {`official`, `synthetic`, `generated`}; bỏ tầng `secondary`. Không đưa vinfastvn.vn vào corpus khách hàng, kể cả dạng chunk. Scraper đã bị xóa ngày 09/11/2026; cập nhật 10/11/2026: khôi phục collector và đăng ký manifest ứng viên để đối chiếu. `prepare_ingest` giữ nguồn này trong review_candidates, không đưa vào manifest khách hàng hoặc tự ghi DB.
2. Mỗi loại dữ liệu là một bảng Postgres có kiểu, mỗi dòng có `doc_id` và `source_locator`. Đồng thời sinh chunk mô tả bảng để `search_docs` tìm được. Danh sách bảng ở [DATA-MODEL §4](../design/DATA-MODEL.md#4-bảng-có-cấu-trúc). Phí đường bộ, bảo hiểm TNDS và đăng kiểm gộp vào `fee_rules`, chờ văn bản nhà nước.
3. Migration chỉ tạo khi bộ trích của bảng đó có code. `fee_rules` chỉ tạo khi đã có văn bản nhà nước.
4. Dòng đọc từ ảnh (`from_image`) chỉ được ghi sau khi `asset_caption` được duyệt, nên bảng không cần cột `verified`.
5. Quy tắc mâu thuẫn chung ([DATA-MODEL §4.4](../design/DATA-MODEL.md#44-mâu-thuẫn-giữa-các-dòng)):
   - Khi cùng khóa có giá trị khác nhau trên các dòng hiện hành, vẫn lưu đủ như nguồn ghi.
   - Lúc build snapshot, tạo `review_items(kind=data_conflict)`.
   - Lúc truy vấn, tool trả `status = "conflict"` kèm mọi giá trị và nguồn, không tính tiếp từ giá trị đó.
   - Không có thứ tự ưu tiên ngầm giữa các nguồn chính thức.

## Consequences, limitations and review triggers

- `estimate_on_road_cost` hiện chỉ trả giá xe và danh sách khoản chưa gồm, cho tới khi có văn bản thuế phí.
- Brochure có hai sản phẩm cùng tên mẫu (`vf8-brochure-vi-2026`, `vf8-new-brochure-vi-2026`) phải có `version_key` khác nhau. Không ghép được thì tạo `data_conflict`.
- Review lại nếu: một nhóm câu hỏi quan trọng không có nguồn chính thức nào (cân nhắc nhận văn bản do đại lý ủy quyền cung cấp, ghi rõ trong `source_tier`), hoặc số `data_conflict` quá nhiều để Admin xử lý tay.
