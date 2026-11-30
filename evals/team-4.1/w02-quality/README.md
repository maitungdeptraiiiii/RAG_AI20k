# Data quality tuần 2: 15 bộ tài liệu cài lỗi

[evals team 4.1](../README.md) · Yêu cầu: T4.1-W02-03 trong [tracker](../../../weeks/week-02/team-4.1-TRACKER.md)

Đo các bước kiểm tra **đang có** của pipeline bắt được bao nhiêu lỗi cài sẵn (TP), bỏ sót bao
nhiêu (FN), báo nhầm bao nhiêu (FP). Không sửa code pipeline để làm bài đo này.

| File | Nội dung |
|---|---|
| `build_fixtures.py` | Tạo 15 bộ từ dữ liệu thật trên máy vào `fixtures/` (git-excluded, không commit) |
| `labels.jsonl` | Nhãn: lỗi cài vào từng bộ, split dev/test |
| `run_quality.py` | Chạy bước kiểm tra thật, ghi `findings.jsonl`, `run-config.json` |
| `score.py` | So findings với nhãn, ra TP/FN/FP theo split và mã lỗi |

## Chạy (từ `app/team-4.1`)

```bash
Q=../../evals/team-4.1/w02-quality
python $Q/build_fixtures.py
# Database riêng, khác DATABASE_URL đang dùng; script tự migrate và làm trống trước mỗi bộ
QUALITY_DATABASE_URL=postgresql+psycopg://carassist:<mật khẩu>@localhost:5432/carassist_quality \
    python $Q/run_quality.py
python $Q/score.py
```

Không gọi API trả phí: hình chạy với `describe_figures=False`, không embed.

## Bước kiểm tra được đo

Theo đúng thứ tự khi nạp thật:

1. `load_source_entries`: đọc manifest, chặn checksum trùng trong một manifest.
2. `prepare_ingest.inspect_document`: file thiếu, sai checksum, PDF cần OCR (trung vị < 30 từ/trang), lỗi parse, cảnh báo NUL.
3. `IngestionPipeline.ingest` ghi DB: xung đột `doc_id` (identity) hoặc metadata; cờ chú giải hình (`callout_issues`).

## Kết quả (2026-11-12, commit `fb3f762`, code pipeline không đổi)

| Bộ | Split | Lỗi cài vào | Kết quả |
|---|---|---|---|
| q01 | dev | Thêm byte vào PDF sau khi ghi checksum | TP `source.checksum_mismatch` |
| q02 | test | Manifest có entry, không có file | TP `source.missing` |
| q03 | dev | Cùng file khai hai lần, khác `doc_id` | TP `source.duplicate` |
| q04 | test | Lần sau nạp cùng file dưới `doc_id` khác | TP `store.identity_conflict` |
| q05 | dev | Lần sau khai cùng file là VF 7 | TP `store.metadata_conflict` |
| q06 | dev | PDF chỉ còn ảnh trang | TP `pdf.needs_ocr` |
| q07 | test | **Không lỗi**: bìa, lời nói đầu, mục lục President | **FP** `pdf.needs_ocr` |
| q08 | dev | 3 ký tự NUL trong Markdown | TP `text.nul` |
| q09 | test | Markdown chỉ có khoảng trắng | TP `text.empty` |
| q10 | dev | Đảo 2 dòng bảng chú giải một hình HDSD VF 6 HTML | TP `figure.legend_mismatch` |
| q11 | test | EB 10: hình có nhãn số, xóa dòng chú giải | TP `figure.legend_missing` |
| q12 | dev | Dòng số liệu thật in sát mép dưới, lặp 3 trang | **FN** `parse.content_dropped` |
| q13 | test | HDSD VF 3 khai model VF 5 | **FN** `meta.wrong_model` |
| q14 | dev | Cùng nội dung, lưu lại nên khác checksum | **FN** `dedup.near` |
| q15 | test | Hai nguồn VF 6: bảo hành pin 10 năm và 8 năm | **FN** `numeric.conflict` |

| Phạm vi | TP | FN | FP | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| dev | 6 | 2 | 0 | 100% | 75,0% |
| test | 4 | 2 | 1 | 80,0% | 66,7% |
| **Tất cả** | **10** | **4** | **1** | **90,9%** | **71,4%** |

Đơn vị khớp là (bộ, mã lỗi), mỗi bộ cài đúng một lỗi.

## Phân tích

**Bắt được (10):** mọi lỗi về **danh tính file** (checksum, thiếu file, trùng, đổi `doc_id`,
đổi metadata), **chữ không dùng được** (scan, rỗng, NUL) và **chú giải hình**.

**Bỏ sót (4): đều là lỗi về nội dung, pipeline chưa có bước kiểm tra nào.**

- q12 `parse.content_dropped`: dòng "Lực siết đai ốc bánh xe: 140 N.m" có trong lớp chữ của
  3 trang, sau parse **mất cả 3** mà không có cảnh báo. Bước bỏ header/footer coi mọi dòng sát
  mép lặp từ 3 trang là header/footer. Rủi ro thật: số liệu bị xóa im lặng.
- q13 `meta.wrong_model`: không có bước nào đối chiếu `model` khai báo với nội dung (tên xe
  trong tài liệu). Lỗi này làm lẫn số liệu giữa các xe, đúng loại rủi ro lớn nhất của corpus.
- q14 `dedup.near`: chỉ so checksum, nên hai bản cùng nội dung khác byte vào index thành hai tài liệu.
- q15 `numeric.conflict`: không so số liệu giữa các nguồn cùng xe.

**Báo nhầm (1):** q07 là 3 trang đầu sách có 4, 0 và 128 từ; trung vị 4 < 30 nên bị xếp
`needs_ocr`. Ngưỡng tính trên trung vị cả tài liệu: với sách đầy đủ President không bị báo,
nhưng tài liệu ngắn nhiều trang bìa/trống thì bị chặn nhầm.

**Phát hiện thêm khi đo:**

- Lỗi chú giải hình **có sẵn trong dữ liệu thật**: HDSD VF 6 mục `om-1341369` có 3 hình
  (`-02`, `-04`, `-05`), VF 3 có 2 hình (`om-1272217-02`, `om-1272238-06`) bị cờ
  `badge_order_mismatch` ngay trên bản gốc. Các cờ này bị loại khỏi phép chấm (ghi ở
  `run-config.json` → `pre_existing_figure_flags`) để không tính nhầm thành TP của q10 hay FP
  của q13. q10 được tính TP vì hình bị đảo (`om-1341369-01`) chuyển từ có chú giải sang bị cờ.
- Markdown rỗng bị chặn với trạng thái `parse_error` ("Markdown has no usable text"), trong khi
  PDF không có chữ là `needs_ocr`; `inspect_document` chỉ nhận chuỗi "No usable text" phân biệt
  hoa thường. Phép chấm map theo nội dung thông báo; trạng thái báo cáo nên thống nhất.

## Giới hạn

- **15 bộ, mỗi mã lỗi 1 bộ:** đủ để biết bước kiểm tra có chạy hay không, không đủ để ước lượng
  tỉ lệ trên dữ liệu thật. 100% của một mã nghĩa là bắt được 1/1.
- **Người cài lỗi cũng là người biết code kiểm tra** (Claude, chưa có người review nhãn): các lỗi
  được chọn theo bước kiểm tra đã có, cộng 4 lỗi cố ý ngoài phạm vi. Cần bộ do người khác soạn.
- Trích đoạn ngắn (2–4 trang) làm thay đổi hành vi ngưỡng tính trên cả tài liệu (q07).
- `chunk_config_hash` trong `run-config.json` (`03375488`) là config của HEAD, đã gồm bước mask
  PII (PR #40, `processing_version …-pii-v8`). Index đang phục vụ (`2b6fa32c`, ghim bằng
  `CHUNK_CONFIG_HASH`) được nạp trước khi merge PII. Các bước kiểm tra được đo không phụ thuộc hash.
