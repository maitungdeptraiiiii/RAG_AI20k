# Evaluation tuần 2 — Team 4.1

Ngày chạy: 2026-11-12. Trạng thái: **đã chạy, nhãn chưa có người review** (nhãn do Claude gán).
Phạm vi: retrieval và agent RAG trên corpus nhiều xe, cộng data quality trên dữ liệu cài lỗi.
Không phải kết luận nghiệm thu.

## 1. Điều kiện chạy

| Mục | Giá trị |
|---|---|
| Commit | `fb3f762` + thay đổi chưa commit: `evals/team-4.1/w02/` (5 câu bảo hành thay câu xe máy điện, cờ `--scope`), `vehicles.yaml` (thêm EB 6/8/10, từ lượt agent thứ hai) |
| Index | Chunk config `2b6fa32c` (index app đang phục vụ, ghim bằng `CHUNK_CONFIG_HASH`): 51 tài liệu, 15.015 chunk, gồm 374 chunk chú thích hình; **chưa mask PII** |
| Bộ câu hỏi | [149 câu](../../../evals/team-4.1/w02/cases.jsonl), chấm **147 câu RAG** (bỏ 2 câu `scope: tool` cần `find_location`). Split: 98 dev, 49 test |
| Retrieval | BM25 (bigram + bỏ dấu), dense `text-embedding-3-small`, hybrid RRF (k=60), hybrid + reranker trên 20 ứng viên (`mongodb/rerank-3` hoặc TypeSafe Jev 1.14); top 5; có và không filter xe |
| Agent | `run_agent` (agent RAG chỉ có `search_docs`), prompt `agent.v7`, `openai/gpt-5.6-luna`, hybrid + reranker@20; **không phải** đường `/chat` 9 tool. Cùng đường với UI (`POST /agent/chat`) |
| Chi phí | Mỗi lượt agent 147 câu ≈ $0,27–0,31 (LLM + rerank); 4 lượt agent và 2 lượt rerank retrieval, tổng ≈ $1,2 |

Kết quả từng câu: [runs/](../../../evals/team-4.1/w02/runs/) (`db-2b6fa32c__*.jsonl`).

## 2. Retrieval

**Toàn bộ 147 câu, top 5**

| Method | Filter xe | unit@5 | strict@5 | MRR | Leak |
|---|---|---:|---:|---:|---:|
| BM25 | có | 0,79 | 0,73 | 0,55 | 7% |
| Dense | có | 0,78 | 0,60 | 0,45 | 4% |
| Hybrid RRF | có | 0,79 | 0,72 | 0,53 | 4% |
| **Hybrid + rerank-3@20** | **có** | **0,86** | **0,84** | **0,73** | **4%** |
| Hybrid + Jev@20 | có | 0,84 | 0,80 | 0,69 | 6% |
| BM25 | không | 0,45 | 0,39 | 0,23 | 69% |
| Hybrid + rerank-3@20 | không | 0,51 | 0,46 | 0,32 | 59% |

`unit@5`: có hit cùng trang/mục với evidence. `strict@5`: cùng trang/mục **và** chứa quote.
`leak`: tỉ lệ hit thuộc xe không được phép.

Hai thay đổi đem lại nhiều nhất:

1. **Filter theo xe:** strict@5 của BM25 0,39 → 0,73; leak 69% → 7%. Không filter thì gần 7/10 kết quả là của xe khác.
2. **Rerank:** strict@5 của hybrid 0,72 → 0,84; MRR 0,53 → 0,73.

**rerank-3 so với Jev** (cùng 20 ứng viên hybrid): rerank-3 hơn trên bộ tuần 2 (strict@5 0,84 so với
0,80; Jev kém rõ ở `false_premise` 0,29 so với 0,57), rẻ hơn ($0,025–0,057 so với $0,048–0,071 mỗi
lượt 147 câu). Trên bộ tuần 1 (21 câu, một xe) Jev lại hơn (1,00 so với 0,98). App giữ rerank-3 làm mặc định.

**Theo nhóm (hybrid + rerank-3@20, có filter)**

| Nhóm | n | strict@5 | MRR | Nhận xét |
|---|---:|---:|---:|---|
| spec_cross | 32 | 1,00 | 0,96 | Cùng câu thông số cho 11 xe: filter xử lý tốt |
| warranty_cross | 26 | 0,96 | 0,76 | |
| howto_cross | 13 | 1,00 | 0,96 | |
| price | 9 | 1,00 | 0,94 | Giá từ chunk trang vinfastvn |
| figure | 6 | 1,00 | 0,88 | Chunk chú thích hình (mới tuần này) |
| compare | 8 | **0,38** | 0,19 | Cần bằng chứng nhiều xe, một lần tìm top 5 không đủ |
| false_premise | 7 | 0,57 | 0,30 | |
| paraphrase | 4 | **0,25** | 0,08 | Hỏi khác chữ trong sách |
| multi_hop | 2 | **0,00** | 0,00 | Cần hai dữ kiện ở hai nơi |

## 2b. Thí nghiệm chunking: tuần 1 so với tuần 2 (W02-04)

Cùng 51 tài liệu, cùng 147 câu RAG (128 câu có evidence), cùng bộ lọc xe, cùng BM25 mới; chỉ đổi
parse/chunk. Tuần 1: `PDFParser` (pypdf) + `fixed` 800/100. Tuần 2: `StructuredPDFParser` +
`structured` 800 (theo khối, lặp heading). HTML và Markdown dùng cùng parser ở hai bên. Không tính
chunk chú thích hình. Phía tuần 2 cho đúng 14.641 chunk chữ như index `2b6fa32c`.
Script: [chunk_ab.py](../../../evals/team-4.1/w02/chunk_ab.py).

| | Tuần 1 · fixed | Tuần 2 · structured |
|---|---:|---:|
| Số chunk | 7.564 | 14.641 |
| Độ dài trung vị / trung bình (ký tự) | 800 / 725 | 349 / 395 |
| Chunk dưới 100 ký tự | 118 | 463 |
| Thời gian parse + chunk (không embed) | 6 s | 136 s |
| BM25: unit@5 / strict@5 / MRR | 0,73 / 0,63 / 0,49 | **0,77 / 0,71 / 0,55** |
| BM25 + rerank-3@20: unit@5 / strict@5 / MRR | 0,85 / 0,79 / 0,64 | **0,85 / 0,81 / 0,71** |
| Câu thắng / thua (strict, BM25 + rerank) | — | thắng 8, thua 5 |

**Theo loại tài liệu (BM25 + rerank-3@20, strict@5)**

| Loại | n | Tuần 1 | Tuần 2 |
|---|---:|---:|---:|
| HDSD HTML | 66 | 0,71 | **0,77** |
| HDSD PDF | 5 | 0,40 | **1,00** |
| Sổ bảo hành PDF | 35 | **0,89** | 0,80 |
| Trang xe vinfastvn (Markdown) | 12 | **0,92** | 0,83 |
| Chính sách chung (Markdown) | 10 | 1,00 | 1,00 |

**Kết luận:**

- Structured hơn ở HDSD và câu thông số (`spec_cross` 0,78 → 0,94, MRR 0,69 → 0,90): bảng và
  mục có tiêu đề đi kèm nên đúng chunk lên đầu.
- Structured **kém** ở sổ bảo hành PDF (0,89 → 0,80) và nhóm `warranty_cross` (1,00 → 0,92).
  Giả thuyết, chưa kiểm chứng: sổ bảo hành chia nhỏ thành nhiều khối ngắn cùng tiêu đề, các khối
  gần giống nhau chiếm chỗ trong top 5; chunk 800 ký tự của fixed giữ trọn một điều khoản.
- Rerank thu hẹp chênh lệch (strict@5 0,79 so với 0,81) nhưng MRR vẫn cách xa (0,64 so với 0,71).
- Cái giá: gấp đôi số chunk (chi phí embed, kích thước index) và parse PDF chậm hơn ~20 lần.
- Hướng thử: gộp khối ngắn liền kề cùng tiêu đề tới gần 800 ký tự, đo lại riêng nhóm bảo hành.
- Chưa đo dense/hybrid (cần embed thêm bộ chunk fixed) và chưa đo agent trên chunk fixed.

## 3. Agent RAG

`openai/gpt-5.6-luna`, 147 câu, 0 lỗi API. Lượt đầu chạy trước khi thêm xe buýt EB vào
`vehicles.yaml`; hai lượt sau chạy cùng danh mục đã sửa, nên so được rerank-3 với Jev.

| Chỉ số | rerank-3, trước sửa danh mục | **rerank-3, sau sửa** | Jev, sau sửa |
|---|---:|---:|---:|
| **Hành vi đúng** (answer / clarify / abstain) | 0,95 | **0,99** | 0,99 |
| Evidence có trong chunk agent đã lấy (`found`) | 0,93 | **0,98** | 0,97 |
| Evidence được trích dẫn (`cited`) | 0,89 | **0,96** | 0,95 |
| Tìm với đúng filter xe (`filtered`) | 0,98 | 1,00 | 1,00 |
| `false_premise` found | 0,86 | **0,86** | 0,43 |
| Citation thuộc xe không được phép | 12 | 12 | 11 |
| Số lần gọi tool trung bình | 1,50 | 1,44 | 1,36 |
| p50 / p95 mỗi câu | 14,4 / 26,8 s | 10,5 / 18,2 s | 12,7 / 22,5 s |
| Chi phí LLM + rerank | $0,253 + $0,057 | $0,249 + $0,025 | $0,239 + $0,071 |

Sửa danh mục (thêm EB 6/8/10) đưa behavior 0,95 → 0,99: cả 7 câu xe buýt EB chuyển sang đúng.
Hai reranker cho agent gần như ngang nhau; rerank-3 rẻ hơn và giữ được câu tiền đề sai tốt hơn.
Hai câu còn sai hành vi ở cả hai lượt: q-manual-080 (xem mục 4) và q-warranty-055 ("Pin xe điện
được bảo hành mấy năm?"): nhãn chỉ chấp nhận hỏi lại, agent liệt kê thời hạn theo từng nhóm xe
có trích dẫn; lượt trước sửa danh mục cùng câu này lại hỏi lại, tức là dao động giữa các lần chạy.

Agent bù được phần retrieval yếu nhờ tìm nhiều lần: `compare` strict@5 chỉ 0,38 nhưng agent
tìm khoảng 2,2 lần/câu và đạt found 0,88; `multi_hop` 0,00 ở retrieval nhưng agent đạt 1,00.

## 4. Failure cases

| # | Câu | Kỳ vọng → thực tế | Nguyên nhân |
|---|---|---|---|
| 1 | q-manual-020, 021, 114; q-warranty-042, 043, 124, 145 (7 câu xe buýt EB) | answer → abstain/clarify | **EB 6/8/10 không có trong `vehicles.yaml`.** Agent không nhận ra "EB 10" là mẫu xe nên không lọc được, tìm trong sổ ô tô rồi kết luận không có, dù sổ bảo hành và HDSD EB 10 đã có trong index. Chiếm 7/8 câu sai hành vi. **Đã sửa:** thêm EB vào danh mục, chạy lại cả 147 câu: 7/7 đúng, behavior 0,99 |
| 2 | q-price-129 (`false_premise`) | phải bác bỏ → **chấp nhận tiền đề sai** ở 2/3 lượt (rerank-3 lượt đầu, Jev) | Người hỏi nói giá VF 5 là 529 triệu: đó là giá ưu đãi tham khảo, không phải giá niêm yết. Lượt rerank-3 sau sửa danh mục bác bỏ đúng (496 triệu). Lỗi không ổn định giữa các lần chạy |
| 3 | q-price-083, q-manual-084 (`not_in_catalog`) | Hành vi trả lời được nhãn chấp nhận (`accept`), nhưng 12 citation bị tính rò rỉ | VF Wild và VF 8 The All New có trang vinfastvn trong index nhưng chưa có trong danh mục xe, nên mọi citation đều "ngoài xe được phép". Cần chốt hai xe này thuộc danh mục hay không |
| 4 | q-manual-080 (`missing_doc`) | abstain → trả lời | Hỏi kích thước lốp VF Wild; agent trả lời từ trang vinfastvn. Cùng gốc với #3. Cùng 7 câu EB là 8 câu sai hành vi |
| 5 | q-manual-073, 075 (`figure`) | trích hình → trả lời đúng bằng chữ, **không trích hình** | Tìm đúng mục (found 1,00) nhưng chỉ 4/6 câu hình trích được hình (`cited` 0,67) |
| 6 | q-compare-061 (`compare`) | đủ hai xe → thiếu evidence | Câu so sánh nhiều xe: tìm đủ một xe, thiếu xe còn lại |

## 5. Data quality (dữ liệu cài lỗi)

[15 bộ tài liệu cài lỗi](../../../evals/team-4.1/w02-quality/README.md), chạy bước kiểm tra thật của
pipeline trên DB riêng.

| Phạm vi | TP | FN | FP | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| dev (8) | 6 | 2 | 0 | 100% | 75,0% |
| test (7) | 4 | 2 | 1 | 80,0% | 66,7% |
| **Tất cả** | **10** | **4** | **1** | **90,9%** | **71,4%** |

- Bắt được mọi lỗi danh tính file (checksum, trùng, đổi `doc_id`/metadata), chữ không dùng được (scan, rỗng, NUL) và chú giải hình.
- Bỏ sót 4 lỗi nội dung chưa có bước kiểm tra: **số liệu sát mép trang bị xóa im lặng**, gán sai xe, file gần trùng, số liệu mâu thuẫn giữa nguồn.
- Báo nhầm 1: tài liệu ngắn nhiều trang bìa bị xếp cần OCR.

## 6. So với tuần 1

| | Tuần 1 | Tuần 2 |
|---|---|---|
| Corpus | 1 PDF Theon, 127 chunk | 51 tài liệu, 15 mẫu xe, 15.015 chunk |
| Bộ câu | 24 câu (21 có evidence), đã review | 147 câu RAG, **chưa review** |
| Chỉ số | Recall@5 (cùng trang) | `unit@5` (cùng trang/mục) và `strict@5` (+ quote) |
| BM25 | Recall@5 0,93 · MRR 0,71 | unit@5 0,79 · strict@5 0,73 · MRR 0,55 |
| Hybrid | Recall@5 0,90 · MRR 0,77 | unit@5 0,79 · strict@5 0,72 · MRR 0,53 |
| Tốt nhất | Hybrid, MRR 0,77 | Hybrid + rerank, strict@5 0,84 · MRR 0,73 |
| Generation | Behavior 19/24 (0,79), nội dung 16/21 pass | Agent behavior 0,99, cited 0,96 |

### Chạy lại bộ tuần 1 với BM25 mới và rerank

Cùng 24 câu đã review (21 câu có evidence), cùng corpus Theon tuần 1 (127 chunk, config
`5c941c6d`, dựng lại từ PDF trong bản backup). BM25 cũ cho lại đúng số tuần 1, nên đây là so sánh
cùng điều kiện. Rerank lấy 20 ứng viên từ BM25 mới; dense chưa embed lại cho corpus này.

| Cấu hình | Recall@5 | MRR@5 | Đủ evidence |
|---|---:|---:|---:|
| BM25 tuần 1 (tách từ đơn, có dấu) | 0,9286 | 0,7103 | 19/21 |
| BM25 mới (+ bigram, + bản bỏ dấu) | 0,9206 | 0,8492 | 19/21 |
| BM25 mới + rerank-3@20 | 0,9841 | 0,9762 | 20/21 |
| BM25 mới + Jev@20 | 1,0000 | 1,0000 | 21/21 |

| Failure case tuần 1 | BM25 tuần 1 (trang top 5) | BM25 mới | + rerank-3 | + Jev |
|---|---|---|---|---|
| q-multi_hop-001 (cần p34, 35, 36) | 0/3 | 1/3 | 2/3 | **3/3** |
| q-manual-009 (cần p69) | hạng 4 | **hạng 1** | hạng 1 | hạng 1 |
| q-multi_hop-003 (cần p73, 74) | 1/2 | **2/2** | 2/2, p73 hạng 1 | 2/2, p73 hạng 1 |

BM25 mới chủ yếu kéo trang đúng lên cao (MRR 0,71 → 0,85); rerank giải các câu cần bằng chứng
nhiều trang. Giới hạn: 21 câu này đã được dùng khi chỉnh tokenizer BM25, không còn là tập mù.

### So sánh số giữa hai tuần

**Không so trực tiếp từng số.** Tuần 2 khó hơn nhiều: 15 xe với số liệu gần nhau, có câu bẫy,
câu không dấu, câu cần nhiều xe, và chỉ số `strict` chặt hơn. Kết luận rút ra được: trên bài toán
nhiều xe, BM25/hybrid giảm so với một xe, và **filter + rerank kéo strict@5 lên 0,84**, cao hơn
mức hybrid tuần 1 đạt trên bài toán dễ hơn. Agent tuần 2 dùng model và vòng lặp tool khác hẳn
generation một lượt của tuần 1.

## 7. So với Team 4.2

Nguồn: báo cáo khảo sát Team 4.2 ngày 11/11/2026 (snapshot `e85894d`). Hai team làm hai bài toán
khác nhau (xe VinFast so với văn bản pháp luật), nên chỉ so được phương pháp và mức đầy đủ bằng chứng.

| Hạng mục | Team 4.1 | Team 4.2 |
|---|---|---|
| Data quality TP/FN/FP | 15 bộ cài lỗi: TP 10, FN 4, FP 1; recall 71,4% | 30 fixture, đơn vị fixture + mã lỗi: test TP 8, FN 3, FP 0; recall 72,7% (toàn nhãn) |
| Lỗi bỏ sót | Lỗi nội dung: số liệu bị xóa, sai xe, gần trùng, mâu thuẫn số | Near-duplicate, version mơ hồ, mất cấu trúc |
| Bộ câu retrieval/agent | 147 câu RAG, 21 nhóm, một bộ | ~130 câu chia 4 bộ (fixture 20, đời thường 70, temporal 18, multi-hop 25) |
| Retrieval tốt nhất | strict@5 0,84, MRR 0,73 (147 câu) | Recall@5 0,85, MRR 0,80 (64 câu); hard25 Recall@5 0,80 |
| Agent end-to-end | 147 câu: behavior 0,99, cited 0,96, p50 10,5 s, $0,27 | 10 câu chọn lọc: 0/10 đủ gold ở nguồn cuối, 5 lỗi, ~97 s/câu |
| Hệ thống chạy được | Ingest → index → agent chạy trọn; unit test 603/603 | Chat JSON/SSE hỏng ở snapshot tích hợp (P0) |
| OCR | Chưa có (3 PDF scan chờ) | Có benchmark 3 engine (CER, TEDS) |
| Version/hiệu lực | Chưa có version theo hiệu lực trong RAG | Có kho luật phiên bản và temporal QA |
| Chunking A/B | So sánh định tính fixed/structured; chưa có bảng số | Chưa có |
| Nhãn đã review | Chưa | Chưa có bộ mù độc lập |

**Đánh giá:**

- **4.1 mạnh hơn** ở chỗ có số đo end-to-end trên toàn bộ câu hỏi với hệ thống chạy được, và có số đo tác động của filter và rerank.
- **4.2 mạnh hơn** ở OCR và xử lý phiên bản theo thời gian, hai mảng 4.1 chưa làm.
- **Data quality hai team ngang nhau về recall (~72%)**, và đều bỏ sót đúng loại lỗi khó: gần trùng và nội dung.
- **Cả hai cùng thiếu:** nhãn có người review, bộ test độc lập, và thí nghiệm chunking A/B có số đo.

## 8. Giới hạn

- **Nhãn do Claude gán, chưa review.** Split chỉ chia theo thứ tự câu; prompt đã chỉnh qua nhiều phiên bản trên chính bộ này, nên tập test không còn "mù".
- Nhiều nhóm có dưới 10 câu (figure 6, compare 8, multi_hop 2): một câu sai đổi điểm nhóm 10–50%.
- Chỉ đo **agent RAG một tool**. 8 tool còn lại và đường `/chat` chưa có eval.
- Index đo (`2b6fa32c`) chưa mask PII. Index có mask (`03375488`) đang mask cả hotline công khai, làm 1 câu (q-manual-030) không còn đáp án; chờ chốt quy tắc mask.
- Một lần chạy, chưa lặp để đo dao động của LLM.

## 9. Chạy lại

Từ `app/team-4.1/`:

```bash
E=../../evals/team-4.1/w02
python $E/run_eval.py --methods bm25,dense,hybrid_rrf --config-hash 2b6fa32c
python $E/run_eval.py --methods hybrid_rrf --rerank-jev 20 --reranker mongodb/rerank-3 --config-hash 2b6fa32c
python $E/run_agent_eval.py --models openai/gpt-5.6-luna --rerank-jev 20 --reranker mongodb/rerank-3 \
    --prompt prompts/agent.v7.md --config-hash 2b6fa32c --workers 4
```

Mặc định `--scope rag` (147 câu); `--scope all` chạy cả 149 câu. Data quality: xem
[w02-quality/README.md](../../../evals/team-4.1/w02-quality/README.md).
