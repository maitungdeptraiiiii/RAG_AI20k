# Kết quả benchmark PII 54 nhãn v2 — 16/11/2026

Đã tạo benchmark mới và chạy checkpoint BigMed thật trên RTX 3050 CUDA FP16, hoàn toàn offline. **Độ phủ kiểm thử đã mở rộng, nhưng model vẫn chưa đạt chất lượng bảo vệ PII production.** Không sửa dataset, threshold hoặc model sau khi xem điểm test.

## Dữ liệu

- [Dataset và hướng dẫn](../../datasets/pii_bigmed54_v2.README.md): 1,956 câu, 978 dev / 978 test, 19 nhóm tình huống; mỗi nhãn có đủ 14 kiểu câu đơn và tình huống kết hợp/âm.
- Test có 1,194 thực thể thuộc đúng 54 nhãn gốc, mỗi nhãn 17–53 thực thể, cùng 120 câu không có giá trị PII. 227 câu có quy ước phân loại hoặc ngữ cảnh thiếu tên trường còn mơ hồ, được báo cáo riêng nhưng vẫn giữ trong tổng điểm.
- [Ma trận phủ từng nhãn](coverage_matrix_test.csv) · [Manifest gốc](../../datasets/pii_bigmed54_v2.manifest.json).
- Gold và generator được đóng băng trước inference. Dataset SHA-256: `1fe9cd32b319b3a1a047f3b97f755b5ced8e6ff681d3d7214845556e1328314e`.

## Kết quả

| Chạy / mức chấm | Precision | Recall | F1 | Che trọn gold |
|---|---:|---:|---:|---:|
| BigMed — đúng 54 nhãn gốc | 33.06% | 20.10% | 25.00% | 28.98% |
| bigmed-model-all — masking ứng dụng | 38.80% | 22.40% | 28.41% | 25.59% |
| bigmed-hybrid-all — masking ứng dụng | 44.38% | 27.69% | 34.10% | 30.87% |
| bigmed-hybrid-legal — masking ứng dụng | 41.46% | 31.44% | 35.76% | 35.28% |
| regex-all — masking ứng dụng | 100.00% | 8.65% | 15.93% | 8.65% |

Không so trực tiếp hàng legal với all để kết luận model tốt hơn: all có 1,098 gold ứng dụng sau gộp tên/địa chỉ; legal chỉ yêu cầu che 703 gold, giữ 395 span theo policy. Chấm 54 nhãn gốc luôn có 1,194 gold. Raw label đúng và che đủ dữ liệu là hai phép chấm khác nhau.

### Nhận xét

- Raw BigMed có 240 TP, 486 FP, 954 FN. Chỉ **22/54 nhãn có ít nhất một TP exact** trên các câu đã thử; không có nghĩa model chỉ hỗ trợ chừng đó nhãn trong mọi ngữ cảnh. Xem [54 hàng kết quả](bigmed-model-all/per_label_54.csv).
- Lát cắt ít mơ hồ hơn vẫn có raw F1 **26.70%**; vì vậy không thể quy toàn bộ điểm thấp cho các nhãn mơ hồ.
- Các lượt model/all, hybrid/all và hybrid/legal cho kết quả raw 54 giống nhau: **True**. Chênh lệch masking ứng dụng đến từ rules, canonical grouping và policy, không phải ba checkpoint khác nhau.
- Regex đối chứng chỉ bao phủ một phần taxonomy 54 nhãn, nên recall thấp là điều cần ghi nhận khi so toàn bộ phạm vi; không dùng điểm này để nói regex sai ở mọi loại nó hỗ trợ.
- Không ghi nhận dự đoán dư trên 120 câu âm trong cả bốn lượt. Precision tổng vẫn thấp vì còn sai loại/ranh giới và dự đoán dư trong câu dương. Những câu âm này hữu hạn, chưa chứng minh khả năng tránh mọi false positive thực tế.
- Legal có **3/395 span dự kiến giữ lại bị che**; 3/403 câu có gold cần che rỗng theo policy bị che nhầm. Đây là lỗi cần xem ở file chi tiết, không bị loại khỏi điểm.
- Lát cắt họ tên + địa chỉ đầy đủ của hybrid/legal có F1 **85.23%**; bộ giãn ký tự có F1 **0.00%**. Các lát cắt cho biết nhóm cần cải tiến, không thay thế tổng điểm.

## Xem từng câu sau masking

Mở trực tiếp HTML trong trình duyệt; gõ PASSWORD, EMAIL, CREDITCARD, long_tail, error hoặc ID để lọc:

- [Riêng BigMed / all — HTML](bigmed-model-all/review.html) · [JSONL](bigmed-model-all/predictions.jsonl).
- [BigMed + regex / all — HTML](bigmed-hybrid-all/review.html) · [JSONL](bigmed-hybrid-all/predictions.jsonl).
- [Cấu hình ứng dụng hiện tại / legal — HTML](bigmed-hybrid-legal/review.html) · [JSONL](bigmed-hybrid-legal/predictions.jsonl).
- [Regex đối chứng / all — HTML](regex-all/review.html).

Mỗi dòng có câu gốc, gold gốc 54 nhãn, dự đoán gốc, spans ứng dụng, câu sau che, window count và số TP/FP/FN. Những giá trị này chỉ là dữ liệu tổng hợp; không đưa PII thật vào file xuất để chia sẻ công khai.

## Kiểm tra và giới hạn

- **19 tests passed**, gồm ma trận đủ 54 nhãn, support tối thiểu, không trùng nguyên văn/group/template ID giữa dev/test, tách pool tên gọi, offsets Unicode/spacing, checksum Luhn/IBAN, gộp gold ứng dụng, chính sách legal, scorer raw và HTML escaping.
- SHA dataset/generator và checksum code của cả bốn báo cáo đã được đối chiếu; mỗi file predictions có đủ 978 dòng. Không sửa `.env`, detector production hay index trong công việc benchmark này.
- 54 câu long_tail thực sự đi qua nhiều window ở mỗi lượt neural. Nhóm near_window_boundary chỉ kiểm tra vị trí gần giới hạn, không chứng minh từng nhãn đều bị cắt chính xác tại ranh giới token.
- Dữ liệu vẫn là tổng hợp theo ma trận, không phải corpus pháp lý thật được chuyên gia gán nhãn; các split vẫn chia sẻ dạng JSON/bảng và một số giá trị đóng. Có thể còn sai/mơ hồ ngữ nghĩa gold. Không thể bao quát mọi trường hợp thực tế.
- Chưa đo lại retrieval/citation, OCR engine hay latency toàn RAG. Thời gian trong report gồm raw + application inference với các câu dài, không so trực tiếp với P95 chat ngắn trước đây.
- Điểm trên bộ 300 mẫu cũ và bộ mới không so trực tiếp: số loại, độ khó, mật độ PII, cách chấm và ranh giới gold đã khác.

## Việc tiếp theo

Dùng predictions và dev để phân tích nhầm nhãn/ranh giới, thử ngưỡng hoặc fine-tune; giữ nguyên test để so sánh. Nếu dùng chính các lỗi test để sửa hành vi, cần một holdout độc lập mới cho nghiệm thu. Bổ sung reviewer và corpus thực được phép dùng trước khi quyết định triển khai production.
