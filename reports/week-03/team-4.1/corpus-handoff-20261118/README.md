# Handoff phần dữ liệu/OCR của Huy — 2026-11-18

**Máy mới/chạy corpus đầy đủ:** theo [Data Quickstart](../../../../app/team-4.1/docs/DATA-QUICKSTART.md),
bật `REVIEWED_OCR=1`. OCR đã được nối vào preparer/ingest/index/API chung;
không cần lấy ZIP trial hoặc thư mục OCR trung gian để chạy ứng dụng.
[Kiểm chứng phạm vi hiện tại](ocr-only-scope-checks.json): chỉ thêm adapter OCR,
giữ nguyên catalog, bộ lọc và cách nạp các nhóm data khác. Khi bật OCR cần
version lại index chung; nội dung/chunk của PDF native, HTML và Markdown được
kiểm không đổi ngoài ID/config. [Lượt kiểm 39 tài liệu trước đó](unified-ingestion-checks.json)
là bằng chứng lịch sử, không phải thay đổi cách chọn nguồn hiện tại.

Huy chỉ cần kiểm theo [checklist cuối](../HUY-FINAL-CHECKLIST.md): ba trang
bắt buộc kiểm mẫu, ba trang tùy chọn và các ngoại lệ nhận bàn giao.

Đã hoàn tất lượt công việc độc lập: đối chiếu Lux A, sửa đường chọn bản chữ,
re-ingest corpus thử, kiểm API, xuất snapshot eval, kiểm kê/spike chú thích hình,
thử khôi phục nguồn thiếu và đóng gói artifact bàn giao. **Chưa nghiệm thu toàn
dự án hoặc phát hành corpus phục vụ `/agent/chat`.**

## Kết quả và nơi kiểm

| Hạng mục | Kết quả | Bằng chứng |
|---|---|---|
| Lux A | Xem đủ108 trang PDF;719 sửa đổi theo trang trên97 trang; PDF107 sơ đồ vẫn loại,108 trắng | [Bản chữ, PDF và nhật ký từng trang](../ocr-review-20261117/detailed-lux-a/README.md) |
| Corpus thử |39 tài liệu;16.128 chunks; cùng config `69ca658c` | [Manifest](manifest.json) |
| PostgreSQL/API |Đọc lại toàn bộ chunk khớp artifact;18/18 câu tìm đúng trang/mục trong top5 | [DB](db-checks.json), [HTTP](http-smoke.json), [cases](smoke-cases.json) |
| Snapshot eval |`snap-20261110-48fa6e6d`, đủ39 tài liệu/16.128 chunks, loader hiện có đọc được | [Export readback](export-checks.json) |
| Bàn giao |ZIP7.372.736byte; dựng hai lần cùng SHA; giải nén thư mục sạch và đọc lại khớp | [Package checks](package-checks.json) |
| Regression |160 unit tests liên quan và4 integration tests PostgreSQL đạt; Ruff check/format đạt | [Validation](validation.json) |

Smoke có lọc `doc_id`, không đo router, chất lượng câu trả lời, latency hoặc zero
leakage. Các đoạn mô tả trong ngoặc là biên tập, không phải nguyên văn nguồn.
Mọi dữ kiện còn `facts_eligible=false`, chờ người duyệt; năm/phiên bản/hiệu lực
chưa xác minh được giữ null. Các cảnh báo bản gốc đi cùng từng trang/chunk.

## Artifact để Huy kiểm và bàn giao Nhóm3

- [ZIP local](../../../../data/team-4.1/processed/corpus-trial/huy-handoff-v3.zip).
- Corpus: `data/team-4.1/processed/corpus-trial/v3`,
  ID `corpus-trial-36e7f694708a`.
- Eval: `data/team-4.1/processed/corpus-trial/retrieval-v3`.
- OCR: `data/team-4.1/processed/ocr-handoff/trial-v6`, dùng [input lock](input-lock.json).
- API trial đã được kiểm tại `http://127.0.0.1:18091`, schema
  `ocr_trial_corpus_v3`, container riêng `team41-ocr-trial`.

ZIP có `bundle/`, `retrieval/`, `handoff.json` và hướng dẫn. Không cần OCR lại
hoặc có toàn bộ các bản OCR trung gian để import ZIP. Không kèm `.env`,
credentials, PDF gốc hoặc ảnh. Metadata trích dẫn/provenance vẫn giữ URL và
hash nguồn để đối chiếu. Artifact lớn ở `data/` không nằm trong Git: cần chuyển
ZIP qua kho dùng chung khi bàn giao; chưa gửi/push/upload tới người khác.

SHA-256 ZIP:
`880233d1f2dd3089f1aad4a53e27c9c2fa2070b73a31cbb798ab236fec154615`.

Nhóm3 dùng `retrieval/` sau giải nén với loader eval hiện có; dùng cùng snapshot
cho các biến thể ablation. Không đưa file candidate chú thích hình bên dưới
vào snapshot này. Provenance ở `bundle/provenance.jsonl`, nối bằng `chunk_id`.
Ngày trong snapshot eval ID lấy theo contract export/mốc nguồn, không phải ngày
đối chiếu OCR. DB thử dùng tmpfs, có thể dựng lại từ bundle nếu container dừng.

## Thay đổi code

- `scripts.curate_ocr_transcripts`: chọn rõ `reviewed.txt` hoặc `text.txt`,
  không tự ưu tiên nhầm raw; phát lại corrections, so hash108 trang và nhật ký
  trước khi ghi; giữ lineage raw/geometry và sinh trang HTML để Huy kiểm.
- `scripts.prepare_corpus_trial`: đưa trạng thái review thực tế từ gói OCR vào
  manifest, bỏ ghi cứng “Lux A mới review mẫu”. Các snapshot cũ giữ để đối chứng.
- `scripts.package_corpus_trial`: chỉ đóng gói danh sách file cho phép; kiểm
  corpus/eval khớp nhau, ZIP tái tạo được, từ chối ghi đè archive đã có.
- `scripts.audit_corpus_images`: inventory bitmap và hình HTML, đọc caption
  cấu trúc bằng code; xuất ảnh inline PDF bằng render vùng nguồn200dpi, không
  suy nội dung hình; có trang tìm theo tài liệu/mục/chữ chú giải.
- `scripts.audit_pdf_captions`: chạy matcher hiện có trên18 PDF native với
  `describe=False`; ảnh/caption giữ trạng thái candidate và không merge vào RAG.
- `scripts.scape.manuals.api`: retry có giới hạn cho lỗi HTTP `IncompleteRead`,
  không nhận JSON trả dở làm dữ liệu hoàn chỉnh. Có test phục hồi và hết3lần.

## Spike hình: kết quả và giới hạn

[Inventory](image-inventory.json) gồm5.182 **lần xuất hiện/tham chiếu ảnh**,
không phải5.182 hình minh họa duy nhất:3.275 hình HTML và1.907 bitmap PDF.
Có45 ảnh gần toàn trang và23 tham chiếu inline có bbox rỗng/không hiển thị;
không tạo pixel giả cho23 tham chiếu đó. Có20 bitmap nằm trên trang đã loại
khỏi retrieval. Bản render inline được phân biệt với bitmap gốc trong metadata.

- HTML:367/3.275 hình có candidate chú giải từ cấu trúc bảng (**11,2%**);
  2.908 chỉ có ngữ cảnh mục.22 trường hợp thứ tự badge không khớp bị bỏ chú giải.
- PDF native: matcher tìm201 vùng hình, tạo52 candidate caption;17 sổ bảo hành
  không tạo được caption;52 candidate đều thuộc HDSD President. Xem
  [kết quả PDF](pdf-caption-spike.json).
- Hai phép đếm trên có đơn vị khác nhau, không cộng/chia để báo một tỷ lệ
  coverage chung. Vector-only drawings không thuộc inventory bitmap; phần
  matcher PDF kiểm riêng vùng hình theo thuật toán hiện có.
- [Đối chiếu6 trường hợp chọn có chủ đích](image-spike-review.json) phát hiện
  thiếu nhãn11 ở hình vô lăng PDF16, title ghép sai ở PDF56 và ghép các bước
  khởi động thành nhãn trên ảnh chỉ có+/− ở PDF159. [Crops đối chứng](image-failure-crops/).
  Đây là failure analysis, không phải tập nhãn ngẫu nhiên hoặc số đo accuracy.

[Trang review/tìm hình local](../../../../data/team-4.1/processed/image-spike/structural-v3/REVIEW.html)
cho phép tìm theo `doc_id`, mục và chữ chú giải/ngữ cảnh. **Tìm được vị trí
hình theo mục không chứng minh hiểu được nội dung hình không chú giải.**
Không dùng LLM/VLM; PDF layout của parser hiện có có thể chạy ONNX local.
Chưa đưa các candidate này vào corpus chat vì còn lỗi ghép nhãn. Vì vậy chưa
đạt yêu cầu sản phẩm “mọi hình không chú giải đều tìm được theo nội dung”.

## Nguồn còn thiếu và phần chờ phối hợp

Đã chạy collector có cache vào vùng riêng
`data/team-4.1/processed/manual-gap-staging`; không sửa manifest nguồn chính.
[Biên bản thu thập](manual-gap-collection.json):

- VF5 BCO3:47/47 chương, checksum khớp artifact đã đăng ký; bản Markdown đã
  khôi phục ở staging. Survey gọi mã này là `Herio Green - 2026`; chưa nạp
  thêm bản này vì có khả năng trùng HDSD Herio đang có, cần đối chiếu registry.
- VF8NP:59/59 chương; VF WILD:50/50 chương đã tải đủ. Checksum khác đăng ký,
  collector giữ candidate ở `processed/manuals/review/.../candidate.md` và
  không ghi đè artifact/manifest đã đăng ký. Không tự đổi checksum để vượt guard.
-18 đầu vào thiếu file local trong manifest cũ vẫn ghi đúng trạng thái ở
  snapshot39 tài liệu đã chốt; không thay nội dung của snapshot sau khi đo.

Việc còn chờ: Huy duyệt bản chữ; Nhóm1 xử lý registry/canonical ID, alias và
phiên bản mới theo luồng có duyệt; Nhóm2 xác minh năm/phiên bản/hiệu lực và
dữ kiện prices/specs/promotions/warranty/fees; Nhóm3 tích hợp `/agent/chat`,
guard/trace và chạy eval/ablation độc lập. Chưa có kết luận chốt quy tắc PII
cho số công khai; corpus thử và corpus đo trong lượt này đều dùng `mask_text`
hiện có, không tự đổi chính sách. Chưa có migration/đổi index phục vụ.

## Các lệnh tự chạy, không cần Codex

Chạy từ gốc repo. Ví dụ dưới dùng output mới để không ghi đè artifact chốt.

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.curate_ocr_transcripts \
  --source data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf \
  --baseline data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/review-ready \
  --transcripts reports/week-03/team-4.1/ocr-review-20261117/detailed-lux-a \
  --output /tmp/luxa-curation-check

PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.prepare_ocr_handoff \
  --lock reports/week-03/team-4.1/corpus-handoff-20261118/input-lock.json \
  --output /tmp/ocr-handoff-check

PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.prepare_corpus_trial \
  --ocr-bundle data/team-4.1/processed/ocr-handoff/trial-v6 \
  --output /tmp/corpus-build-check

PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.export_corpus_trial \
  --bundle /tmp/corpus-build-check --output /tmp/corpus-eval-check

PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.package_corpus_trial \
  --bundle /tmp/corpus-build-check --snapshot /tmp/corpus-eval-check \
  --output /tmp/corpus-handoff-check.zip
```

Để import artifact sau giải nén ZIP: đặt `TEST_DATABASE_URL` cho DB local thử
riêng (xem [hướng dẫn PostgreSQL](../ocr-staging-20261117/README.md)), rồi:

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.ingest_ocr_trial \
  --bundle /path/to/unpacked/bundle --schema ocr_trial_huy_review --serve --port 18092
```

Kiểm API đang chạy, hoặc đổi URL/bundle cho bản vừa dựng:

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.smoke_ocr_trial_api \
  --base-url http://127.0.0.1:18091 --bundle data/team-4.1/processed/corpus-trial/v3 \
  --cases reports/week-03/team-4.1/corpus-handoff-20261118/smoke-cases.json \
  --output /tmp/corpus-api-check.json
```

Chạy lại spike hình với `scripts.audit_corpus_images` hoặc `scripts.audit_pdf_captions`,
truyền `--bundle ... --output <thư mục mới>`. Không dùng `--describe` hay VLM.
Đầu vào/code thay đổi phải tạo snapshot mới và đo lại; không dùng ID chốt cho
một bộ dữ liệu đã đổi.

## Dọn gọn ngày 2026-11-18

Bỏ hai script thí nghiệm đã được thay thế (`full_book.py`, `refine_cells.py`)
và bản ghi chú trùng `review-notes.json`; đủ 108 ghi chú vẫn giữ nguyên trong
`review-log.json`. Các helper Lux A còn được baseline import vẫn giữ để đối chiếu.
[README thử nghiệm](../../../../experiments/team-4.1/w03-ocr-luxa/README.md)
đã rút gọn, dẫn PDF mới sang pipeline dùng chung.

Xóa năm thư mục output trung gian chưa nằm trong Git, giải phóng khoảng
417 MiB nội dung file. Giữ các nguồn gốc, bản chữ đã review, snapshot đã đo,
corpus v3, OCR trial-v6, bộ spike cuối và ZIP bàn giao. Không thay nội dung
hoặc checksum của artifact đã chốt. [Biên bản dọn gọn](cleanup-checks.json).

Lịch sử công việc được gộp thành ba commit: pipeline OCR và baseline; review
nguồn; corpus/API/spike và bàn giao. Nhánh backup ở máy này:
`backup/team-4.1/w03-corpus-before-cleanup-20261118`. Chưa push hoặc force-push.
