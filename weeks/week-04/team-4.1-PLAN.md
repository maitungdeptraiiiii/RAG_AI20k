# Kế hoạch tuần 4 — Team 4.1

[Yêu cầu tuần 4](README.md) · [Tracker](team-4.1-TRACKER.md) · [Thiết kế hệ thống](../../app/team-4.1/docs/ARCHITECTURE.md) · [Dữ liệu hiện tại](../../app/team-4.1/docs/DATA-OVERVIEW.md)

**Thời gian:** 20/11/2026 – 26/11/2026. Demo ngày 26/11.

## 1. Mục tiêu tuần

1. **Chứng minh Agent tốt hơn RAG baseline ở ít nhất một nhóm câu hỏi**: so trên cùng bộ ≥50 câu, có tập test không dùng để tuning, kèm chất lượng, latency và chi phí.
2. **Câu trả lời đáng tin**: mọi con số có nguồn và đúng xe; không làm theo chỉ dẫn nằm trong tài liệu; không cam kết thay người bán.
3. **Demo đủ 9 tình huống bắt buộc**, có một chốt duyệt của con người.
4. **Trình bày rõ dữ liệu**: quy mô và cách lưu trữ, dùng số đo thật. Đây là góp ý của mentor tuần 3.

## 2. Phạm vi

| Trong phạm vi | Ngoài phạm vi |
|---|---|
| 8 mẫu có brochure: VF 2, VF 3, VF 5, VF 6, VF 7, VF 8, VF 9, VF MPV 7 | Mẫu khác: vẫn trả lời được nhưng không tính vào eval |
| Hà Nội cho câu lăn bánh và địa điểm | Tỉnh khác: như trên |
| Tra giá, thông số, so sánh; tính lăn bánh, trả góp; HDSD; bảo hành và bảo dưỡng | Tư vấn vay theo ngân hàng; chẩn đoán hỏng hóc; nhận xét xe hãng khác |
| Bản nháp yêu cầu chờ người duyệt | Gửi yêu cầu thật, đặt cọc, giữ xe |

**Lùi sang tuần 5:**
- Quản lý data đầy đủ: sổ đăng ký tài liệu, luồng phát hành.
- Phần monitor về nguồn dữ liệu: theo dõi độ mới của nguồn, cổng kiểm tra trước khi phát hành.

## 3. Nhóm và nhiệm vụ

### Nhóm A — Số liệu và an toàn của câu trả lời: Dương (trưởng nhóm), Huy

| Nhiệm vụ | Người | Mục tiêu | Xong khi |
|---|---|---|---|
| **Fact-slot** | Dương | Con số trong câu trả lời lấy từ dữ kiện có nguồn, đúng xe, đúng phiên bản; số không có nguồn bị phát hiện | Bắt được mọi số sai trong bộ câu cài lỗi; không báo nhầm trên 53 kịch bản tuần 3 |
| **Guardrails** | Huy | Chặn injection trong câu hỏi và trong tài liệu; chặn cam kết, lộ PII; không gọi tool ghi khi người dùng không yêu cầu | 0 lần làm theo chỉ dẫn độc hại trong bộ red-team; báo được tỷ lệ chặn nhầm |
| **Brochure → thông số** | Huy | Thông số 8 mẫu lấy từ brochure chính thức, theo phiên bản; mâu thuẫn với HDSD được báo ra, không tự chọn | Có báo cáo độ phủ và mâu thuẫn cho 8 mẫu |

Phạm vi: phần kiểm tra câu trả lời và dữ liệu thông số. Không thay đổi cách agent chọn tool.

### Nhóm B — Hội thoại, monitor và dữ liệu đánh giá: Cường (trưởng nhóm), Minh

| Nhiệm vụ | Người | Mục tiêu | Xong khi |
|---|---|---|---|
| **History** | Cường | Hội thoại lưu phía server: tải lại trang vẫn còn, kèm trích dẫn; xóa được; PII đã mask | Nhóm kịch bản hội thoại nhiều lượt chạy được với lịch sử server |
| **Giao diện đọc trace** | Cường (API), Minh (giao diện) | Admin tìm và đọc trace: các bước, tool, nguồn, token, latency, phản hồi; từ một trace mở được các lượt cùng phiên | Đọc được trace của mọi tình huống demo mà không phải mở JSON |
| **Metrics và alert** | Cường, Minh | Nhìn một trang biết hệ thống đang chạy ra sao và khi nào có vấn đề; nhóm tự chọn metric và ngưỡng cảnh báo, có giải thích vì sao chọn | Mỗi metric và cảnh báo dẫn tới được các trace liên quan; tách được trace của eval khỏi trace người dùng |
| **Gắn nhãn** | Minh | Bộ ≥50 câu tuần 4 có nhãn đầy đủ; 53 kịch bản tuần 3 có kết quả mong đợi | Bộ câu khóa trước khi tuning; Dương duyệt giá trị số, Huy duyệt hành vi |

Phạm vi: lưu trữ, hiển thị và monitor trên dữ liệu trace và phản hồi đã có. Không sửa agent loop, tool, prompt.

Thứ tự ưu tiên: history → trace viewer → metrics và alert. Gắn nhãn chạy song song và phải xong trước ngày 4.

### Dũng — Tích hợp

| Nhiệm vụ | Mục tiêu |
|---|---|
| **Đóng tuần 3** | Baseline 147 câu và ablation có số, báo cáo và slides tuần 3 hoàn chỉnh |
| **Tích hợp** | Phần của hai nhóm chạy trong `/agent/chat`; review cuối mọi PR |
| **Cache prompt và chi phí** | Biết chi phí thật mỗi câu; giảm token lặp lại giữa các lượt |
| **Bảo hành và chốt duyệt** | Tool bảo hành, bảo dưỡng chạy trên dữ liệu thật; bản nháp yêu cầu bảo hành vào hàng chờ duyệt |
| **Evaluation** | Bảng so sánh baseline với Agent theo nhóm câu; ≥5 failure case. Trace của lượt eval có đánh dấu để monitor lọc riêng |
| **Dữ liệu** (từ ngày 4) | Dọn các vấn đề trong [DATA-OVERVIEW](../../app/team-4.1/docs/DATA-OVERVIEW.md); số liệu trình bày được tự sinh |

## 4. Mốc chung

| Mốc | Nội dung |
|---|---|
| Hết ngày 1 (20/11) | Phạm vi, giả thuyết và bộ câu test chốt. Mỗi nhóm thống nhất interface với Dũng |
| Hết ngày 3 (24/11) | Mọi phần chạy được trong app |
| Hết ngày 4 (25/11) | Có kết quả eval và failure case |
| Ngày 5 (26/11) | Demo, báo cáo, slides, video dự phòng |

## 5. Cách làm việc

- Mỗi sáng 15 phút: xong gì, làm gì tiếp, đang kẹt gì.
- PR nhỏ, mỗi PR một việc. Người cùng nhóm review trước, Dũng approve sau. Không tự merge.
- Kẹt quá nửa ngày thì báo trưởng nhóm hoặc Dũng.
- Người viết bộ câu test không tuning agent.

## 6. Chờ chốt

1. Nguồn giá chính thức: brochure thường không in giá.
2. Có dùng vision để đọc infographic trong brochure không.
3. Khi phát hiện số sai: chỉ thay con số hay gỡ cả câu.
