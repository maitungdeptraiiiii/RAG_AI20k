# Tracker tuần 3 — Team 4.1

[Kế hoạch](README.md) · [Phân công](team-4.1-PLAN.md) · [Tiến độ toàn khóa](../../docs/PROGRESS.md)

Thời gian: 13/11/2026 – 19/11/2026. Status: In progress. Owner tích hợp: Dung (merge các PR vào `team4.1`). Mentor: anh Mạnh, anh Cường, anh Hiếu. Team: 4.1.

## Tasks and acceptance criteria

Trạng thái: Not started / In progress / Blocked / In review / Done. Tách task lớn thành các dòng nhỏ; mỗi dòng có một owner và reviewer.

Reviewer ghi theo comment review, approval hoặc người merge PR trên GitHub. Tài khoản: Dung34 – Dung, absolute-avatar – Cuong, minhduong814 – Duong, gminh123 – Minh, hshdhu – Huy.

| ID | Task / acceptance criteria | Owner | Reviewer | Status | Issue / PR / evidence |
|---|---|---|---|---|---|
| T4.1-W03-01 | Bảng ánh xạ loại câu hỏi → phương pháp → bằng chứng. | Dung | Chưa có review | In progress | Bảng 6 loại trong [report.md](../../reports/week-03/team-4.1/report.md#bảng-w03-01-loại-câu-hỏi--phương-pháp--bằng-chứng). Còn thiếu: gán loại cho 147 câu cũ ([công cụ gán nhãn](../../evals/team-4.1/review/label-w03-01.html) có, chưa xuất nhãn) |
| T4.1-W03-02 | Một phương pháp chuyên sâu chạy end-to-end. | Dung | Chưa có review (Dung tự merge PR #62) | Done | Bảng dữ kiện + agent tự chọn 6 tool trên `/agent/chat`, MCP server: [PR #62](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/62); [TOOLS-DESIGN-W03.md](../../app/team-4.1/docs/TOOLS-DESIGN-W03.md) |
| T4.1-W03-02a | Guard phạm vi, timeout tổng, trần token, trace mọi request cho `/agent/chat`. | Dung | Chưa có review (Dung tự merge PR #50) | Done | [PR #50](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/50). Trần token mới kiểm bằng unit test; chưa xác nhận dòng trong bảng `traces` bằng truy vấn DB ([checklist ngày 2](../../reports/week-03/team-4.1/day-2-checklist.md)) |
| T4.1-W03-02b | Kiểm tra con số, SSE tiến trình, nút phản hồi, lọc xe theo thông số; UI chat. | Dung | Chưa có review (Dung tự merge PR #62) | Done | `ad1541a`, `9d34504`. Kiểm tra con số chưa bắt được số sai thật nào |
| T4.1-W03-02c | Dữ kiện cho tool: giá, thông số HDSD theo phiên bản, phí lăn bánh có VAT. | Duong | Chưa có review (Dung merge PR #59) | Done | [PR #59](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/59); 511 dòng thông số từ 15 HDSD ([báo cáo độ phủ](../../data/team-4.1/reviewed/specs/REPORT.md)), quy tắc phí từ 6 văn bản. Thông số chờ duyệt; `color_name` chưa có |
| T4.1-W03-02d | OCR 3 cuốn HDSD 2019 (không dùng VLM), review đối chiếu nguồn, vùng ảnh PDF; tích hợp pipeline chung. | Huy | Chưa có review (Dung merge PR #58) | Done | [PR #58](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/58); 540 trang, 1.302 chunk, 615 vùng ảnh; [kiểm cuối](../../reports/week-03/team-4.1/HUY-FINAL-CHECKLIST.md). Bản thử, chưa thành snapshot phục vụ; checklist xác nhận của Huy chưa tick |
| T4.1-W03-02e | Sổ đăng ký tài liệu, catalog xe trong DB, API tài liệu, luồng candidate → review → publish. | Cuong | Chưa có review | In progress | [PR #51](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/51) đã đóng ngày 18/11, **chưa merge**; lý do đóng chưa ghi trên PR. Kế hoạch giao Nhóm 1 (Minh, Cuong); chưa có commit của Minh trong tuần |
| T4.1-W03-03 | Evaluation ≥40 câu tổng; kết quả theo nhóm, latency và chi phí cùng điều kiện. | Dung | Chưa có review (Dung tự merge PR #62) | In progress | 53 kịch bản / 96 lượt, hai lượt chạy trước và sau sửa: [results-20261118.md](../../evals/team-4.1/w03/results-20261118.md), [runs/](../../evals/team-4.1/w03/runs/). Còn thiếu: nhãn `expected`, reviewer, chi phí USD, baseline 147 câu trên `03375488` + `v8` |
| T4.1-W03-04 | Reproducible configuration, ablation và ít nhất 5 failure cases. | Dung | Chưa có review | In progress | Config và lệnh chạy lại trong [report.md](../../reports/week-03/team-4.1/report.md#scope-and-version); 7 failure cases, 5 đã sửa và chạy lại. Còn thiếu: **ablation** (BM25 / Dense / Hybrid / + rerank / + bảng / tắt filter xe) |
| T4.1-W03-05 | README và slides; kết luận dựa trên dữ liệu kể cả khi phương pháp mới không thắng. | Dung | Chưa có review | In progress | [report.md](../../reports/week-03/team-4.1/report.md) chờ merge. Còn thiếu: slides, kết luận giữ/bỏ tool bảng (chờ ablation) |

## Daily log

Ghi theo ngày có commit. Các việc không có commit (họp, đọc tài liệu) để nhóm bổ sung.

| Ngày | Hoàn thành và bằng chứng | Blocker | Bước tiếp theo / owner |
|---|---|---|---|
| 13/11 | Guard, timeout, trần token, trace cho `/agent/chat` `394793b`, merge PR #50; giả thuyết và bảng W03-01 trong bản nháp báo cáo `ccd1425`. | Baseline chưa chạy lại trên index đang phục vụ | Lớp tool mới / Dung; schema dữ kiện / Duong |
| 14/11–15/11 | Không có commit team 4.1. | — | Nhóm bổ sung nếu có |
| 16/11 | UI chat có hiển thị bằng chứng `9d34504`; tool giá xe, tỉnh, trả góp `7b8a5f6`; sổ đăng ký, catalog API, luồng candidate (Cuong, nhánh PR #51). Chốt [thiết kế tool](../../app/team-4.1/docs/TOOLS-DESIGN-W03.md). | Bảng `specs`, `fee_rules` rỗng | Nối tool vào agent / Dung |
| 17/11 | `trace_id`, `tool_outputs` trong response `abe073d`; kịch bản người dùng `9ac8c50`; backend phê duyệt, phát hành corpus và frontend quản lý corpus (Cuong, nhánh PR #51); gói OCR thử 3 cuốn (Huy). | — | Chạy 53 kịch bản / Dung |
| 18/11 | Chạy 53 kịch bản trước sửa `031844Z`, sửa 5 lỗi, chạy lại `043938Z` (`ad1541a`, `af81339`); OCR tích hợp pipeline chung `01f9fc5`–`ccb828f` (Huy); thông số HDSD, phí lăn bánh, `sync_tool_data` `a08ecf7`–`63f69d6` (Duong). PR #51 đóng không merge. | Dữ liệu PR #59 chưa có trong DB lúc chạy eval | Merge các nhánh / Dung |
| 19/11 | Merge PR #58, #59, #62; gộp alembic heads `1c123b4`. `ruff check .` sạch, unit test 806/806 tại `42e3a98`. Báo cáo tuần 3. | Chưa có baseline, ablation, nhãn | Baseline + ablation / Dung; nhãn / Duong, Huy |

Bài nộp: [Team 4.1](../../reports/week-03/team-4.1/README.md).

## Acceptance review and retrospective

- Commit/tag: `42e3a98`; tag chưa có.
- Báo cáo và demo: [report.md](../../reports/week-03/team-4.1/report.md) chờ merge; chưa có slides; chưa demo.
- Kết luận mentor: chưa có phản hồi, chưa nghiệm thu.
- Điều làm tốt: chưa ghi.
- Điều cần đổi: chưa ghi. Dữ kiện để nhóm thảo luận: 0/5 PR team 4.1 tuần này có review; dữ liệu Nhóm 2 merge sau lượt eval nên tool bảng chưa được đo trên dữ liệu thật; PR #51 đóng không merge.
- Việc chuyển tuần sau, owner và lý do:
  - Baseline 147 câu và ablation / Dung: cần để kiểm giả thuyết và quyết định giữ/bỏ tool bảng.
  - Nhãn `expected` cho 53 kịch bản, gán loại W03-01 cho 147 câu / Duong, Huy: kết quả hiện do một người chấm.
  - Chạy lại nhóm mua xe, tìm hiểu sau khi nạp thông số và phí; thêm `color_name` / Duong, Dung: failure F6.
  - Chặn gọi `search_docs` lặp / Dung: failure F7, dừng vì `budget` tăng 3 → 8.
  - Sổ đăng ký tài liệu; phát hành corpus có OCR thành snapshot phục vụ / Cuong, Huy: PR #51 chưa merge, OCR còn là bản thử.
