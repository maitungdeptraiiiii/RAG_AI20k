# Kịch bản thuyết trình tuần 2 — Team 4.1

45 phút theo [rubric](../../../docs/ASSESSMENT.md): bài toán 5 · kiến trúc 8 · demo 12 · evaluation 10 · Q&A 10.
Cả 5 người đều nói. Mỗi slide một người, một sơ đồ, một con số (học từ cách trình bày của Team 4.2).

Người phụ trách ghi `[chốt]` là đề xuất, team chốt lại theo người thực sự làm phần đó.

## Lộ trình tổng

| Phút | Phần | Slide | Người nói |
|---|---|---|---|
| 0–5 | Bài toán, phạm vi | 1 | Dung |
| 5–13 | Kiến trúc và lựa chọn kỹ thuật | 2–5 | Dung, [chốt], Duong, [chốt] |
| 13–25 | Live demo | — | Dung điều khiển, từng người giải thích phần mình |
| 25–35 | Evaluation và failure analysis | 6–9 | Dung (slide 6), Huy, [chốt] |
| 35–45 | Q&A cá nhân | 10 (dự phòng) | Cả team |

## Phần 1 — Bài toán và phạm vi (5 phút)

**Slide 1 · Bài toán · Dung**

- Một câu mở đầu: *"Khách hỏi pin VF 6 bảo hành bao lâu; nếu hệ thống lấy nhầm sổ VF 7 hoặc xe máy điện, câu trả lời sai mà vẫn trôi chảy."*
- Scope lớn: 8 nhóm xe, ~20 mẫu, hỏi đáp có trích dẫn, 9 tool (giá, showroom, bảo hành…).
- Scope tuần 2 (đã làm): 51 tài liệu, 15 mẫu xe + 3 xe buýt EB, 15.015 chunk; HDSD HTML/PDF, sổ bảo hành, tài liệu chung, trang giá; dữ liệu bảng cho tool (332 showroom, 6.534 trạm sạc…).
- Ngoài phạm vi, nói rõ: 3 PDF scan (Fadil, LUX) chờ OCR; xe máy điện; hướng dẫn cứu hộ.
- **Con số chốt:** không lọc theo xe thì **69%** kết quả là của xe khác.

## Phần 2 — Kiến trúc (8 phút)

**Slide 2 · Pipeline · Dung (2 phút)**

```
Thu thập → Parse (HTML / PDF / MD) → Mask PII → Chunk theo khối + heading → BM25 + embedding
Câu hỏi → nhận diện xe → search_docs (hybrid, lọc xe) → rerank → agent trả lời có trích dẫn
```

Nói: mọi chunk mang `model`, `doc_type`; tài liệu chung có `model: null` nên luôn được lấy.

**Slide 3 · Parse và chunk · [chốt] (2 phút)**

- 3 dạng nguồn, 1 khung chung: mục → khối → dòng; mỗi chunk lặp tiêu đề mục và tiêu đề cột.
- Chiếu 1 ví dụ trong [chunk-comparison.html](chunk-comparison.html): bảng trang 52 President bị cắt giữa từ (tuần 1) so với chunk có tiêu đề cột (hiện tại).
- **Con số chốt (A/B cùng 147 câu, chỉ đổi chunk):** strict@5 0,63 → 0,71 (BM25), MRR 0,64 → 0,71 (+ rerank).
  HDSD và thông số hơn rõ (`spec_cross` 0,78 → 0,94); **sổ bảo hành PDF kém hơn** (0,89 → 0,80). Nói thẳng
  điểm kém và giả thuyết: khối ngắn cùng tiêu đề chiếm chỗ top 5. Cái giá: gấp đôi số chunk.

**Slide 4 · Hình ảnh · [chốt] (2 phút)**

- Không dùng VLM. Hình có chú giải → 1 chunk `figure_caption` chữ nguồn; `figures.chunk_id` trỏ tới chunk đó.
- Chiếu [figure-types.html](figure-types.html): 3 loại A (352) / B (22) / C (2.541, 87% không tìm được).
- **Con số chốt:** "Nắp đổ dầu President ở đâu?" → chunk chú thích trang 137 đứng đầu.

**Slide 5 · PII và dữ liệu cho tool · Duong (2 phút)**

- Mask email, SĐT, VIN, biển số, CCCD trước chunk; mask câu hỏi và trace trong agent.
- Nói thật phát hiện: quy tắc đang mask cả hotline công khai 1900 23 23 89 (52 chunk). App đang ghim index chưa mask; chờ chốt loại trừ số công khai.
- Dữ liệu bảng cho tool qua snapshot đã duyệt, có audit và rollback.

## Phần 3 — Live demo (12 phút)

Chạy trên UI React (`/agent/chat`, index `2b6fa32c`). Mở sẵn terminal và DB. Video dự phòng quay trước.
**Chạy thử cả 6 câu trên UI trước buổi trình bày**: kết quả ghi dưới đây lấy từ lần eval, chưa thử trực tiếp trên UI.

| Phút | Thao tác | Điều cần chỉ ra | Người giải thích |
|---|---|---|---|
| 13–15 | Hỏi: "Pin VF 6 bảo hành bao lâu?" | 8 năm/160.000 km, trích dẫn sổ VF 6, không lẫn xe khác | Dung |
| 15–17 | Hỏi: "Pin bảo hành bao lâu?" (không nêu xe) | Agent **hỏi lại xe nào** thay vì đoán | Dung |
| 17–19 | Hỏi: "Nắp đổ dầu President ở đâu?" | Trả lời "số 4 trên hình", hiện ảnh hình | [chốt hình] |
| 19–21 | Hỏi: "Công suất động cơ xe buýt EB 10?" | 200 kW. Kể ngắn: trước khi thêm EB vào danh mục, agent từ chối câu này (failure case đã sửa) | Huy |
| 21–23 | Terminal: ingest lại cùng manifest | `status: duplicate`, số chunk không tăng; đổi config → `rechunked`, config cũ vẫn giữ | [chốt ingest] |
| 23–25 | Terminal: `python score.py` trong `w02-quality` | Bảng TP/FN/FP; chỉ dòng q12 "số liệu bị xóa im lặng" | [chốt quality] |

Nếu demo hỏng: chuyển ngay sang video, không sửa trực tiếp trước mentor.

## Phần 4 — Evaluation và failure analysis (10 phút)

**Slide 6 · Từ tuần 1 sang tuần 2: BM25 mới và rerank · Dung (3 phút)**

Chạy lại **đúng 24 câu đã review và đúng corpus Theon của tuần 1** (127 chunk, config `5c941c6d`).
BM25 cũ cho lại đúng số đã báo cáo tuần 1, nên phép so sánh là cùng điều kiện.

| Cấu hình | Recall@5 | MRR@5 | Đủ evidence |
|---|---:|---:|---:|
| BM25 tuần 1 (tách từ đơn) | 0,93 | 0,71 | 19/21 |
| BM25 mới (+ bigram, + bỏ dấu) | 0,92 | **0,85** | 19/21 |
| BM25 mới + rerank-3@20 | 0,98 | 0,98 | 20/21 |
| BM25 mới + Jev@20 | **1,00** | **1,00** | **21/21** |

Ba failure case tuần 1 ghi trong [REVIEW-NOTES](../../../evals/team-4.1/results/REVIEW-NOTES.md):

| Case tuần 1 | Tuần 1 | BM25 mới | + rerank |
|---|---|---|---|
| q-multi_hop-001: thiếu chuỗi bật điện → khởi động (p34–36) | Recall 0 | 1/3 | rerank-3 2/3 · Jev **3/3** |
| q-manual-009: tìm được p69 nhưng ở hạng 4 | hạng 4 | **hạng 1** | hạng 1 |
| q-multi_hop-003: thiếu p73 số động cơ | Recall 0,5 | **1,0** | p73 lên **hạng 1** |

Nói: bigram giữ cụm từ tiếng Việt (`số_động_cơ`, `áp_suất`) nên đúng trang lên cao hơn (MRR 0,71 → 0,85);
rerank đọc lại cả câu hỏi và đoạn văn, gom được bằng chứng nhiều trang mà BM25 bỏ sót.
Giới hạn cần nói: bộ 21 câu này đã được dùng khi chỉnh tokenizer, nên không còn là tập mù;
rerank ở đây lấy 20 ứng viên từ BM25 mới (chưa embed lại corpus Theon), còn app lấy từ hybrid.

**Slide 7 · Retrieval trên bộ tuần 2 · Huy (2 phút)**

Bộ đo: 147 câu RAG, 21 nhóm lỗi (chéo xe, bẫy giá, tiền đề sai, không dấu, thiếu tài liệu…);
2 câu cần tool tách riêng. Nhãn do Claude gán, chưa review.

| | strict@5 | MRR | Leak |
|---|---:|---:|---:|
| BM25 không lọc xe | 0,39 | 0,23 | 69% |
| BM25 lọc xe | 0,73 | 0,55 | 7% |
| Hybrid + rerank-3 | **0,84** | **0,73** | 4% |
| Hybrid + Jev | 0,80 | 0,69 | 6% |

Biểu đồ đề xuất: cột strict@5 theo 5 cấu hình; cột leak có/không lọc.
rerank-3 hơn Jev trên bộ nhiều xe (ngược với bộ tuần 1) và rẻ hơn, nên app giữ rerank-3.
**Thông điệp:** filter và rerank là hai thay đổi đem lại nhiều nhất.

**Slide 8 · Agent và data quality · [chốt] (2 phút)**


- Agent (rerank-3): behavior **0,99**, cited 0,96, p50 10,5 s, ≈ $0,27/147 câu. Trước khi thêm EB vào danh mục: 0,95.
- Jev cho agent: behavior 0,99, cited 0,95, nhưng câu tiền đề sai kém hơn (found 0,43 so với 0,86).
- Data quality, tách hai phạm vi như Team 4.2:

| Phạm vi | TP | FN | FP |
|---|---:|---:|---:|
| Lỗi có bước kiểm tra | 10 | 0 | 1 |
| Toàn bộ nhãn | 10 | 4 | 1 |

**Slide 9 · Failure cases · Huy + [chốt] (3 phút)**

| # | Lỗi | Nguyên nhân | Trạng thái |
|---|---|---|---|
| 1 | 7 câu xe buýt EB bị từ chối | EB không có trong danh mục xe | **Đã sửa**, 7/7 đúng; behavior 0,95 → 0,99 |
| 2 | Sổ xe máy điện lọt vào câu hỏi ô tô | `model: null` được coi là tài liệu chung | **Đã sửa**: bỏ khỏi phạm vi, snapshot tool mới |
| 3 | Số liệu sát mép trang bị xóa | Coi nhầm là footer | Chưa sửa |
| 4 | Chấp nhận tiền đề sai về giá VF 5 | Giá ưu đãi bị coi là giá niêm yết | Chưa sửa; sai ở 2/3 lượt chạy, không ổn định |
| 5 | Hotline bị mask | Quy tắc PII quá rộng | Chờ chốt |

**Thông điệp:** bộ eval bắt được lỗi thật, và hai lỗi đã được sửa nhờ eval.

## Phần 5 — Q&A (10 phút)

**Slide 10 (dự phòng) · So sánh và kế hoạch**

- So với tuần 1: không so trực tiếp từng số (1 xe so với 15 xe, chỉ số chặt hơn).
- Tuần tới: OCR 3 PDF; tích hợp 9 tool vào agent và eval cho tool; guardrail; MCP; review nhãn eval; chốt quy tắc mask.

**Câu hỏi dễ gặp, ai cũng phải trả lời được**

| Câu hỏi | Ý chính |
|---|---|
| Cắt chunk thế nào? | Cắt theo khối trong mục (đoạn, bảng, cảnh báo), mỗi chunk mang tiêu đề mục; quá 800 ký tự thì chia ở cuối câu |
| Có so fixed và structured không? | Có, cùng 147 câu: structured hơn tổng thể (strict@5 0,63 → 0,71 BM25) nhưng kém ở sổ bảo hành PDF (0,89 → 0,80 khi có rerank) |
| Nhận biết bảng, cảnh báo trong PDF? | Bảng: lưới nét kẻ có chữ trong ô. Cảnh báo: khung một cột. PDF chưa tách cảnh báo thành khối riêng |
| Tách hình thế nào? | PyMuPDF tìm vùng hình, cắt PNG, ghép số với chú giải bằng code; không dùng VLM |
| Ingest trùng thì sao? | Checksum SHA-256 trên byte gốc; cùng file thì `duplicate`; khác `doc_id`/metadata thì báo lỗi, không ghi đè |
| BM25 khác tuần 1? | Thêm bigram và bản bỏ dấu cho tiếng Việt; thêm lọc theo xe. Trên bộ tuần 1: MRR 0,71 → 0,85 |
| Rerank làm gì, vì sao 20 ứng viên? | Lấy 20 ứng viên từ hybrid, model rerank chấm lại từng cặp câu hỏi–đoạn văn, giữ top 5. Gom được bằng chứng nhiều trang (q-multi_hop-001 tuần 1: 0 → 3/3 với Jev) |
| Dense đổi gì? | Model giữ nguyên; chỉ dùng pgvector; lọc xe ngay trong SQL; thêm rerank sau hybrid |
| Vì sao không dùng VLM? | Tránh mô tả bịa; dùng chữ nguồn có thể kiểm chứng |
| Metric cao có đủ không? | Không: nhãn chưa review, nhóm nhỏ, test đã dùng để chỉnh prompt |
| Eval có đo 9 tool không? | Không, chỉ agent RAG một tool; 2 câu cần tool tách riêng |

## Học từ cách làm của Team 4.2

| Nên làm theo | Lý do |
|---|---|
| Mỗi slide ghi rõ người thực hiện | Mentor hỏi đúng người; rubric yêu cầu cả 5 người nói |
| Mỗi slide một sơ đồ luồng | Dễ theo hơn bảng chữ |
| Tách "trong phạm vi" và "toàn bộ nhãn" khi báo TP/FN/FP | Trung thực, không phóng đại |
| Sơ đồ có nhánh lỗi (partial / abstain / error) | Cho thấy hệ thống xử lý khi thiếu bằng chứng |

| Tránh | Lỗi của 4.2 theo khảo sát |
|---|---|
| Sơ đồ vẽ sai luồng dữ liệu | Mũi tên `Labels → Detector` trong khi nhãn chỉ dùng khi chấm |
| Số benchmark không khớp cấu hình đang chạy | CER của Gemini 2.5 Flash nhưng sản phẩm dùng model khác, OCR mặc định tắt |
| Trình bày tính năng chưa chạy được end-to-end | Chat hỏng, agent trace lỗi nhưng slide không nói |

## Việc cần xong trước buổi trình bày

- [ ] Team chốt người nói các slide `[chốt]`.
- [ ] Dựng 10 slide theo kịch bản này (nội dung chi tiết trong [slides-content.md](slides-content.md) cần cập nhật số mới).
- [ ] Quay video demo dự phòng.
- [x] Chạy lại agent đủ 147 câu sau khi thêm EB: behavior 0,99 (rerank-3 và Jev).
- [ ] Commit `vehicles.yaml` (EB 6/8/10) cùng các thay đổi eval.
- [ ] Commit các thay đổi và ghi commit vào báo cáo; điền [tracker](../../../weeks/week-02/team-4.1-TRACKER.md) và [README bài nộp](README.md).
- [ ] Mỗi người đọc [evaluation.md](evaluation.md) và bảng Q&A ở trên.
