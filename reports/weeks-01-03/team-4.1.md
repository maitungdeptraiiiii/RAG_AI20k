# Team 4.1 — Phân tích tiến độ tuần 1 đến tuần 3

Ngày tổng hợp: **21/11/2026** (Việt Nam). Dựa trên báo cáo, tracker, code và lịch sử Git cục bộ; không fetch remote, không chạy lại test/benchmark. Mốc main khi tổng hợp: `bf72cdc`; nhánh Team 4.2 được đọc ở `ea1763f`. Các con số là kết quả đã lưu, không phải kết quả chạy mới hay xác nhận nghiệm thu.

Khung thời gian đối chiếu: tuần 1 30/10–05/11, tuần 2 06–12/11, tuần 3 13–19/11. Đây là lịch ghi cho Team 4.1; Team 4.2 có hoạt động tuần 1 ghi 01–04/11 và chưa xác nhận lịch chính thức cho các tuần sau. Ngày commit là bằng chứng ghi nhận thay đổi, không tự xác định ngày thực hiện toàn bộ công việc.

## Nhận định

Nhóm đi từ **RAG một tài liệu → trợ lý nhiều mẫu xe → agent dùng bảng dữ kiện và công cụ tính toán**. Tuần 2 có bằng chứng thực nghiệm rõ nhất về tác động của filter xe và rerank. Tuần 3 giải quyết đúng vấn đề so sánh/giá và tài liệu scan từ tuần 2, nhưng tốc độ mở rộng tính năng đang vượt tốc độ xác minh chất lượng.

## Thành viên và diễn biến đóng góp

Mapping chuẩn: [README Team 4.1](../../teams/team-4.1/README.md). Bảng mô tả bằng chứng công việc, không chấm năng lực theo commit.

| Mã / thành viên / GitHub / mã học viên | Tuần 1 | Tuần 2 | Tuần 3 |
|---|---|---|---|
| A — Nguyễn Quốc Cường / absolute-avatar / 2A202602886 | Parse PDF/Markdown, chunk, PostgreSQL, snapshot | Scraper vinfastvn/locator; checksum; backend tool và publish/rollback | Registry, catalog DB, candidate → review → publish; PR #51 chưa merge theo báo cáo |
| B — Nguyễn Việt Dũng / Dung34 / 2A202602533 | BM25, Dense, RRF, data contract, tích hợp/tài liệu | Structured parser, hình, filter xe, rerank, agent, eval và quality benchmark | Sáu tool + MCP, guard/trace/budget, UI, eval hội thoại, tích hợp |
| C — Nguyễn Minh Dương / minhduong814 / 2A202602920 | LLM client, generation, citation, behavior | Mask PII trước index | 511 dòng thông số/15 HDSD; sáu nguồn quy tắc phí; sync dữ kiện |
| D — Nguyễn Quang Huy / hshdhu / 2A202602820 | Nhãn, retrieval/generation evaluation, failure analysis | React website, chat widget, API frontend | OCR ba HDSD 2019, review nguồn, vùng ảnh và pipeline |
| E — Nguyễn Danh Gia Minh / gminh123 / 2A202602441 | FastAPI/Streamlit, UI và service giả | Scraper VinFast tĩnh | Kế hoạch registry cùng A; chưa có đóng góp Git tuần 3 trong báo cáo, cần bổ sung bằng chứng nếu có |

Nguồn từng tuần: [W1](../week-01/team-4.1/report.md), [W2](../week-02/team-4.1/report.md), [W3](../week-03/team-4.1/report.md).

## Tuần 1 — Dựng baseline đo được

Đã có upload → ingest → retrieval → answer/citation, trên một PDF Theon 78 trang, 127 chunk. Phân chia năm module rõ và đã demo theo báo cáo. Bộ dev 24 câu gồm 21 answer, hai abstain và một clarify.

- BM25 Recall@5 **0,9286**, Dense **0,8651**, Hybrid **0,8968**; Hybrid MRR@5 **0,7714**.
- Generation Hybrid: **16/21 đạt nội dung**, behavior đúng **19/24**; citation hợp lệ về cấu trúc **24/24** không đồng nghĩa đúng căn cứ.
- Bảy failure cases được phân tích, chưa sửa và đo lại ở mốc báo cáo tuần 1.
- Chênh method nhỏ, bộ dev một PDF; latency không kiểm soát cache/mạng. Commit/model thực tế của run retrieval chưa được ghi đầy đủ.

Bài học: cần phân biệt lỗi tìm thiếu bằng chứng với lỗi generation khi context đã đủ; không mặc định Hybrid luôn tốt hơn BM25.

## Tuần 2 — Mở rộng corpus và đo tác động kỹ thuật

Mở lên **51 tài liệu, 15 mẫu xe, 15.015 chunk**, gồm 374 chunk chú thích hình. Bộ 149 câu, 147 câu dùng cho đánh giá RAG. Các metric tuần này khác tuần 1: strict@5 đòi đúng trang/mục và có quote, không được vẽ nối thẳng với Recall@5 tuần 1.

| Thí nghiệm cùng bộ tuần 2 | Kết quả | Diễn giải |
|---|---|---|
| BM25 không/có filter xe | strict@5 0,39 → 0,73; leak 69% → 7% | Chọn đúng phạm vi xe là cải thiện lớn nhất quan sát được |
| Hybrid / Hybrid + rerank-3 | strict@5 0,72 → 0,84 | Rerank hỗ trợ xếp đúng bằng chứng |
| Fixed / structured với BM25 | strict@5 0,63 → 0,71 | Hữu ích tổng thể, nhưng sổ bảo hành giảm 0,89 → 0,80 |
| Sửa catalog EB trong agent | behavior 0,95 → 0,99 | Lỗi dữ liệu danh mục ảnh hưởng trực tiếp hành vi |
| Quality fixtures | TP 10, FN 4, FP 1 | Vẫn bỏ sót lỗi nội dung dù phát hiện lỗi file tốt |

Hạn chế: nhãn do model gán chưa review độc lập, prompt chỉnh trên cùng bộ câu, index eval chưa mask PII, nhóm multi-hop chỉ hai câu. Chỉ eval agent search_docs, không đo toàn bộ các tool khác. Ba PDF scan còn thiếu OCR; demo cập nhật phiên bản end-to-end chưa có biên bản, slides mới ở dạng nội dung/kịch bản.

Nguồn: [evaluation W2](../week-02/team-4.1/evaluation.md), [quality](../../evals/team-4.1/w02-quality/README.md).

## Tuần 3 — Công cụ và dữ kiện có cấu trúc

Sáu tool và MCP đã tích hợp; dữ kiện giá/thông số/phí và OCR bổ sung khoảng trống tuần 2. OCR có 540 trang, 1.302 chunk và 615 vùng ảnh, nhưng chưa trở thành snapshot phục vụ đã duyệt.

53 kịch bản/96 lượt trước–sau sửa: lỗi get_vehicle_info **8 → 1**, answer **40 → 51**, nhưng dừng vì budget **3 → 8**, p95 **18,2 → 19,4 giây**. Bảng specs/fee_rules rỗng lúc eval; hậu kiểm độ đúng sau sửa chưa hoàn tất. Vì vậy chưa chứng minh cấu hình cuối có dữ liệu thật tốt hơn baseline. Registry chưa merge theo báo cáo; thiếu baseline 147 câu, ablation và slides.

Chi tiết: [phân tích W3 theo thành viên](../week-03/team-4.1/review-2026-11-21.md).

## Việc tồn đọng xuyên tuần

| Vấn đề ban đầu | Tiến triển đến hết tuần 3 | Việc còn thiếu |
|---|---|---|
| Multi-hop/multi-vehicle thiếu bằng chứng | Filter, rerank, agent nhiều lượt và tool nhận nhiều xe | So sánh cùng điều kiện, ngăn search lặp |
| Sai giá/nhầm danh mục | Bổ sung EB, đưa giá và phí vào bảng | Nạp dữ liệu cuối, chạy lại và chốt catalog |
| Scan/hình mất nội dung | Figure extraction W2, OCR W3 | Review độc lập, publish snapshot phục vụ |
| Citation/behavior chưa chắc đúng | Prompt, tracing và số liệu hành vi tốt hơn trong từng run | Chấm ý nghĩa citation và câu trả lời trên bộ độc lập |
| Tái lập/thẩm định | Có report và config ngày càng chi tiết | Pin commit sạch + snapshot + prompt, reviewer và acceptance tag |

## Đánh giá nhóm và ưu tiên tiếp theo

Điểm mạnh là có sự nối tiếp giữa lỗi quan sát và thay đổi kỹ thuật; báo cáo nêu cả regression. Rủi ro điều phối: nhiều đầu việc tích hợp, eval và báo cáo tập trung ở Nguyễn Việt Dũng. Nên phân công reviewer và người vận hành benchmark khác người sửa pipeline, đồng thời ghi rõ phần bàn giao registry của A/E.

1. Nguyễn Minh Dương + Nguyễn Việt Dũng: nạp dữ kiện thật, kiểm tra phí và thông số qua endpoint đang demo.
2. Nguyễn Quang Huy + Nguyễn Minh Dương: hoàn thiện nhãn, tổ chức review độc lập và chấm sau sửa.
3. Nguyễn Việt Dũng: pin baseline/ablation, sửa budget regression, đo token/latency/chi phí cùng điều kiện.
4. Nguyễn Quốc Cường + Nguyễn Danh Gia Minh + Nguyễn Quang Huy: chốt registry, nhiệm vụ cá nhân và snapshot OCR đã duyệt.

Kết luận: **W1 có baseline; W2 có cải thiện retrieval đo được; W3 có mở rộng chức năng nhưng chưa chứng minh lợi ích cấu hình cuối.** Đây không phải kết luận nghiệm thu hay xếp loại cá nhân.
