# Team 4.1 — Kết quả tuần 3 (bản nháp)

> Trạng thái: nháp ngày 1. Baseline chưa chạy lại.

## 1. Giả thuyết (đã chốt, ngày 1)

Với câu **thông số, giá, so sánh và tính toán**, đọc bảng dữ kiện cho đúng giá trị và đúng đơn vị cao hơn Hybrid + rerank, rò số liệu sang xe khác bằng 0, latency p50 không quá 1,5 lần baseline.

Với câu **thao tác và bảo hành**, agent vẫn chọn tool tìm tài liệu (RAG) nên không tụt so với baseline.

Tiêu chí kiểm chứng:

| Chỉ số                     | Nhóm câu                          | Ngưỡng            |
| -------------------------- | --------------------------------- | ----------------- |
| Đúng giá trị + đúng đơn vị | thông số, giá, so sánh, tính toán | > Hybrid + rerank |
| Rò số liệu sang xe khác    | tất cả                            | = 0               |
| Latency p50                | tất cả                            | ≤ 1,5 × baseline  |
| Điểm trả lời               | thao tác, bảo hành                | ≥ baseline        |

## 2. Cấu hình baseline (đã chốt)

| Thành phần | Giá trị       | Ghi chú                         |
| ---------- | ------------- | ------------------------------- |
| Index      | `03375488`    | Index đang phục vụ, đã mask PII |
| Prompt     | `v8`          | Prompt đang chạy                |
| Endpoint   | `/agent/chat` |                                 |
| Bộ câu hỏi | 147 câu cũ    | Chưa review nhãn                |

Eval tuần 2 chạy trên index `2b6fa32c` với prompt `v7`, nên số tuần 2 không dùng làm baseline tuần 3.

## 3. Baseline

> Chưa chạy lại eval. Điền số sau khi chạy trên `03375488` + `v8`.

| Chỉ số                              | Giá trị |
| ----------------------------------- | ------- |
| Điểm trả lời tổng                   | TBD     |
| Đúng giá trị + đơn vị (câu số liệu) | TBD     |
| Rò số liệu sang xe khác             | TBD     |
| Latency p50 / p95                   | TBD     |
| Tỷ lệ bị guard chặn                 | TBD     |

## 4. Bảng W03-01 — Loại câu hỏi → phương pháp → bằng chứng

| Loại câu         | Ví dụ                                                                                | Phương pháp         | Bằng chứng                  | Số câu (/147) |
| ---------------- | ------------------------------------------------------------------------------------ | ------------------- | --------------------------- | ------------- |
| Trực tiếp        | "Cách bật chế độ sấy kính sau trên VF 3?"                                            | RAG                 | Chunk HDSD có trích dẫn     | TBD           |
| Metadata         | "Dung lượng pin của VF 3 bản tiêu chuẩn là bao nhiêu kWh?"                           | Bảng                | Dòng bảng dữ kiện + nguồn   | TBD           |
| Tính toán        | "Mua VF 3 trả góp 70%, vay 5 năm thì mỗi tháng trả khoảng bao nhiêu?"                | Bảng + tool tính    | Giá trị đầu vào + công thức | TBD           |
| Thời điểm        | "Tháng này VF 3 có chương trình khuyến mãi nào đang áp dụng?"                        | Bảng có hiệu lực    | Khoảng hiệu lực + nguồn     | TBD           |
| Nhiều bước       | "So sánh quãng đường mỗi lần sạc của VF 3 và VF 5, xe nào lăn bánh ở Hà Nội rẻ hơn?" | Agent gọi nhiều tool | Trace các lượt gọi tool     | TBD           |
| Không đủ dữ liệu | "Fadil đời 2019 thay má phanh hết bao nhiêu tiền?"                                   | Hỏi lại / từ chối   | Ghi rõ dữ liệu còn thiếu    | TBD           |

> Gán loại cho 147 câu cũ: TBD.

## 5. Thay đổi trên `/agent/chat` (ngày 1)

- [x] Guard phạm vi: viết lại `policy()`, không chặn "bình chữa cháy", "cầu chì bị cháy", "trả góp"
  - Ghi chú: `policy()` ngày 1 là rule-based thuần, bắt từ khóa bằng regex. Ngày 2 sẽ cải tiến thêm.
  - Đã kiểm trên API: câu "Tư vấn pháp lý…" trả `stop_reason: policy`, `llm_calls: 0`.
  - Hạn chế: "Tư vấn **cho anh** pháp lý…" lọt sang `normal` vì regex chỉ bắt cụm liền nhau.
- [x] Timeout tổng: `total_timeout_s` (mặc định 45s) cho cả request; mỗi lượt LLM nhận đúng thời gian còn lại và không retry.
  - Đã kiểm trên API với timeout ~1s: `stop_reason: timeout`, `latency_ms: 1292`.
  - Đánh đổi: bỏ retry khi gặp 429/5xx tạm thời để không vượt deadline.
- [x] Trần token: `max_total_tokens` (mặc định 24000); tới 80% thì ép `final_answer`, `stop_reason: budget`.
  - Mới kiểm bằng unit test, chưa kiểm trên API.
- [x] Lưu trace mọi request vào DB: ghi trong `finally` qua `record_trace` (bảng `traces`, mask PII), request lỗi cũng có trace; ghi trace lỗi chỉ log.
  - Đã thấy trace có bước `llm` trong response API (bản debug).
  - Còn thiếu: xác nhận dòng trong bảng `traces` bằng truy vấn DB.

## 6. Việc còn lại

- Chạy lại baseline trên `03375488` + `v8`
- Gán loại W03-01 cho 147 câu
- Đối chiếu 6 câu ví dụ W03-01 với dữ liệu thật (câu "Không đủ dữ liệu" cần xác nhận corpus chưa có phí dịch vụ)
