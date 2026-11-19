# Local PII migration — Evaluation report

**Benchmark mở rộng 16/11/2026:** xem [54-label v2](../pii-benchmark-v2/SUMMARY.md), gồm 1,956 câu/19 nhóm tình huống, chấm nhãn gốc và masking ứng dụng riêng, có HTML/JSONL từng câu. Các bảng v3/v4 bên dưới dùng bộ cũ, không so trực tiếp điểm với bộ mới.

**Cập nhật 15/11/2026:** người dùng yêu cầu chuyển local sang BigMed-278M. Xem [báo cáo BigMed policy v4](BIGMED.md) và các JSON `v4-bigmed-*`. Các số dưới đây là lịch sử ELECTRA/SuperClinical policy v3, không mô tả model local đang được cấu hình hiện tại.

Ngày: 14/11/2026 (Asia/Saigon). Trạng thái: **implementation/staging; chưa phê duyệt production**.

[PRD](../../../../app/team-4.2/docs/superpowers/specs/2026-11-14-pii-model-migration-prd.md) · [task tracker](../../../../app/team-4.2/docs/plans/2026-11-14-pii-model-implementation.md) · [runbook và reproduction steps](../../../../app/team-4.2/docs/PII_MODEL_RUNBOOK.md).

## 1. Kết luận

Hybrid local đã được tích hợp, giữ placeholder/mở che hiện có, thêm bảo vệ boundary và fingerprint cho artifact/index/cache. Trên các thử nghiệm đã chạy, **ELECTRA NER tiếng Việt + rules** phù hợp hơn OpenMed cho bộ dữ liệu dự án đang kiểm tra. Đây là lựa chọn staging có bằng chứng, không phải kết luận tối ưu toàn cục.

Không bật model mặc định: dữ liệu đánh giá còn tổng hợp, chưa được reviewer độc lập kiểm nhãn, chưa đo retrieval/citation trên snapshot thực và chưa đóng các yêu cầu vận hành/phạm vi policy. Runner luôn ghi `production_approved: false`.

## 2. Dữ liệu và cách chấm

- `pii_synthetic_v1.jsonl`: 1,000 đoạn tổng hợp, 700 dev / 300 test; 800 đoạn dương chứa 11 loại, 200 đoạn âm pháp lý. Holdout tổng hợp có 2,640 entity và 60 đoạn âm. Template lặp nhiều; điểm cao không chứng minh khả năng tổng quát hóa.
- `pii_challenge_v1.jsonl`: 28 ca, 20 entity và 8 đoạn âm; tên tự do/chữ thường/không dấu/Việt–Anh, địa chỉ, ngày sinh, giấy tờ và dữ kiện luật. Chưa có reviewer độc lập.
- Chấm exact type + character span, full-entity coverage, per-type và protected legal spans. Che một phần không được tính full coverage; không dùng token accuracy hoặc model tự chấm.
- Báo cáo JSON lưu config, fingerprint, checksum code/dataset, số mẫu, failure IDs/counts và phép đo; không chứa text PII đầu vào trong failure report.

## 3. Kết quả chất lượng

| Thử nghiệm | Tập | Precision | Recall | F1 | Full coverage | Evidence |
|---|---|---:|---:|---:|---:|---|
| Regex legacy | 700 dev tổng hợp | 100% | 56.82% | 72.46% | 56.82% | [baseline](final-regex-dev.json) |
| Rules bổ sung, tắt neural — ablation | 700 dev tổng hợp | 100% | 93.18% | 96.47% | 93.18% | [ablation v3](v3-rules-ablation.json) |
| OpenMed hybrid | 700 dev tổng hợp | 58.79% | 56.62% | 57.69% | 93.18% | [OpenMed v3](v3-openmed-dev.json) |
| ELECTRA hybrid | 300 test tổng hợp | 100% | 100% | 100% | 100% | [policy v3](v3-electra-gpu-test.json) |
| ELECTRA hybrid trước sửa lỗi | 28 challenge | 90% | 90% | 90% | 90% | [trước sửa](validated-challenge-electra.json) |
| ELECTRA hybrid sau sửa lỗi | 28 development regression | 100% | 100% | 100% | 100% | [policy v3](v3-challenge-regression.json) |

Các ablation cho thấy không nên bỏ rules: NER đơn lẻ không bao phủ đầy đủ giấy tờ và fields tài chính. So sánh checkpoint OpenMed/GLiNER2 là bước khảo sát; không suy rộng điểm benchmark của model card thành kết quả của RAG luật.

**Giới hạn thí nghiệm:** challenge đã được dùng để tìm/sửa lỗi ở policy v3, nên điểm 100% sau sửa là kết quả regression, không còn là kiểm chứng trên holdout chưa từng xem. Không có điều chỉnh threshold trên test; các sửa hành vi đã được ghi thành regression test. Synthetic holdout vẫn thiếu tính đại diện và reviewer độc lập.

## 4. Failure analysis và quyết định model

| Case / model | Quan sát | Xử lý / trạng thái |
|---|---|---|
| challenge-07 | Địa chỉ bị tách thành hai span, còn connector hành chính ở giữa; exact/full coverage không đạt | Hợp nhất các span address qua connector có giới hạn; không gộp qua dấu `;`. Có unit test và regression. |
| challenge-18 | Ngày sinh ISO `1990-03-12` bị bỏ sót | Bổ sung ISO sau từ khóa ngày sinh; ngày ký/hiệu lực không bị che theo rule này. Có regression riêng. |
| OpenMed | Tải và inference được; bản khảo sát hybrid chưa đạt precision/recall yêu cầu | Giữ làm đối chứng, không chọn staging mặc định. [Kết quả cùng bộ dev/policy v3](v3-openmed-dev.json). |
| AITeamUIT GLiNER2 | Checkpoint không khớp kiến trúc `gliner2==2.1.0` ở span scorer | Từ chối load, không bỏ qua trọng số. [Load check](gliner2-load-check.json). |
| Tạo challenge lần đầu qua PowerShell stdin | `$OutputEncoding` ASCII làm mất dấu tiếng Việt | Bộ lỗi không dùng cho chọn model; tạo lại bằng file Python UTF-8, thêm test encoding. Các `final-challenge-*.json` là diagnostic không hợp lệ cho đánh giá tiếng Việt chuẩn. |

Checkpoint staging: [NlpHUST/ner-vietnamese-electra-base](https://huggingface.co/NlpHUST/ner-vietnamese-electra-base), revision `0292941f879af923edf4acf5b082b41f7492b352`. Đây là NER tiếng Việt; không gọi nó là model PII toàn diện. Các ứng viên khác: [OpenMed](https://huggingface.co/OpenMed/OpenMed-PII-Vietnamese-SuperClinical-Base-184M-v1), [AITeamUIT](https://huggingface.co/AITeamUIT/gliner2-pii500k-final-model). Việc sử dụng/phân phối production cần xác minh license checkpoint.

## 5. Hiệu năng trên máy thực

Máy: Intel Core i7-12700H, RTX 3050 Laptop 4 GB, Windows 11, Python 3.12; torch `2.10.0+cu128`, transformers `4.57.6`, tokenizers `0.22.2`, safetensors `0.7.0`. GPU FP16, CPU FP32 với 4 torch threads. Đo 20 warm-up + 200 lần mỗi bucket; bao gồm tokenization/windowing/model/rules/render, đồng bộ CUDA; không tính OCR/embedding/rerank/LLM bên ngoài.

| Bucket | P95 | Max | Evidence |
|---|---:|---:|---|
| Chat ngắn: input mask + output scan trên GPU | 17.67 ms | 22.85 ms | [GPU v3](v3-electra-gpu-test.json) |
| Chat ngắn: input mask + output scan trên CPU | 56.59 ms | 62.98 ms | [CPU smoke v3, 40 mẫu accuracy](v3-electra-cpu-smoke.json) |
| History 1,024 token, GPU | 58.51 ms | 65.82 ms | [GPU v3](v3-electra-gpu-test.json) |
| Ingest 10,000 token, GPU | 551.22 ms | 605.65 ms | [GPU v3](v3-electra-gpu-test.json) |
| 2 chat + ingest, 60 request | 530.57 ms gồm chờ | 0 lỗi quan sát | [load test](v3-electra-gpu-test.json) |

Cold load + lần mask đầu khoảng **6.67 giây GPU**, **7.01 giây CPU**. Peak CUDA tensor allocated/reserved quan sát khoảng **305 / 322 MiB**; đây không phải peak tổng bộ nhớ của tiến trình/driver WDDM, nên chưa dùng để đóng gate “tổng worker ≤3 GiB”. Các ứng dụng desktop vẫn dùng GPU; đây là phép đo trên máy làm việc, không phải môi trường tải được cô lập hoàn toàn.

Các phép đo trên là bước PII, không phải latency toàn bộ RAG. Concurrency test không chứng minh fairness/HA hay mọi tải production.

## 6. Kiểm thử phần mềm

Đã chạy baseline 55 test PII; các test mới cho config/manifest, offline/fail closed, window tail/Unicode, overlap và provenance mapping, concurrency/state, JSON key/value, cache namespace, external boundary, OCR riêng tư và graph references. Đối chứng leak khi tắt masking của bộ legacy vẫn được chạy.

- Real checkpoint GPU: **2 passed**; socket bị chặn trong test inference local.
- Real checkpoint CPU: **2 passed**; cùng checkpoint và test tail-of-document.
- Vòng full trước policy v3: **1,333 passed, 8 skipped**, không failed. Hai thay đổi v3 có targeted suite **107 passed**.
- Vòng full chính xác trên policy v3: **1,335 passed, 8 skipped, 0 failed**, 386.26 giây. [Test summary](test-summary.json).
- Sau full suite đã cài optional TypeSafe SDK và chạy nhóm adapter/boundary: **15 passed**, gồm test Jev trước đó bị skip. Hai test model local đã chạy riêng trên CPU/GPU như trên. Còn 3 test live Neo4j và 2 test Tesseract chưa chạy do chưa có server/executable; không diễn giải chúng là đã pass.

Các lần lỗi môi trường trước đó (pytest temp permission, `tests` package/import subprocess và thiếu Neo4j) đã được xử lý bằng basetemp workspace, `--import-mode=importlib`, PYTHONPATH tuyệt đối và dependency trong venv; không sửa assertion để giấu lỗi. PyMuPDF còn warning API `fitz` từ code hiện hữu.

## 7. Release decision và việc còn lại

**Không phát hành production / không tự bật hybrid mặc định.** Code và công cụ kiểm thử được bàn giao; các điều kiện sau vẫn mở:

1. Bộ nhãn tiếng Việt in-domain có reviewer độc lập, gồm hợp đồng/văn bản thật được phép dùng, OCR, các loại PII ít gặp và mẫu âm đủ đa dạng; benchmark holdout mới sau các sửa lỗi.
2. Đạt toàn bộ quality và RAG retrieval/citation gates của PRD trên bộ đó; không thay bằng điểm 100% trên template/regression.
3. Xác nhận policy PII công khai/riêng tư, retention raw source, ranh giới truy cập phiên/hợp đồng, license model và owner vận hành/reviewer.
4. Kiểm tra peak VRAM toàn worker, readiness/cold load, tải thực và runbook vận hành. Local OCR hoàn chỉnh và scheduler ưu tiên chat chưa được cung cấp trong phiên bản này.

Không có snapshot/cache/index sản xuất nào bị xóa, chuyển đổi hay tự động công bố trong đợt triển khai. Báo cáo `v3-*` là bản ưu tiên cho code hiện tại; các `final-*`, `validated-*`, `acceptance-*` còn lại là lịch sử thí nghiệm, phải đọc config/policy/checksum trước so sánh.
