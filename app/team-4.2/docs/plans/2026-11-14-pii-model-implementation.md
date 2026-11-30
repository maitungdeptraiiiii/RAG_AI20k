# Implementation tracker — Local model PII

**Cải tiến A — 16/11/2026:** [thiết kế và Decision Log](../superpowers/specs/2026-11-16-pii-structured-hybrid-design.md) và [kế hoạch P0–P9](2026-11-16-pii-structured-hybrid-implementation.md) đã qua review tuần tự, Arbiter **APPROVED ở mức thiết kế**. Các task code mới chưa bắt đầu; `.env` và runtime không đổi trong bước này. Các trạng thái Done lịch sử dưới đây không có nghĩa enhancement A đã được triển khai.

Căn cứ: [PRD](../superpowers/specs/2026-11-14-pii-model-migration-prd.md). Người dùng đã yêu cầu triển khai ngày 14/11/2026. Owner thực hiện: Codex; human reviewer phát hành: chưa gán. `Done` ở đây là code/test của task đạt DoD, không phải phê duyệt production.

| Task | Status | Dependency |
|---|---|---|
| T1 — Baseline và môi trường | Done | — |
| T2 — Detector/config/manifest local | Done | T1 |
| T3 — Model inference/windowing/offset | Done | T2 |
| T4 — Hybrid masking/state/table | Done | T2–T3 |
| T5 — Tích hợp boundary và migration | Done | T4 |
| T6 — Test unit/integration/regression | Done | T3–T5 |
| T7 — Dataset/evaluation/benchmark thật | Done | T3–T6 |
| T8 — Runbook và release decision | Done | T7 |
| R1 — Production quality/approval gates | In progress | T1–T8 + reviewer độc lập |

## Checklist bàn giao

- [x] T1 — Baseline/môi trường CUDA riêng, không đổi Python hệ thống.
- [x] T2 — Config, manifest/checksum, local-only và fingerprint.
- [x] T3 — Inference checkpoint thật, CPU/GPU, token windows và lỗi an toàn.
- [x] T4 — Hybrid, state, bảng, overlap, Unicode và source-offset mapping.
- [x] T5 — Boundary, direct agent, private OCR guard, index/cache/graph migration support.
- [x] T6 — Full regression + test model thật và tests bổ sung; các integration chưa có hạ tầng ghi riêng.
- [x] T7 — Dataset/metric runner, benchmark/ablation có kết quả thật; đây là nghiệm thu tooling.
- [x] T8 — README, runbook, báo cáo và quyết định chưa phát hành production.
- [ ] R1 — Đạt quality trên holdout in-domain có reviewer độc lập và hoàn tất release gates của PRD.

## T1 — Baseline và môi trường

- **Task Description:** kiểm tra GPU/dependencies; chạy baseline PII; chuẩn bị venv GPU riêng, không sửa Python hệ thống hoặc dữ liệu sản xuất.
- **Self-Testing Strategy:** chạy test PII/query/history/stream hiện có; kiểm tra `torch.cuda.is_available()` và model smoke trong venv.
- **Evaluation Criteria:** phân biệt lỗi môi trường với regression; ghi phiên bản và GPU thực, không suy từ tên card.
- **DoD:** baseline có kết quả; môi trường thử model chạy được hoặc lỗi được ghi chính xác; reproduction commands được lưu.

## T2 — Detector/config/manifest local

- **Task Description:** thêm span protocol, config có validation, fingerprint, factory local-only; utility tải artifact pin revision và tạo manifest checksum; không tải model khi import hoặc khi request inference.
- **Self-Testing Strategy:** config sai/NaN/nhãn không rõ; manifest thiếu/sai checksum; model path không tồn tại; patch network để chắc fail trước download.
- **Evaluation Criteria:** cấu hình model lỗi phải fail closed, lỗi không chứa raw input; cùng artifact/config cùng fingerprint.
- **DoD:** tests đạt; optional dependencies và cấu hình mẫu; runtime không yêu cầu mạng.

## T3 — Model inference/windowing/offset

- **Task Description:** adapters token-classification và GLiNER2 local; tokenizer windows có overlap, offset text gốc; model worker serialize inference với timeout chờ, load một lần; CPU/GPU device/dtype rõ.
- **Self-Testing Strategy:** fake tokenizer/model kiểm chứng cửa sổ, BIO grouping, malformed offsets, missing labels, lỗi model/queue; real checkpoint smoke CPU/GPU và network disabled.
- **Evaluation Criteria:** không truncate phần cuối; offset đúng Unicode; không tự rơi về regex khi model hỏng.
- **DoD:** adapters và tests chạy; giới hạn supported runtime/checkpoint ghi trong runbook, không hứa tốc độ trước benchmark.

## T4 — Hybrid masking/state/table

- **Task Description:** nối model và rules vào API hiện tại; hợp nhất overlap không bỏ phần đuôi; bảo vệ placeholder; lock state; table headers và known values; thay private `_spans` consumer.
- **Self-Testing Strategy:** ca overlap nối chuỗi, idempotence, giả token, prefix khác phiên, concurrency, Unicode, bảng và protected legal negatives; chạy lại PII legacy.
- **Evaluation Criteria:** giữ placeholder/unmask/citation tương thích; không che số luật do bật mọi nhãn DATE/MONEY/ORG.
- **DoD:** unit tests mới + legacy đạt, không log/serialize mapping mới.

## T5 — Tích hợp boundary và migration

- **Task Description:** áp detector dùng chung cho pipeline/temporal/contracts/graph; đóng helper agent bypass; mask bản dẫn xuất kho luật, giữ raw canonical; namespace index/cache theo fingerprint; chặn cloud OCR cho hợp đồng riêng; lỗi PII ra API có thông báo cố định.
- **Self-Testing Strategy:** canary vào embedding/LLM/log/cache/graph; invalid model chặn external call; snapshot/index thay policy không tái dùng vector cũ; OCR không được gọi mạng trước khi từ chối; API/SSE lỗi an toàn.
- **Evaluation Criteria:** không claim raw nguồn bị xóa; kiểm tra tuyến thực tế và helper; giữ hiệu lực/provenance.
- **DoD:** integration tests liên quan đạt; migration không sửa/xóa index hoặc cache hiện hữu; hạn chế còn lại ghi riêng.

## T6 — Test unit/integration/regression

- **Task Description:** bổ sung test có ý nghĩa cho những invariant trên; chạy suite liên quan rồi suite toàn app; phân loại lỗi có sẵn.
- **Self-Testing Strategy:** pytest offline với basetemp riêng; đối chứng cố ý vô hiệu mask để chứng minh leak test nhạy; real-model tests không thay thế fake wiring tests.
- **Evaluation Criteria:** không skip lỗi mới cho xanh suite; ghi failed/skipped và nguyên nhân.
- **DoD:** tests mới và regression chịu ảnh hưởng đạt; báo cáo tổng có đường chạy lại.

## T7 — Dataset/evaluation/benchmark thật

- **Task Description:** runner exact precision/recall/F1, full-span coverage, protected facts, per-type và latency/memory; dataset giả lập phân nhóm/split rõ; so regex/model/hybrid trên checkpoints thật.
- **Self-Testing Strategy:** kiểm metric bằng ca FN/FP/partial overlap, chống trùng split và metadata không đưa vào inference; smoke runner + benchmark GPU/CPU; ghi failure IDs không raw PII vào report mặc định.
- **Evaluation Criteria:** không dùng synthetic fixture lặp làm bằng chứng tổng quát; không tune trên holdout; không chọn model nếu chưa đạt gate.
- **DoD code/tooling:** runner và tests đạt, báo cáo thật có revisions/hardware/config; **release gate riêng:** bộ nhãn reviewer độc lập và toàn ngưỡng PRD phải đạt trước production.

## T8 — Runbook và release decision

- **Task Description:** hướng dẫn cài GPU, provision offline artifact, chọn backend, chạy eval/tests; cập nhật tracker/evidence và quyết định deploy/không deploy theo kết quả.
- **Self-Testing Strategy:** kiểm links/config/run commands; đối chiếu checklist với log test và report thực.
- **Evaluation Criteria:** code complete không đồng nghĩa model đạt 99.5% recall; không tự bật model chưa được chứng minh trên môi trường thật.
- **DoD:** tài liệu, bảng trạng thái, release decision và tồn đọng rõ; không ghi production-ready nếu gate chưa đạt.

## Evidence

- T1: baseline **55 passed**; PyTorch CUDA `2.10.0+cu128` trong `.test-tmp/pii-venv`, RTX 3050 4096 MiB được nhận. Python hệ thống giữ bản CPU.
- T2–T4: tests manifest/config/offset/overlap/Unicode/state/queue và egress/evaluation đạt; suite liên quan **119 passed** ở vòng tích hợp. Model thật chạy GPU; hai test offline/checkpoint-tail **2 passed**.
- T3 checkpoint limitation: AITeamUIT GLiNER2 revision `e15225965c361fc4ec6e5681eaec5312c63b71a8` bị runtime `gliner2==2.1.0` từ chối do unexpected `span_scorer.null_bias`, `span_scorer.u_null`. Không bỏ qua trọng số. OpenMed đã tải và chạy; NlpHUST ELECTRA được bổ sung sau khi OpenMed không đạt chất lượng dev.
- Vòng full đầu: **1305 passed, 4 failed, 7 skipped**; 4 lỗi do thiếu neo4j và PYTHONPATH cho subprocess demo. Đã cài optional dependency trong venv, sửa command chạy test; chạy lại nhóm này: **7 passed, 1 skipped**. Không sửa test sản phẩm để giấu lỗi môi trường.
- T5: direct-agent và API fail-closed tests, graph luật mask + remap offset, raw nguồn giữ nguyên, metadata bảng được che, cache/index đổi fingerprint. Vòng tập trung graph/masking **65 passed**; vòng PII + bổ sung policy v3 **107 passed**.
- T7: đã tạo 1,000 mẫu tổng hợp, 28 ca challenge và runner exact/coverage/per-type; chạy model thật, CPU/GPU, ablation, 200 mẫu timing/bucket và 60 request concurrency. [Báo cáo và giới hạn](../../../../evals/team-4.2/results/pii-migration/REPORT.md). `Done` là DoD tooling đã ghi ở T7, không đóng release gate R1.
- Policy v3: sửa địa chỉ nhiều span và DOB ISO theo lỗi tìm được. Bộ challenge sau đó là development regression, không được gọi holdout độc lập.
- R1 chưa Done: nhãn độc lập/in-domain và RAG gold thực chưa có; policy/retention/license/owner production chưa chốt. Không tự bật hybrid, không đổi snapshot hoặc xóa index/cache thật.
- T6 cuối trên policy v3: **1,335 passed, 8 skipped, 0 failed**, 386.26 giây. Test model thật được chạy riêng trên GPU **2 passed** và CPU **2 passed**; nhóm optional SDK được bổ sung sau full suite: **15 passed**, gồm test Jev trước đó bị skip. Còn 3 test Neo4j server và 2 test Tesseract chưa có hạ tầng. [Test summary](../../../../evals/team-4.2/results/pii-migration/test-summary.json).
- T8: [runbook](../PII_MODEL_RUNBOOK.md), [report](../../../../evals/team-4.2/results/pii-migration/REPORT.md), README/config và link validation đã hoàn tất. Quyết định: hybrid opt-in ở staging, **không tự bật mặc định/production**.

## Runtime follow-up — 15/11/2026

### BigMed migration theo yêu cầu người dùng

**B7 — Thiết kế lại benchmark và đánh giá (16/11/2026): Done.** Đã tạo 1,956 câu/978 test, đủ 54 nhãn gốc với ít nhất 17 gold mỗi nhãn và 19 nhóm tình huống; freeze SHA trước inference. Runner chấm 54 nhãn và ứng dụng riêng, xuất từng câu trước/sau che, CSV và HTML. **19 targeted tests passed**; đã chạy model/all, hybrid/all, hybrid/legal và regex/all bằng checkpoint thật/offline cho các lượt neural. [Báo cáo và giới hạn](../../../../evals/team-4.2/results/pii-benchmark-v2/SUMMARY.md). Chưa có reviewer độc lập; R1 vẫn mở. Không sửa model hoặc `.env` trong B7.

| Task | Status | Evidence / DoD |
|---|---|---|
| B1 — Provision BigMed local, pin revision/checksums | Done | `f253fd932f0508be1eac3d1323e41bc3efe2ef70`, manifest đã xác minh, inference không mạng |
| B2 — Ánh xạ 54 nhãn, legal/all policy và BIO subwords | Done | Kiểm thử từng nhãn, giữ pháp lý chung, placeholder/mở che và cache fingerprint |
| B3 — Chuyển `.env` và signature local | Done | Hybrid CUDA FP16 legal; xác nhận index rỗng, backup PII config/signature; không xóa nguồn |
| B4 — Benchmark riêng model/hybrid và 54-label smoke | Done | [Báo cáo và JSON thật](../../../../evals/team-4.2/results/pii-migration/BIGMED.md); không sửa gold theo dự đoán |
| B5 — Regression và BigMed integration | Done | Full **1,419 passed / 7 skipped / 0 failed**; checkpoint/query/history/ingest thật **2 passed**, UI init 200 |
| B6 — Runbook/dataset/evidence | Done | Hướng dẫn GPU venv, restart/phiên mới, legal/all và lệnh eval đã cập nhật |
| R1 — Production quality gates | In progress | Recall hybrid **97.95% < 99.5%**; 54-label smoke chỉ che trọn 24/54 gold; chưa có reviewer/holdout thực |

Đây là triển khai local để người dùng thử BigMed, không phải phê duyệt production. [Test summary](../../../../evals/team-4.2/results/pii-migration/v4-bigmed-test-summary.json). Lịch sử ELECTRA/Qdrant bên dưới được giữ để đối chiếu.

- Theo yêu cầu chạy thử trên UI, `.env` local đã bật hybrid CUDA. Index baseline rỗng được kiểm tra không có chunk/point, metadata policy được cập nhật và bản cũ sao lưu trong `.test-tmp/pii-config-backups`; không đổi kho tài liệu.
- Lỗi `/api/info` 500: app `.venv` dùng Qdrant 1.20.0 nhưng GPU venv kế thừa 1.17.1, không đọc được collection metadata mới (`memory`, `payload`, `id_tracker`). Đã cài 1.20.0 trong GPU venv và pin dependency/runbook; không xóa hay sửa collection metadata để né validation.
- Kiểm thử sau sửa: **75 passed** (dense + PII + boundary), gồm regression mở lại metadata 1.20 giữ point/query. Smoke `/api/info` dùng bản sao index thực trả **200**, chặn kết nối ra ngoài và xác nhận checksum metadata gốc không đổi. Server đang chạy cần restart để nạp dependency mới.
