# Phân tích tuần 1–3 — 21/11/2026

- [Team 4.1: từ RAG một tài liệu đến agent dùng dữ kiện](team-4.1.md)
- [Team 4.2: từ tìm kiếm luật đến soát hợp đồng bằng graph](team-4.2.md)

## Đối chiếu tiến trình

| Khía cạnh | Team 4.1 | Team 4.2 |
|---|---|---|
| W1 | Một PDF, baseline và chấm generation | Sáu bộ luật, baseline và thử retrieval nâng cao |
| W2 | Nhiều xe; filter, rerank, structured chunking | Bảng/OCR/quality, versioning, chunking, temporal agent |
| W3 | Dữ kiện giá/thông số/phí và sáu tool | Contract/legal graph, concept/rule bridge, PII |
| Bằng chứng mạnh | W2 filter xe và rerank, W3 sửa lỗi tool | W1 phát hiện lệch benchmark, W2 chunking/quality, W3 component tests |
| Khoảng trống chung | Nhãn độc lập, eval cấu hình cuối, reproducibility | Nhãn độc lập, eval đầu cuối, đồng bộ report và nhánh |

Hai team dùng miền dữ liệu, đơn vị bằng chứng và bộ câu khác nhau; không xếp hạng bằng cách so trực tiếp Recall, F1 hoặc pass rate. W1/W2/W3 cũng không tạo một chuỗi điểm liên tục vì thay corpus, task và metric. Chưa có căn cứ để tự xác nhận nghiệm thu mentor.
