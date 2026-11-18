# OCR staging — ingest PostgreSQL → retrieval/API

> Báo cáo lịch sử: API/chat OCR thử riêng đã bỏ. Chạy ứng dụng hiện tại theo `app/team-4.1/docs/DATA-QUICKSTART.md`; các lệnh server dưới đây chỉ ghi nhận cách kiểm tra trước khi tích hợp.

Đã import gói `ocr-trial-414b9de1b321` vào PostgreSQL riêng: **3 documents,
1.302 chunks, 1.302 bản ghi provenance**. Đọc lại nội dung từ DB khớp gói nguồn;
import lại trả `duplicate` cho cả ba tài liệu. Không thay DB/index phục vụ.

- Container: `team41-ocr-trial`, chỉ publish PostgreSQL tại `127.0.0.1:55439`.
- Schema: `ocr_trial_handoff_v1`.
- API riêng đang chạy tại `http://127.0.0.1:18089` (chỉ localhost).
- [Kết quả DB](db-checks.json), [HTTP smoke thực tế](http-smoke.json).
- Gói đầu vào: [handoff trial-v4](../ocr-handoff-20261117/README.md).

## Code

- `src/ingestion/ocr/trial_store.py`: adapter kiểm hash, metadata, trang nguồn,
  nội dung/provenance trước khi ghi; dùng `PostgresDocumentStore.write` thật,
  giữ nguyên chunk ID và trang PDF. Lưu provenance và manifest trong hai bảng
  `ocr_trial_evidence`, `ocr_trial_state` thuộc schema riêng.
- Import chỉ nhận schema `ocr_trial_*`, từ chối `public`; từ chối snapshot khác
  trong cùng schema. Marker snapshot chỉ ghi sau khi đọc lại toàn bộ chunk
  khớp nguồn. Nếu import bị ngắt giữa các tài liệu, API không công bố bộ thiếu;
  có thể chạy lại cùng gói để hoàn tất. Đây không phải transaction toàn corpus.
- `scripts/ingest_ocr_trial.py`: CLI tạo/migrate schema local và import gói OCR,
  tùy chọn mở API riêng. Extension vector phải ở `public` trong DB trial để
  các schema dùng chung; không tạo extension trong schema sẽ bị dọn ở test.
- `src/api/ocr_trial.py`: build BM25 từ chunk đọc lại PostgreSQL; tái sử dụng
  handler search hiện có. Startup từ chối thiếu provenance hoặc nội dung DB đã
  bị sửa so với hash lưu. Không sửa `src/api/main.py` hay wiring phục vụ.
- `scripts/smoke_ocr_trial_api.py`: gọi HTTP thật, so từng chunk và provenance
  với gói chốt, kiểm đúng trang kỳ vọng.

## Các endpoint

```text
GET  /api/v1/ocr-trial
POST /api/v1/search
GET  /api/v1/ocr-trial/evidence/{chunk_id}
```

Search mặc định chỉ BM25; yêu cầu dense/hybrid bị trả422. Không cần embedding,
LLM hoặc VLM. Trích dẫn dùng trang PDF vật lý; trang in, URL nguồn, hash, trạng
thái review, cảnh báo và `facts_eligible=false` đọc ở endpoint evidence. Phải
URL-encode dấu `#` trong chunk ID thành `%23` khi đặt ID vào đường dẫn.

Ví dụ:

```bash
curl http://127.0.0.1:18089/api/v1/ocr-trial
curl -X POST http://127.0.0.1:18089/api/v1/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"Dung tích xy lanh 1399","methods":["bm25"],"top_k":5,"filters":{"doc_ids":["fadil-2019-caec6dfd"]}}'
```

## Tái chạy

Container hiện dùng tmpfs: dữ liệu thử mất khi container dừng, có thể dựng lại
bằng gói chốt. Không chỉnh `.env` đang dùng của dự án. Từ gốc repo, đặt biến
`TEST_DATABASE_URL` cho đúng PostgreSQL local trial. Với container thử hiện có,
URL là `postgresql+psycopg://postgres:ocr_trial_local_only@127.0.0.1:55439/ocr_trial`
(mật khẩu dành riêng DB thử này).

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.ingest_ocr_trial \
  --bundle data/team-4.1/processed/ocr-handoff/trial-v4 \
  --schema ocr_trial_handoff_v1 --serve --port 18089
```

Nếu API đã chạy ở cổng trên thì không mở tiến trình thứ hai. Khi gói thay đổi,
chọn tên schema `ocr_trial_*` mới; không ghi đè snapshot cũ trong cùng schema.

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.smoke_ocr_trial_api \
  --bundle data/team-4.1/processed/ocr-handoff/trial-v4 \
  --cases reports/week-03/team-4.1/ocr-handoff-20261117/smoke-cases.json \
  --output /tmp/ocr-api-smoke.json
```

## Kiểm chứng và phạm vi

- 37 unit tests OCR/handoff/contract đạt; 4 integration tests PostgreSQL/API đạt.
  Mỗi integration test dùng schema tạm riêng và dọn đúng schema đó.
- Kiểm import lần đầu/lần lặp, so toàn bộ DB chunk với gói nguồn, API search và
  evidence, từ chối schema public, thiếu provenance, chunk bị sửa sau import.
- HTTP thật: **9/9 câu tìm trang kỳ vọng trong top5**; mọi nội dung chunk và
  provenance trả về khớp gói nguồn. Có lọc doc_id rõ ràng. Đây là smoke wiring,
  chưa phải bộ eval chất lượng độc lập hoặc kiểm router tự chọn xe.
- `public.documents` không tồn tại trong DB trial. DB/container phục vụ cũ
  không được khởi động hay ghi vào.
- Lux A vẫn chỉ review mẫu; các trang sơ đồ Lux A107/Lux SA218 vẫn bị loại;
  bất thường nguồn, năm xe chưa xác minh và trạng thái chờ duyệt giữ nguyên.

Bước tiếp theo: nối adapter vào composition root staging thống nhất và kiểm
`/agent/chat` (router, guard, trace), sau đó eval độc lập trên đúng snapshot đó.
API thử này chưa cung cấp generation, dense/hybrid hoặc luồng cập nhật có duyệt.
