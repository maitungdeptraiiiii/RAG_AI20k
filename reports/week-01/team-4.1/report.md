# Báo cáo tuần 1 — Team 4.1

Tuần 1 có baseline RAG end-to-end trên một PDF (VinFast Theon, 78 trang). Trên 21 câu có bằng chứng, BM25 đạt Recall@5 cao nhất (0,9286) và Hybrid RRF đạt MRR@5 cao nhất (0,7714). Chênh lệch chỉ 1–2 câu nên chưa đủ để kết luận method nào tốt hơn. Các lỗi đã phân tích chưa được sửa hay chạy lại.

## Scope and version

**Team:** 4.1. **Thời gian:** 30/10/2026 – 05/11/2026. **Mentor:** anh Mạnh, anh Cường, anh Hiếu.

| Thành viên | Phụ trách | Đầu ra chính |
|---|---|---|
| Cuong | Ingestion | Parse PDF/Markdown, chunk, lưu PostgreSQL, xuất snapshot |
| Dung | Retrieval | BM25, Dense (pgvector), Hybrid RRF, run file, data contract |
| Duong | Generation | Client LLM, prompt có version, citation `[n]`, phân loại behavior |
| Minh | UI và tích hợp | FastAPI, Streamlit, service giả `USE_FAKES` |
| Huy | Evaluation | Bộ câu hỏi, chấm retrieval và generation, failure analysis |

**Mục tiêu:** dựng app RAG baseline end-to-end và đo được từng bước, chưa làm Agent. Trạng thái theo [checklist tuần 1](../../../weeks/week-01/README.md):

| Yêu cầu | Trạng thái | Bằng chứng / còn thiếu |
|---|---|---|
| UI upload → ingest → hỏi → trả lời có citation | Hoàn thành | Commit `939eaf9`; đã chạy end-to-end trên service thật và đã demo |
| BM25, Dense, Fusion có kết quả riêng | Hoàn thành | [Ba run file](../../../evals/team-4.1/results/runs/) và [báo cáo retrieval](../../../evals/team-4.1/results/snap-20261102-e41ee057__b78f0058__retrieval-eval.md) |
| Evaluation ≥10 câu, Recall@5, MRR@5, ≥3 failure cases | Hoàn thành | 24 câu, 7 failure cases ở dưới. [Báo cáo evaluation](evaluation.md) do Nguyễn Quang Huy thực hiện |
| README cài đặt, chạy lại; cấu hình mẫu không có bí mật | Hoàn thành | [Quickstart](../../../app/team-4.1/docs/QUICKSTART.md), [`.env.example`](../../../app/team-4.1/.env.example); chạy được trên máy sạch, các thành viên không báo lỗi cài đặt |
| 5–10 slides | Vượt yêu cầu | [Deck](slides.pdf) hiện có 14 slide |

**Chưa làm trong tuần 1:** Agent tự quyết định vòng lặp, PDF scan/OCR, bảng và hình, nhiều nguồn dữ liệu. Lĩnh vực sơ bộ cho các tuần sau là trợ lý mua và sử dụng xe VinFast ([SPEC](../../../app/team-4.1/SPEC.md), bản nháp). Phạm vi mẫu xe chưa chốt.

**Phiên bản:**

| Mục | Giá trị |
|---|---|
| Commit báo cáo | `8e57d0b` trên nhánh `team4.1` |
| Commit lúc chấm evaluation | `350f3e69`, working tree có thay đổi chưa commit |
| Commit tạo run retrieval | Không được ghi lại trong schema cũ |
| Tag nghiệm thu | Chưa có |
| Config | [`configs/base.yaml`](../../../app/team-4.1/configs/base.yaml), [prompt `answer.v2`](../../../app/team-4.1/configs/prompts/answer.v2.md) |
| Snapshot | `snap-20261102-e41ee057`: 1 PDF, 127 chunk |
| Chunking | Cố định 800 ký tự, overlap 100 |
| Retrieval | Config hash `b78f0058`: `top_k` 5, `rrf_k` 60, 50 ứng viên mỗi bên |
| Embedding | `openai/text-embedding-3-small` theo cấu hình; model thực tế của run không được lưu |
| Generation | OpenRouter, `openai/gpt-4o-mini`, prompt `answer.v2`, temperature 0, `max_tokens` 1024, tối đa 5 context chunk |

**Chạy lại:** làm theo [Quickstart](../../../app/team-4.1/docs/QUICKSTART.md) để tạo snapshot, sau đó dùng các lệnh trong [mục Chạy lại của báo cáo evaluation](evaluation.md#chạy-lại). Bước chấm retrieval từ run file có sẵn không cần API hay DB. Ngày 2026-11-05, tại commit `8e57d0b`, `ruff check .` sạch và `pytest tests/unit` đạt 250/250. Integration test không được chạy cho báo cáo này.

**Slides:** [PDF](slides.pdf), [HTML](slides.html), [bản gốc](https://claude.ai/artifact/58KH26iLuZfTNmiimWoWRZ).

## Design decisions

| Bài toán | Lựa chọn | Trade-off |
|---|---|---|
| Giữ nguồn để citation mở đúng chỗ | Giữ số trang vật lý của PDF, chuẩn hóa Unicode NFC | Khác số in trên trang: sách Theon lệch 6 trang |
| Chia tài liệu | Chunk cố định 800 ký tự, overlap 100 | Đơn giản và lặp lại được, nhưng chia không theo ý, ý nhỏ dễ bị loãng |
| Tìm theo từ khóa tiếng Việt | BM25Okapi, tách theo âm tiết, giữ dấu | Không cần API, nhưng khác chữ là không khớp |
| Tìm theo nghĩa | `text-embedding-3-small`, pgvector, quét toàn bảng | Dữ liệu tuần 1 nhỏ nên chưa cần index HNSW; không đặt ngưỡng nên luôn trả đủ `top_k` |
| Gộp hai thang điểm khác nhau | RRF chỉ dùng thứ hạng, `rrf_k` 60 | Không cần chuẩn hóa điểm, nhưng có thể đẩy chunk đúng ra khỏi top 5, như q-manual-009 |
| Trả lời có căn cứ | Marker `[n]` trỏ về chunk, ba behavior `answer` / `clarify` / `abstain` | Code kiểm tra được marker có tồn tại, không kiểm tra được marker có đúng nghĩa |
| Nhãn không phụ thuộc chunk | Chấm evidence theo trang hoặc mục | Đổi chunk size không hỏng nhãn, nhưng đúng trang chưa chắc đúng đoạn |
| Làm song song khi module chưa xong | UI Streamlit gọi FastAPI qua HTTP, có service giả `USE_FAKES` ([ADR-0002](../../../app/team-4.1/docs/adr/0002-ui-streamlit.md)) | Nhanh và thuần Python, nhưng ít tùy biến |

## Evaluation

**Dataset:** 24 câu split dev trên một PDF, gồm 21 `answer`, 2 `abstain`, 1 `clarify`. Nguyễn Quang Huy thực hiện phần nhãn ([bảng nhãn](../../../evals/team-4.1/datasets/theon-question-review.md)). Bộ này dùng để phát triển, không dùng làm test mù.

**Retrieval:** chấm 21 câu có bằng chứng, theo đơn vị trang vật lý, cùng câu hỏi và snapshot. Ba câu `abstain`/`clarify` được loại khỏi Recall@5 và MRR@5.

**Generation:** chạy lại từ top 5 Hybrid đã lưu, không đưa ground truth vào prompt. Nguyễn Quang Huy thực hiện phần chấm, dựa trên câu trả lời và cited chunks theo rubric. Điểm nội dung và citation chưa tự động tái lập được.

### Kết quả tổng

| Cấu hình | Nhóm / số câu | Recall@5 | MRR@5 | Độ đúng/citation | Latency | Chi phí |
|---|---|---:|---:|---|---:|---|
| BM25 | Tất cả / 21 | 0,9286 | 0,7103 | N/A | 0,05 ms | Không gọi API |
| Dense | Tất cả / 21 | 0,8651 | 0,6500 | N/A | 1.391,86 ms | Chưa ghi nhận |
| Hybrid RRF | Tất cả / 21 | 0,8968 | 0,7714 | Xem bảng generation | 4,86 ms | Chưa ghi nhận |

Latency lấy từ run file, chỉ để tham khảo: cache và mạng không được kiểm soát nên không phải benchmark. Hybrid 4,86 ms thấp hơn Dense vì điều kiện này, không có nghĩa Hybrid nhanh hơn Dense.

### Kết quả theo nhóm câu hỏi

| Nhóm | Số câu | BM25 Recall@5 / MRR@5 | Dense Recall@5 / MRR@5 | Hybrid Recall@5 / MRR@5 |
|---|---:|---|---|---|
| manual | 15 | 1,0000 / 0,7056 | 0,8667 / 0,5878 | 0,9333 / 0,7467 |
| maintenance | 3 | 1,0000 / 1,0000 | 1,0000 / 1,0000 | 1,0000 / 1,0000 |
| multi_hop | 3 | 0,5000 / 0,4444 | 0,7222 / 0,6111 | 0,6111 / 0,6667 |

Số câu tìm đủ toàn bộ bằng chứng: BM25 19/21, Hybrid 18/21, Dense 17/21. Nhóm `multi_hop` yếu nhất ở cả ba method, nhưng chỉ có 3 câu.

### Generation trên Hybrid

| Tiêu chí | Kết quả | Mẫu số |
|---|---:|---|
| Nội dung | 16 đạt, 1 một phần, 4 không đạt | 21 câu `answer` |
| Behavior khớp kỳ vọng | 19/24 | Toàn bộ dataset |
| Behavior ở nhóm câu `abstain`/`clarify` | 2/3 | 3 câu |
| Groundedness | 17/20 | Output có phát biểu thực tế |
| Citation coverage | 17/20 | Output có phát biểu thực tế |
| Cấu trúc citation | 24/24 | Toàn bộ dataset |

Citation coverage xét các citation kết hợp, không đo độ chính xác từng marker. Ba câu có marker phụ yếu (q-manual-002, 004, 008) được ghi riêng trong [bảng chấm](../../../evals/team-4.1/results/generation-review.md). Sử dụng 34.020 token input và 1.497 token output. Latency generation trung bình khoảng 2.043 ms. Chi phí USD: N/A vì client chưa ghi nhận.

## Failure analysis

Tất cả cột "Cách sửa" là hướng sẽ thử. **Chưa case nào được sửa hay chạy lại để so sánh trước/sau**, nên nguyên nhân vẫn là giả thuyết. Chi tiết ở [REVIEW-NOTES](../../../evals/team-4.1/results/REVIEW-NOTES.md).

| Case | Kỳ vọng / thực tế | Bằng chứng | Bước gây lỗi | Cách sửa / kết quả chạy lại |
|---|---|---|---|---|
| q-multi_hop-001 | Cần p34, p35, p36. BM25 Recall 0, Dense 2/3, Hybrid 1/3 | Run file ba method: Hybrid có p36, thiếu p34–35 | Retrieval | Thử tách truy vấn theo từng bước hoặc lấy thêm đoạn liền kề. Chưa chạy lại |
| q-manual-009 | Cần p69 mục 7.2. BM25 có p69 ở hạng 4; Dense và Hybrid không có trong top 5 | Hybrid trả p61, p33, p57, p55, p27 | Retrieval, ở bước xếp hạng hoặc fusion | Xuất candidate ranks, thử trọng số fusion hoặc rerank. Chưa chạy lại |
| q-multi_hop-003 | Đáp án 12 ký tự, khắc trên thân động cơ. Output trả 15 ký tự, ở nhãn mác | Cả ba method thiếu p73; output cite mục lục p5, không hỗ trợ phát biểu | Retrieval, sau đó generation không báo thiếu phần này | Thử truy vấn từng nhánh; yêu cầu đánh dấu từng phần thiếu nguồn. Chưa chạy lại |
| q-manual-005 | Cần trả lời không để sạc đang kết nối trong cốp. Output vừa nói không có thông tin vừa trích đúng cảnh báo p29, behavior `abstain` | Context có đủ nội dung | Generation / behavior | Xem lại prompt và prefix. [Debug](../../../evals/team-4.1/results/generation/behavior-debug-01/README.md) bên dưới, chưa sửa |
| q-manual-012 | Cần cấm kéo rê, nêu nguy cơ và cách vận chuyển. Output phủ nhận có thông tin rồi lại trích quy định, thiếu nguy cơ | p71 đã có trong context | Generation / behavior | Thử tách quy tắc "không được làm" khỏi "không đủ dữ liệu". Debug bên dưới, chưa sửa |
| q-maintenance-003 | Nội dung phân biệt xăng/SAE90 đúng, nhưng behavior phải là `answer`, thực tế `abstain` | Output khớp p66, sai nhãn behavior | Generation / behavior | Kiểm tra việc dùng `ABSTAIN` khi từ chối hành động. Debug bên dưới, chưa sửa |
| q-missing_info-001 | Nên nói sách không có số khung cá nhân. Output yêu cầu người dùng cung cấp số khung, behavior `clarify` | Không bịa nhưng không đáp ứng rubric | Generation / behavior | Phân biệt dữ liệu cá nhân ngoài corpus với câu có thể hỏi lại. Chưa chạy lại |

**Debug bổ sung:** chạy lại q-manual-005, q-manual-012 và q-maintenance-003 với raw output. Cả ba đều bắt đầu bằng `ABSTAIN:` do LLM phát ra và parser xử lý đúng. Kết luận này chỉ áp dụng cho lần chạy mới; baseline cũ không lưu raw output nên không thể suy ngược, và điểm baseline giữ nguyên.

## Findings and limitations

**Dữ liệu ủng hộ:**

- BM25 và Dense hỏng ở các câu khác nhau: trong top 5, BM25 có p69 của q-manual-009 mà Dense thì không, còn Dense có p35–36 của q-multi_hop-001 mà BM25 thì không.
- Hybrid không phải lúc nào cũng tốt hơn từng method: ở q-manual-009, BM25 tìm thấy p69 nhưng Hybrid không.
- Một số lỗi behavior không đến từ thiếu tài liệu: ở q-manual-005 và q-manual-012, bằng chứng đã có trong context mà output vẫn phủ nhận có thông tin.

**Dữ liệu chưa đủ để kết luận:**

- Method nào tốt hơn, vì chênh lệch chỉ 1–2 câu trên 21 câu.
- Nguyên nhân của từng lỗi retrieval, vì chưa xuất candidate ranks và chưa chạy so sánh từng thay đổi.
- Hệ thống có hallucinate hay không: kết quả chỉ phản ánh mẫu nhỏ này.

**Giới hạn:**

- Một PDF, 24 câu dev; q-manual-013 và q-manual-016 gần trùng nhau.
- Đúng trang chưa chắc đúng đoạn. Báo cáo chỉ bù phần này bằng cách đọc cited chunks ở khâu generation.
- Chưa đánh giá generation trên BM25 và Dense, test mù, nhiều nguồn, độ ổn định qua nhiều lần chạy, hay regression sau sửa.
- Chưa có commit và model thực tế của lần tạo run retrieval. Chấm evaluation trên working tree có thay đổi chưa commit.
- Chưa có chi phí USD. Latency chưa đo trong điều kiện kiểm soát.

**Rủi ro còn lại:** lỗi âm thầm vẫn tạo ra chunk hợp lệ, và câu trả lời có citation chưa chắc được citation đó hỗ trợ, nên cả hai không tự lộ ra ở bước kiểm tra cấu trúc.

**Việc tiếp theo:**

| Việc | Owner | Nguồn |
|---|---|---|
| Xuất candidate ranks, thử truy vấn theo nhánh và fusion/rerank; đo từng thay đổi trên toàn bộ dev | Dung | q-multi_hop-001, q-multi_hop-003, q-manual-009 |
| Sửa cách dùng `ABSTAIN` và đánh dấu từng phần thiếu nguồn; chạy lại để so sánh | Duong | q-manual-005, q-manual-012, q-maintenance-003, q-multi_hop-003 |
