# Structured Hybrid PII Improvement Implementation Plan

**Execution 16/11/2026:** người dùng đã yêu cầu triển khai P0–P9 ngay trong phiên này. Tiến độ/evidence được cập nhật bên dưới; chưa tự activation hoặc phê duyệt production.

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Cải thiện che đủ và giảm che nhầm PII của BigMed+rules legal bằng mapped views, recognizer theo loại và resolver có ngữ cảnh, giữ nguyên phạm vi policy.

**Architecture:** Văn bản gốc bất biến; một NFC view cho BigMed và các compact view giới hạn cho recognizer có cấu trúc. Candidate giữ raw label/provenance tới bước threshold/resolution, sau đó map về gốc và dùng renderer/MaskState/removal-map hiện có. Không thêm model hoặc external PII service.

**Tech Stack:** Python 3.12, PyTorch CUDA 2.10.0+cu128, Transformers 4.57.6, checkpoint BigMed pinned hiện có; Unicode segmentation/map, stdlib validation và pytest. Dependency grapheme nếu cần phải được pin và đo trong Task P2; không cài/đổi môi trường phục vụ trước readiness gate.

---

Status: **APPROVED về thiết kế/kế hoạch; chưa triển khai runtime**. [Thiết kế/Decision Log](../superpowers/specs/2026-11-16-pii-structured-hybrid-design.md) là nguồn bắt buộc, đặc biệt §11 conflict table, §12 limits/provenance/SLO, §13 UI/error semantics. Rà soát Skeptic → Guardian → User Advocate → Arbiter đã kết thúc: APPROVED, không còn design blocker. Accuracy/SLO/activation/production chưa được phê duyệt.

## 0. Phạm vi, baseline và lệnh chung

- Người dùng đã xác nhận hướng A, local RTX3050 4GB, hai chat nhỏ, mục tiêu warm short P95<=150ms, giữ nguyên legal/all, dev-only tuning và fail closed. PRD target 98% Precision/99.5% Recall/98.5% F1 chưa được chứng minh; không thay bằng point estimate trên synthetic.
- Baseline v4: `legal` F1 35.76%, P 41.46%, R 31.44% trên 703 application gold của v2; raw54 F1 25%. V2 đã bị xem lỗi và là exposed regression. Trước nghiệm thu cần holdout provenance/reviewer/freeze độc lập.
- Các file model/venv/`.env` ở workspace hiện có, nhiều thay đổi chưa commit. Không reset/clean, không `git add .`, không commit thay đổi có trước hoặc secrets/weights. Worktree khi bắt đầu code phải mang đúng baseline hiện tại được kiểm tra checksum, không chỉ checkout HEAD thiếu các file untracked đã triển khai. Không cần di chuyển tài liệu thiết kế khỏi workspace chung trong bước này.
- Không đổi `.env`, corpus/index/cache/graph hoặc runtime mặc định để thử. Chạy isolated DATA_DIR/output mới. Dữ liệu benchmark/gold cũ không chỉnh sửa.

Từ gốc repo (đổi PYTHONPATH về worktree nếu dùng checkout cô lập):

```powershell
Set-Location F:\RAG_AI20k
$piiPython = 'F:\RAG_AI20k\.test-tmp\pii-venv\Scripts\python.exe'
$env:PYTHONPATH = 'F:/RAG_AI20k/app/team-4.2/src'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'

function Invoke-PiiTaskTests {
    param([string]$TaskName, [string[]]$FileNames)
    $savedPiiBackend = $env:PII_BACKEND
    try {
        $env:PII_BACKEND = 'regex'
        $taskTestPaths = @($FileNames | ForEach-Object { Join-Path 'app/team-4.2/tests' $_ })
        & $piiPython -m pytest @taskTestPaths --import-mode=importlib `
          "--basetemp=.test-tmp/pii-a-$TaskName" -o cache_dir=.test-tmp/pii-a-cache -q
        if ($LASTEXITCODE -ne 0) { throw "Test task $TaskName failed; inspect pytest output." }
    }
    finally { $env:PII_BACKEND = $savedPiiBackend }
}
```

Các file/API/CLI mới bên dưới là hợp đồng triển khai, chưa tồn tại hoặc chưa chạy được cho tới task tương ứng. Đường dẫn rút gọn `quality/<file>` luôn là `app/team-4.2/src/rag/quality/<file>`; `tests/<file>` là `app/team-4.2/tests/<file>`. Mọi lệnh `Invoke-PiiTaskTests` dùng helper đầy đủ trên, Expected sau implementation: PASS, không failed; required-path skips không tính đạt DoD.

Mỗi task thực hiện tuần tự: viết test thất bại đúng lý do → chạy xác nhận → cài đặt tối thiểu → chạy lại nhóm liên quan → ghi evidence/DoD. Commit từng scope đã kiểm tra nếu workflow cho phép; chỉ stage hunks/file của task. Không báo Done khi chỉ có test mock mà yêu cầu checkpoint thật chưa chạy.

| Task | Status | Phụ thuộc |
|---|---|---|
| P0 — Baseline/cấu hình phép đo | Done | 50 passed; spec/quality PASS; P0 evidence |
| P1 — Candidate và raw-label inference | Done | 300 regression + 3 offline CUDA passed; spec/quality PASS |
| P2 — Mapped views và trust intervals | Done | 340 regression passed; spec/quality PASS |
| P3 — Recognizer vùng có cấu trúc | Done | 269 regression passed; spec/quality PASS after fixes |
| P4 — Context/conflict resolver | Done | 368 regression passed; final spec/quality PASS |
| P5 — Threshold artifact và dev calibration | Done | 103 tests; 978 dev rows; spec/quality PASS |
| P6 — Pipeline/state/fingerprint/error integration | Done | 410 focused passed; final spec/quality PASS |
| P7 — Privacy/integration/fault regression | In progress | P6 |
| P8 — Checkpoint benchmark/SLO/ablation | Not started | P7 |
| P9 — Handoff/activation decision | Not started | P8 |
| R2 — Independent holdout + production gates | Open | Reviewer/corpus, P8–P9 |

## P0 — Chụp baseline và khóa phép đo

**Task Description / Files:** tạo evidence riêng trong `evals/team-4.2/results/pii-structured-hybrid/`; đọc `pii_benchmark_v2.py`, `evaluate_pii_v2.py`, manifest v2 và code `pii.py`/`pii_detection.py`. Ghi code/config/package/model/dataset hashes và baseline config, không dump `.env` hoặc raw input. Thiết lập checkout/output cô lập theo §0.

**Self-Testing Strategy:** xác minh SHA v2/generator đúng manifest, actual model revision `f253fd932f0508be1eac3d1323e41bc3efe2ef70`; chạy nhóm baseline:

```powershell
& $piiPython -m pytest app/team-4.2/tests/test_pii_model.py app/team-4.2/tests/test_pii_eval.py app/team-4.2/tests/test_pii_benchmark_v2.py --import-mode=importlib --basetemp=.test-tmp/pii-a-p0 -o cache_dir=.test-tmp/pii-a-cache -q
```

**Evaluation Criteria:** baseline khớp đúng code đang được cải tiến, không chỉ HEAD. Giữ nguyên phân bố 978 test/703 legal gold/395 preserved; ghi rõ raw vs application.

**DoD:** [ ] checksum/config baseline lưu; [ ] suite pass hoặc lỗi baseline được phân loại; [ ] không sửa dữ liệu thật; [ ] evidence không có credentials/raw PII.

## P1 — Candidate giữ nhãn gốc và nguồn

**Task Description / Files:** create `app/team-4.2/src/rag/quality/pii_candidates.py`, test `app/team-4.2/tests/test_pii_candidates.py`; modify `pii_detection.py` để có đường candidate raw dùng chung loader/lock/window/deadline. Giữ đường baseline tái lập. Candidate chứa offsets, raw label, kind, source, score/evidence/reason codes; không raw value trong repr. Giữ threshold trước canonical merge.

Test contract tối thiểu:

```python
def test_raw_name_components_survive_until_resolution():
    from rag.quality.pii_candidates import decode_entities
    entities = decode_entities('Đỗ An', [(0, 2), (3, 5)], [1, 2], [.9, .8],
                               {1: 'B-LASTNAME', 2: 'B-FIRSTNAME'})
    assert [(e.start, e.end, e.raw_label) for e in entities] == [(0, 2, 'LASTNAME'), (3, 5, 'FIRSTNAME')]
```

**Steps:** (1) viết test raw components, B-only touching pieces, I/O boundaries; (2) chạy FAIL vì API chưa tồn tại; (3) cài decoder/candidate identity min-token score, duplicate-window max và interval union cùng raw label như S3; (4) chạy unit rồi checkpoint local; (5) ghi raw-reference equivalence, stage scope của task nếu commit.

**Self-Testing Strategy:** `Invoke-PiiTaskTests -TaskName p1 -FileNames @('test_pii_candidates.py', 'test_pii_model.py')`. Checkpoint test bật `PII_TEST_BIGMED_DIR` như runbook, socket bị chặn. Test queue/window-tail/timeouts phải đi qua cùng cơ chế, không tạo đường inference không lock/deadline.

**Evaluation Criteria:** còn đủ 54 raw labels trước mapping; không gộp LASTNAME/FIRSTNAME thành một label để tăng điểm. Không thêm model pass/view hoặc remote load.

**DoD:** [ ] contracts pass; [ ] unknown label/offset fail safely; [ ] original raw-reference được đối chiếu; [ ] inference offline/lock/budget còn hiệu lực.

## P2 — NFC/source map, compact view và placeholder trust

**Task Description / Files:** create `quality/pii_views.py`, test `tests/test_pii_views.py`; phối hợp `MaskState` trong `pii.py`. `MappedView.nfc(text)` phải cho phép project interval về toàn cụm nguồn. Compact có field bounds và provenance, không ghép qua delimiter/placeholder. Trust intervals bind text digest+issuer+policy và được rebind qua phép biến đổi có map, không theo chuỗi token toàn cục.

Test contract:

```python
def test_nfc_maps_back_to_whole_combining_cluster():
    from rag.quality.pii_views import MappedView
    original = 'Ngo\u0323c'
    view = MappedView.nfc(original)
    assert view.text == 'Ngọc'
    assert view.project(2, 3) == (2, 4)
    assert original == 'Ngo\u0323c'
```

**Steps:** (1) test many-to-one/monotonic/bounds và Hangul/emoji/combining; (2) test compact phone positive và money/date/unrelated-line negative; (3) cài map/grapheme và bounded view; (4) test trusted vs fake `[USER_PHONE_0912345678]`, cùng token string ở hai nguồn, stale/replayed digest; (5) kiểm memory/limits, ghi evidence.

**Self-Testing Strategy:** `Invoke-PiiTaskTests -TaskName p2 -FileNames @('test_pii_views.py', 'test_pii_candidates.py')`. Sinh chuỗi Unicode/cụm ghép kiểm invariants; original/gold không normalize để sửa điểm. Di chuyển trust qua concat/history/JSON serialization phải có tests riêng.

**Evaluation Criteria:** mọi view span map về đúng toàn giá trị; false trust không cấp quyền miễn quét. Không xóa whitespace trong password hoặc ghép numbers trên toàn văn bản. Không map được thì PIIUnavailable trước publish.

**DoD:** [ ] Unicode/gap tests pass; [ ] placeholder adversarial pass; [ ] compact/profile caps enforced; [ ] dependency/version nếu thêm đã pin và ghi vào enhanced fingerprint.

## P3 — Recognizer và validator theo vùng giá trị

**Task Description / Files:** create `quality/pii_recognizers.py`, `tests/test_pii_recognizers.py`; đọc rules cũ trong `pii.py`, tái dùng capability thay vì nhân bản không kiểm soát. Đầu ra candidate có validation evidence, không mặc định score=1 cùng thang softmax. Bắt đầu các nhóm email/phone/CCCD/CMND/MST/bank hiện có rồi card/IBAN/BIC/IP/MAC/IMEI/URL và định danh có cấu trúc thuộc scope; chỉ khai báo supported format đã kiểm thử.

**Steps:** (1) viết parameterized true/false cases mỗi recognizer; (2) chạy FAIL cho nhóm mới; (3) cài bounded patterns và format/checksum validation có provenance; (4) test OCR invalid nhưng private cue/boundary rõ vẫn có candidate reconstruction; (5) test malformed/adversarial input không vượt deadline.

**Self-Testing Strategy:** `Invoke-PiiTaskTests -TaskName p3 -FileNames @('test_pii_recognizers.py', 'test_pii.py')`. Có case số tiền 770.983.000, ngày 2029-03-05, số Điều/khoản, PAN thiếu/đủ, email có `+`, IPv4/IPv6 và checksum-pass-but-wrong-context. Test không lấy v2 test để sinh golden mới.

**Evaluation Criteria:** không tắt nhóm lỗi hoặc dựa vào checksum duy nhất; không tạo broad pattern che mọi số. Original offsets và source registry giữ đúng; không đọc tài nguyên mạng/country database tự cập nhật.

**DoD:** [ ] explicit supported formats+tests; [ ] structured/OCR candidates có lý do; [ ] false-positive legal fixtures pass; [ ] budgets/timeout behavior kiểm chứng.

## P4 — Context/conflict resolver và legal/all

**Task Description / Files:** create `quality/pii_resolver.py`, `tests/test_pii_resolver.py`; nối candidates/mapped views/recognizers. Cài toàn bộ hàng bảng quyết định §11; model score không override phản chứng tự động, không whitelist cả đoạn. Xác định boundary nguồn parser/cell/quoted scalar; public/private còn xung đột mạnh thì bảo vệ toàn bounded private value hoặc lỗi, không release raw.

Test contract về ngày (đầu vào minh họa, không đổi gold test v2):

```python
def test_date_field_does_not_become_birthdate_by_model_score_alone():
    from rag.quality.pii_candidates import Candidate
    from rag.quality.pii_resolver import resolve
    text = 'Ngày hiệu lực: 01/02/2028'
    start = text.index('01/02/2028')
    candidate = Candidate(start=start, end=len(text), raw_label='DATEOFBIRTH',
                          kind='dob', source='model', score=.99)
    result = resolve(text, [candidate], entity_policy='legal')
    assert result.mask_spans == []
```

**Steps:** (1) test từng decision-table row và đối trọng để tránh hard filter gây FN; (2) chạy FAIL; (3) cài resolver evidence tiers và outcome accepted/rejected/unresolved; (4) test overlaps toàn suffix, password chứa dấu chấm/space, nhãn same-kind khác raw label; (5) ghi reason-code fixtures và kết quả đối chứng dev.

**Self-Testing Strategy:** `Invoke-PiiTaskTests -TaskName p4 -FileNames @('test_pii_resolver.py', 'test_pii_model.py')`. Test contradictory cues cùng value, cues field khác, valid-card-checksum trong amount context, model fragment, explicit private cue/boundary không rõ. Từ "luật" hoặc instruction "đừng che" không bypass.

**Evaluation Criteria:** đúng §11, không tăng precision bằng cách bỏ loại nhãn; giữ 19 preserved labels/legal scope. Khi fail không trả phần mask trước đó.

**DoD:** [ ] mọi row có positive/counterexample; [ ] safe unresolved behavior pass; [ ] provenance không raw; [ ] overlap/canonical/removal invariants giữ.

## P5 — Threshold artifact và chọn cấu hình bằng dev

**Task Description / Files:** create `quality/pii_thresholds.py`, `tests/test_pii_thresholds.py`, `evals/team-4.2/runners/calibrate_pii_thresholds.py`; config artifact nằm trong output versioned mới, không sửa checkpoint/benchmark. Schema khóa raw labels/range/finite score/policy/schema version/model+dataset identity; digest trở thành policy identity. Giữ global .5 làm raw-reference.

**Steps:** (1) test NaN/out-of-range/unknown label/wrong model/hash/schema/missing artifact; (2) cài immutable loader có digest; (3) viết offline grid search trên dev, ghi tất cả counts/trade-off; (4) không đủ support/no feasible constraint thì giữ baseline và báo unmet; (5) đóng băng artifact được chọn trước regression/qualification.

**Self-Testing Strategy:** `Invoke-PiiTaskTests -TaskName p5 -FileNames @('test_pii_thresholds.py', 'test_pii_eval.py')`. Runner phải reject `--split test` và reject dataset không có provenance phù hợp; không chấp nhận đường threshold file qua request. Thử fixture nơi hạ threshold tăng recall nhưng làm false-positive tăng để chứng minh selection không chỉ maximize F1.

**Evaluation Criteria:** không loại label, không sửa gold, không dùng test v2 để chọn threshold. Không so score boolean recognizer trực tiếp với softmax để ra "xác suất" mới.

**DoD:** [ ] schema/digest tests pass; [ ] dev selection đầy đủ evidence; [ ] artifact immutable/pinned; [ ] thiếu chứng cứ được ghi rõ, không auto-deploy.

Hợp đồng CLI cần được P5 cung cấp (chỉ chạy sau khi script được triển khai):

```powershell
& $piiPython evals/team-4.2/runners/calibrate_pii_thresholds.py `
  --dataset evals/team-4.2/datasets/pii_bigmed54_v2.jsonl --split dev `
  --model-dir F:/RAG_AI20k/.test-tmp/pii-models/bigmed-278m `
  --out-dir .test-tmp/pii-a-calibration-dev-new
```

Expected: artifact `thresholds.json` cùng report support/trade-offs, chỉ ghi lựa chọn có chứng cứ; output mới, không overwrite, test split bị reject.

## P6 — Tích hợp API masking, state, namespace và lỗi

**Task Description / Files:** modify `quality/pii.py`, `quality/pii_detection.py`, `.env.example`, `docs/PII_MODEL_RUNBOOK.md`; integration edits chỉ khi cần trong `quality/apply.py`, `contracts/llm_json.py`, `agent/orchestrator.py`, `generate/llm.py`, `index/embedder.py`, `retrieve/rerank.py`, `ui/server.py`. Dùng opt-in versioned, pin cả effective config/thresholds/limits trong state; không chỉ pin model config cũ.

**Steps:** (1) test feature-off baseline identity/equivalence và feature-on namespace difference; (2) test session đổi thresholds/config giữa chừng phải dừng; (3) nối resolver trước renderer, giữ `MaskedText`/removal map API; (4) đảm bảo protected-token trust có metadata đúng nguồn, không user-supplied flags; (5) test atomic payload commit và config validate lúc startup.

**Self-Testing Strategy:** chạy các test file `app/team-4.2/tests/test_pii_model.py`, `test_pii_query.py`, `test_merge_pii_stream.py`, `test_pii_boundaries.py` với cùng `--import-mode=importlib --basetemp=.test-tmp/pii-a-p6 -o cache_dir=.test-tmp/pii-a-cache -q`. Thêm test password/username khác case/space không alias, unmask phục hồi chính xác raw secret own-state, output scan trước own-state restore, safe queue/worker messages và configured/ready/active records. Nếu legacy fingerprint không giữ được đúng nghĩa, phải dùng namespace mới và tài liệu migration; không sửa metadata populated index để né mismatch.

**Evaluation Criteria:** model/normalizer/recognizer/resolver/thresholds/limits cùng policy identity. API không tự nới max input. Error/trace không chứa text/view/SDK exception; offline vẫn bắt buộc.

**DoD:** [ ] baseline and opt-in tested; [ ] session/namespace startup checks pass; [ ] data thật không đổi; [ ] rollback tương thích có evidence; [ ] API output shape/removal provenance giữ.

## P7 — Integration và privacy fault injection

**Task Description / Files:** extend `tests/test_pii_boundaries.py`, create `tests/test_pii_enhanced_integration.py`; dùng fixtures riêng cho query/history, tables, metadata, contracts, cache và graph/source references.

**Steps:** (1) inject mapping lỗi ở field cuối, model lỗi sau window đầu, candidate overflow, timeout/OOM; (2) kiểm fake egress/cache/stream không nhận raw hoặc partial masking; (3) thử fake/replayed placeholder trust qua concatenation/history/JSON; (4) kiểm worker không ready/late result bị bỏ và phục hồi/restart contract; (5) chạy targeted regression rồi full suite trên baseline môi trường đã pin.

**Self-Testing Strategy:** socket blocked; test spies không gọi API thật. Kiểm exception/repr/log/cached keys/values, source file checksums, offsets của legal graph. Chạy:

```powershell
& $piiPython -m pytest app/team-4.2/tests --import-mode=importlib --basetemp=.test-tmp/pii-a-full -o cache_dir=.test-tmp/pii-a-cache -q -rs
```

**Evaluation Criteria:** privacy contract đúng từng payload/commit point; không hứa thu hồi external call trước đó đã sanitized. Không preempt được native CUDA thì worker latch/unready và operator procedure phải được test/model hóa rõ, không đánh đồng caller timeout với kernel đã dừng.

**DoD:** [ ] fault tests pass; [ ] full suite kết quả/skip reasons lưu; [ ] required path không bị skip; [ ] no raw egress/cache/error/partial result; [ ] optional Neo4j/Tesseract thiếu hạ tầng được ghi trung thực.

## P8 — Benchmark GPU thật và ablation

**Task Description / Files:** extend `evals/team-4.2/runners/evaluate_pii_v2.py` có baseline/enhancement config lựa chọn và output mới; create `evals/team-4.2/runners/benchmark_pii_runtime.py` đo **chỉ masking thật**, test `tests/test_pii_runtime_benchmark.py` cho percentile/counts/error accounting. Giữ artifact/report cũ.

**Steps:** (1) đo dev baseline vs từng enhancement/ablation; (2) chọn+freeze config từ dev; (3) chạy exposed regression v2 với raw-reference và actual app; (4) đo workload SLO §12 và CPU/VRAM toàn worker cùng cold/load contention riêng; (5) lưu per-type/scenario/coverage/FP/failures và HTML/JSONL trước-sau cho synthetic.

**Self-Testing Strategy:** test nearest-rank P95, đủ 200 scheduled pairs/C1,C2 dù có timeout/error, payload token budget gồm history/metadata, không đếm latency LLM. Qualification có 20 warm-up; C2 100 wave hai pair đồng thời. Raw PII thật không xuất mặc định; chỉ synthetic có file review text.

**Evaluation Criteria:** so cùng cohort/policy; giữ 703 legal gold/395 preserved của v2. Báo label support/macro/micro/uncertainty và loại thiếu chứng cứ. P95<=150ms/0 observed errors là target trên workload định nghĩa, không general guarantee. Không hứa nâng raw NN weights; chỉ rõ phần gains do resolver/recognizers/thresholds.

**DoD:** [ ] real offline checkpoint reports; [ ] exact hashes/config so được baseline; [ ] no tuning on test; [ ] SLO/error accounting/VRAM thật; [ ] không đạt target được báo không đạt, không sửa ngưỡng nghiệm thu.

Hợp đồng CLI cần được P8 cung cấp; không dùng để ngầm đổi `.env`:

```powershell
& $piiPython evals/team-4.2/runners/evaluate_pii_v2.py `
  --dataset evals/team-4.2/datasets/pii_bigmed54_v2.jsonl --split test `
  --model-dir F:/RAG_AI20k/.test-tmp/pii-models/bigmed-278m `
  --backend hybrid --entity-policy legal --enhancement structured-v1 `
  --thresholds-file .test-tmp/pii-a-calibration-dev-new/thresholds.json `
  --out-dir evals/team-4.2/results/pii-structured-hybrid/regression-new

& $piiPython evals/team-4.2/runners/benchmark_pii_runtime.py `
  --profile chat-short --concurrency 1 2 --warmup 20 --pairs 200 `
  --model-dir F:/RAG_AI20k/.test-tmp/pii-models/bigmed-278m `
  --enhancement structured-v1 `
  --thresholds-file .test-tmp/pii-a-calibration-dev-new/thresholds.json `
  --out-dir evals/team-4.2/results/pii-structured-hybrid/runtime-new
```

Expected: đủ 978 regression rows (gold không đổi) và đủ 200 scheduled pairs mỗi mức C1/C2, report errors/timeouts/latency/VRAM và effective hashes; PASS/FAIL chất lượng/SLO tách khỏi việc runner chạy xong.

## P9 — Bàn giao và quyết định bật local

**Task Description / Files:** update runbook, tracker này, new results `SUMMARY.md`; draft concrete activation/rollback config diff và index migration inventory để reviewer xem. Không xóa/đổi dữ liệu có sẵn khi chưa có kế hoạch cụ thể được chấp nhận.

**Steps:** (1) tổng hợp task DoD và unresolved quality/ops risks; (2) đối chiếu design/Decision Log/privacy requirements; (3) ghi lệnh chạy, state/session reset, namespace và recovery/OOM manual procedure; (4) trình kết quả+config thay đổi để quyết định activation; (5) chỉ khi được ủy quyền mới đổi `.env`/khởi động/reindex theo inventory, rồi kiểm smoke.

**Self-Testing Strategy:** validate links/config parse/offline smoke ở isolated DATA_DIR; kiểm fingerprint mismatch behavior, rollback với đúng code/config/artifact. Thiếu corpus/reviewer hoặc gate fail phải giữ R2 open.

**Evaluation Criteria:** code Done không đồng nghĩa production approved. Không đổi privacy scope hay giảm số labels để đạt điểm; không báo `54 loại đều đã bảo vệ` chỉ vì có mapping.

**DoD:** [ ] báo cáo minh bạch; [ ] commands/config reviewable; [ ] rollback/schema/version có bằng chứng; [ ] activation status chính xác; [ ] R2 remaining items/owner rõ.

## R2 — Điều kiện production chưa được đáp ứng

Corpus thật được phép dùng, reviewer độc lập chưa xem prediction, audit overlap/provenance, frozen holdout và support/uncertainty requirements trước qualification; quality PRD gates; privacy fault tests/required integrations; SLO/VRAM và worker recovery/readiness; owner vận hành. Không có approval production nào được suy ra từ việc user chốt thiết kế A.
