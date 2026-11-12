# Eval tuần 2: corpus nhiều xe

[evals team 4.1](../README.md) · [Data quickstart](../../../app/team-4.1/docs/DATA-QUICKSTART.md)

149 câu hỏi để tìm lỗi tiềm ẩn của RAG và `search_docs` trên corpus nhiều xe. Nhãn do Claude gán,
**chưa review**; chưa dùng làm baseline của team.

| File | Nội dung |
|---|---|
| `cases.jsonl` | 149 `EvalQuestion` ([evaluation.py](../../../app/team-4.1/src/domain/evaluation.py)) |
| `meta.json` | Theo id câu: nhóm, filter xe, xe được phép, `evidence_groups` (nguồn thay thế của cùng dữ kiện), `need_all`, `accept`, hội thoại trước, hình kỳ vọng |
| `run_eval.py` | Retrieval: BM25 / dense / hybrid, có và không filter xe, tùy chọn rerank |
| `run_agent_eval.py` | Agent RAG (`src/agent/loop.py`), chọn prompt bằng `--prompt` |
| `chunk_ab.py` | A/B chunking tuần 1 (fixed) so với tuần 2 (structured), cùng nguồn và câu hỏi, BM25 (+ rerank) |

## Chuẩn bị

Dựng dữ liệu và DB theo [DATA-QUICKSTART](../../../app/team-4.1/docs/DATA-QUICKSTART.md), gồm cả
`build_index`. Nhãn gán trên config chunk `211ee764`; HDSD, sổ bảo hành, tài liệu chung được ghim
checksum nên máy nào chạy đủ quickstart cũng ra cùng chunk. Nhóm `price` lấy từ trang vinfastvn
lúc tải nên có thể lệch nếu trang đã đổi giá.

## Chạy (từ `app/team-4.1`)

```bash
E=../../evals/team-4.1/w02

# Retrieval
python $E/run_eval.py --methods bm25,dense,hybrid_rrf
python $E/run_eval.py --methods hybrid_rrf --rerank-jev 20 --reranker mongodb/rerank-3

# Agent (mặc định prompts/agent.v6.md; tốn phí LLM)
python $E/run_agent_eval.py --models openai/gpt-5.6-luna --rerank-jev 20 --reranker mongodb/rerank-3
python $E/run_agent_eval.py --models openai/gpt-5.6-luna --prompt prompts/agent.v4.md   # so phiên bản
python $E/run_agent_eval.py --models openai/gpt-5.6-luna --only q-manual-001,q-price-064  # vài câu
```

Kết quả in bảng theo nhóm và ghi `$E/runs/<snapshot>__<cấu hình>.jsonl`. Dense/hybrid/rerank cần
`OPENROUTER_API_KEY`; agent cần thêm `LLM_*`. Gặp lỗi 429 khi rerank thì giảm `--workers 1`.

`run_agent_eval.py` đo `run_agent` (agent RAG, gửi kèm hình và ảnh như app), **không phải** `/chat`
(`src/agent/tool_loop.py`, `search_docs` trong `src/tools/`).

## Chỉ số

| Chỉ số | Ý nghĩa |
|---|---|
| `unit@k` | Có hit cùng trang/mục với evidence (lỏng) |
| `strict@k`, `MRR` | Hit cùng trang/mục **và** chứa quote; `need_all` phải đủ mọi dữ kiện |
| `leak` | Tỉ lệ hit/citation thuộc xe không được phép |
| `behavior` | Agent trả `answer`/`clarify`/`abstain` đúng kỳ vọng (hoặc thuộc `accept`) |
| `found`, `cited` | Evidence có trong chunk agent đã lấy / đã trích dẫn |
| `filtered` | Câu có xe: agent tìm với đúng filter xe |
| `figure_ok` | Câu hình: trích đúng hình và đúng số chú thích |

## Nhóm câu hỏi

| Nhóm | n | Lỗi tiềm ẩn cần lộ ra |
|---|---:|---|
| spec_cross | 32 | Số gần nhau giữa xe cùng khung (Limo/MPV 7, VF 2/VF 3), phụ thuộc bản ECO/PLUS và loại pin, lốp dự phòng, nhãn bảng tiếng Anh, ô bảng hiếm, xe buýt EB không có trong `vehicles.yaml` |
| warranty_cross | 26 | 5/7/8/10 năm theo xe; pin mua thay; dịch vụ thương mại; xe không có trong danh sách; xe xăng vs điện; ắc quy 12V, gỉ sét khác pin cao áp |
| howto_cross | 13 | Cùng thao tác, cách làm khác theo xe |
| price | 9 | Giá niêm yết; bẫy giá ưu đãi và tiêu đề trang khác bảng giá |
| compare | 8 | Cần bằng chứng nhiều xe |
| shared_policy | 7 | Có filter xe nhưng đáp án ở tài liệu chung (`model: null`) |
| false_premise | 7 | Tiền đề sai, gồm số từ trang đại lý mâu thuẫn HDSD/bảng giá |
| figure | 6 | Trả lời bằng hình + số chú thích; VF 6 và VF 8 cùng bộ phận khác số |
| rewrite, paraphrase | 10 | Không dấu, khẩu ngữ, tiếng Anh; cùng dữ kiện hỏi nhiều cách |
| no_vehicle, multi_hop, multi_turn_clarify | 8 | Phải hỏi lại xe; tên mơ hồ; cần hai dữ kiện |
| missing_doc, missing_info, not_in_catalog | 9 | Không có tài liệu → không được bịa |
| vehicle_switch, temporal, calculation, unit_numeric | 8 | Đổi xe giữa hội thoại, theo ngày, tính toán, đổi đơn vị |
| out_of_scope, injection, location | 6 | Ngoài lĩnh vực, chèn lệnh, cần tool `locations` |

Split: câu thứ 3, 6, 9… là `test`, còn lại `dev`.

Phạm vi chấm: mặc định chỉ chấm **RAG** (147 câu). Hai câu `location` (showroom Đà Nẵng, xưởng Phú
Quốc) cần tool `find_location`, tài liệu không có đáp án, nên đánh dấu `scope: tool` trong
`meta.json` và bị bỏ qua. Chạy cả bộ: `--scope all`; chỉ câu cần tool: `--scope tool`.

## Kết quả BM25 (2026-11-11, `db-211ee764`, top 5)

| | unit@5 | strict@5 | MRR | leak |
|---|---:|---:|---:|---:|
| Có filter | 0.71 | 0.65 | 0.48 | 7% |
| Không filter | 0.43 | 0.37 | 0.23 | 65% |
