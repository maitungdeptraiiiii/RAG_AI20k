# Gói corpus OCR thử nghiệm — 2026-11-17

> Báo cáo lịch sử: API/chat OCR thử riêng đã bỏ. Chạy ứng dụng hiện tại theo `app/team-4.1/docs/DATA-QUICKSTART.md`; các lệnh server dưới đây chỉ ghi nhận cách kiểm tra trước khi tích hợp.

Đã chuẩn bị **3 tài liệu, 540 trang nguồn, 1.302 chunk**, chạy BM25 độc lập và
kiểm trích dẫn. **Không thay DB, API hay index phục vụ.** Đây là gói để chạy thử
và review bàn giao, chưa phải snapshot đã được duyệt production.

| Nguồn | Bản chốt để thử | Chunk | Trạng thái |
|---|---|---:|---|
| Fadil | review-v18 | 559 | Đã xem nguồn 214/214; chờ duyệt độc lập |
| Lux SA2.0 | review-v15 | 377 | Chữ/bảng đã đối chiếu; PDF218 sơ đồ chưa xác minh, không tạo chunk |
| Lux A2.0 | review-ready | 366 | Đủ108 trang OCR nhưng mới review cấu trúc/mẫu; PDF107 sơ đồ chưa xác minh, không tạo chunk |

**Lux A chưa được coi là đã duyệt toàn cuốn.** Ba trang trắng không tạo chunk;
trang bị loại và trang trắng vẫn có bản ghi trong `pages.jsonl` để kiểm đủ trang.

## Mở bản bàn giao

- [READY local](../../../../data/team-4.1/processed/ocr-handoff/trial-v4/READY.md).
- [input-lock.json](input-lock.json): metadata tài liệu, đúng SHA PDF, phiên bản OCR, hash từng bản chữ/page metadata, log review và các cảnh báo nguồn.
- [build-report.json](build-report.json): snapshot, số trang/chunk, hash output và kết quả build lặp lại.
- [smoke-cases.json](smoke-cases.json), [smoke-results.json](smoke-results.json): 9 câu kiểm retrieval/trích dẫn và các hit thực tế.

Output local gồm `documents.jsonl`, `pages.jsonl`, `chunks.jsonl`,
`provenance.jsonl`, `manifest.json`. Ảnh/PDF/OCR nguồn giữ nguyên.

## Xử lý và bảo toàn nguồn

- Chuẩn hóa Unicode NFC, bỏ NUL; tách dòng `[Đầu trang nguồn: ...]` ra metadata.
  Không tự thay số/đơn vị hay sửa bất thường bản gốc.
- Mỗi chunk chỉ thuộc một trang PDF vật lý; số trang in lưu riêng. Lux A là PDF
  trang đôi, số trang in chưa xác minh để null. Khóa bằng chứng là `doc_id@pN`.
- Dùng chunker structured, lặp ngữ cảnh và đầu bảng khi chia bảng Markdown,
  bảng tab hoặc bảng có dấu `|`. Giữ nguyên nhãn đơn vị như `[mm]`, không loại
  chúng như ghi chú biên tập. Dòng bảng dài vẫn chịu cách chia câu/từ của
  StructuredChunker; cần kiểm với bảng mới khi mở rộng corpus.
- Bản chữ review có thể chứa mô tả biên tập: đánh dấu `evidence_kind`, giữ mô
  tả ở bản chữ và không coi là nguyên văn hay facts. Việc nhận diện dựa trên
  các nhãn mô tả; nó không chứng nhận mọi chữ khác đều là nguyên văn.
- Các bất thường nguồn đi cùng từng trang/chunk trong sidecar, đồng thời lặp
  cảnh báo nguồn trong nội dung chunk để người đọc thấy ngay. Có11 trang mang
  cảnh báo từ10 bất thường Fadil (một bất thường áp dụng hai trang).
- `model_year`, `trim`, `effective_date` để null vì chưa có xác minh tương ứng;
  giữ năm2019 của catalog trong sidecar, không suy nó thành đời xe. Mọi chunk
  có `facts_eligible=false` và `independent_approval=pending`.
- Bản chốt kiểm toàn bộ hash trước khi xuất. Khi nguồn/bản chữ/log thay đổi,
  phải tạo lock và output mới; không bỏ qua lỗi hash. ID chunk phụ thuộc cả
  source lock, code chuẩn hóa/chia chunk và cấu hình để tránh tái sử dụng ID
  cho nội dung đã đổi. Không ghi đè output không rỗng.

## Chạy lại

Từ gốc repository, dùng output mới:

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.prepare_ocr_handoff \
  --lock reports/week-03/team-4.1/ocr-handoff-20261117/input-lock.json \
  --output /tmp/ocr-handoff-check
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.smoke_ocr_handoff \
  --bundle /tmp/ocr-handoff-check \
  --cases reports/week-03/team-4.1/ocr-handoff-20261117/smoke-cases.json \
  --output /tmp/ocr-handoff-smoke.json
```

Không cần OCR lại, gọi LLM/VLM, embedding, kết nối mạng hay DB. BM25 được build
riêng trong RAM từ đúng output đã kiểm hash. Không chạy ingest trực tiếp các
PDF scan gốc để thay cho gói này: đường PDF parser hiện tại sẽ không tự dùng
các bản chữ OCR đã review.

## Kiểm tra và giới hạn

- **83 tests đạt**: handoff mới, OCR contract/review và parsing/chunking.
  Bao gồm nguồn bị sửa phải bị từ chối, metadata trang giả, ID thay khi review
  thay đổi, đầu bảng/đơn vị, không suy năm xe và không ghi đè output.
- Scoped Ruff và `git diff --check` đạt.
- Build hai lần cho cùng snapshot và file hashes, cùng ID chunk.
- **9/9 smoke tìm trang kỳ vọng trong top5**, có lọc doc_id rõ ràng. Trích dẫn
  khớp nguồn và trang vật lý. Đây là kiểm wiring/provenance với câu đã chọn,
  **không phải eval chất lượng, không kiểm router, không đo độ chính xác câu
  trả lời và không chứng minh zero leakage khi hệ thống tự chọn xe**.

Bước tích hợp tiếp theo: review gói này, hoàn thiện đối chiếu Lux A, rồi nối
adapter đọc bản OCR/metadata vào môi trường staging theo schema Nhóm1. Chỉ
sau khi retrieval/guard/trace và bộ eval độc lập đạt mới thay snapshot phục vụ;
index phục vụ và index eval phải trùng nhau ở thời điểm đo.
