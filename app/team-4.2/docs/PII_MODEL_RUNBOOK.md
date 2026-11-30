# Local PII model — Runbook

## Structured hybrid opt-in (16/11/2026)

Code đã bổ sung `structured-v1`; `.env` phục vụ hiện tại **chưa bật** enhancement này.
Baseline `PII_ENHANCEMENT=none` giữ fingerprint v4 và cách mask cũ. Enhanced dùng
BigMed trên NFC có source map, structured recognizer, resolver và ngưỡng theo raw
label từ dev; không đổi weights hoặc phạm vi `legal`/`all`. `legal` vẫn cố ý giữ
19 nhãn BigMed mô tả dữ kiện chung, không là cam kết che hết PII.

Cấu hình thử trong **process mới**, GPU venv và DATA_DIR/index/cache mới; không ghi
đè metadata của index cũ để bỏ qua fingerprint mismatch. Đây là cấu hình review,
không phải lệnh tự activation hoặc bằng chứng production:

```powershell
$env:PII_ENHANCEMENT = 'structured-v1'
$env:PII_THRESHOLDS_FILE = 'F:/RAG_AI20k/evals/team-4.2/results/pii-structured-hybrid/calibration-dev-v1/thresholds.json'
$env:PII_THRESHOLDS_SHA256 = 'a4aaccde954c9842f72b11feebffe9550c6993934c11b807fc49f070678ecd1f'
# Giữ backend hybrid, token-classification, local BigMed, CUDA float16, legal.
# Dùng GPU interpreter và isolated DATA_DIR như kế hoạch triển khai.
```

Startup kiểm cấu hình/artifact và ghi operator record chỉ gồm policy, digest,
limits version, configured/activated và worker loaded/ready/active/queued.
Configured không có nghĩa model đã load; lần inference thành công mới ghi ready.
Fingerprint enhanced bao gồm code toàn masking, baseline model identity/package,
Unicode/regex version, thresholds digest và limits. Sửa artifact tại chỗ bị chặn;
đổi policy/model/config cần process mới, phiên mới và tái lập derived index/cache.
Rollback: process mới với `PII_ENHANCEMENT=none`, bỏ hai biến threshold, dùng lại
đúng index/cache v4 cũ; không trộn derived data giữa hai namespace.

Profile cố định: payload tối đa200k codepoints/800k UTF-8 bytes,2048 nodes/depth32;
window≤256/overlap≤64/max1024; field1024/regions128/compact views4 mỗi text-call;
candidates/session registry20k; một active model và hai pending, chờ≤1s; tổng
normalization/rules/queue/inference≤30s theo monotonic deadline. Vượt giới hạn dừng
trước publish, không truncate hoặc tự fallback regex. Payload system+user,
query+history, embedding batch và JSON keys/values được kiểm toàn bộ trước egress.
Schema scalar/cell có nhãn riêng tư bảo vệ toàn giá trị, kể cả OCR sai format.

`PIIUnavailable.reason=queue_busy`: thử lại sau. `worker_unready`: dừng yêu cầu,
operator kiểm tra/restart process; không retry liên tục. Deadline/OOM/model failure
latch worker unready, chặn kết quả muộn và window tiếp theo. Watchdog **không dừng
được CUDA native kernel**; nếu kernel treo phải restart process. Không có hard
wall-time, unattended recovery hoặc HA guarantee. Cold load báo riêng khỏi warm SLO.

Trust placeholder là capability nội bộ có digest chính xác, issuer, policy và
interval, không cấp theo hình dạng `[USER_...]` hoặc token trùng chữ. Renderer phát
capability; JSON encoder nội bộ chuyển interval qua map escape. Plain concat/JSON
decode/client text mất capability và được quét lại; persisted artifact không được
tự cấp trust. Password/username khác case/space có token riêng và restore đúng raw.
Output được scan trước cache/protected publish và own-state restore. UI cuối có
thể hiện PII đã phục hồi, không phải bản khử định danh để chia sẻ.

Dev calibration và fault tests không thay holdout độc lập. Xem
[execution](../../../evals/team-4.2/results/pii-structured-hybrid/EXECUTION.md);
quality/SLO/activation gates và R2 còn cần kết quả P7–P9.

**Benchmark mới 16/11/2026:** [PII 54 nhãn v2 — dataset, kết quả và từng câu trước/sau masking](../../../evals/team-4.2/results/pii-benchmark-v2/SUMMARY.md). Bộ 1,956 câu thay thế vai trò đánh giá sơ bộ của bộ 54 câu, không xóa dữ liệu/báo cáo cũ và không tự đổi cấu hình ứng dụng.

Phạm vi: triển khai hybrid có thể chạy thử, chưa phê duyệt production. Xem [tracker](plans/2026-11-14-pii-model-implementation.md), [PRD](superpowers/specs/2026-11-14-pii-model-migration-prd.md) và [báo cáo evaluation](../../../evals/team-4.2/results/pii-migration/REPORT.md).

## 1. Trạng thái và model

- Default trong code và `.env.example` vẫn là `regex`. Theo yêu cầu ngày 15/11/2026, `.env` local đã chuyển sang **BigMed hybrid / CUDA FP16 / policy legal**; cần restart bằng GPU venv.
- Backend `hybrid`: Transformer nhận diện theo ngữ cảnh + rules hiện có + rules có ngữ cảnh cho ngày sinh, hộ chiếu, BHXH và địa chỉ có nhãn. Backend `model` chỉ dành cho ablation.
- Model local hiện tại: `OpenMed/OpenMed-PII-Vietnamese-BigMed-Large-278M-v1`, revision `f253fd932f0508be1eac3d1323e41bc3efe2ef70`, XLM-RoBERTa token classifier, 54 loại/76 BIO tags. Artifact ở `.test-tmp/pii-models/bigmed-278m`; runtime không gọi Hub. Xem [báo cáo BigMed](../../../evals/team-4.2/results/pii-migration/BIGMED.md).
- ELECTRA revision `0292941f879af923edf4acf5b082b41f7492b352` vẫn giữ làm đối chứng/rollback. Điểm cũ của ELECTRA hybrid không phải điểm riêng NER. OpenMed revision `7960bf5842c314e7258b5873a02e7708443ed061` là **SuperClinical-184M**, khác BigMed-278M.
- AITeamUIT GLiNER2 revision `e15225965c361fc4ec6e5681eaec5312c63b71a8` không khớp runtime `gliner2==2.1.0` ở span scorer. Adapter giữ fail closed, không load non-strict/khởi tạo ngẫu nhiên trọng số còn thiếu. `PII_MODEL_KIND=gliner2` là đường thử nghiệm, không được khuyến nghị production.

## 2. Môi trường đã kiểm tra

Windows, Python 3.12, NVIDIA RTX 3050 4 GB. Python hệ thống đang dùng PyTorch CPU; môi trường CUDA riêng nằm trong `.test-tmp/pii-venv`. File model/venv không đưa vào Git.

Thực hiện tại gốc repository, dùng PowerShell:

```powershell
python -m venv --system-site-packages .test-tmp/pii-venv
$piiPython = '.test-tmp/pii-venv/Scripts/python.exe'
& $piiPython -m pip install 'torch==2.10.0' --index-url https://download.pytorch.org/whl/cu128 --upgrade
& $piiPython -m pip install 'transformers==4.57.6' 'tokenizers==0.22.2' 'safetensors>=0.4,<1' 'qdrant-client==1.20.0' pytest pytest-asyncio 'neo4j>=5.28,<6'
# Optional Jev adapter test (không gọi API trong unit test):
& $piiPython -m pip install 'typesafe-sdk==0.7.5'
$env:PYTHONPATH = (Resolve-Path 'app/team-4.2/src').Path
$env:PYTHONIOENCODING = 'utf-8'
& $piiPython -c 'import torch; print(torch.__version__, torch.cuda.is_available())'
```

Extra `[pii]` trong `pyproject.toml` chứa dependency inference; `[pii-gliner]` là tùy chọn cho thử nghiệm GLiNER2. Chọn PyTorch CUDA wheel phù hợp riêng thay vì mặc định cho rằng `pip install torch` sẽ bật CUDA.

Qdrant phải đồng bộ giữa môi trường app và GPU: bản 1.17.1 không đọc được metadata 1.20.0 có các trường `memory`, `payload`, `id_tracker`. Dependency được pin 1.20.0; nếu gặp lỗi `CreateCollection / extra_forbidden`, kiểm tra interpreter và phiên bản trước, không xóa index để xử lý lỗi phiên bản.

## 3. Provision artifact — bước duy nhất cần mạng cho PII

```powershell
& $piiPython app/team-4.2/scripts/provision_pii_model.py OpenMed/OpenMed-PII-Vietnamese-BigMed-Large-278M-v1 `
  --revision f253fd932f0508be1eac3d1323e41bc3efe2ef70 `
  --out .test-tmp/pii-models/bigmed-278m
```

Script chỉ tải JSON, safetensors, README và vocab cần thiết; không tải/import custom Python hoặc pickle weights. `pii-manifest.json` liệt kê SHA-256 từng artifact và revision. Runtime xác minh file/checksum trước load, chỉ nhận thư mục local, `trust_remote_code=False` cho token-classification, không tự download. Manifest xác minh một lần trong mỗi cấu hình của tiến trình; đổi artifact phải restart và provision sang thư mục mới.

## 4. Bật hybrid ở môi trường thử

```powershell
$env:PII_BACKEND = 'hybrid'
$env:PII_MODEL_KIND = 'token-classification'
$env:PII_MODEL_DIR = (Resolve-Path '.test-tmp/pii-models/bigmed-278m').Path
$env:PII_ENTITY_POLICY = 'legal'
$env:PII_DEVICE = 'cuda'
$env:PII_DTYPE = 'float16'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
& $piiPython -c 'from rag.quality.pii import mask_text; print(mask_text("Email an@example.test").masked_text)'
```

App `Settings.load()` nạp `.env` vào môi trường nhưng không ghi đè biến đã export trong PowerShell. Khi chuyển model, bỏ các override cũ hoặc mở terminal mới. Các `Settings` tạo thủ công không có side effect cấu hình PII toàn tiến trình. `.env` local đã được cập nhật theo yêu cầu; index rỗng được kiểm tra và chỉ đổi fingerprint, có backup trong `.test-tmp/pii-config-backups/bigmed-*`.

Chạy UI từ đúng thư mục người dùng đang sử dụng:

```powershell
Set-Location F:\RAG_AI20k\app\team-4.2
& F:\RAG_AI20k\.test-tmp\pii-venv\Scripts\python.exe ui/server.py
```

`PII_ENTITY_POLICY=legal`: hỗ trợ 54 nhãn nhưng giữ nguyên 19 nhãn mô tả/ngữ cảnh chung của BigMed: AGE, AMOUNT, CREDITCARDISSUER, CURRENCY/CURRENCYCODE/CURRENCYNAME/CURRENCYSYMBOL, DATE, EYECOLOR, GENDER, HEIGHT, JOBDEPARTMENT, JOBTITLE, OCCUPATION, ORDINALDIRECTION, ORGANIZATION, PREFIX, SEX, TIME. CITY/COUNTY/STATE/ZIPCODE cần dấu hiệu địa chỉ riêng tư phía trước. Đây là bộ lọc chính sách rõ ràng, không phải bộ phân loại ngữ cảnh riêng tư/công khai hoàn hảo; tuổi, giới tính hoặc ngày hẹn cá nhân cũng được giữ theo chính sách này.

`PII_ENTITY_POLICY=all`: che tất cả 54 loại được model phát hiện, kể cả ngày/giờ, số tiền, tổ chức và địa danh không có từ dẫn. Dùng khi cần khử định danh rộng; đo ảnh hưởng retrieval/citation trước khi dùng cho luật. Thay policy cần restart, phiên mới và lập lại chỉ mục nếu đã có dữ liệu. Model không có nhãn riêng CCCD/CMND/MST/hộ chiếu/BHXH nên backend local giữ `hybrid` để rules hỗ trợ. Không chạy ELECTRA song song.

CPU: đặt `PII_DEVICE=cpu`, `PII_DTYPE=float32`, `PII_CPU_THREADS=4`. Không tự fallback từ CUDA sang CPU/regex; nếu device/model không dùng được, request dừng. Thay backend/device/threshold cần tiến trình và phiên mới.

| Biến | Default | Ý nghĩa |
|---|---|---|
| PII_BACKEND | regex | regex / model / hybrid |
| PII_MODEL_KIND | token-classification | Adapter; gliner2 là thử nghiệm |
| PII_MODEL_DIR | rỗng | Thư mục có manifest, bắt buộc cho neural |
| PII_ENTITY_POLICY | legal | legal giữ dữ kiện chung; all che tất cả nhãn model |
| PII_DEVICE / PII_DTYPE | cpu / float32 | CUDA có thể dùng float16 |
| PII_THRESHOLD | 0.5 | Ngưỡng entity; chưa hiệu chuẩn như xác suất |
| PII_MAX_TOKENS / PII_OVERLAP | 256 / 64 | Giới hạn theo tokenizer/checkpoint; không truncate âm thầm |
| PII_QUEUE_TIMEOUT | 1 giây | Thời gian tối đa chờ model lock |
| PII_INFERENCE_TIMEOUT | 30 giây | Kiểm tra trước/sau từng window, không preempt native GPU call |
| PII_MAX_CHARS | 200000 | Dừng input vượt giới hạn |
| PII_CPU_THREADS | 4 | Ngân sách PyTorch threads khi chọn CPU |

Một model worker cho mỗi tiến trình; chưa có scheduler ưu tiên chat hay inference phân tán. Không chạy nhiều web worker trên GPU 4 GB. Queue có timeout nhưng không cam kết fairness/starvation ở lưu lượng ngoài bài test.

## 5. Tích hợp và dữ liệu

- `quality/pii.py` giữ API placeholder, bổ sung span/removal map; state có lock và pin config, đổi policy giữa phiên sẽ bị từ chối. Offset theo text đầu vào, không normalize âm thầm.
- Ingest, baseline/history, temporal, direct agent, hợp đồng và graph cùng gọi detector. `USER_`, `HD_`, `SOURCE_`, `LAW_`, `SAFE_` tách mục đích; không mở che dữ liệu SAFE của transport bằng state người dùng.
- Boundary LLM/embedding/Jev thêm kiểm tra khi backend neural được bật; output OpenAI LLM được quét trước cache. Streaming neural được buffer trước phát ra để kiểm tra toàn output, không phát raw token ngay.
- Kho luật raw/canonical và file hợp đồng persist giữ theo thiết kế lưu nguồn. Model không xóa PII gốc khỏi vùng nguồn riêng. Mapping PII không được persist.
- `VersionedIndex` dùng text dẫn xuất đã che và chunk ID kèm fingerprint. Graph build ID kèm fingerprint; đồ thị luật điều chỉnh offset dẫn chiếu và giữ `source_offset` để đối chiếu raw. Không sửa hiệu lực, article ID hay checksum nguồn.
- Private contract OCR chỉ nhận engine khai báo `is_local=True`; engine cloud/không rõ bị chặn tại lúc cần OCR. Text PDF vẫn đọc local. Chưa cung cấp OCR local hoàn chỉnh trong task PII; nếu chưa có adapter local thì hợp đồng scan phải bị từ chối.
- Không đồng nhất che PII với anonymization hay chứng nhận pháp lý. Các nhãn tài chính/sức khỏe riêng ngoài taxonomy hiện tại vẫn là giới hạn.

## 6. Index/cache migration và rollback

Fingerprint gồm artifact manifest, policy, model kind, threshold, windowing, precision/device và phiên bản torch/transformers/tokenizers/safetensors. Đổi fingerprint tạo namespace cache mới; index baseline có cấu hình neural khác bị từ chối mở như cùng index.

1. Chọn `DATA_DIR` staging mới; reprocess từ raw nguồn, không chỉ đọc lại placeholder của index cũ.
2. Dựng lại derived index/graph theo fingerprint mới; kiểm tra quality và provenance.
3. Chỉ chuyển snapshot sau khi toàn bộ release gate đạt. Chưa thực hiện chuyển/xóa snapshot, cache hay index thật trong đợt này.
4. Rollback bằng restart vào cấu hình và snapshot đã được nghiệm thu tương ứng. Không dùng snapshot regex cũ để phục vụ hợp đồng riêng dưới cam kết policy mới.
5. Các vector cũ trong kho chia sẻ có thể còn tồn tại cho audit; tập chunk hiện hành lọc theo fingerprint. Việc dọn artifact cũ cần quy trình riêng.

## 7. Kiểm thử và đánh giá

```powershell
$env:PYTHONPATH = (Resolve-Path 'app/team-4.2/src').Path
# Xóa biến backend ở shell thử nghiệm nếu muốn chạy legacy regression.
$env:PII_BACKEND = 'regex'
& $piiPython -m pytest app/team-4.2/tests -q --import-mode=importlib --basetemp=.test-tmp/pii-regression-local

# BigMed thật: offline CUDA, query/history, ingest và đủ 54 nhãn.
$env:PII_TEST_BIGMED_DIR = (Resolve-Path '.test-tmp/pii-models/bigmed-278m').Path
& $piiPython -m pytest app/team-4.2/tests/test_pii_bigmed.py app/team-4.2/tests/test_pii_bigmed_real.py `
  -q --import-mode=importlib --basetemp=.test-tmp/bigmed-check-new
# test_pii_real_model.py là regression checkpoint ELECTRA cũ; không trỏ
# PII_TEST_MODEL_DIR của test đó sang BigMed rồi coi assertion NER là gate mọi model.

python evals/team-4.2/runners/build_pii_benchmark.py --out .test-tmp/pii-synthetic.jsonl
python evals/team-4.2/runners/build_pii_challenge.py --out .test-tmp/pii-challenge.jsonl
& $piiPython evals/team-4.2/runners/evaluate_pii.py `
  --dataset evals/team-4.2/datasets/pii_synthetic_v1.jsonl --split test `
  --backend hybrid --model-dir .test-tmp/pii-models/bigmed-278m --device cuda --dtype float16 `
  --entity-policy legal `
  --extended --out .test-tmp/pii-result-new.json
```

`--out` phải là file chưa có để không ghi đè evidence. Runner không gửi gold/label vào inference; output mặc định chỉ lưu failure IDs/counts, không sao chép giá trị PII gốc. `--disable-neural` là ablation của runner, không phải fallback runtime. Không dùng dữ liệu thật trong các script benchmark này.

Dataset 1,000 mẫu là dữ liệu tổng hợp có nhiều mẫu lặp theo template, không phải expert-reviewed holdout. Bộ challenge 28 ca đa dạng hơn vẫn nhỏ và chưa được reviewer độc lập kiểm nhãn. `production_approved` luôn false trong runner; người review toàn bộ gates mới có quyền quyết định phát hành.

Bộ `pii_bigmed54_smoke_v1.jsonl` thêm 54 câu, mỗi nhãn gốc một ví dụ; chỉ là smoke chưa review. Chấm với `--backend model --entity-policy all`; xem [mô tả dataset](../../../evals/team-4.2/datasets/pii_bigmed54_smoke_v1.README.md). Test đủ ánh xạ nhãn không thay thế benchmark model thật.

Policy v4: full regression **1,419 passed, 7 skipped, 0 failed**; 2 test BigMed checkpoint/query/history/ingest chạy riêng đều pass. Bảy skip cũ là ELECTRA opt-in/Neo4j/Tesseract; không diễn giải thành đã pass. [Evidence](../../../evals/team-4.2/results/pii-migration/v4-bigmed-test-summary.json).

## 8. Release gate còn mở

Code/template mặc định vẫn regex; `.env` local đã bật BigMed hybrid để thử theo yêu cầu. Chưa phê duyệt production: hybrid trên 300 test có recall 97.95%, thấp hơn target 99.5%; model riêng trên 54-label smoke che trọn 24/54 gold. Cần dữ liệu luật/hợp đồng thực được phép sử dụng và gán nhãn độc lập, sửa các lỗi bỏ sót/che nhầm, đánh giá retrieval/citation trên snapshot thật và xác nhận policy/retention/license. Không thay các gate này bằng số lượng nhãn hỗ trợ hoặc việc unit tests pass.
