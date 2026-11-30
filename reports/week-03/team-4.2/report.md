# Báo cáo tuần 3 — Team 4.2

## Scope and version

- **Team:** 4.2 — truy xuất và kiểm tra căn cứ cho hợp đồng lao động Việt Nam; đồng thời hoàn thiện lớp bảo vệ PII trước khi dữ liệu được đưa vào các bước xử lý sau.
- **Mục tiêu tuần:** nối loại câu hỏi/điều khoản với cách lấy bằng chứng phù hợp (điều kiện, ngoại lệ, nhiều điều, nhiều văn bản, mốc hiệu lực và ngoài phạm vi); xây graph có provenance; đóng băng corpus và benchmark; so sánh chunking; cải thiện nhận diện và che PII.
- **Thành viên và đóng góp** (chỉ tính commit không phải merge):

| Ký hiệu | Họ tên | Đóng góp chính | Commit |
|---|---|---|---|
| A | Nguyễn Quốc Tuấn | Catalog khái niệm hợp đồng lao động, rule engine, gắn nhãn LLM và lớp ánh xạ fact–concept–căn cứ. | `53bab7c` |
| B | Mai Phan Anh Tùng | Graph hợp đồng, truy vấn căn cứ bằng graph/Cypher, benchmark fact và trace pipeline hợp đồng. | `70fba9e` |
| C | Nguyễn Anh Tú | Fact/parts/xrefs cho hợp đồng, graph model, concept-check bridge, CLI, dữ liệu demo và tài liệu workflow. | `d59aec3`, `5012b48`, `bf498b4`, `532f172` |
| D | Nguyễn Gia Khánh | Detector/resolver/masking PII, calibration ngưỡng và benchmark 54 nhãn. | `40b48cd` |
| E | Lương Quang Huy | Snapshot kho luật, corpus lao động, trích xuất/kiểm tra fact hợp đồng, Legal/Contract Graph Neo4j, tối ưu pipeline temporal, benchmark và runner offline. | `c0b0680`, `b9a6718`, `19482e6`, `438c2ae`, `8331b52`, `d5472c6`, `495208f`, `e83839e`, `440731b` |

- **Đã hoàn thành:**
  - Đóng gói corpus pháp luật lao động có manifest/checksum và snapshot bất biến; luồng upload giữ raw file, metadata, diff và draft để review trước khi publish.
  - Trích xuất fact, cấu trúc điều khoản, bằng chứng, tham chiếu chéo và kiểm tra hợp đồng; catalog concept và bridge kiểm tra concept tạo liên kết từ điều khoản đến căn cứ luật.
  - Xây Legal Graph và Contract Graph có provenance, version/effectivity và Neo4j; graph truy xuất theo concept/anchor, quan hệ tham chiếu và mốc thời gian.
  - Tạo benchmark truy xuất căn cứ hợp đồng 74 tình huống/34 family, tách dev/test, có kiểm tra ngân sách bằng chứng, version hiệu lực, câu thiếu bối cảnh và ngoài phạm vi.
  - Chạy benchmark graph, benchmark Legal Graph, ablation chunk cố định/structural, và benchmark PII 54 nhãn. Hoàn thiện resolver PII theo trường/ngữ cảnh và giá trị lặp.
- **Chưa hoàn thành / chưa thể kết luận:**
  - Chưa có baseline Dense, Hybrid RRF và Hybrid + graph chạy cùng benchmark hợp đồng; vì vậy chưa thể kết luận graph thắng retrieval semantic/hybrid.
  - Gold benchmark hợp đồng mới là `source_checked_draft`, chưa được chuyên gia độc lập duyệt; điểm graph chỉ là provisional, không phải xác nhận pháp lý hay chất lượng trên hợp đồng thật.
  - Benchmark hợp đồng chỉ chấm truy xuất căn cứ khi concept đã được cung cấp; chưa chấm phát hiện concept, rule engine, kết luận vi phạm hoặc câu trả lời sinh.
  - PII benchmark vẫn là dữ liệu tổng hợp đã lộ kết quả; cần holdout thực đã được phép dùng và có reviewer độc lập trước khi dùng làm bằng chứng production.
- **Commit/snapshot/cấu hình:** chỉ tổng hợp các commit chức năng/tài liệu không phải merge. Contract-evidence benchmark pin manifest `ea8a…24621e`, Legal Graph snapshot `s20261117024643-c06f0c`, build `12622da3d53bc9ed`. PII dùng dataset v2 SHA-256 `1fe9…8314e` (978 dev, 978 test), checkpoint BigMed chạy offline CUDA FP16; ngưỡng recall-v2 được chọn trên dev trước khi chạy test.
- **Chạy lại:**

  ```powershell
  python scripts/team-4.2/legal_corpus.py unpack
  python evals/team-4.2/contract_graph_benchmark/benchmark.py prepare
  python evals/team-4.2/contract_graph_benchmark/benchmark.py verify
  python evals/team-4.2/contract_graph_benchmark/benchmark.py lexical --out .test-tmp/contract-lexical
  python evals/team-4.2/contract_graph_benchmark/benchmark.py score --run .test-tmp/contract-lexical/run.json --split test --out .test-tmp/contract-lexical/test.json
  python evals/team-4.2/runners/run_chunk_compare.py
  ```

  Hướng dẫn đầy đủ và checksum nằm trong [contract graph benchmark](../../../evals/team-4.2/contract_graph_benchmark/README.md), [Legal Graph acceptance run](../../../evals/team-4.2/results/legal-graph-labor-v1/README.md), [PII benchmark v2](../../../evals/team-4.2/results/pii-benchmark-v2/SUMMARY.md) và [PII completion v3](../../../evals/team-4.2/results/pii-completion-v3-final/SUMMARY.md). Slides: `slide.pdf`; video demo: N/A.

## Design decisions

| Bài toán | Lựa chọn | Phương án đã cân nhắc | Trade-off |
|---|---|---|---|
| Corpus pháp luật | Bundle có manifest, checksum, raw attachment và snapshot pin được | Đọc kho luật hiện hành trực tiếp | Có thể tái lập đúng corpus/bằng chứng; đổi lại cần unpack và quản lý snapshot. |
| Căn cứ cho hợp đồng | Graph structural: concept/anchor → provision version → passage; đi theo replacement chain, guidance và reference một hop | Chỉ BM25/Dense trên chunk | Giữ provenance, mốc hiệu lực và quan hệ nhiều điều; phụ thuộc catalog/anchor, cần đánh giá công bằng với dense/hybrid. |
| Bằng chứng nhiều điều | Chấm đủ mọi nhóm evidence, đúng version, không kèm văn bản hết hiệu lực, tối đa 20 passage/16.000 byte | Chỉ Recall@k cấp chunk | Phản ánh bài toán cần đủ căn cứ hơn; strict nên một thiếu sót làm cả case fail. |
| Thiếu dữ kiện / ngoài phạm vi | Trả `insufficient_context` hoặc `out_of_scope`, không tự suy diễn ngày áp dụng | Luôn truy xuất rồi kết luận | An toàn hơn với mốc thời gian chưa biết; cần benchmark riêng decision/abstention. |
| Chunking luật | Giữ chunk theo cấu trúc Điều làm mặc định | Fixed 300 âm tiết, overlap 50 | Citation sạch và hợp với versioning; BM25 đơn lẻ bất lợi vì fixed chunk dài hơn, phủ nhiều từ khóa hơn. |
| PII | Resolver kết hợp detector/model, trường có schema, ngưỡng dev-calibrated và exact-value lặp | Mask chỉ theo regex hoặc chỉ model | Recall/precision tăng đáng kể; còn phụ thuộc taxonomy, policy và có giới hạn lan truyền để tránh che quá mức. |

## Evaluation

### Ánh xạ loại câu hỏi → retrieval → bằng chứng

| Loại | Cách xử lý | Bằng chứng/đầu ra cần có |
|---|---|---|
| Quy tắc đơn, điều kiện, ngoại lệ | Concept/anchor đến provision version; kèm guidance khi cần | Passage căn cứ đúng version tại `assessment_date` |
| Nhiều điều / nhiều văn bản | Graph traversal theo reference và value source | Đủ tất cả evidence group bắt buộc, theo thứ tự ưu tiên |
| Mốc thời gian | Lọc interval hiệu lực `[from,to)` và replacement chain | Không trả version hết hiệu lực; ghi source warning nếu có |
| Thiếu ngày/bối cảnh | Abstain có cấu trúc | `insufficient_context` và đúng trường còn thiếu |
| Ngoài quan hệ lao động | Abstain | `out_of_scope`, không kèm căn cứ lao động |
| Văn bản luật thường | BM25/Dense/Hybrid + rerank, ablation chunk | Top-k passage cùng snapshot; citation theo Điều |

### Contract-evidence benchmark

Dataset có 74 tình huống tổng hợp thuộc 34 family (22 dev, 52 test), trên 6 văn bản lao động và 1.115 passage cố định. Test có các nhóm single-rule, condition, exception, cross-article, cross-document, multiple-evidence, temporal-boundary và out-of-scope. Một case `ready` chỉ pass khi tìm đủ evidence group, đúng version hiệu lực, không vượt 20 passage/16.000 byte và khai báo đúng warning; do đó metric chính là **complete-evidence pass rate**, không ép về Recall@5/MRR@5.

| Cấu hình | Nhóm / số câu test | Complete-evidence pass | Evidence-group recall | Temporal error | Latency p50 / p95 | Ghi chú |
|---|---:|---:|---:|---:|---:|---|
| TF-IDF lexical | 52 / 23 family | 43/52 (82,69%) | 93,67% | 0 | 5,62 / 7,55 ms | Baseline tạm thời |
| Structural anchors v1 | 52 / 23 family | 38/52 (73,08%) | 82,67% | 0 | 1,70 / 125,14 ms | Thiếu anchor cho một số căn cứ nhiều bước |
| Structural anchors v2 | 52 / 23 family | 52/52 (100%)* | 100% | 0 | 9,90 / 186,30 ms | Catalog/anchor v2, cache chia sẻ tuần tự |

Nguồn: [lexical](../../../evals/team-4.2/contract_graph_benchmark/validation/lexical-test.json), [structural v1](../../../evals/team-4.2/contract_graph_benchmark/validation/structural-test.json), [structural v2](../../../evals/team-4.2/contract_graph_benchmark/validation/structural-v2-test.json). *Mọi gold hiện chưa được reviewer pháp lý độc lập duyệt và structural v2 dùng catalog anchor đã đóng băng, nên đây là điểm provisional; không diễn giải là 100% chất lượng thực tế hay ưu thế so với hybrid/dense chưa chạy.

### Legal Graph acceptance run

Legal Graph phát hành 114 văn bản, 56.792 provision, 72.088 provision version và 39 appendix. Chạy API Neo4j thực trên 28 tình huống curated đạt 28/28, p50 16,59 ms và p95 199,22 ms; đây là đo tuần tự tại máy local, không phải tải đồng thời. Có 12 nguồn `verified`, 6 kết quả `needs_review`; pass truy xuất không đồng nghĩa phê duyệt văn bản pháp luật. Nguồn: [evaluation](../../../evals/team-4.2/results/legal-graph-labor-v1/evaluation.json).

### Chunking ablation

Trên 64 câu đời thường (test 36), cùng corpus, Jina v5, HyDE, Jev và `MAX_SYLLABLES=300`: structural có 3.422 chunk (163 âm tiết TB), fixed có 2.125 chunk (300 âm tiết TB). Kết quả test:

| Cấu hình | Fixed R@5 / MRR@5 | Structural R@5 / MRR@5 | Kết luận |
|---|---:|---:|---|
| BM25 | 0,250 / 0,199 | 0,125 / 0,089 | Fixed tốt hơn, chủ yếu do passage dài và phủ nhiều Điều. |
| Dense | 0,718 / 0,668 | 0,708 / 0,665 | Gần hòa. |
| Hybrid RRF | 0,519 / 0,537 | 0,565 / 0,472 | Structural tăng R@5, fixed nhỉnh MRR. |
| Hybrid + rerank | 0,745 / 0,773 | **0,806 / 0,817** | Giữ structural làm mặc định. |

Nguồn: [W02 chunk compare](../../../evals/team-4.2/results/w02-chunk-compare/summary.md). So sánh không cân bằng ngân sách văn bản; chỉ 36 test nên chưa có kết luận ý nghĩa thống kê.

### PII benchmark

Benchmark PII v2 có 1.956 câu tổng hợp (978 dev/978 test), 54 nhãn gốc và 19 nhóm tình huống. Completion v3 giữ nguyên weights, gold, policy và ngưỡng recall-v2; chỉ cải thiện resolver vùng che/kind theo schema và giá trị lặp. Kết quả strict trên test:

| Policy | Phiên bản | Precision | Recall | F1 | TP / FP / FN | Phủ kín gold |
|---|---|---:|---:|---:|---:|---:|
| all | Recall v2 | 91,97% | 65,76% | 76,69% | 722 / 63 / 376 | 70,22% |
| all | Completion v3 | **93,60%** | **66,58%** | **77,81%** | 731 / 50 / 367 | 69,76% |
| legal | Recall v2 | 96,45% | 84,92% | 90,32% | 597 / 22 / 106 | 87,77% |
| legal | Completion v3 | **98,38%** | **86,49%** | **92,05%** | 608 / 10 / 95 | 87,48% |

Legal Completion v3 có 1 câu bị chặn và che nhầm 0/395 span policy yêu cầu giữ lại; vẫn có 10 gold từng đúng nay không khớp và 21 gold mới khớp, nên không chỉ dựa vào F1. 505 regression tests đã qua. Nguồn: [summary](../../../evals/team-4.2/results/pii-completion-v3-final/SUMMARY.md).

## Failure analysis

| Case | Kỳ vọng / thực tế | Bằng chứng | Bước gây lỗi | Cách sửa / kết quả chạy lại |
|---|---|---|---|---|
| `ce1-012-01/02` | Quy tắc đơn cần căn cứ đầy đủ; structural v1 coverage 0,00 | `structural-test.json` | Thiếu anchor/căn cứ trong structural v1 | Bổ sung catalog/anchor v2; v2 đạt coverage 1,00. |
| `ce1-014-01/02` | Case nhiều căn cứ; lexical và structural v1 chỉ coverage 0,67 | Báo cáo lexical/structural v1 | Thiếu một evidence group bắt buộc | Structural v2 đạt pass; vẫn cần review độc lập để tránh anchor phù hợp quá sát draft gold. |
| `ce1-019-01/02` | Case nhiều căn cứ; structural v1 coverage 0,00 | `structural-test.json` | Traversal/anchor chưa đi tới đủ provision liên quan | v2 đạt pass; cần ablation graph traversal trước khi khẳng định nguyên nhân. |
| `ce1-021/022/028` | Quan hệ xuyên văn bản phải đủ căn cứ; structural v1 coverage 0,50 | `structural-test.json` | Thiếu liên kết/reference cần thiết | Mở rộng reference/guidance trong v2; cần kiểm tra trên corpus và hợp đồng chưa thấy. |
| `ce1-024/025` | Exception/cross-article cần toàn bộ nhóm; lexical chỉ 0,33–0,67 | `lexical-test.json` | Top lexical không bao phủ hết các Điều | Dùng graph structural cho loại quan hệ; chưa có Hybrid + graph đối chứng. |
| `ce1-034-01/02` | Out-of-scope phải abstain, không trả căn cứ lao động | `lexical-test.json` | Baseline lexical không có decision gate | Structural v2 pass nhóm out-of-scope; cần đánh giá thêm với câu thật. |
| PII completion v3 | F1 tăng nhưng 10 gold từng đúng thành không khớp | `comparison.json` trong completion v3 | Hoàn thiện vùng/value lặp làm thay đổi match của một số gold | Giữ regression từng gold và không thay threshold; cần phân tích dev trước thay đổi tiếp theo. |

## Findings and limitations

**Kết quả được dữ liệu hỗ trợ:** graph structural v2 đáp ứng toàn bộ 52 case test của benchmark draft, bao gồm temporal và abstention, dưới ngân sách evidence đã định; Legal Graph có provenance/version và acceptance run 28/28. Với retrieval chunk, structural chỉ thắng rõ ở cấu hình chạy thật Hybrid + rerank (R@5 0,806 so với 0,745). Với PII, Completion v3 cải thiện F1 strict legal từ 90,32% lên 92,05% mà không đổi ngưỡng/model và không che nhầm span policy giữ lại trên test này.

**Giới hạn và rủi ro:** benchmark contract dùng tình huống tổng hợp, test đã nằm trong repo và nhãn chưa duyệt độc lập; structural v2 là hệ thống anchor có catalog dự án, chưa có dense/hybrid/graph ablation ngang hàng; cache được chia sẻ khi đo nên p50/p95 không phải latency người dùng thực. Legal Graph vẫn có nguồn `needs_review` và tham chiếu chưa giải quyết. PII data là synthetic đã được xem kết quả; F1 cao không đủ chứng minh an toàn trên tài liệu thật, và chỉ số phủ kín legal giảm nhẹ 87,77% xuống 87,48%.

**Hành động tiếp theo**

| Việc | Owner |
|---|---|
| Bổ sung baseline Dense, Hybrid RRF và Hybrid + graph trên cùng manifest; tune dev, đóng băng config rồi mới chạy test | Lương Quang Huy + Mai Phan Anh Tùng |
| Độc lập duyệt gold/evidence benchmark, bổ sung hợp đồng đã ẩn danh và holdout mới | Nguyễn Anh Tú + Nguyễn Quốc Tuấn |
| Rà soát các anchor/reference v2 bằng ablation và kiểm tra không neo theo test | Nguyễn Quốc Tuấn + Nguyễn Anh Tú |
| Xử lý nguồn Legal Graph `needs_review`, tham chiếu chưa giải quyết và kiểm tra lại corpus/version | Lương Quang Huy |
| Phân tích 10 regression PII, bổ sung holdout thật có reviewer và chỉ quyết định production sau đánh giá mới | Nguyễn Gia Khánh |
