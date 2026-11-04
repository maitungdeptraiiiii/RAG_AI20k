# Evaluation tuần 1 — Team 4.1

Người phụ trách: Nguyễn Quang Huy. Trạng thái: đã chạy retrieval và generation; **đã được Nguyễn Quang Huy review và chấp thuận**. Đây là báo cáo phần D, không khẳng định app/UI hoặc toàn bộ deliverable của team đã nghiệm thu.

## Dataset và điều kiện

- Dataset dev 24 câu, 21 answer có evidence PDF, 2 abstain, 1 clarify; nhãn đã được Nguyễn Quang Huy duyệt. [Dataset](../../../evals/team-4.1/datasets/snap-20261102-e41ee057.jsonl), [bảng nhãn/rubric](../../../evals/team-4.1/datasets/theon-question-review.md).
- Snapshot `snap-20261102-e41ee057`: 1 PDF Theon 2021, 127 chunk; unit đánh giá là trang vật lý PDF, không phải số trang in hoặc ID chunk.
- Retrieval config hash `b78f0058`. Cùng câu hỏi/snapshot, top 5. Ground truth không đưa vào prompt generation.
- Generation replay từ run Hybrid đã lưu, prompt answer.v2, OpenRouter/openai/gpt-4o-mini, temperature 0, max_tokens 1024, tối đa 5 context chunks.
- [Manifest generation](../../../evals/team-4.1/results/generation/hybrid-02/manifest.json) lưu commit và hash code/prompt/dataset/run; từng output lưu model phản hồi, context, usage, latency. Code trong working tree chưa commit được xác định thêm bằng hash.
- Commit/model chính xác khi tạo run retrieval chưa được lưu trong schema cũ; không dùng commit lúc chấm làm commit lúc retrieval. Tag nghiệm thu chưa có.

## Kết quả

| Method | Số câu retrieval | Recall@5 | MRR@5 | Đủ evidence |
|---|---:|---:|---:|---:|
| BM25 | 21 | 0,9286 | 0,7103 | 19/21 |
| Dense | 21 | 0,8651 | 0,6500 | 17/21 |
| Hybrid RRF | 21 | 0,8968 | 0,7714 | 18/21 |

Recall là trung bình theo câu; MRR dùng rank chunk đúng đầu tiên. Loại 3 câu không có tập evidence trả lời xác định. Không coi câu API lỗi là miss; các run được kiểm tra đủ 24 qid, snapshot/config khớp và rank/chunk không trùng.

Chấm generation trên Hybrid: 16/21 nội dung pass, 1 partial, 4 fail; behavior khớp 19/24, riêng ba câu hành vi đạt 2/3. Groundedness/citation coverage đạt 17/20 output có phát biểu thực tế; output chỉ hỏi lại/báo thiếu không đưa vào mẫu số này. Các citation được xét kết hợp; ba câu có marker phụ yếu đã được ghi nhận riêng. Không gộp các tiêu chí này thành một điểm chất lượng tùy ý.

Input 34.020 token, output 1.497 token. Chi phí USD chưa được client ghi nhận. Latency generation trung bình khoảng 2.043 ms theo output; không dùng so sánh benchmark do cache/mạng và điều kiện chạy chưa kiểm soát.

## Failure analysis và review

[Phân tích lỗi, hướng thử và danh sách reviewer cần xem](../../../evals/team-4.1/results/REVIEW-NOTES.md).

[24 câu trả lời, bảng chấm đã review và toàn bộ cited context](../../../evals/team-4.1/results/generation-review.md).

Điển hình: thiếu nhánh bằng chứng nhiều trang; fusion làm mất p69 dù BM25 tìm thấy; số động cơ bị trả sai 15 thay vì 12 ký tự và cite mục lục; câu có cảnh báo được trả kèm lời phủ nhận có thông tin. Đã tách lỗi retrieval, nội dung và behavior; chưa sửa pipeline hoặc chạy ablation để chứng minh giả thuyết nguyên nhân.

## Chạy lại

Từ `app/team-4.1/`, kích hoạt .venv. Với run file có sẵn, bước chấm retrieval không cần API/DB:

```bash
python -m scripts.run_eval \
  --questions ../../evals/team-4.1/datasets/snap-20261102-e41ee057.jsonl \
  --runs ../../evals/team-4.1/results/runs/snap-20261102-e41ee057__bm25__b78f0058.jsonl \
         ../../evals/team-4.1/results/runs/snap-20261102-e41ee057__dense__b78f0058.jsonl \
         ../../evals/team-4.1/results/runs/snap-20261102-e41ee057__hybrid_rrf__b78f0058.jsonl
```

Generation cần LLM_* trong .env và snapshot/chunks local. Baseline `hybrid-02` là artifact lịch sử: xem JSON để đối chiếu, không dùng thư mục đó để resume với runner/code mới.

Lệnh dưới tạo run mới. Chỉ resume trong cùng out-dir nếu identity v2 khớp: dataset/run/prompt/model, danh sách qids, giới hạn context và hash code. Đường dẫn code tương đối theo app/team-4.1; đổi vị trí clone hoặc commit không làm đổi identity nếu các nội dung trên giữ nguyên. Thay code generation hoặc runner sau merge vẫn phải dùng out-dir mới. Manifest cũ không được tự chuyển đổi hay ghi đè.

```bash
python -m scripts.run_generation_eval \
  --questions ../../evals/team-4.1/datasets/snap-20261102-e41ee057.jsonl \
  --run ../../evals/team-4.1/results/runs/snap-20261102-e41ee057__hybrid_rrf__b78f0058.jsonl \
  --out-dir ../../evals/team-4.1/results/generation/hybrid-v2-01
```

Mỗi output mới có `raw_text` nguyên văn trước parse (null khi context rỗng và không gọi LLM). Wrapper ghi lại phản hồi, giữ nguyên logic `answer_question` và parser. Baseline cũ không có raw_text; không thể khôi phục prefix quá khứ từ một lần chạy mới.

Chạy riêng ba câu debug trên cùng retrieval đã lưu:

```bash
python -m scripts.run_generation_eval \
  --questions ../../evals/team-4.1/datasets/snap-20261102-e41ee057.jsonl \
  --run ../../evals/team-4.1/results/runs/snap-20261102-e41ee057__hybrid_rrf__b78f0058.jsonl \
  --out-dir ../../evals/team-4.1/results/generation/behavior-debug-01 \
  --qids q-manual-005 q-manual-012 q-maintenance-003
```

[Kết quả debug 3 câu](../../../evals/team-4.1/results/generation/behavior-debug-01/README.md): cả ba raw_text có prefix `ABSTAIN:` do LLM phát ra, parser giữ đúng prefix. Kết luận áp dụng cho lần chạy mới, không khôi phục raw baseline cũ.

Chấm nội dung/citation là đánh giá đọc rubric và cited chunks, chưa phải một automated judge tái lập điểm ngữ nghĩa. [Assessment JSON](../../../evals/team-4.1/results/generation/hybrid-02/assessment.json) lưu từng phán định đã review và hash output để đối chiếu. Không gọi rerun với model khác rồi dùng lại điểm cũ.

## Giới hạn

Một PDF, tập dev nhỏ, q-manual-013 và q-manual-016 gần trùng. Page match chưa đảm bảo đúng đoạn; báo cáo bổ sung đọc cited chunk. Chưa đánh giá generation trên BM25/Dense, test mù, đa nguồn/URL, UI/upload, độ ổn định nhiều lần hoặc regression sau sửa. Không kết luận “không hallucinate”. Kết quả được chấp thuận để báo cáo baseline; các lỗi quan sát vẫn được giữ nguyên.
