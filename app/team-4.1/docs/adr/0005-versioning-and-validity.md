# ADR 0005: Mô hình phiên bản tài liệu và hiệu lực mức dòng

- Ngày: 2026-11-09
- Status: Accepted (thiết kế; code ở tuần 2)
- Owner và reviewer: chủ dự án (Dung34); reviewer: chưa điền

## Context

Hệ thống phải trả lời đúng theo thời điểm: giá tại ngày hỏi, sổ bảo hành tại ngày mua, "giá trước đây thế nào". Mục tiêu 3 của [ARCHITECTURE](../ARCHITECTURE.md) đòi hỏi tái lập được và rollback rẻ.

Thiết kế ban đầu gắn hiệu lực vào tài liệu: mỗi phiên bản một `effective_date`, bản hiện hành là bản mới nhất ≤ `as_of`. Dữ liệu thật trong [sales_policy_validity_review.yaml](../../../../data/team-4.1/manifest/sales_policy_validity_review.yaml) (264 khoảng hiệu lực đã duyệt trong 30 thông báo chính sách) cho thấy mô hình đó không đủ:

- Một thông báo có nhiều khoảng hiệu lực theo mục và theo mẫu xe.
- Ngày kết thúc được ghi rõ trong văn bản (176 khoảng `fixed_date`), ví dụ "Từ ngày 01/10/2026 đến hết ngày 19/12/2026".
- Khoảng có thể tính theo ngày đặt cọc, ngày xuất hóa đơn, ngày mua hoặc không nói rõ (134 khoảng `unspecified`).
- Các khoảng chồng nhau và cho khách chọn, ví dụ "Khách hàng đặt cọc từ ngày 01/07/2026 đến ngày 18/09/2026 … được lựa chọn: (1) các chính sách tại thời điểm đặt cọc; hoặc (2) …".

## Alternatives and trade-offs

| Lựa chọn | Ưu | Nhược |
|---|---|---|
| Hiệu lực chỉ ở tài liệu, `effective_until` suy ra | Đơn giản, không có trạng thái lệch | Không biểu diễn được nhiều khoảng trong một văn bản, ngày kết thúc ghi sẵn, hay quyền chọn |
| Lưu `effective_until` trên tài liệu | Có ngày kết thúc | Vẫn một khoảng cho mỗi tài liệu; lẫn ngày do nguồn ghi với ngày suy ra |
| **Tài liệu theo phiên bản + hiệu lực mức dòng cho bảng có thời hạn** | Đúng với văn bản; truy được từng khoảng về bằng chứng trang | Thêm cột và một bước lọc trên dòng; cần duyệt khoảng hiệu lực trước khi trích |

## Decision and evidence

1. Mỗi phiên bản tài liệu là một `doc_id`. `doc_family` chỉ gom **các bản sửa của cùng một văn bản**: brochure tái bản, sổ bảo hành v1.5 → v1.6. Bản hiện hành của family là bản có `effective_date` lớn nhất ≤ `as_of`; `effective_until` suy ra từ bản kế tiếp, không lưu.
2. Thông báo giá mỗi tháng là **một văn bản riêng**, mỗi thông báo một family. Hiệu lực nằm trên từng dòng `prices`:
   - `valid_from` và `valid_to` (null khi văn bản ghi "đến khi có thông báo mới" hoặc không ghi);
   - `date_basis`, chép nguyên từ file validity, kể cả `unspecified`;
   - `condition`.

   Bảng `fee_rules` dùng cùng cách khi có nguồn.
3. Ngày kết thúc mà văn bản ghi là dữ kiện nguồn nên được lưu. Chỉ ngày suy ra được thì không lưu.
4. Quy tắc chọn giá tại `as_of`, chi tiết ở [DATA-MODEL §4.2](../design/DATA-MODEL.md#42-prices):
   - lọc các dòng đang hiệu lực;
   - trong các dòng không có `valid_to`, giữ dòng mới nhất;
   - còn nhiều giá khác nhau thì trả tất cả kèm điều kiện, không tự chọn.
5. Chỉ trích các khoảng có `review_status = reviewed`. Khoảng `source_date_malformed` thì không trích và tạo `data_conflict`.
6. Snapshot là danh sách `doc_id`. Chunk, embedding và dòng bảng đều gắn `doc_id`, nên đổi snapshot active là rollback đồng thời mọi thứ.

## Consequences, limitations and review triggers

- Tool phải hỏi lại loại ngày (ngày đặt cọc, ngày mua…) khi `date_basis` làm kết quả khác nhau. Khi `date_basis = unspecified`, câu trả lời phải nói rõ văn bản không ghi tính theo ngày nào.
- Ghép tên phiên bản giữa thông báo giá và brochure cần bảng ánh xạ do team duyệt ([ADR 0004](0004-structured-tables-official-only.md)).
- Review lại nếu: nguồn bảo hành hoặc bảo dưỡng cũng có nhiều khoảng hiệu lực trong một văn bản (khi đó mở rộng hiệu lực mức dòng sang bảng đó), hoặc số dòng giá làm truy vấn theo `as_of` chậm (thêm index theo `valid_from`, `valid_to`).
