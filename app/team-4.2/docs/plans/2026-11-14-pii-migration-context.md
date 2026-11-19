# Context review — Model-based PII masking

Ngày: 14/11/2026 (Asia/Saigon). Phạm vi: Phase 1, làm căn cứ cho [PRD](../superpowers/specs/2026-11-14-pii-model-migration-prd.md).

## 1. Tài liệu đã đọc trong `./docs`

Đã đọc toàn văn cả 8 file hiện có, kể cả các thư mục con nếu có; tại thời điểm rà soát không có tài liệu trong thư mục con.

| Tài liệu từ gốc repository | Điều ràng buộc công việc này |
|---|---|
| `docs/CURRICULUM.md` | Sản phẩm xuyên suốt ingestion → retrieval → generation → evaluation → agent/review; chứng minh lựa chọn bằng thí nghiệm; không commit PII thật. |
| `docs/EVALUATION.md` | Chốt nhãn/split/ngưỡng trước tuning; so sánh cùng dữ liệu và snapshot; báo cáo latency, failure analysis; LLM judge không phải ground truth. |
| `docs/ASSESSMENT.md` | Tách kết quả đã đo khỏi mục tiêu/giả thuyết; có reproduction steps và giới hạn. |
| `docs/WORKING-AGREEMENTS.md` | Mỗi task có owner/reviewer khác nhau; cập nhật config/README và bằng chứng trước Done. |
| `docs/GIT-WORKFLOW.md` | Scope Team 4.2, PR/review trước merge; kiểm tra link cho thay đổi chỉ có tài liệu. Không tự push/merge trong công việc này. |
| `docs/TERMINOLOGY.md` | Viết tiếng Việt, giữ thuật ngữ kỹ thuật; trạng thái task và ADR theo quy ước. |
| `docs/PROGRESS.md` | Đây là tổng quan khóa học còn ghi Not started, không phải bằng chứng trạng thái code hiện tại. |
| `docs/REFERENCES.md` | Các thư viện là nguồn tham khảo, không bắt buộc thêm framework; kiểm tra tài liệu đúng phiên bản khi triển khai. |

Tài liệu gốc không mô tả đủ kiến trúc ứng dụng luật. Đã đọc bổ sung `app/team-4.2/docs/WORKFLOW_WEEK_3.md`, `docs/plans/week-02/W02-02f-pii.md`, các phần liên quan trong `tech_stack.md`, `WORKFLOW_WEEK_2.md`, `SCHEMA_AND_INTERFACES.md`, `MULTIHOP_AGENT.md` và đối chiếu mã nguồn. Không tuyên bố đã đọc toàn bộ mọi tài liệu trong `app/team-4.2/docs`.

## 2. Mục tiêu sản phẩm hiểu từ tài liệu

- Hỏi đáp pháp luật Việt Nam từ kho có nguồn, citation và phiên bản theo thời gian; không tự kết luận khi thiếu căn cứ.
- Nạp tài liệu có cấu trúc, bảng và PDF scan, ghi nhận chất lượng và provenance để review.
- Hỗ trợ soát hợp đồng lao động: xác minh dữ kiện, nối điều khoản với luật, trình bày rủi ro/quyền lợi có bằng chứng và điều kiện. Hợp đồng riêng không nhập vào kho luật chung.
- Đánh giá retrieval, generation, agent và dữ liệu bằng bộ nhãn có thể chạy lại; thiết kế trong tài liệu không tự chứng minh tính năng đã hoàn thành.
- Nâng cấp PII để nhận ra ngữ cảnh tiếng Việt, giảm bỏ sót nhưng giữ thông tin cần thiết cho lập luận luật.
- Ràng buộc người dùng đã chốt: inference PII nội bộ; GPU RTX 3050, VRAM 4 GB. Chưa đo hiệu năng hay xác nhận cấu hình driver/runtime.

## 3. Kiến trúc hiện tại đã đối chiếu code

| Luồng | Kiến trúc và điểm PII |
|---|---|
| Tài liệu thường | Loader/OCR → `RAGPipeline.prepare()` → `mask_pages()` → quality → chunk/contextual enrichment → embedding/BM25/Qdrant. Có cờ tắt mask nên đây không phải invariant tuyệt đối. |
| Chat baseline | `_prepare_query()` che câu hỏi/history trước condense, HyDE, retrieval/rerank và LLM; mở che câu trả lời sau cache, có `_StreamUnmasker`. |
| Chat luật trên UI hiện tại | `handle_chat()` → `_sync_chat()`/`_sync_stream()` → `TemporalQA`; câu hỏi được che trước timeline/retrieval/LLM, ghi log trước mở che. Kho phiên bản chưa sẵn sàng thì báo lỗi. |
| Think trên UI hiện tại | `_think_json()`/`_think_stream()` → `run_store_agent()`; che câu hỏi/history trước agent. `_sync_ask()` nhánh agent và `_sync_agent_stream()` là helper còn gọi thẳng agent; không suy diễn chúng là tuyến UI chính đang rò rỉ. |
| Hợp đồng | `MaskState(prefix="HD_")`, `mask_payload()`/`ask_json()`, query tra luật và agent adapter; graph build che title/text, validator kiểm tra thuộc tính. |
| Kho luật có phiên bản | UploadService lưu draft text chưa che; parser/builder/snapshot là đường riêng với ingest tài liệu thường. Cần audit bản dùng cho index/context/graph, không mặc định được bảo vệ bởi `mask_pages()`. |

Retrieval dùng BM25 + dense, RRF và rerank tùy cấu hình. Kho luật có snapshot/phiên bản; hợp đồng có tree, facts, operation log và graph tùy chọn. UI/server hiện dùng Starlette; tài liệu Sprint 1 còn nêu Streamlit và model cũ nên không dùng chúng làm nguồn duy nhất cho runtime. `config.py` hiện có embedding/LLM/OCR bên ngoài; yêu cầu PII local không đồng nghĩa toàn bộ RAG offline.

## 4. Hiện trạng và khoảng trống PII

- `quality/pii.py`: regex/context/header cho email, phone, CCCD, CMND, MST, bank và tên sau nhãn; chưa có model inference. Tên tự do, địa chỉ và lỗi OCR là khoảng trống cần đo.
- `MaskState`: mapping hai chiều trong RAM, prefix tài liệu/USER_/HD_; không phải anonymization không thể đảo ngược. Không hợp nhất người chỉ vì tên giống nhau.
- `apply.py` xử lý bảng trước, text sau và thay giá trị đã biết; chưa phải cơ chế nhận diện ngữ cảnh toàn tài liệu bằng model.
- Gemini OCR gửi ảnh gốc ra ngoài trước masking. `TesseractConfidence` đang là tín hiệu chất lượng local, không mặc định là adapter OCR nội bộ hoàn chỉnh.
- Bản nguồn, draft và hợp đồng chọn persist có thể chứa PII gốc. `contracts/store.py` lưu original, text, facts và reports; không được nói mọi PII gốc chỉ tồn tại trong RAM. Yêu cầu không lưu mapping không đồng nghĩa không lưu tài liệu gốc.
- `contracts/structure.py` import private `_spans`; đổi detector phải giữ ý nghĩa loại trừ PII khỏi số liệu hợp đồng, tránh chạy model lặp theo từng node.
- Test PII hiện có bao phủ ingest/query/history/stream/temporal/contract/graph ở nhiều mức. Chưa chạy lại trong Phase 1–2, chưa có benchmark model hay evidence GPU.

## 5. Giả định đề xuất để viết PRD

Phạm vi thiết kế bao gồm ingest, chat/history, temporal, agent, hợp đồng và các bản dẫn xuất dùng bởi dịch vụ; triển khai theo từng luồng ở Phase 3. Giả định một tiến trình phục vụ inference GPU, tối đa 2 request chat đồng thời và một job ingest xếp hàng; owner tích hợp Team 4.2 và reviewer độc lập sẽ được gán trước triển khai. Các giả định này chưa được người dùng xác nhận.

Chưa biết CPU/RAM, lưu lượng thực, kích thước tài liệu, quyền lưu PII của từng nguồn và nhu cầu triển khai khác máy. PRD đưa ngưỡng nghiệm thu đề xuất, không biến những điều chưa biết thành kết quả đo.
