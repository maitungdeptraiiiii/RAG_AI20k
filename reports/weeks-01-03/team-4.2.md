# Team 4.2 — Phân tích tiến độ tuần 1 đến tuần 3

Ngày tổng hợp: **21/11/2026** (Việt Nam). Dựa trên báo cáo, tracker, code và lịch sử Git cục bộ; không fetch remote, không chạy lại test/benchmark. Mốc main khi tổng hợp: `bf72cdc`; nhánh Team 4.2 được đọc ở `ea1763f`. Các con số là kết quả đã lưu, không phải kết quả chạy mới hay xác nhận nghiệm thu.

Khung thời gian đối chiếu: tuần 1 30/10–05/11, tuần 2 06–12/11, tuần 3 13–19/11. Đây là lịch ghi cho Team 4.1; Team 4.2 có hoạt động tuần 1 ghi 01–04/11 và chưa xác nhận lịch chính thức cho các tuần sau. Ngày commit là bằng chứng ghi nhận thay đổi, không tự xác định ngày thực hiện toàn bộ công việc.

## Nhận định

Nhóm đi từ **RAG sáu bộ luật → ingestion/phiên bản pháp luật và truy vấn nhiều bước → soát hợp đồng bằng hai đồ thị**. Thực nghiệm tuần 1 đã chỉ ra benchmark tra cứu quá dễ; tuần 2 có so sánh chunking và quality thật; tuần 3 có component benchmarks rõ phạm vi. Khoảng trống xuyên suốt là đánh giá độ đúng câu trả lời/kết luận cuối bởi reviewer độc lập và một đường demo được xác minh trên đúng commit tích hợp.

Main còn các tracker/report placeholder tuần 2–3; lịch sử nhánh cho thấy có công việc thực tế. Không đánh đồng placeholder với không làm việc. Tài liệu nhánh tại ea1763f được dùng để đọc các artifact mang nhãn tuần 2; việc artifact tồn tại trong snapshot này không tự chứng minh nó đã được nộp đúng hạn tuần 2.

## Thành viên và diễn biến đóng góp

Mapping: [README Team 4.2](../../teams/team-4.2/README.md); [README ứng dụng](../../app/team-4.2/README.md) cung cấp bối cảnh kỹ thuật, không có roster.

| Mã / thành viên / GitHub / mã học viên | Tuần 1 | Tuần 2 — bằng chứng commit | Tuần 3 |
|---|---|---|---|
| A — Mai Phan Anh Tùng / maitungdeptraiiiii / 2A202602980 | BM25, RRF, reranker, tích hợp | Kế hoạch W2; OCR, quality wiring, upload UI (0ed3a35) | Labor-contract KG, concept-check, graph Q&A/demo; kế hoạch owner tích hợp/eval |
| B — Nguyễn Gia Khánh / Khanh-AI-Developer / 2A202602851 | Loader, chunk theo Điều, store/header | Versioning/data quality, Legal Version Builder và review UI (8af54b7, 4cfb565) | PII masking/detection, benchmark và merge PR #61 |
| C — Lương Quang Huy / huyluong1910 / 2A202602698 | Dense/Qdrant, HyDE, eval/embedding benchmarks | Decomposition/listwise, Starlette UI/citation, SSE, temporal QA, Think agent, catalog (8bda64e, ebbc41a, a36935c, 8de6ab5) | Legal/contract graphs, corpus, verification/review, tích hợp, benchmarks, Contract Studio |
| D — Nguyễn Quốc Tuấn / quoctuan2005 / 2A202602910 | Schema/config, pipeline, Streamlit UI | UI (92cfb47); thuộc nhóm quality theo kế hoạch, cần xác nhận phần bàn giao chi tiết | Concept catalog, rule engine, LLM tagger (53bab7c) |
| E — Nguyễn Anh Tú / nguyenanhtu205 / 2A202602881 | Context, generation/citation, ask CLI | CSV/XLSX/DOCX tables, PII, numeric/table validation (99a6ae4, 4d92bcb, 290cb61) | Facts/graph model, concept bridge, CLI/demo và tài liệu |

Nguồn: [report W1](../week-01/team-4.2/report.md), [phân công W2](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/blob/ea1763ffa8e747a39d24b2522fda1a4afae80838/app/team-4.2/docs/plans/week-02/PHAN-CONG.md), [phân công W3](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/blob/ea1763ffa8e747a39d24b2522fda1a4afae80838/app/team-4.2/docs/phan_cong_w03_hop_dong_luat.md). Phân công sở hữu file không đồng nghĩa tác giả mọi thay đổi: ưu tiên commit cụ thể khi mô tả đóng góp thực tế. Không tính merge như một lần triển khai độc lập.

## Tuần 1 — Baseline và phát hiện độ lệch benchmark

Corpus sáu bộ luật, 3.422 chunk; BM25/Dense/Hybrid, citation, Streamlit, và thử HyDE/Jev. Bộ 40 câu mở rộng lên 100; thêm 64 câu đời thường.

| Phạm vi thí nghiệm | Kết quả | Điều có thể kết luận |
|---|---|---|
| 40 câu, OpenAI embedding, Hybrid → +HyDE+Jev | Recall@5 0,633 → 0,821; MRR 0,658 → 0,875 | Kết hợp cải thiện retrieval trên bộ này |
| 64 câu đời thường, Jina | Dense 0,594; Hybrid 0,458 Recall@5 | BM25 fusion có thể làm giảm chất lượng |
| 64 câu, Dense+HyDE+Jev, bỏ BM25 | Recall@5 0,849; MRR 0,826 | Cấu hình triển vọng cho câu đời thường; chưa là độ đúng trả lời |

Câu lookup của bộ 40 câu đạt 1,0 ở mọi cấu hình; cần bộ khó để phân biệt. Việc đổi đồng thời embedding/HyDE/rerank không phải ablation một yếu tố. Chưa chấm correct/citation_ok, chưa có out-of-scope, latency và USD; tuning trên chính benchmark. So sánh giữa bộ 20/40/64/100 câu không phải thí nghiệm cùng điều kiện. Recall@5 là tỷ lệ bằng chứng gold thu hồi trung bình, không phải tỷ lệ câu hỏi được trả lời đúng.

## Tuần 2 — Chất lượng dữ liệu, phiên bản và agent

Commit cho thấy bổ sung bảng CSV/XLSX/DOCX, OCR, masking, numeric validation, version/review, UI citation và agent nhiều bước có ngày áp dụng. Có revert temporal QA ở main (0432ce8), sau đó tích hợp lại trên nhánh (2f3bbd4); vì vậy “đã từng commit” không đồng nghĩa “đang bật trên main”.

**Quality:** 30 fixture; test toàn bộ mã lỗi có **TP 8, FN 3, FP 0**, recall **0,73**. Dòng chỉ xét detector đang có cho **8/8**, nhưng loại trừ lỗi chưa hỗ trợ nên không thể gọi toàn pipeline 100%. Thiếu near-dup/version ambiguity và structure loss trong phạm vi run. Một fixture test phát sinh từ fixture dev đã dùng sửa luật; cần bộ mù độc lập.

**Chunking:** 64 câu, cùng nguồn/Jina/HyDE/Jev, fixed overlap 50. Hybrid+rerank: fixed Recall@5 **0,826** → structural **0,859**; trên 36 câu test **0,745 → 0,806**. BM25 lại tốt hơn với fixed (**0,328 vs 0,258**). Fixed có 2.125 chunk dài hơn, structural 3.422 chunk; ngân sách chữ top-5 không bằng nhau nên chưa cô lập toàn bộ tác động cấu trúc. Giữ structural hợp lý cho citation/version, nhưng không khẳng định thắng mọi retriever. Chưa đánh giá chunking trên bộ bảng/OCR/version theo checklist.

**Temporal agent:** artifact sau sửa ghi một case before_change trả partial/qualified trong **166,085 giây**, cùng các ca validation trả 400/503 đúng kỳ vọng. Đây là smoke có trace, không phải latency tổng quát hay chứng minh agent nhanh. Có slide.pdf trong nhánh dù main submission còn placeholder.

Nguồn: [quality và giới hạn](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/blob/ea1763ffa8e747a39d24b2522fda1a4afae80838/evals/team-4.2/results/w02-quality/README.md), [TP/FN/FP](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/blob/ea1763ffa8e747a39d24b2522fda1a4afae80838/evals/team-4.2/results/w02-quality/summary.md), [chunking](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/blob/ea1763ffa8e747a39d24b2522fda1a4afae80838/evals/team-4.2/results/w02-chunk-compare/summary.md), [temporal smoke](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/blob/ea1763ffa8e747a39d24b2522fda1a4afae80838/evals/team-4.2/results/dated-agent-e2e-20261110-after/summary.json), [inventory](https://github.com/aiop-aickh-a20-ai-thuc-chien/agentic-batch-4/blob/ea1763ffa8e747a39d24b2522fda1a4afae80838/reports/week-02/team-4.2/data_inventory.md).

## Tuần 3 — Soát hợp đồng bằng graph

Contract Studio nối upload, xác minh facts, contract graph, concept bridge, legal evidence và findings. Legal graph có phiên bản theo thời gian; PII được mở rộng và benchmark riêng. Chi tiết đóng góp và failure cases: [review W3](../week-03/team-4.2/review-2026-11-21.md).

- Legal Graph API: **28/28 case tuyển chọn**, 114 tài liệu; vẫn có needs_review và unresolved references.
- Structural adapter v2: **52/52 test**, concept được cung cấp sẵn, **0 case duyệt độc lập**. Không đo trích facts, concept detection, rule hay final answer; adapter không tự là pipeline ứng dụng.
- PII legal strict: F1 **90,32% → 92,05%**, recall **84,92% → 86,49%** trên 978 câu tổng hợp; mức che kín giảm nhẹ. Không chứng minh hết rò PII.
- Graph agent bốn câu × năm lần: đúng **18/20 → 17/20**, answer qua hậu kiểm **10/20 → 18/20**. Tăng khả năng xuất answer không tự là tăng độ đúng.

## Việc tồn đọng xuyên tuần

| Vấn đề | Đã tiến triển | Chưa được xác nhận |
|---|---|---|
| Câu nhiều vế thiếu căn cứ W1 | Decomposition/Think W2, graph W3 | Hiệu quả toàn pipeline trên held-out cùng điều kiện |
| Nhãn benchmark chưa độc lập | W2 có split, W3 có family split và provenance | Reviewer độc lập; test chưa bị điều chỉnh cấu hình theo kết quả |
| Luật thay đổi theo ngày | Version builder, temporal retrieval, legal graph | Độ phủ đầy đủ và duyệt nguồn needs_review |
| Bảo vệ dữ liệu hợp đồng | W2 PII trước index/log, W3 detector mạnh hơn | Masking đầy đủ trên đường model và dữ liệu thực độc lập |
| Chấm câu trả lời/citation | Có hậu kiểm và component assertions | Bộ end-to-end đủ lớn do người độc lập chấm |
| Tracker không theo kịp code | Nhiều artifacts có trên integration | Report/owner/demo commit thống nhất, trạng thái main rõ ràng |

## Đánh giá nhóm và ưu tiên tiếp theo

Điểm mạnh là sẵn sàng đổi thiết kế khi benchmark cho thấy Hybrid không thắng, bảo toàn version/provenance và nêu giới hạn trong artifact. Rủi ro: nhiều thay đổi xuyên UI/retrieval/graph/tích hợp tập trung ở Lương Quang Huy; phạm vi mở rộng nhanh khiến khó quy kết metric cho một thay đổi. Cần tách “đã xây”, “đã tích hợp”, “đã đo” và “đã duyệt” trong mỗi bàn giao.

1. Mai Phan Anh Tùng + Lương Quang Huy: pin commit/corpus, demo hợp đồng thật đã ẩn danh và đo endpoint hoàn chỉnh.
2. Mai Phan Anh Tùng điều phối evaluation; Nguyễn Anh Tú + Nguyễn Quốc Tuấn kiểm bridge/rules; reviewer độc lập kiểm gold và citation.
3. Lương Quang Huy: xác minh ngày áp dụng, nguồn needs_review, cấu hình graph so với Hybrid cùng input/ngân sách.
4. Nguyễn Gia Khánh: kiểm PII FN và che kín, có regression trên đường gọi dịch vụ thật.
5. Cả nhóm: cập nhật tracker/phân công thực tế, nêu latency/chi phí và trạng thái tích hợp thay vì chỉ điểm component.

Kết luận: **W1 tìm ra vấn đề benchmark; W2 mở rộng xử lý dữ liệu và có thí nghiệm chunking; W3 chuyển sang graph với bằng chứng thành phần, chưa chứng minh độ đúng soát hợp đồng tổng thể.** Không dùng 52/52 graph test để kết luận sản phẩm đạt 100%.
