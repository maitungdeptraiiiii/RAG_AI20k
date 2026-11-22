# Báo cáo tuần 2 — Team 4.2

## Scope and version

- **Team:** 4.2 — lĩnh vực: **hỏi đáp văn bản luật Việt Nam**; tuần 2 mở rộng pipeline theo hướng kiểm soát chất lượng dữ liệu, văn bản có phiên bản theo thời gian và câu hỏi nhiều bước.
- **Thành viên và đóng góp** (theo commit trong `app/`, `evals/`, `data/`, `scripts/` team-4.2):

| Ký hiệu | Họ tên | Đóng góp chính |
|---|---|---|
| A | Mai Phan Anh Tùng | OCR, kiểm tra chất lượng extraction và luồng upload hai pha (`0ed3a357`) |
| B | Nguyễn Gia Khánh | Legal Version Builder, kho luật có phiên bản và workflow review (`4cfb5650`) |
| C | Lương Quang Huy | Temporal Legal QA; agent multi-hop opt-in và đánh giá hard-25 (`ebbc41ab`, `a36935c9`, `3a974325`) |
| D | Nguyễn Quốc Tuấn | Fixtures Data Quality, manifest, labels, data inventory và bộ câu hỏi kiểm thử (`f90c4eb9`) |
| E | Nguyễn Anh Tú | Ingest bảng CSV/XLSX/DOCX; che PII; validation số/bảng; benchmark carry-over và runner đánh giá chất lượng (`99a6ae42`, `4d92bcb2`, `290cb619`, `bc820e4f`, `b913025b`) |

- **Mục tiêu tuần:** xây dựng fixtures và nhãn lỗi; ingest OCR/bảng có cấu trúc, che PII và kiểm tra chất lượng; dựng kho luật có phiên bản, hỏi đáp theo mốc thời gian và agent multi-hop thử nghiệm.
- **Đã hoàn thành:**
  - Tạo 30 fixtures có manifest/labels, gồm văn bản thường, bảng CSV/XLSX, DOCX và scan; có inventory, câu hỏi fixture và benchmark carry-over.
  - Pipeline nhận CSV/XLSX/DOCX table, OCR, kiểm tra extraction, che PII trước khi indexing/logging; upload hai pha hiển thị kết quả kiểm tra trước khi hoàn tất nhập dữ liệu.
  - Phát hiện PII, lỗi số/locale/tổng, thiếu đơn vị hoặc kỳ của bảng và trang OCR confidence thấp; kết quả chạy được lưu dưới `evals/team-4.2/results/w02-quality/`.
  - Dựng kho luật bất động sản có phiên bản, crawler, parser thao tác sửa đổi/bãi bỏ, hàng đợi review và trang `/review`.
  - Temporal QA lọc văn bản theo hiệu lực trước retrieval và chạy end-to-end trên bộ 18 câu bất động sản.
  - Agent multi-hop có cơ chế opt-in, truy hồi/kiểm chứng theo vòng và trả trạng thái an toàn khi thiếu căn cứ.
- **Chưa hoàn thành:** chưa có detector cho `dedup.near`, `version.ambiguous`, `flow.structure_loss`; OCR chưa có bộ trang luật tự tạo/chưa tối ưu prompt Gemini cho bảng và heading; kho luật còn thao tác `pending`/`needs_review`; agent multi-hop còn lỗi output/tool và chưa đưa đủ gold vào final context; chưa có slides hoặc video demo.
- **Commit / snapshot / cấu hình:**
  - Commit chính: `f90c4eb9`, `0ed3a357`, `99a6ae42`, `4d92bcb2`, `290cb619`, `bc820e4f`, `b913025b`, `4cfb5650`, `ebbc41ab`, `a36935c9`, `3a974325`.
  - Fixture và nhãn: [`data/team-4.2/fixtures/`](../../../data/team-4.2/fixtures/) và [`labels.jsonl`](../../../data/team-4.2/fixtures/labels.jsonl). Chi tiết inventory: [`data_inventory.md`](data_inventory.md).
  - Cấu hình OCR: Tesseract 5.5 `vie`, Gemini 2.5 Flash và MinerU 4.1.7. Temporal retrieval dùng BM25 + Dense Jina v5 + HyDE + rerank trong cấu hình hybrid.
- **Chạy lại:** hướng dẫn đầy đủ nằm trong [tổng hợp OCR](../../../evals/team-4.2/results/w02-ocr-summary/README.md) và [Temporal QA](../../../evals/team-4.2/results/w02-temporal-qa/README.md).

  ```bash
  python evals/team-4.2/runners/score_w02_quality.py
  python evals/team-4.2/runners/run_temporal_eval.py --fixture
  # Chạy kho thật cần .env và --legal-dir; xem README Temporal QA.
  ```

## Design decisions

| Bài toán | Lựa chọn | Phương án đã cân nhắc | Trade-off |
|---|---|---|---|
| Ingest tài liệu | Upload hai pha: phân tích/chấm chất lượng trước, rồi mới ingest | Ingest ngay khi upload | Người dùng thấy cờ rủi ro và có thể dừng trước khi dữ liệu đi vào index; luồng phức tạp hơn. |
| PII | Mask trước indexing và logging | Chỉ che ở UI | Giảm rủi ro rò PII trong index/log, nhưng có thể giảm ngữ cảnh truy hồi. |
| OCR | MinerU local mặc định; đối chiếu Gemini cho trang rủi ro/low confidence | Một engine duy nhất | MinerU giữ dữ liệu tại chỗ và tốt về cấu trúc; Gemini đọc tiếng Việt tốt hơn nhưng có chi phí, gửi dữ liệu ra ngoài và có thể bị RECITATION. |
| Luật theo thời gian | Dựng timeline hiệu lực, lọc trước mọi nhánh retrieval/rerank | Tìm kiếm trước, lọc sau | Ngăn văn bản sai thời điểm vào context; cần parser phiên bản và review thao tác phức tạp. |
| Multi-hop | Agent opt-in, có verifier và trả `partial`/`clarify` khi thiếu bằng chứng | Tự động trả lời mọi câu | An toàn hơn nhưng latency và số lần gọi model tăng; chất lượng hiện chưa đủ để làm nguồn chân lý. |

## Evaluation

### Data quality

Dataset gồm 30 fixtures có nhãn dev/test. Một match yêu cầu cùng `fixture_id` và cùng mã issue. Các số chính dùng split **test**.

| Cấu hình | Nhóm / số mẫu | Precision | Recall | Kết quả |
|---|---:|---:|---:|---|
| Detector đang có trong pipeline (PII/numeric/table/OCR) | test / 8 nhãn dương | 1.00 | 1.00 | TP 8, FN 0, FP 0 |
| Toàn bộ mã issue trong labels | test / 11 nhãn dương | 1.00 | 0.73 | TP 8, FN 3, FP 0 |
| Detector đang có trong pipeline | dev / 3 nhãn dương | 1.00 | 1.00 | TP 3, FN 0, FP 0 |
| Toàn bộ mã issue trong labels | dev / 6 nhãn dương | 1.00 | 0.50 | TP 3, FN 3, FP 0 |

Nguồn: [W02 quality summary](../../../evals/team-4.2/results/w02-quality/summary.md). Recall toàn bộ thấp vì ba loại lỗi chưa có detector, không phải detector hiện có bỏ sót trên split này.

### OCR

Benchmark dùng 159 trang OCR tiếng Việt, 20 trang cấu trúc chung và tập kiểm tra chéo MDPBench-VI. Kết quả tiêu biểu:

| Cấu hình | Nhóm / số trang | Chỉ số | Kết quả | Chi phí / giới hạn |
|---|---:|---|---:|---|
| Gemini 2.5 Flash | OCR tiếng Việt / 159 | CER | **3.95%** | 0.247 USD/199 trang; ảnh rời máy |
| Tesseract | OCR tiếng Việt / 159 | CER | 5.79% | Chạy CPU, miễn phí |
| MinerU 4.1.7 | OCR tiếng Việt / 159 | CER | 7.09% | Chạy local, miễn phí |
| MinerU 4.1.7 | OmniDocBench / 52 bảng | TEDS / TEDS-S | **93.0% / 96.6%** | Tốt nhất về cấu trúc trên tập này |
| Gemini 2.5 Flash | MDPBench-VI / 20 trang chung | điểm script chính thức | **80.4** | Tốt nhất trên tập tiếng Việt chung |

Nguồn và điều kiện chạy: [W02 OCR summary](../../../evals/team-4.2/results/w02-ocr-summary/README.md). Mẫu OCR cấu trúc còn nhỏ; không suy rộng các số này thành chất lượng cho toàn bộ văn bản luật.

### Legal Version Builder và Temporal QA

- Crawler kho bất động sản xác nhận thêm 9 văn bản, loại 42 ứng viên không xác nhận được quan hệ, 34 văn bản dưới luật và 15 văn bản thiếu nội dung.
- Bản dựng có khoảng 16.900 phiên bản điều khoản `verified`; các thao tác chưa chắc chắn được đưa vào review thay vì tự áp dụng.
- Temporal QA dùng 18 câu về các luật Đất đai, Nhà ở và Kinh doanh bất động sản qua mốc chuyển giao 01/08/2024.

| Cấu hình | Nhóm / số câu | Độ đúng mốc | Độ đúng phiên bản | Khác |
|---|---:|---:|---:|---|
| Kho mẫu, test tự động | 18 | 18/18 (100%) | 18/18 (100%) | Không cần LLM |
| Kho thật, BM25 | 18 | 18/18 (100%) | 17/18 (94.4%) | 11 `cannot_conclude` |
| Kho thật, Hybrid + HyDE + rerank | 18 | 18/18 (100%) | **18/18 (100%)** | 6 `cannot_conclude`, 16.7 giây/câu trung bình |

Nguồn: [Legal Version Builder](../../../evals/team-4.2/results/w02-legal-builder/README.md) và [Temporal QA](../../../evals/team-4.2/results/w02-temporal-qa/README.md). Chỉ số phiên bản kiểm tra việc văn bản kỳ vọng có trong top-10 và không có văn bản sai hiệu lực; không thay thế đánh giá pháp lý của chuyên gia.

### Multi-hop agent

Đánh giá trên 10 câu hard-25 mà baseline thiếu một phần gold: candidate recall trung bình **0.667**, chỉ **2/10** câu có toàn bộ gold trong candidate pool và **0/10** câu có toàn bộ gold trong final context. Kết quả này là benchmark chẩn đoán, không phải bằng chứng agent trả lời đúng. Nguồn: [`summary.json`](../../../evals/team-4.2/results/multihop-agent-missing-gold-eval/summary.json).

## Failure analysis

| Case | Kỳ vọng / thực tế | Bằng chứng | Bước gây lỗi | Cách sửa / hành động tiếp theo |
|---|---|---|---|---|
| `dedup.near`, `version.ambiguous`, `flow.structure_loss` | Có nhãn nhưng pipeline không phát hiện | 6 FN trên dev+test | Chưa có detector | Thêm detector và test regression; không diễn giải recall toàn bộ là chất lượng hoàn chỉnh. |
| Gemini RECITATION | Trang `vi_textbook_38` chỉ trả khoảng 1/3 trang | `truncated_or_recitation` trong benchmark OCR | Ràng buộc từ engine API | Fallback sang MinerU local cho trang bị cờ. |
| MinerU sai dấu hợp lệ bề mặt | Ví dụ `Tuyên bố` → `Tuyên bổ` | Phân tích lỗi OCR | OCR tiếng Việt có lỗi dấu khó bắt bằng rule | Đối chiếu Gemini cho trang có số/ngày/“Điều N” hoặc confidence thấp. |
| Temporal t15 | Lấy đúng phiên bản nhưng citation không hợp lệ nên `cannot_conclude` | `answers.jsonl` trong W02 Temporal QA | Citation/generation | Sửa kiểm tra citation và mở rộng retrieval theo tên điều. |
| Multi-hop hard-25 | 5 lỗi `OutputError`/`tool_failure`, final context thiếu gold ở mọi mẫu | `multihop-agent-missing-gold-eval/summary.json` | Điều phối agent, tool output và giới hạn vòng | Giữ opt-in; harden tool schema/parse, đo lại sau khi bổ sung candidate coverage. |

## Findings and limitations

**Dữ liệu hỗ trợ:** detector hiện có đạt 8/8 TP trên test, nhưng chỉ với các loại issue đã được cài đặt. Temporal filter loại được văn bản sai hiệu lực trước retrieval và hybrid cải thiện độ đúng phiên bản từ 17/18 lên 18/18. Trong OCR, Gemini tốt nhất về nhận chữ tiếng Việt, còn MinerU nổi trội về cấu trúc bảng trên OmniDocBench.

**Giới hạn:** fixtures và benchmark OCR/temporal còn nhỏ; độ đúng temporal không đồng nghĩa câu trả lời pháp lý đúng; kho luật vẫn có mục chờ review; benchmark multi-hop cho thấy agent chưa đủ tin cậy để tự đưa kết luận; chưa có demo/slides.

**Hành động tiếp theo**

| Việc | Owner |
|---|---|
| Bổ sung detector near-duplicate, version ambiguity và structure loss; mở rộng fixtures | Nguyễn Quốc Tuấn + Nguyễn Anh Tú |
| Hoàn thiện fallback/đối chiếu OCR và benchmark trang luật | Mai Phan Anh Tùng |
| Harden multi-hop agent, sửa output/tool failure và đo lại hard-25 | Lương Quang Huy |
| Xử lý hàng đợi review, tăng độ phủ sửa đổi luật và rà soát pháp lý | Nguyễn Gia Khánh |
