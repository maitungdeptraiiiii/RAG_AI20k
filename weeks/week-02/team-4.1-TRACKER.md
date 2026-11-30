# Tracker tuần 2 — Team 4.1

[Kế hoạch](README.md) · [Tiến độ toàn khóa](../../docs/PROGRESS.md)

Thời gian: 06/11/2026 – 12/11/2026. Status: In review. Owner tích hợp: Dung (merge các PR vào `team4.1`). Mentor: anh Mạnh, anh Cường, anh Hiếu. Team: 4.1.

## Tasks and acceptance criteria

Trạng thái: Not started / In progress / Blocked / In review / Done. Tách task lớn thành các dòng nhỏ; mỗi dòng có một owner và reviewer.

Reviewer ghi theo comment review, approval hoặc người merge PR trên GitHub. Tài khoản: Dung34 – Dung, absolute-avatar – Cuong, minhduong814 – Duong, gminh123 – Minh, hshdhu – Huy.

| ID | Task / acceptance criteria | Owner | Reviewer | Status | Issue / PR / evidence |
|---|---|---|---|---|---|
| T4.1-W02-01 | Data inventory và lý do biểu diễn từng loại dữ liệu. | Dung | Chưa có review | Done | [report.md §Data inventory](../../reports/week-02/team-4.1/report.md#data-inventory), [slides-content.md](../../reports/week-02/team-4.1/slides-content.md) slide 3–4; [system design](../../app/team-4.1/docs/) `40a7519` |
| T4.1-W02-01a | Thu thập dữ liệu: scraper VinFast tĩnh, vinfastvn (giá, trang xe), locator showroom/xưởng/trạm sạc/đổi pin; gom thư mục dữ liệu, sửa checksum. | Minh, Cuong | Chưa có review (Dung merge PR #27, #41) | Done | [PR #27](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/27), [PR #41](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/41): 332 showroom, 427 xưởng, 6.534 trạm sạc, 10.785 trạm đổi pin |
| T4.1-W02-02 | Pipeline hoàn chỉnh cho ba nhóm; demo ingest lặp và cập nhật phiên bản. | Dung | Chưa có review (Dung tự merge PR #25, #34, #45) | In progress | Văn bản (HTML, PDF có chữ, Markdown), bảng và hình chạy tới index: [PR #25](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/25), [PR #34](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/34), [PR #45](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/45). Còn thiếu: OCR 3 PDF scan (chuyển tuần 3), biên bản demo cập nhật phiên bản |
| T4.1-W02-02a | Parser PDF có cấu trúc, chunker `structured`, tách hình/icon từ PDF và HTML, chunk chú thích hình. | Dung | Chưa có review (Dung tự merge PR #25, #34, #45) | Done | `86529fc`, `7504776`, `fa33600`, `ef1342b`; 374 chunk chú thích hình trong index `2b6fa32c` |
| T4.1-W02-02b | Mask PII (email, SĐT, VIN, biển số, CCCD) trước khi index. | Duong | Dung (approve PR #40) | Done | [PR #40](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/40). Hạn chế: mask cả hotline công khai, chưa chốt quy tắc |
| T4.1-W02-02c | Backend 9 tool và quy trình review → snapshot → publish/rollback. | Cuong | Chưa có review (Dung merge PR #34) | Done | `50dbe74` qua [PR #34](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/34). [PR #46](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/46) (chuyển tool sang query DB) đã đóng, không merge; việc này làm lại ở tuần 3 |
| T4.1-W02-02d | Agent RAG (`search_docs`), filter xe, BM25 bigram + bỏ dấu, rerank `rerank-3`. | Dung | Chưa có review (Dung tự merge PR #25, #34) | Done | `6694fe3`, `22ee038`, `bd26495` |
| T4.1-W02-02e | Website React, chat widget, nối frontend với API catalog và chat; phục vụ agent `v7` cho UI có trích hình. | Huy, Dung | Chưa có review (Huy tự merge PR #44; Dung tự merge PR #47) | Done | [PR #44](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/44), [PR #47](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/47) |
| T4.1-W02-03 | Data quality report có số lỗi phát hiện, bỏ sót, báo nhầm trên dữ liệu cài sẵn. | Dung | Chưa có review (Dung tự merge PR #48) | Done | [PR #48](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/48); [w02-quality](../../evals/team-4.1/w02-quality/README.md): 15 bộ, TP 10, FN 4, FP 1 |
| T4.1-W02-04 | So sánh hai chunking strategy trên cùng nguồn và câu hỏi. | Dung | Chưa có review (Dung tự merge PR #48) | Done | [evaluation.md §2b](../../reports/week-02/team-4.1/evaluation.md#2b-thí-nghiệm-chunking-tuần-1-so-với-tuần-2-w02-04): fixed 800/100 so với structured 800, 147 câu; [chunk_ab.py](../../evals/team-4.1/w02/chunk_ab.py) |
| T4.1-W02-04a | Bộ eval 149 câu nhiều xe; eval retrieval và agent. | Dung | Chưa có review (Dung tự merge PR #45, #48) | In review | [cases.jsonl](../../evals/team-4.1/w02/cases.jsonl), [evaluation.md](../../reports/week-02/team-4.1/evaluation.md). Nhãn do Claude gán, **chưa có người review** |
| T4.1-W02-05 | Ít nhất 5 failure cases, README và 5–10 slides. | Dung | Chưa có review | In progress | 7 failure cases trong [report.md](../../reports/week-02/team-4.1/report.md#failure-analysis); [nội dung slides](../../reports/week-02/team-4.1/slides-content.md) 10 slide và [kịch bản trình bày](../../reports/week-02/team-4.1/presentation-script.md). Còn thiếu: file `slides.pdf` |
| T4.1-W02-05a | Báo cáo tuần theo mẫu. | Dung | Chưa có review | In review | [report.md](../../reports/week-02/team-4.1/report.md); chưa merge |

## Daily log

Ghi theo ngày có commit. Các việc không có commit (họp, đọc tài liệu) để nhóm bổ sung.

| Ngày | Hoàn thành và bằng chứng | Blocker | Bước tiếp theo / owner |
|---|---|---|---|
| 06/11 | Parser PDF có cấu trúc và chunker `86529fc`; tách hình/icon từ PDF `7504776`; BM25 bigram + bỏ dấu `6694fe3`; scraper locator và trang xe `a1d3da6`; scraper dữ liệu tĩnh `f1dff58` (Minh); cập nhật dữ liệu locator, vinfastvn `ac40952` (Cuong). | — | Gom cấu trúc thư mục dữ liệu / Cuong |
| 07/11 | Đổi cấu trúc theo nhánh data-scrape `f8901d2`; giữ catalog HDSD và cấu hình dữ liệu `cd511d4` (Cuong). | — | Merge scraper / Dung |
| 09/11 | Merge PR #25 (figure extraction), #27 (scrapers), #29; HDSD HTML omapi, filter xe, manifest VF 3/VF 6 `e98e88d`; system design tuần 1–5 `40a7519`; backend tool + snapshot review `50dbe74` (Cuong). | Bỏ vinfastvn khỏi retrieval (`bae4ff1`), chỉ dùng cho tool | Agent RAG + rerank / Dung |
| 10/11 | Agent RAG, rerank-3, chunk Markdown theo khối `22ee038`; agent trích hình theo số chú giải `bd26495`; hình HTML có chú giải `fa33600`; mask PII `138b3bf` (Duong); scraper vinfastvn, sửa checksum `8d1c020`, `c993691` (Cuong); website + chat widget `6526bc1` (Huy); data quickstart, giá vinfastvn tự động `0045db1`. Merge PR #34, #41, #42. | — | Bộ eval nhiều xe / Dung; nối frontend / Huy |
| 11/11 | Bộ eval 149 câu `604e4e4`; mỗi hình gắn chunk chú thích riêng `ef1342b`; nối frontend với API `6773df9` (Huy). Merge PR #40, #44, #45, #47. PR #46 (Cuong) đóng không merge. | — | Chạy eval, data quality, chunking / Dung |
| 12/11 | Eval tuần 2, benchmark data quality, sửa danh mục xe (thêm EB 6/8/10) `c01996b`; agent `v7` cho React UI `02468b0`; kế hoạch tuần 3 `7459c00`. Merge PR #48, #49. Unit test 603/603. | Nhãn chưa review; 3 PDF scan chưa OCR | Báo cáo, slides / Dung; OCR / Huy |

Bài nộp: [Team 4.1](../../reports/week-02/team-4.1/README.md).

## Acceptance review and retrospective

- Commit/tag: eval chạy tại `fb3f762` + thay đổi chưa commit (commit sau trong `c01996b`); tag chưa có.
- Báo cáo và demo: [evaluation.md](../../reports/week-02/team-4.1/evaluation.md) đã merge; [report.md](../../reports/week-02/team-4.1/report.md) chờ merge; chưa có `slides.pdf`.
- Kết luận mentor: chưa có phản hồi, chưa nghiệm thu.
- Điều làm tốt: chưa ghi.
- Điều cần đổi: chưa ghi. Dữ kiện để nhóm thảo luận: chỉ 1/13 PR team 4.1 tuần này có review (PR #40); nhãn eval chưa có người review.
- Việc chuyển tuần sau, owner và lý do:
  - OCR 3 PDF scan (Fadil, LUX A2.0, LUX SA 2.0) / Huy: chưa có công cụ OCR.
  - Chuyển tool sang query DB / Cuong, Dung: PR #46 không merge.
  - Review nhãn 149 câu / Duong, Huy: nhãn do Claude gán.
  - Bảng dữ kiện giá, thông số cho câu so sánh / Duong, Dung: `compare` strict@5 0,38.
