# Tracker tuần 1 — Team 4.1

[Kế hoạch](README.md) · [Tiến độ toàn khóa](../../docs/PROGRESS.md)

Thời gian: 30/10/2026 – 05/11/2026. Status: In review. Owner tích hợp: Minh. Mentor: anh Mạnh, anh Cường, anh Hiếu. Team: 4.1.

## Tasks and acceptance criteria

Trạng thái: Not started / In progress / Blocked / In review / Done. Tách task lớn thành các dòng nhỏ; mỗi dòng có một owner và reviewer.

Reviewer ghi theo comment review, approval hoặc người merge PR trên GitHub. Tài khoản: Dung34 – Dung, absolute-avatar – Cuong, minhduong814 – Duong, gminh123 – Minh, hshdhu – Huy.

| ID | Task / acceptance criteria | Owner | Reviewer | Status | Issue / PR / evidence |
|---|---|---|---|---|---|
| T4.1-W01-01 | App có UI chạy upload → ingest → hỏi → trả lời có citation. | Minh | Huy (merge PR #13) | Done | [PR #13](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/13); đã chạy end-to-end trên service thật và đã demo |
| T4.1-W01-01a | Ingestion: parse PDF/Markdown, chunk, lưu PostgreSQL, xuất snapshot có ID. | Cuong | Dung (comment PR #3, merge qua PR #4) | Done | [PR #3](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/3), [PR #4](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/4); [INGESTION.md](../../app/team-4.1/docs/INGESTION.md) |
| T4.1-W01-01b | Generation: client LLM, prompt `answer.v2`, citation `[n]`, behavior `answer` / `clarify` / `abstain`. | Duong | Dung (approve PR #14) | Done | [PR #12](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/12), [PR #14](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/14); [GENERATION.md](../../app/team-4.1/docs/GENERATION.md) |
| T4.1-W01-01c | FastAPI, Streamlit ba tab, service giả `USE_FAKES`. | Minh | Huy (merge PR #13) | Done | [PR #13](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/13); [ADR-0002](../../app/team-4.1/docs/adr/0002-ui-streamlit.md) |
| T4.1-W01-02 | Chứng minh BM25, Dense và Fusion đều hoạt động với kết quả riêng. | Dung | Cuong (comment PR #4); Dung tự merge | Done | [PR #4](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/4); [ba run file](../../evals/team-4.1/results/runs/), [báo cáo retrieval](../../evals/team-4.1/results/snap-20261102-e41ee057__b78f0058__retrieval-eval.md) |
| T4.1-W01-02a | Hợp đồng dữ liệu và khung dự án để 5 người làm song song. | Dung | Chưa có review (Dung tự merge PR #1) | Done | [PR #1](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/1); [DATA-CONTRACT.md](../../app/team-4.1/docs/DATA-CONTRACT.md) |
| T4.1-W01-02b | Smoke test ingest → BM25 và gom cấu hình trùng lặp. | Dung | PR #6 chưa có review; Cuong (comment PR #8) | Done | [PR #6](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/6), [PR #8](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/8) |
| T4.1-W01-03 | Evaluation report ≥10 câu/bộ tài liệu, Recall@5 và MRR@5, ít nhất 3 failure cases. | Huy | Duong (comment và merge PR #15) | Done | [PR #15](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/pull/15); [evaluation.md](../../reports/week-01/team-4.1/evaluation.md): 24 câu, Hybrid Recall@5 0,8968, MRR@5 0,7714 |
| T4.1-W01-03a | Chấm generation và failure analysis từng bước. | Huy | Duong (comment và merge PR #15) | Done | [REVIEW-NOTES](../../evals/team-4.1/results/REVIEW-NOTES.md), [bảng chấm 24 câu](../../evals/team-4.1/results/generation-review.md) |
| T4.1-W01-04 | README cài đặt/chạy lại, cấu hình mẫu không có bí mật; 5–10 slides. | Dung | Dung | Done | [Quickstart](../../app/team-4.1/docs/QUICKSTART.md), [`.env.example`](../../app/team-4.1/.env.example); chạy được trên máy sạch, các thành viên không báo lỗi cài đặt |
| T4.1-W01-04a | Slides trình bày tuần 1 (hiện 14 slide). | Dung | Dung | Done | [slides.pdf](../../reports/week-01/team-4.1/slides.pdf); đã demo, chưa merge |
| T4.1-W01-04b | Báo cáo tuần theo mẫu. | Dung | Dung | Done | [report.md](../../reports/week-01/team-4.1/report.md); chưa merge |

## Daily log

Ghi theo ngày có commit. Các việc không có commit (họp, đọc tài liệu) để nhóm bổ sung.

| Ngày | Hoàn thành và bằng chứng | Blocker | Bước tiếp theo / owner |
|---|---|---|---|
| 30/10 | Cập nhật spec: `d144b23`. | — | Dựng khung dự án / Dung |
| 01/11 | Khung dự án: `37eb4b0`. | — | Chốt data contract / Dung |
| 02/11 | Data contract `cc96e75`; BM25, Dense, RRF `37fc217`; ingestion PDF/Markdown `1c8b1e3`; nối pgvector `4f92dd8`. | PR #3 đóng, ingestion gộp vào qua PR #4 | Viết smoke test, dọn cấu hình / Dung; làm generation / Duong |
| 03/11 | Merge retrieval (PR #4), smoke test (PR #6), dọn cấu hình (PR #8); generation và citation: `d583a1f`, `c5fe885`. | — | Nối UI / Minh; chấm evaluation / Huy |
| 04/11 | Merge generation (PR #12), sửa generation (PR #14); evaluation, merge PR #15; UI nối service thật, merge PR #13. | Review PR #15 phát hiện lệnh chạy lại generation lỗi; đã sửa ở `045cc4b` | Làm slides và báo cáo / Dung |
| 05/11 | `ruff check .` sạch, `pytest tests/unit` đạt 250/250 tại `8e57d0b`; slides và báo cáo trong [bài nộp](../../reports/week-01/team-4.1/README.md). | — | Merge báo cáo và slides; tạo tag sau nghiệm thu |

Bài nộp: [Team 4.1](../../reports/week-01/team-4.1/README.md).

## Acceptance review and retrospective

- Commit/tag: `8e57d0b`; tag chưa có.
- Báo cáo và demo: đã demo; [báo cáo](../../reports/week-01/team-4.1/report.md) và [slides](../../reports/week-01/team-4.1/slides.pdf) chờ merge.
- Kết luận mentor: chưa có phản hồi, chưa nghiệm thu.
- Điều làm tốt: chưa ghi.
- Điều cần đổi: chưa ghi.
