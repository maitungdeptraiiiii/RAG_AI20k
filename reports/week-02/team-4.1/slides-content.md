# Nội dung slide tuần 2 — Team 4.1

> Bản nháp nội dung. Số liệu lấy từ repo ngày 2026-11-11; chỗ ghi `[cần xác nhận]` là cần team kiểm lại trước khi trình bày.

---

## Slide 1 — Bài toán và phạm vi

**Bài toán:** Trợ lý hỏi đáp cho khách hàng xe VinFast: thông số, cách sử dụng, bảo hành, bảo dưỡng, giá, showroom/trạm sạc. Câu trả lời phải có trích dẫn nguồn, không lẫn số liệu giữa các xe, không bịa khi thiếu tài liệu.

| | Scope lớn (đích dự án) | Scope tuần 2 (đã làm) |
|---|---|---|
| Xe | 8 nhóm xe (MINICAR, SUV, MPV, VAN, CUV, SEDAN, PICKUP, E-BUS), ~19 mẫu ô tô + xe máy điện | 15 mẫu có HDSD dạng HTML/PDF có chữ; 17 sổ bảo hành |
| Nguồn | HDSD, sổ bảo hành, chính sách, giá, khuyến mãi, showroom, trạm sạc, lịch bảo dưỡng | Đủ các nguồn trên ở mức thu thập; tài liệu đã vào index + dữ liệu bảng cho tool |
| Truy hồi | Agent nhiều tool, lọc theo xe, chống rò rỉ chéo xe | Hybrid BM25 + dense, filter xe, rerank, LLM rewrite |
| Hành vi | Trả lời / hỏi lại / từ chối đúng lúc, guardrail, MCP | Agent RAG với `answer`/`clarify`/`abstain`; 9 tool đã có backend |
| Ngoài phạm vi tuần 2 | 3 PDF scan cần OCR (Fadil, LUX A2.0, LUX SA 2.0), tài liệu ứng phó khẩn cấp (dành cho cứu hộ) | |

---

## Slide 2 — Pipeline hiện tại

```
OFFLINE (ingest)
Thu thập ──► Parse ──────────────► Chunk ──────► Build index ───────────► Embedding
(scrape,     (PDF: PyMuPDF,        (structured:   (BM25 + Mask PII:        (vector vào
 omapi,       HTML: OmHtmlParser,   theo đề mục,   email, SĐT, VIN,         PostgreSQL/
 locator)     MD: sections)         bảng, 800/100) biển số, CCCD)           pgvector)

ONLINE (hỏi đáp)
user_query ──► LLM rewrite + filter xe ──► tool search_docs (hybrid RRF, top 20)
           ──► rerank (rerank-3 / Jev) ──► top 5 ──► generate có trích dẫn
```

Điểm chính: mọi chunk mang metadata `model`, `doc_type`, `model_year`; tài liệu dùng chung có `model: null` nên vẫn được lấy khi lọc theo xe.

---

## Slide 3 — Khối lượng dữ liệu

| Nhóm | Số lượng | Dùng cho |
|---|---:|---|
| Hướng dẫn sử dụng (HDSD) | 12 cuốn HTML qua API + 5 PDF (President, EB 10, Fadil, LUX A2.0, LUX SA 2.0) | `search_docs` |
| Sổ bảo hành | 17 xe (+ xe buýt EB, pin xe máy điện theo ngày mua) | `search_docs`, `check_warranty` |
| Tài liệu dùng chung | 4: chính sách bảo hành chung, dịch vụ bảo dưỡng, sửa chữa, cứu hộ/eCall | `search_docs` (`model: null`) |
| Chính sách bán hàng | 30 văn bản [cần xác nhận] | `document_versions` |
| Trang xe vinfastvn (giá, màu, thông số) | 15 trang xe | `get_vehicle_info`, `estimate_on_road_cost` |
| Showroom | 332 | `find_location` |
| Xưởng dịch vụ | 427 | `find_location` |
| Trạm sạc | 6.534 | `find_location` |
| Trạm đổi pin | 10.785 | `find_location` |

**Index:** 14.719 chunk, gồm 13.230 HDSD, 924 bảo hành, 535 hồ sơ xe, 30 chính sách dịch vụ.

Gợi ý biểu đồ: thanh ngang số chunk theo `doc_type`; hai cột "tài liệu cho RAG" và "dữ liệu bảng cho tool".

---

## Slide 4 — Data inventory: các dạng nguồn

| Case | Dạng | Ví dụ | Khó khăn |
|---|---|---|---|
| A | HTML qua API omapi | HDSD VF 3, VF 6, Limo Green… | Icon thành `[biểu tượng]`, hình phải ghép riêng |
| B | PDF có chữ | President V8, sổ bảo hành | Header/footer khác nhau giữa các file |
| C | PDF mất chữ (scan) | Fadil, LUX A2.0, LUX SA 2.0 | Cần OCR; dễ sai mà câu vẫn trôi chảy |
| D | Trang web chặn bot (403) | Chính sách bảo hành, dịch vụ | Lưu HTML tay → Markdown, ghi ngày lưu |
| E | Bảng có cấu trúc | Lịch bảo dưỡng (mốc km, `○` `●`), bảng thông số | Lệch cột khi có ô gộp |
| F | Bảng dạng ảnh | Lịch bảo dưỡng 10 xe | Đọc ảnh và kiểm tay |

Ảnh/hình: câu hỏi "nằm ở đâu" trả lời bằng hình + số chú giải; VF 6 và VF 8 cùng bộ phận nhưng khác số chú giải.

---

## Slide 5 — Parse và chunk

- **Parse:** `OmHtmlParser` cho HTML ghép từ API; `StructuredPDFParser` (PyMuPDF) cho PDF có chữ, bỏ header/footer lặp; Markdown giữ đề mục.
- **Chunk `structured`:** cắt theo đề mục, giữ bảng nguyên khối, 800 ký tự, overlap 100; mỗi chunk gắn đường dẫn đề mục, trang/mục, xe, loại tài liệu.
- **So với chunk `fixed`** (cắt đều theo ký tự, tuần 1): bảng bị cắt đôi, mất ngữ cảnh đề mục.
- **Sửa chunk Markdown** (config `211ee764`): behavior agent 0.90 → 0.97, cited 0.76 → 0.85 (gpt-4o-mini, bộ 58 câu).
- Checksum từng nguồn được ghim → máy nào chạy quickstart cũng ra cùng chunk.

---

## Slide 6 — Quy trình generate

1. Kiểm tra phạm vi và chèn lệnh trong câu hỏi (`policy.py`).
2. LLM viết lại câu hỏi (không dấu, khẩu ngữ, tiếng Anh) và xác định xe làm filter.
3. Không rõ xe mà đáp án khác theo xe → **hỏi lại** (`clarify`).
4. Gọi `search_docs` → rerank → 5 chunk tốt nhất, kèm hình nếu có.
5. Sinh câu trả lời, mỗi số liệu gắn trích dẫn; `evidence.py` kiểm số liệu có trong chunk đã trích.
6. Không có tài liệu → **từ chối** (`abstain`), không suy đoán.

Prompt đã qua v1 → v6; đầu ra JSON có cấu trúc.

---

## Slide 7 — Eval truy hồi: tuần 1 so với tuần 2

| | Bộ câu hỏi | Kết quả chính |
|---|---|---|
| Tuần 1 (1 xe) | 21 câu | BM25 Recall@5 0.93; Hybrid MRR 0.77 |
| Tuần 2 (nhiều xe) | 99 câu, có filter | Hybrid strict@5 0.68 → **0.84** với rerank-3; MRR 0.50 → 0.71 |
| Tuần 2, corpus đầy đủ | 149 câu, BM25 | Có filter: strict@5 0.65, leak 7%. **Không filter: strict@5 0.37, leak 65%** |

Thông điệp: khi tăng từ 1 lên nhiều xe, điểm giảm mạnh nếu không lọc theo xe; filter và rerank là hai thay đổi đem lại nhiều nhất.

Lưu ý: hai tuần dùng bộ câu và chỉ số khác nhau (`Recall@5` lỏng so với `strict@5` cần đúng trang và quote), không so trực tiếp từng số. Nhãn tuần 2 chưa được người review.

Gợi ý biểu đồ: cột nhóm strict@5 cho hybrid / + Jev / + rerank-3; cột leak có/không filter.

---

## Slide 8 — Eval agent (generate)

| Cấu hình | Đạt | Hành vi đúng | Tìm thấy evidence | Trích dẫn đúng | Chi phí (99 câu) |
|---|---:|---:|---:|---:|---:|
| Prompt v2 + Jev@20 | 0.89 | 0.93 | 0.93 | 0.93 | — |
| Prompt v3 + Jev@20 | 0.93 | 0.96 | 0.94 | 0.94 | $0.16 |
| **Prompt v3 + rerank-3@20** | **0.95** | **0.97** | **0.95** | **0.95** | **$0.14** |

So sánh model (bộ 58 câu): gpt-4o-mini behavior 0.97 / cited 0.85, $0.032; gpt-5.6-luna 0.92 / 0.91, $0.050; p50 ~12 s.

Gợi ý biểu đồ: cột theo cấu hình cho 4 chỉ số; scatter chi phí theo chất lượng cho từng model.

---

## Slide 9 — Phần làm thêm

- **9 tool** cho agent (backend, API, UI liên hệ): `search_docs`, `list_vehicles`, `get_vehicle_info`, `estimate_on_road_cost`, `check_warranty`, `maintenance_schedule`, `find_location`, `document_versions`, `draft_request`.
- 14 bảng nghiệp vụ mới trên PostgreSQL; quy trình review → snapshot → publish/rollback, không dùng số giả.
- Mask PII (email, SĐT, VIN, biển số, CCCD) trước khi index và trong log.
- Thu thập tự động: giá vinfastvn, locator showroom/trạm sạc/đổi pin, manifest có checksum.
- Bộ eval 149 câu theo nhóm lỗi tiềm ẩn (chéo xe, bẫy giá, tiền đề sai, thiếu tài liệu, injection…).

---

## Slide 10 — Công việc tuần tới

| Việc | Mục tiêu |
|---|---|
| Sửa 3 PDF khó (Fadil, LUX A2.0, LUX SA 2.0) | Chọn công cụ OCR, kiểm tay trang có số liệu |
| Tích hợp tool vào agent loop | Gộp agent RAG và `/chat` tool calling thành một luồng; chạy eval cho các tool |
| Guardrail | Phạm vi, an toàn, chống injection, kiểm số liệu trước khi trả lời |
| MCP | Đưa các tool ra qua MCP server |
| Tinh chỉnh UI | Hiển thị nguồn, hình, bảng; form liên hệ |
| Dữ liệu | Review nhãn eval, nạp bảng tool vào DB chung, tải 6 HDSD còn lại |
