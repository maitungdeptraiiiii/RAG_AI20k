# BigMed-278M local integration — 15/11/2026

Trạng thái: **đã tích hợp và cấu hình chạy thử local theo yêu cầu; chưa đạt gate chất lượng production**. Server đang chạy phải restart bằng GPU venv để nạp model/policy mới.

## Checkpoint và phạm vi

- Repo: `OpenMed/OpenMed-PII-Vietnamese-BigMed-Large-278M-v1`.
- Revision cố định: `f253fd932f0508be1eac3d1323e41bc3efe2ef70`.
- Kiến trúc thực tế: `XLMRobertaForTokenClassification`, 54 entity types / 76 BIO tags.
- Artifact local: `.test-tmp/pii-models/bigmed-278m`, có manifest SHA-256 đầy đủ; không nạp remote code/pickle, inference không cần mạng.
- `.env` local: `hybrid`, `cuda`, `float16`, threshold `0.5`, windows `256`, overlap `64`, entity policy `legal`. Không điều chỉnh threshold sau khi xem kết quả test.
- Code đã ánh xạ đủ 54 nhãn, gộp tên/địa chỉ về loại chuẩn của ứng dụng. Bộ lọc `legal` giữ 19 nhãn mô tả chung; `all` cho phép che mọi nhãn. Danh sách từng nhãn/chính sách: [JSON inventory](v4-bigmed-label-policy.json).
- 54 nhãn được hỗ trợ không có nghĩa nhận diện đúng mọi loại hay che 100%. Model không có nhãn riêng CCCD/CMND/MST/hộ chiếu/BHXH; rules tiếp tục hỗ trợ các trường này.
- `legal` không phải một model phân loại công khai/riêng tư: nó chủ động giữ các nhãn DATE/TIME/AMOUNT/ORGANIZATION/AGE/GENDER… kể cả khi chúng xuất hiện trong ngữ cảnh cá nhân. Xem danh sách đầy đủ trong [runbook](../../../../app/team-4.2/docs/PII_MODEL_RUNBOOK.md).

## Chất lượng checkpoint thật

Chấm exact type + character span; coverage yêu cầu xóa trọn gold entity. Inference chỉ nhận `text`, không nhận gold hay `source_label`.

| Chạy | Dữ liệu / policy | Precision | Recall | F1 | Full entity coverage |
|---|---|---:|---:|---:|---:|
| BigMed riêng, không rules | 300 test tổng hợp, 11 loại / legal | 63.44% | 23.86% | 34.68% | 30.38% |
| BigMed + rules | Cùng 300 test, 2,640 gold / legal | 100% | 97.95% | 98.97% | 97.95% |
| BigMed riêng, 54 loại | 54 câu smoke tự soạn / all | 60% | 38.89% | 47.19% | 44.44% |

Evidence: [model-only](v4-bigmed-model-test.json), [hybrid](v4-bigmed-hybrid-test.json), [54-label smoke](v4-bigmed-all54-model-smoke.json).

Hybrid còn **54 FN, tất cả là tên người**, 2,586 TP, 0 FP; không che 60 protected legal spans trong bộ này. Model-only bị phạt cả sai ranh giới và sai loại: SSN không được tự đổi thành CCCD/CMND. Không bỏ qua lỗi hay sửa gold cho khớp dự đoán.

Bộ 1,000 mẫu gốc còn lặp template, không có reviewer độc lập; 300 test không đại diện đầy đủ tài liệu luật thực. Bộ 54 câu mới có đúng một ví dụ mỗi nhãn, gold tự soạn/chưa review, không đủ khẳng định recall từng loại. Điểm 54-label smoke là kiểm tra sơ bộ chất lượng model thật, khác với unit test dùng dự đoán giả để xác minh code có hỗ trợ đủ 54 nhãn.

**Quyết định:** bật local theo yêu cầu người dùng để thử nghiệm. Không gọi production-ready: recall hybrid 97.95% thấp hơn gate PRD 99.5%, và các loại mới còn bỏ sót rõ ràng. Không tự quay về ELECTRA khi inference lỗi; request dừng an toàn nếu model không dùng được. Chưa có đánh giá retrieval/citation trên corpus thực (kho hiện tại rỗng).

## Hiệu năng GPU

RTX 3050 Laptop 4 GB, i7-12700H; torch 2.10.0+cu128, transformers 4.57.6. Đo 20 warm-up + 200 lần, CUDA FP16.

| Tác vụ hybrid | P95 |
|---|---:|
| Che input ngắn + quét output | 63.51 ms |
| History 1,024 token | 210.06 ms |
| Tài liệu 10,000 token | 1,520.73 ms |
| 2 chat + ingest, 60 request | 518.07 ms gồm chờ; 0 lỗi quan sát |

Cold load + lần che đầu 16.84 giây. Peak CUDA tensors allocated/reserved 577/596 MiB; không phải tổng VRAM tiến trình/driver. Các phép đo là PII, chưa gồm OCR/embedding/retrieval/LLM. Máy làm việc không cô lập tải; full regression CPU chạy đồng thời trong phép đo hybrid, nên không dùng chênh lệch với lần ELECTRA cũ để kết luận tốc độ tương đối một cách chặt chẽ.

## Tích hợp và kiểm thử

- Cùng detector/masking được dùng cho query/history trước condense, ingestion trước chunk/embed, contracts và các external boundaries sẵn có. Không đưa một model ELECTRA thứ hai vào pipeline.
- Chính sách và checkpoint tham gia fingerprint của index/cache/graph; không tái dùng namespace dữ liệu model cũ.
- Đã xác nhận chunks và vector points local đều rỗng trước khi đổi index signature. Chỉ cập nhật `.env` PII keys và fingerprint; giữ cache/log/canonical nguồn. Backup cấu hình PII và signature cũ ở `.test-tmp/pii-config-backups/bigmed-20261115-231612`.
- Unit/integration PII: **189 passed**. Nhóm BigMed mapping + checkpoint: **84 passed**, trong đó 2 test model thật chạy CUDA, chặn socket network. Sau bổ sung kiểm tra query/history và ingestion thật, chạy lại **2 passed**.
- UI smoke: `/api/info` **200**, model/config BigMed đúng, external network bị chặn (cho phép loopback của Windows asyncio), source checksums không đổi; [evidence](v4-bigmed-ui-smoke.json). Dùng bản sao local data để tránh khóa kho đang mở. Đây là kiểm tra khởi tạo, không phải chat gọi LLM thật.
- Full regression: **1,419 passed, 7 skipped, 0 failed**, 672.96 giây. Bảy test opt-in/hạ tầng gồm 2 test ELECTRA thật (chưa bật biến môi trường), 3 test Neo4j server, 2 test Tesseract. Hai test BigMed thật được chạy riêng như trên. Một warning `fitz` API cũ. [Test summary](v4-bigmed-test-summary.json).

## Chạy lại

Từ gốc repository:

```powershell
$env:PYTHONPATH = 'F:/RAG_AI20k/app/team-4.2/src'
$piiPython = '.test-tmp/pii-venv/Scripts/python.exe'
& $piiPython evals/team-4.2/runners/evaluate_pii.py `
  --dataset evals/team-4.2/datasets/pii_synthetic_v1.jsonl --split test `
  --backend hybrid --model-dir .test-tmp/pii-models/bigmed-278m `
  --device cuda --dtype float16 --entity-policy legal --extended `
  --out .test-tmp/bigmed-hybrid-new-report.json
```

Đổi `--backend model` để đo riêng checkpoint. Bộ 54 loại dùng `pii_bigmed54_smoke_v1.jsonl` và `--entity-policy all`. Mỗi lần dùng output path mới để giữ evidence cũ. Xem [runbook](../../../../app/team-4.2/docs/PII_MODEL_RUNBOOK.md) để start UI, chọn policy và chạy tests.
