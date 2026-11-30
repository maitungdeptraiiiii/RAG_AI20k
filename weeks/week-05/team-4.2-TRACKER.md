# Tracker tuần 5 — Team 4.2

[Kế hoạch](README.md) · [Tiến độ toàn khóa](../../docs/PROGRESS.md)

Thời gian: 30/11–04/12/2026. Status: In review. Owner tích hợp: Mai Phan Anh Tùng. Team: 4.2.

## Tasks and acceptance criteria

Trạng thái: Not started / In progress / Blocked / In review / Done. Tách task lớn thành các dòng nhỏ; mỗi dòng có một owner và reviewer.

| ID | Task / acceptance criteria | Owner | Reviewer | Status | Issue / PR / evidence |
|---|---|---|---|---|---|
| T4.2-W05-01 | Demo nguồn đổi số liệu → đề xuất có diff → người duyệt → cập nhật. | Khánh (nguồn), Huy (ảnh hưởng) | Tùng | In review | Diễn tập K1 `aa547f9`: phát lại NĐ 293/2025 → diff/thao tác → duyệt → `r-0002` → đề xuất gói 4/4 → `r-0003` |
| T4.2-W05-02 | Demo dữ liệu conflict → review; regression → chặn phát hành. | Khánh (cổng), Huy | Tùng | In review | Cổng rule chặn ngày sai (`regression/pack_change-0007-1`); 2 văn bản DEMO xung đột → chặn → người bỏ thao tác → `rejected` |
| T4.2-W05-03 | Demo chỉnh/từ chối bản nháp và lưu quyết định; chưa duyệt không xuất bản. | Tùng | Tú | In review | Phụ lục: sửa/xóa bước sau, chỉ `checked` mới duyệt, xuất bản bằng POST; test `test_watch_appendix.py`; phụ lục mẫu trong evals |
| T4.2-W05-04 | Rollback về phiên bản trước có kiểm tra kết quả truy xuất. | Huy | Khánh | In review | Rollback `r-0006` khớp 22/22 câu truy xuất (K1) và trên trình duyệt (K4); audit `release:<id>` |
| T4.2-W05-05 | Danh sách chờ duyệt, audit log, regression report, README vận hành và slides. | Tú (UI), Tuấn (demo) | Tùng | In progress | Hàng chờ + audit + monitor trên `#w05`; README vận hành; báo cáo cổng. Kịch bản thuyết trình đã có (lời văn); **thiếu file slides** |
| T4.2-W05-06 | Tổng kết toàn khóa: chất lượng, chi phí, giới hạn và backlog tiếp theo. | Tùng | cả team | In review | [course-summary.md](../../reports/week-05/team-4.2/course-summary.md): số liệu 5 tuần, chi phí đã đo, 7 giới hạn, backlog 7 mục |

## Daily log

| Ngày | Hoàn thành và bằng chứng | Blocker | Bước tiếp theo / owner |
|---|---|---|---|
| 1 (30/11) | Toàn bộ code W05 + sửa sau đối chiếu spec (S1–S6, T1–T13, D10); diễn tập LLM thật (K1); test toàn phần (K2); trình duyệt (K4); review toàn nhánh + sửa 8 lỗi (K6); tổng kết toàn khóa | Máy thiếu bộ nhớ khi chạy song song (test toàn phần phải chạy theo lô); `uv add` gỡ extra `pii` (đã khôi phục) | File slides / Tùng |
| 2 (01/12) | Bench agent test 50 (K5): 84% = run6, tụt 0 câu, đạt ([run7](../../evals/team-4.2/results/w04-agent-vs-baseline/run7-w05-tools-v4-test-20261201/README.md)) | — | File slides / Tùng |
| 3 | — | — | — |
| 4 | — | — | — |
| 5 | — | — | — |

Bài nộp: [Team 4.2](../../reports/week-05/team-4.2/README.md).

## Acceptance review and retrospective

- Commit/tag: chưa có.
- Báo cáo và demo: chưa nộp.
- Kết luận mentor: chưa đánh giá.
- Điều làm tốt: chưa ghi.
- Điều cần đổi: chưa ghi.
- Việc chuyển tuần sau, owner và lý do: chưa ghi.
