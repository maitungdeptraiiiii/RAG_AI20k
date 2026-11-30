# Tổng kết toàn khóa — Team 4.2 (T4.2-W05-06)

Ngày tổng hợp: 30/11/2026. Chỉ dùng số đã lưu trong báo cáo / thư mục `evals/` của từng tuần; không chạy lại số của các
tuần trước. Số nào chỉ có một lần chạy, trên dữ liệu nội bộ hoặc do LLM chấm thì ghi rõ.

## 1. Hệ thống đã thành hình qua 5 tuần

| Tuần | Bài toán | Kết quả chính (có bằng chứng) |
|---|---|---|
| 1 | RAG trên 6 bộ luật | BM25 / Dense / Hybrid + HyDE + rerank, 3.422 chunk theo Điều; phát hiện benchmark tra cứu quá dễ ([report](../../week-01/team-4.2/report.md)) |
| 2 | Dữ liệu bẩn, phiên bản luật, agent theo ngày | OCR, bảng, PII, kiểm số; kho luật có phiên bản; agent hỏi đáp theo ngày áp dụng ([tóm tắt W1–3](../../weeks-01-03/team-4.2.md)) |
| 3 | Soát hợp đồng bằng hai đồ thị | Contract Studio: upload → xác minh dữ kiện → đồ thị hợp đồng ↔ đồ thị luật → kết luận có căn cứ |
| 4 | Rule engine đa miền | Gói luật YAML cho 6 miền, logic ba trị (`UNKNOWN` khi thiếu dữ kiện), hai engine Reference / Network, hồ sơ nhiều văn bản; agent dùng công cụ ([report](../../week-04/team-4.2/report.md)) |
| 5 | Vận hành khi luật thay đổi | Phát hiện văn bản mới → người duyệt → hợp đồng bị ảnh hưởng → đề xuất sửa gói luật → soát lại → phụ lục có trích dẫn; cổng regression, audit, monitor, rollback ([report](report.md)) |

Hướng đi chung: **LLM ở biên** (đọc văn bản, trích dữ kiện, đề xuất, soạn thảo), **quyết định pháp lý ở engine tất
định** (rule YAML có căn cứ điều luật), **người duyệt ở mọi chỗ ghi vào kho**. Nhờ vậy mọi kết luận đều tái lập được và
chỉ ra được điều luật đứng sau.

## 2. Chất lượng

| Thành phần | Số đo | Điều kiện / giới hạn |
|---|---|---|
| Truy xuất (W1–W2) | Recall@5 64 câu đời thường: Dense+HyDE+Jev (bỏ BM25) **0,849**; chunk theo cấu trúc **0,859** so với cố định 0,826 | Chỉnh cấu hình trên chính bộ đo; Recall@5 ≠ trả lời đúng |
| Dữ liệu bẩn (W2) | Phát hiện lỗi: TP 8, FN 3, FP 0 (recall 0,73) | 30 fixture nội bộ |
| PII (W3) | F1 90,32% → **92,05%** | 978 câu tổng hợp; chưa chứng minh không rò |
| Đồ thị luật (W3) | 28/28 ca tuyển chọn | Ca do nhóm chọn |
| Rule engine (W4) | Reference = Network = **166/166** nhãn gold; engine cũ thiếu 18 kết quả xuyên văn bản | Gold do nhóm viết, chưa người ngoài duyệt |
| Agent hỏi đáp (W4) | Test 50 câu đóng băng: agent **84%** so với baseline 70%; chuỗi tham chiếu 79% so với 50% ([REPORT](../../../evals/team-4.2/results/w04-agent-vs-baseline/run6-tools-v4-test-20261126/REPORT.test.md)) | Một lần chạy; LLM chấm cùng họ model |
| Luật đổi → hợp đồng (W5) | LLM đề xuất đúng **4/4** mức lương vùng + ngày áp dụng; cổng chặn ngày áp dụng sai; phụ lục ghép vào hợp đồng hết vi phạm; rollback khớp **22/22** câu truy xuất | Một kịch bản luật thật (NĐ 293/2025) + 2 văn bản giả lập |
| Kiểm thử tự động | 4.114 test; 59 lỗi đều có từ trước tuần 5 (PII, agent theo ngày, hội thoại, kho cũ) | Xem [report W5](report.md) |

Bài học về đo lường: tuần 1 cho thấy benchmark dễ thì mọi cấu hình đều đạt; từ tuần 4 nhóm tách **dev / test đóng
băng** và chốt ngưỡng trước khi chạy. Tuần 5 đưa ngưỡng vào code (`gates.yaml`) để cổng chặn thật, không chỉ để báo cáo.

## 3. Chi phí và độ trễ

| Luồng | Chi phí / độ trễ đã đo | Ghi chú |
|---|---|---|
| Agent hỏi đáp (W4 test 50) | 15,1 s trung bình (p90 27,7 s); 3,8 lời gọi LLM, ~8,2 nghìn token vào, ~1,4 nghìn token ra mỗi câu | Baseline: 7,9 s, 1,8 lời gọi, ~1,5 nghìn token vào |
| Agent theo ngày (W2) | 166 s cho một ca | Một ca smoke, không phải độ trễ chung |
| Rule engine (W4) | Network nhanh hơn Reference 8–10 lần khi cập nhật 1 dữ kiện (500–2.000 rule) | Một máy, seed 0 |
| Diễn tập W5 toàn chuỗi | 834 s; 22 lời gọi LLM, 0 lỗi, trung vị 1,27 s; ~69,7 nghìn ký tự vào, ~2,4 nghìn ký tự ra | Ghi ký tự vì client không trả token; tính ảnh hưởng, soát lại, cổng rule không gọi LLM |
| Duyệt một văn bản luật (W5) | ~3 phút, phần lớn là dựng chỉ mục BM25 của kho thật cho cổng truy xuất | Có thể đệm theo snapshot |

Chưa có số tiền (USD) cho bất kỳ luồng nào: các tuần đầu không ghi usage, tuần 5 chỉ ghi ký tự. Đây là khoảng trống
cần lấp trước khi nói tới vận hành thật.

## 4. Giới hạn còn lại (xuyên khóa)

1. **Chưa có người ngoài duyệt** gold, rule inventory và câu trả lời; mọi % ở trên là độ khớp với nhãn của nhóm.
2. **Trích dữ kiện từ hợp đồng thật** (PDF / DOCX) còn bỏ sót; hệ thống an toàn bằng `UNKNOWN` nhưng người dùng phải trả
   lời nhiều câu hỏi (vd. vùng lương luôn phải hỏi).
3. **Soát tại một ngày**, chưa soát theo cả thời gian thực hiện hợp đồng.
4. **Đề xuất sửa gói luật** chỉ cho giá trị có kỳ áp dụng; luật đổi điều kiện rule vẫn phải sửa YAML tay.
5. **Cổng truy xuất** chỉ BM25 với 22 câu viết tay; **bench agent** là cổng tay (tuần 5 đạt bằng phát lại cache, chưa đo lại với lời gọi mới).
6. **Chi phí** chưa có token / USD đầy đủ; số đo hiệu năng chỉ một máy, một lần chạy.
7. **Máy phát triển thiếu bộ nhớ** khi chạy cả bộ test hoặc mô hình PII cùng server; phải chạy theo lô.

Chi tiết tuần 5: [limitations-and-mitigations.md](limitations-and-mitigations.md) (16 mục).

## 5. Backlog tiếp theo (theo thứ tự ưu tiên)

| # | Việc | Vì sao trước | Gợi ý người nắm |
|---|---|---|---|
| 1 | Người có chuyên môn pháp lý duyệt gold + một bộ holdout hợp đồng thật đã ẩn danh | Mọi con số hiện tại phụ thuộc nhãn nội bộ | Tuấn + cả nhóm |
| 2 | Đưa bench agent test 50 vào lịch chạy đêm, ghi vào monitor; thêm một lần chạy không cache để đo độ dao động | Cổng duy nhất còn chạy tay | Khánh |
| 3 | Ghi token / USD cho mọi lời gọi LLM (dùng `complete_bounded`) | Không có chi phí thật thì không ước được vận hành | Khánh |
| 4 | Soát theo khoảng thời gian hợp đồng; sau rollback tự tính lại ảnh hưởng | Hai hạn chế cùng gốc (#1, #7 tuần 5) | Huy + Tùng |
| 5 | Mở rộng đề xuất gói sang ngưỡng cố định; gói đã duyệt tự mở PR về repo | Hiện vẫn phải sửa / chép YAML tay | Tùng |
| 6 | Tra vùng lương theo địa bàn; trích phụ lục `modifies` tốt hơn | Giảm câu hỏi cho người dùng | Huy + Tú |
| 7 | Đưa upload luật cũ vào hàng chờ duyệt khi bật W05; tải lại checksum văn bản đang theo dõi | Đóng hai đường đi vòng cổng (#15, #16) | Khánh + Huy |

## 6. Cách làm việc của nhóm

- **Làm tốt:** đổi thiết kế khi số đo phản bác (thử bỏ BM25 khi thấy Hybrid kém hơn Dense với câu đời thường ở W1, thay agent vòng cố định bằng agent dùng
  công cụ ở W4); giữ phiên bản và nguồn của luật xuyên suốt; mọi tuần đều có file giới hạn.
- **Cần đổi:** tracker và báo cáo thường đi sau code; nhiều phần tập trung ở một hai người (W3 ở Huy, W4–W5 ở Tùng) nên
  phần "người phụ trách" chủ yếu là phân công trình bày; benchmark nặng hay bị dồn tới cuối tuần và bị máy chặn.
- **Đề xuất cho khóa sau:** chốt bộ test đóng băng và ngưỡng ngay ngày đầu tuần; chạy bench theo lịch thay vì chạy tay;
  review toàn nhánh trước khi viết báo cáo (tuần 5 review tìm ra 8 lỗi nghiêm trọng / quan trọng sau khi đã diễn tập đạt).
