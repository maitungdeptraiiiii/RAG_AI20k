# Structured hybrid A — execution evidence

Ngày bắt đầu: 16/11/2026. Người dùng đã ủy quyền triển khai P0–P9 trong phiên này. Task Done chỉ phản ánh DoD của task, không là activation/production approval.

## P0 — Done

- Implementer: `/root/pii_p0_implement`.
- Baseline suite: **50 passed**, 0 failed/skipped, child backend regex, output/cache isolated.
- 302 file source/config đã snapshot read-only vào `.test-tmp/pii-a-baseline`; không dùng HEAD thiếu các file chưa commit.
- Dataset test 978 / raw54 gold 1,194 / legal gold 703 / preserved 395; model revision `f253fd932f0508be1eac3d1323e41bc3efe2ef70`.
- Hash source, frozen dataset/generator, 60 live files và `.env` không đổi trước/sau tests. Không copy `.env`, corpus hoặc raw pytest output vào evidence.
- Spec reviewer `/root/pii_p0_spec`: **SPEC PASS**, đã đối chiếu files/hashes độc lập.
- Quality reviewer `/root/pii_p0_quality`: **QUALITY PASS**, không important issues; no-overwrite/safe allowlist/read-only audit đúng scope.
- Evidence: [P0 summary](P0-BASELINE.md), [JSON](p0-baseline.json), [audit script](p0_audit.py).

## P1 — Done

- Implementer `/root/pii_p1_implement`: `pii_candidates.py`, hai method raw inference bổ sung trong `pii_detection.py`, tests candidates/checkpoint.
- TDD RED missing module và 2 provenance failures trước sửa; GREEN **300 regression + 3 offline CUDA tests passed**.
- Raw predictions tại threshold .5 khớp reference trên synthetic overflow; legacy AST khớp P0 khi loại đúng hai method bổ sung. Không đổi fingerprint/config/loader/decoder legacy.
- Spec `/root/pii_p1_spec`: SPEC PASS, đối chiếu code/AST/hashes độc lập.
- Quality `/root/pii_p1_quality`: QUALITY PASS, tự chạy **102 candidate tests passed**, không important issues.
- Evidence: [p1-candidates.json](p1-candidates.json). Chưa có điểm accuracy/SLO cải tiến hoặc activation.

## P2 — Done

- Implementer `/root/pii_p2_implement`: `pii_views.py`, 59 views tests, pin dependency regex đã có sẵn trong pii extra; không cài môi trường hoặc sửa state/default path.
- TDD RED/import/malformed kind/tab boundary trước GREEN; combined **340 passed**, không fail/skip.
- Spec `/root/pii_p2_spec`: independently **59 passed**; yêu cầu sửa handoff budget wording từ 4 views/region thành **4 compact views tổng/text-call**. Implementer đã sửa evidence, re-review SPEC PASS.
- Quality `/root/pii_p2_quality`: QUALITY PASS, independently 59 tests và thêm escape/astral/control/identical-untrusted-string checks.
- Evidence: [p2-views.json](p2-views.json); NFC map/source offsets, compact có field bounds, HMAC process-local interval trust và explicit concat/JSON-array maps.

## P3 — Done

- Implementer `/root/pii_p3_implement`: `pii_recognizers.py`, tests, controlled evidence enum extensions trong `pii_candidates.py`; legacy/default không đổi, không import benchmark gold.
- Spec `/root/pii_p3_spec` tìm 5 vấn đề: quoted secret spaces, DOB/passport regression, Markdown separators, +84 mobile length, Litecoin coverage. Tất cả sửa RED/GREEN và SPEC PASS lại.
- Quality `/root/pii_p3_quality` tìm 2 vấn đề: alias-valued table cell thay header và repeated-cue quadratic scan. Đã sửa với RED/GREEN, re-SPEC PASS và QUALITY PASS.
- Cuối cùng **269 regression passed**, gồm **64 recognizer cases**. Reviewer tự chạy 64 cases; repeated-cue 1k/2k/4k/8k gần tuyến tính 0.011/0.020/0.041/0.085 giây.
- Minor còn ghi nhận: valid spaced PHONE vẫn tạo compact view; năm field có thể chạm cap4 dù có thể tối ưu native-first. Không nới cap; chưa là blocker, cần ghi/đo availability ở P8.
- Evidence: [p3-recognizers.json](p3-recognizers.json).

## P4 — Done

- Implementer `/root/pii_p4_implement`, hoàn thiện `/root/pii_p4_finish`: resolver/composition dùng chung cho P5/P6, không đổi default hoặc `.env`.
- Rà soát tìm và sửa PAN đầy đủ trong amount/date, DOB fragment trong ngày thường, cue suffix và legal coarse-location scope. Có đối chứng trường lân cận, trust, threshold trước canonical grouping.
- Final **368 regression passed**, gồm **68 resolver tests**; spec `/root/pii_p4_spec_final` và quality `/root/pii_p4_quality_final` đều PASS, tự chạy 68 tests.
- Final resolver SHA `69744f614e2aeb983628af9bf14b80883180ff705e0658fa992e4fd87e7cb51b`. Evidence: [p4-resolver.json](p4-resolver.json).

## P5 — Done

- Implementer `/root/pii_p5_implement`; spec `/root/pii_p5_spec` SPEC PASS, quality `/root/pii_p5_quality` QUALITY PASS (tự chạy 28 threshold cases).
- **103 tests passed**: 28 threshold/provenance/selection, 7 eval, 68 resolver.
- Chạy BigMed offline 978 dev rows trong 83,14 giây; 167 safe errors vẫn tính FN (availability 82,92%). Enhanced .5 P/R/F1 71,95/25,18/37,30%; selected 82,80/32,86/47,05%. Đây là DEV, không phải test/production qualification.
- Artifact đủ 54 nhãn; 16 ngưỡng đổi, 12 nhãn thiếu support giữ .5. Byte SHA `a4aaccde954c9842f72b11feebffe9550c6993934c11b807fc49f070678ecd1f`, khóa trước test.
- Evidence [p5-thresholds.json](p5-thresholds.json), [dev report](calibration-dev-v1/report.json), [thresholds](calibration-dev-v1/thresholds.json). Không sửa `.env`, gold, model hoặc dữ liệu thật.

## P6 — Done

- Implementer `/root/pii_p6_implement`: opt-in `structured-v1`, full policy/artifact pinning, atomic state/payload, trust, limits và safe worker lifecycle; không activation.
- Review đã tìm/sửa output PII bị thêm vào USER registry để mở che, case-insensitive namespace collision, aggregate rerank payload và CPU timeout exception latch.
- **410 focused tests passed**, không fail/skip. Test deadline Windows không ổn định được `/root/pii_p6_test_finish` chuyển sang clock giả xác định; chạy lại 410 pass, runtime không đổi.
- Spec cuối `/root/pii_p6_spec_close`: 26 runtime pass, SPEC PASS. Quality cuối `/root/pii_p6_quality_close`: 40 runtime/boundary pass, QUALITY PASS, 16/16 hashes khớp.
- GPU functional smoke trước các sửa state/rerank/deadline đã pass; policy hash cũ được ghi rõ, P8 sẽ đo final policy. Không dùng smoke này làm bằng chứng P95.
- Evidence [p6-integration.json](p6-integration.json). `.env`, frozen gold, model và threshold artifact không đổi.

## P7 — In progress

Privacy fault injection và full regression; required local checkpoint paths sẽ được bật, optional service skips ghi riêng.

## Integration notes cho các task tiếp theo

- P1 `Candidate`/raw inference trả offsets theo đúng text được truyền vào. P2 `MappedView.project` trả global original offsets; P3 nhận NFC view và đã project candidate/field về original (field có thêm view_start/view_end).
- P2 API: `MappedView.nfc`, `subview`, `compact(..., mode, field_kind)`, `trusted_intervals`; `TrustIssuer.issue/verify`; explicit `concatenate`/`serialize_json_strings`. Trust chỉ trong process, chính sách/issuer/text/interval phải đúng. Compact chỉ ordinary spaces và tối đa **4 views tổng/text-call**; schema boundary thuộc caller, không do compact tự đoán.
- P4 cần composition API tái dùng được ngoài serving để P5 calibration và P6 dùng cùng pipeline, tránh P5 phụ thuộc P6 hoặc lặp lại logic trong runner. API có thể là `resolve_text(original, config, thresholds, candidate_provider=...)` bên cạnh pure `resolve(original,candidates,fields,policy,thresholds)`; chưa render/đổi default path ở P4. Raw model chỉ một pass/window trên NFC detection string, compact views dành cho rule.
- P5 có thể cache một lượt raw candidates/field results của dev rồi thử threshold bằng resolver thuần CPU; không chạy GPU lại cho mọi grid point/label. Threshold không thể phục hồi label không bao giờ là argmax. Giữ raw-reference .5 để so, không đổi weights/gold. Tách local dev-selection constraints khỏi production PRD targets chưa đạt, ghi rõ lựa chọn nào không đủ support.
- P6 phải giữ đường off/baseline tái lập, pin effective policy gồm thresholds/limits/normalizer+regex+Unicode versions; không coi field baru trong dataclass chắc giữ hash. Password/username khác case/space không alias, raw restore đúng own-state. Bounds overflow/model/OOM/deadline không publish partial; không giả vờ có thể preempt CUDA native kernel.
- P8 cần giữ đủ 978 regression rows nếu enhancement chặn từng payload: record safe error/status, FN và availability, không coi như mask thành công hoặc lặng lẽ bỏ câu. Benchmark nguyên thủy dừng ở lỗi không đủ để chấm availability của enhanced path; raw-reference/failure/report semantics phải được làm rõ và test. Runtime SLO chỉ đo actual mask input+output, không lấy runner raw+app hai lượt làm P95 serving.
- Tất cả source/model/dataset/environment hiện có ngoài scope giữ nguyên; `.env` chưa bật enhancement. R2 vẫn cần holdout độc lập, không gọi cải tiến trên exposed v2 là bằng chứng production.
