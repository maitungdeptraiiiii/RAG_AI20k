# Báo cáo tuần 2 — Team 4.1

Tuần 2 mở rộng từ 1 PDF (VinFast Theon) lên 51 tài liệu của 15 mẫu xe, 15.015 chunk. Hai thay đổi có tác động lớn nhất trên 147 câu: **lọc theo xe** (BM25 strict@5 0,39 → 0,73, rò số liệu sang xe khác 69% → 7%) và **rerank** (Hybrid strict@5 0,72 → 0,84). Chunk theo cấu trúc tốt hơn chunk cố định ở HDSD nhưng kém ở sổ bảo hành. Bộ kiểm tra chất lượng dữ liệu bắt được 10/14 lỗi cài sẵn và báo nhầm 1.

## Scope and version

**Team:** 4.1. **Thời gian:** 06/11/2026 – 12/11/2026. **Mentor:** anh Mạnh, anh Cường, anh Hiếu.

| Thành viên                | Đầu ra chính trong tuần (theo commit)                                                                                                                                                                                                          |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Dung                      | Parser PDF có cấu trúc và chunker `structured`; tách hình/icon từ PDF và HTML; BM25 bigram + bỏ dấu; filter xe; agent RAG (`search_docs`) + rerank; bộ eval 149 câu; benchmark chất lượng dữ liệu; thí nghiệm chunking; system design tuần 1–5 |
| Cuong (`absolute-avatar`) | Scraper vinfastvn và locator, gom thư mục dữ liệu, sửa checksum; backend 9 tool và quy trình review → snapshot → publish/rollback                                                                                                              |
| Minh (`gminh123`)         | Scraper dữ liệu tĩnh VinFast                                                                                                                                                                                                                   |
| Duong                     | Mask PII (email, SĐT, VIN, biển số, CCCD) trước khi index                                                                                                                                                                                      |
| Huy                       | Website responsive, chat widget, nối frontend với API catalog và chat                                                                                                                                                                          |

**Mục tiêu:** nhận diện thông tin mất khi parse, chọn cách biểu diễn từng loại dữ liệu và kiểm soát chất lượng trước retrieval. Trạng thái theo [checklist tuần 2](../../../weeks/week-02/README.md):

| Yêu cầu                                            | Trạng thái | Bằng chứng / còn thiếu                                                                                                                                                                                                    |
| -------------------------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Data inventory và lý do biểu diễn                  | Hoàn thành | Mục [Data inventory](#data-inventory) bên dưới; [slides-content.md](slides-content.md) slide 3–4                                                                                                                          |
| Pipeline cho ba nhóm (văn bản; bảng; một nhóm khó) | Một phần   | Văn bản (HTML, PDF có chữ, Markdown) và bảng chạy trọn tới index. Nhóm khó đã làm là **hình**: 374 chunk chú thích hình, agent trích được hình. **3 PDF scan (Fadil, LUX A2.0, LUX SA 2.0) chưa OCR**, chuyển sang tuần 3 |
| Demo ingest lặp và cập nhật phiên bản              | Một phần   | Checksum nguồn được ghim, chunk ID ổn định; bước kiểm tra bắt trùng checksum và đổi `doc_id`. Luồng snapshot publish/rollback có backend (`50dbe74`). Chưa có biên bản demo cập nhật phiên bản end-to-end                 |
| Data quality report: phát hiện / bỏ sót / báo nhầm | Hoàn thành | 15 bộ cài lỗi: TP 10, FN 4, FP 1. [w02-quality](../../../evals/team-4.1/w02-quality/README.md)                                                                                                                            |
| So sánh hai chunking trên cùng nguồn và câu hỏi    | Hoàn thành | Fixed 800/100 so với structured 800, cùng 51 tài liệu, 147 câu. [evaluation.md §2b](evaluation.md#2b-thí-nghiệm-chunking-tuần-1-so-với-tuần-2-w02-04)                                                                     |
| ≥5 failure cases, README, 5–10 slides              | Một phần   | 6 failure cases. Có [nội dung slides](slides-content.md) (10 slide) và [kịch bản trình bày](presentation-script.md), **chưa có file slides.pdf**                                                                          |

**Phiên bản:**

| Mục                  | Giá trị                                                                                                                     |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Commit lúc chạy eval | `fb3f762` + thay đổi chưa commit ở `evals/team-4.1/w02/` và `vehicles.yaml` (thêm EB 6/8/10); đã commit sau trong `c01996b` |
| Index                | Chunk config `2b6fa32c`: 51 tài liệu, 15.015 chunk (14.641 chunk chữ + 374 chunk chú thích hình), **chưa mask PII**         |
| Retrieval            | BM25 (bigram + bỏ dấu), dense `text-embedding-3-small`, Hybrid RRF k=60, rerank `mongodb/rerank-3` trên 20 ứng viên, top 5  |
| Agent                | `run_agent` (chỉ `search_docs`), prompt `agent.v7`, `openai/gpt-5.6-luna`, qua `POST /agent/chat`                           |
| Bộ câu hỏi           | [149 câu](../../../evals/team-4.1/w02/cases.jsonl), chấm 147 câu RAG; split 98 dev / 49 test                                |
| Tag nghiệm thu       | Chưa có                                                                                                                     |

**Chạy lại:** các lệnh ở [evaluation.md §9](evaluation.md#9-chạy-lại). Data quality: [w02-quality/README.md](../../../evals/team-4.1/w02-quality/README.md). Ngày 2026-11-12, unit test đạt 603/603.

## Data inventory

| Case | Dạng                  | Ví dụ                                                                       | Biểu diễn                                                 | Lý do / rủi ro                                        |
| ---- | --------------------- | --------------------------------------------------------------------------- | --------------------------------------------------------- | ----------------------------------------------------- |
| A    | HTML qua API omapi    | HDSD VF 3, VF 6, Limo Green                                                 | `OmHtmlParser`, giữ đề mục; icon thay bằng `[biểu tượng]` | Cấu trúc mục rõ; hình phải ghép riêng                 |
| B    | PDF có chữ            | President V8, sổ bảo hành                                                   | `StructuredPDFParser` (PyMuPDF), bỏ header/footer lặp     | Header/footer khác nhau giữa các file                 |
| C    | PDF scan              | Fadil, LUX A2.0, LUX SA 2.0                                                 | Chưa xử lý                                                | Cần OCR; OCR sai số liệu mà câu vẫn trôi chảy         |
| D    | Trang web chặn bot    | Chính sách bảo hành, dịch vụ                                                | Lưu HTML tay → Markdown, ghi ngày lưu                     | Ngày thu thập khác ngày hiệu lực                      |
| E    | Bảng có cấu trúc      | Lịch bảo dưỡng (`○` `●`), thông số                                          | Giữ bảng nguyên khối, lặp header khi chia                 | Lệch cột khi có ô gộp                                 |
| F    | Hình có chú giải      | Sơ đồ vị trí bộ phận                                                        | Chunk chú thích hình gắn số chú giải, giữ ảnh gốc         | Cùng bộ phận nhưng số chú giải khác giữa VF 6 và VF 8 |
| G    | Dữ liệu bảng cho tool | Giá vinfastvn, 332 showroom, 427 xưởng, 6.534 trạm sạc, 10.785 trạm đổi pin | Bảng PostgreSQL, không đưa vào RAG                        | Dữ liệu tính toán phải truy được dòng nguồn           |

Mọi chunk mang `model`, `doc_type`, `model_year`; tài liệu dùng chung có `model: null` nên vẫn được lấy khi lọc theo xe.

## Design decisions

| Bài toán                     | Lựa chọn                                                         | Phương án đã cân nhắc / trade-off                                                                                                 |
| ---------------------------- | ---------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| Nhiều xe có số liệu gần nhau | Agent xác định xe, lọc chunk theo `model`                        | Không lọc thì 59–69% hit thuộc xe khác. Cần danh mục xe đầy đủ: thiếu EB 6/8/10 làm 7 câu sai (failure #1)                        |
| Bảng và mục bị cắt đôi       | Chunk `structured` theo khối, lặp heading, 800 ký tự             | So với fixed 800/100: hơn ở HDSD, kém ở sổ bảo hành; gấp đôi số chunk, parse PDF chậm ~20 lần                                     |
| Hybrid xếp hạng chưa tốt     | Rerank 20 ứng viên                                               | rerank-3 so với Jev: rerank-3 hơn trên bộ tuần 2 và rẻ hơn, nên giữ làm mặc định. Reranker không tìm được chunk ngoài 20 ứng viên |
| Câu không dấu, khẩu ngữ      | BM25 thêm bigram và bản bỏ dấu; LLM viết lại câu hỏi             | Tăng kích thước index BM25                                                                                                        |
| Câu hỏi "nằm ở đâu"          | Chunk chú thích hình, agent trích hình theo số chú giải          | Chỉ 374/2.915 hình có chú giải (12,8%)                                                                                            |
| PII trong tài liệu           | Mask trước embedding và log                                      | Index có mask (`03375488`) đang mask cả hotline công khai; chưa chốt quy tắc                                                      |
| Dữ liệu tính toán            | Bảng PostgreSQL + quy trình review → snapshot → publish/rollback | Không dùng số giả; tool phải chờ dữ liệu được duyệt                                                                               |

## Evaluation

**Dataset:** 149 câu trên 51 tài liệu, chấm 147 câu RAG (bỏ 2 câu cần `find_location`), 21 nhóm. Split chỉ chia theo thứ tự câu; prompt đã chỉnh trên chính bộ này nên tập test không còn mù.

**Chỉ số:** `unit@5` có hit cùng trang/mục với evidence; `strict@5` cùng trang/mục **và** chứa quote; `leak` tỷ lệ hit thuộc xe không được phép.

### Retrieval (147 câu, top 5)

| Cấu hình                 | Filter xe |   unit@5 | strict@5 |      MRR |   Leak | Chi phí             |
| ------------------------ | --------- | -------: | -------: | -------: | -----: | ------------------- |
| BM25                     | không     |     0,45 |     0,39 |     0,23 |    69% | Không gọi API       |
| BM25                     | có        |     0,79 |     0,73 |     0,55 |     7% | Không gọi API       |
| Dense                    | có        |     0,78 |     0,60 |     0,45 |     4% | Chưa ghi nhận       |
| Hybrid RRF               | có        |     0,79 |     0,72 |     0,53 |     4% | Chưa ghi nhận       |
| Hybrid + Jev@20          | có        |     0,84 |     0,80 |     0,69 |     6% | $0,048–0,071 / lượt |
| **Hybrid + rerank-3@20** | **có**    | **0,86** | **0,84** | **0,73** | **4%** | $0,025–0,057 / lượt |

Theo nhóm (Hybrid + rerank-3, có filter): `spec_cross` (32 câu) 1,00, `warranty_cross` (26) 0,96, `howto_cross` (13) 1,00. Yếu nhất: `compare` (8) 0,38, `paraphrase` (4) 0,25, `multi_hop` (2) 0,00. Các nhóm dưới 10 câu chỉ để tham khảo.

### Chunking: fixed so với structured (W02-04)

Cùng 51 tài liệu, 147 câu (128 câu có evidence), cùng filter và BM25; chỉ đổi parse/chunk.

|                                   | Fixed 800/100 |  Structured 800 |
| --------------------------------- | ------------: | --------------: |
| Số chunk                          |         7.564 |          14.641 |
| Thời gian parse + chunk           |           6 s |           136 s |
| BM25 strict@5 / MRR               |   0,63 / 0,49 | **0,71 / 0,55** |
| BM25 + rerank-3 strict@5 / MRR    |   0,79 / 0,64 | **0,81 / 0,71** |
| HDSD PDF (5 câu) strict@5         |          0,40 |        **1,00** |
| HDSD HTML (66 câu) strict@5       |          0,71 |        **0,77** |
| Sổ bảo hành PDF (35 câu) strict@5 |      **0,89** |            0,80 |

### Agent RAG (147 câu, `gpt-5.6-luna`, rerank-3)

| Chỉ số                                    | Trước sửa danh mục | Sau sửa danh mục (thêm EB) |
| ----------------------------------------- | -----------------: | -------------------------: |
| Hành vi đúng (answer / clarify / abstain) |               0,95 |                   **0,99** |
| Evidence có trong chunk đã lấy            |               0,93 |                       0,98 |
| Evidence được trích dẫn                   |               0,89 |                       0,96 |
| Citation thuộc xe không được phép         |                 12 |                         12 |
| Số lần gọi tool trung bình                |               1,50 |                       1,44 |
| Latency p50 / p95                         |      14,4 / 26,8 s |              10,5 / 18,2 s |
| Chi phí LLM + rerank (147 câu)            |              $0,31 |                      $0,27 |

Agent bù được retrieval yếu nhờ tìm nhiều lần: `compare` strict@5 chỉ 0,38 nhưng agent tìm ~2,2 lần/câu và đạt found 0,88.

### Data quality (15 bộ cài lỗi)

| Phạm vi    |     TP |    FN |    FP | Precision |    Recall |
| ---------- | -----: | ----: | ----: | --------: | --------: |
| dev (8)    |      6 |     2 |     0 |      100% |     75,0% |
| test (7)   |      4 |     2 |     1 |     80,0% |     66,7% |
| **Tất cả** | **10** | **4** | **1** | **90,9%** | **71,4%** |

Bắt được mọi lỗi danh tính file (checksum, trùng, đổi `doc_id`/metadata), chữ không dùng được (scan, rỗng, NUL) và chú giải hình. Bỏ sót 4 lỗi nội dung chưa có bước kiểm tra.

Số liệu đầy đủ, theo từng nhóm và so với tuần 1: [evaluation.md](evaluation.md).

## Failure analysis

| Case                                                                     | Kỳ vọng / thực tế                                                     | Bằng chứng                                                                                | Bước gây lỗi                                      | Cách sửa / kết quả chạy lại                                                                                         |
| ------------------------------------------------------------------------ | --------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| 7 câu xe buýt EB (q-manual-020, 021, 114; q-warranty-042, 043, 124, 145) | answer → abstain/clarify                                              | Agent không nhận "EB 10" là mẫu xe nên không lọc, tìm trong sổ ô tô rồi kết luận không có | Dữ liệu: danh mục `vehicles.yaml` thiếu EB 6/8/10 | **Đã sửa và chạy lại:** thêm EB vào danh mục, chạy lại 147 câu: 7/7 đúng, behavior 0,95 → 0,99                      |
| q-price-129 (`false_premise`)                                            | Phải bác bỏ giá VF 5 529 triệu → chấp nhận tiền đề sai ở 2/3 lượt     | 529 triệu là giá ưu đãi tham khảo, giá niêm yết 496 triệu                                 | Generation / dữ liệu giá từ trang đại lý          | Lượt rerank-3 sau sửa danh mục bác bỏ đúng. Không ổn định giữa các lần chạy; chuyển sang tuần 3 (bảng giá có nguồn) |
| q-price-083, q-manual-084 (`not_in_catalog`)                             | Hành vi được chấp nhận nhưng 12 citation bị tính rò rỉ                | VF Wild, VF 8 The All New có trang vinfastvn trong index nhưng không có trong danh mục    | Dữ liệu: danh mục lệch index                      | Chưa sửa. Cần chốt hai xe này thuộc danh mục hay không                                                              |
| q-manual-080 (`missing_doc`)                                             | abstain → trả lời kích thước lốp VF Wild                              | Trả lời từ trang vinfastvn                                                                | Dữ liệu: cùng gốc với case trên                   | Chưa sửa                                                                                                            |
| q-manual-073, 075 (`figure`)                                             | Trích hình → trả lời đúng bằng chữ, không trích hình                  | found 1,00 nhưng chỉ 4/6 câu hình trích được hình                                         | Generation                                        | Chưa sửa                                                                                                            |
| q-compare-061 (`compare`)                                                | Đủ evidence hai xe → thiếu một xe                                     | Tìm đủ một xe, thiếu xe còn lại                                                           | Retrieval: một lần top 5 không đủ cho nhiều xe    | Chuyển tuần 3: tool tra xe nhận danh sách xe                                                                        |
| q-warranty-055                                                           | Nhãn chỉ chấp nhận hỏi lại → agent liệt kê thời hạn theo từng nhóm xe | Lượt trước sửa danh mục lại hỏi lại                                                       | Generation: dao động giữa các lần chạy            | Chưa sửa; cần xem lại nhãn                                                                                          |

## Findings and limitations

**Dữ liệu ủng hộ:**

- Với nhiều xe, filter theo xe là điều kiện bắt buộc: không filter thì gần 7/10 kết quả là của xe khác.
- Rerank có tác động lớn thứ hai (strict@5 +0,12, MRR +0,20) với chi phí thấp.
- Chunk structured hợp với tài liệu có đề mục và bảng; với sổ bảo hành, chunk lớn giữ trọn điều khoản tốt hơn.
- Lỗi ảnh hưởng nhiều nhất của agent (7/8 câu sai hành vi) đến từ danh mục xe thiếu, không phải từ retrieval hay prompt.

**Dữ liệu chưa đủ để kết luận:**

- Nguyên nhân structured kém ở sổ bảo hành (giả thuyết: nhiều khối ngắn cùng tiêu đề chiếm chỗ top 5), chưa kiểm chứng.
- rerank-3 so với Jev: thứ tự đảo ngược giữa bộ tuần 1 và tuần 2; chênh lệch nhỏ.
- Chunking chưa đo trên dense/hybrid và chưa đo agent trên chunk fixed.

**Giới hạn:**

- Split không mù. Nhiều nhóm dưới 10 câu.
- Chỉ đo agent RAG một tool; 8 tool còn lại và đường `/chat` chưa có eval.
- Index đo (`2b6fa32c`) chưa mask PII, khác index có mask.
- Một lần chạy, chưa đo dao động của LLM (q-price-129, q-warranty-055 đã cho thấy có dao động).
- 3 PDF scan chưa OCR; 87% hình chưa có chú giải.

**Việc tiếp theo** (chi tiết ở [kế hoạch tuần 3](../../../weeks/week-03/team-4.1-PLAN.md)):

| Việc                                                   | Owner       | Nguồn                                      |
| ------------------------------------------------------ | ----------- | ------------------------------------------ |
| Bảng dữ kiện (giá, thông số, phí) + agent tự chọn tool | Dung, Duong | `compare` 0,38, q-price-129, q-compare-061 |
| OCR 3 PDF scan, chú thích hình từ cấu trúc tài liệu    | Huy         | Case C, failure `figure`                   |
| Sổ đăng ký tài liệu và catalog xe trong DB             | Minh, Cuong | Danh mục lệch index (EB, VF Wild)          |
| Review nhãn, tách tập mù                               | Duong, Huy  | Giới hạn nhãn                              |
