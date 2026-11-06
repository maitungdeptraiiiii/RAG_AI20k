# data — Team 4.1

[Trang team](../../teams/team-4.1/README.md) · [Quy chuẩn chung](../README.md)

Pipeline ingestion đã có trong `app/team-4.1/`; xem
[hướng dẫn chạy](../../app/team-4.1/docs/INGESTION.md).

Luồng tải brochure: ghi URL và metadata tài liệu trong `manifest/sources.yaml`,
để `checksum_sha256` và `retrieved_at` là `null`. Dữ liệu hiện được tổ chức theo
các thư mục dưới đây. `scripts.download_sources`,
`scripts.extract_warranty_policies` và `scripts.ingest` dùng cùng cấu trúc thư mục.

- `manifest/catalog.yaml`: danh mục khảo sát nguồn (URL đầu mối, nhóm nội dung, lịch kiểm tra, trạng thái).
- `manifest/sources.yaml`: tài liệu cụ thể đã xác minh URL và metadata, theo model `Document`; downloader tự điền checksum và thời điểm tải.
- `raw/brochures/<doc_id>.pdf`: brochure ô tô gốc, không commit.
- `raw/warranty-books/<slug>.pdf`: sổ bảo hành PDF gốc, không commit.
- `raw/samples/`: tài liệu mẫu Theon; `raw/manuals/` chứa PDF hướng dẫn sử dụng gốc đã tải.
- `manifest/manual_pdfs.yaml`: kết quả khảo sát API hướng dẫn sử dụng theo mẫu xe và năm xe; chỉ các mục `status: pdf` mới được tải.
- `manifest/manual_html.yaml`: trạng thái thu thập hướng dẫn HTML cho năm mới nhất của từng mẫu xe.
- `raw/manuals-html/<model>-<year>-<hash>/`: phản hồi JSON gốc từ API OM, gồm menu và từng mục.
- `derived/manuals/<model>-<year>-<hash>.md`: bản Markdown ghép từ các mục HTML đã thu thập đầy đủ.
- `derived/warranty-policies/<doc_id>.md`: phần chính sách trích từ sổ PDF, không commit.
- `processed/chunks.jsonl`: chunk đúng contract, không commit.
- `processed/snapshot.json`: checksum nguồn, cấu hình và ID snapshot, không commit.

Chỉ commit manifest và dữ liệu test nhỏ không nhạy cảm. Fixture contract là dữ liệu
giả lập, không dùng làm kết quả thực nghiệm thật. Quy trình: thêm trang đầu mối vào
`catalog.yaml` → kiểm tra domain, liên kết, tệp và quyền sử dụng → mỗi tài liệu cụ thể
đã tải đưa vào `sources.yaml` → ingest. Không sửa artifact của team khác nếu chưa
thống nhất; sản phẩm phát triển liên tục qua 5 tuần.

## Thu thập PDF hướng dẫn sử dụng

Từ `app/team-4.1`, chạy:

```bash
.venv/bin/python -m scripts.collect_manual_pdfs discover
```

Lệnh này lấy danh sách mẫu xe và năm xe từ API VinFast, kiểm tra từng menu, rồi
ghi `manifest/manual_pdfs.yaml`. Xem các mục `status: pdf` và URL trước khi tải.
Sau đó chạy:

```bash
.venv/bin/python -m scripts.collect_manual_pdfs download
```

PDF gốc được lưu vào `raw/manuals/`; SHA-256, kích thước và thời gian tải được
ghi lại trong `manifest/manual_pdfs.yaml`. Chạy lại lệnh sẽ bỏ qua tệp có checksum
khớp. Các mục `html_only` không được tạo PDF giả; cần quy trình trích HTML riêng.
Năm xe trong manifest là lựa chọn trên cổng OM, không phải ngày ban hành PDF.
Năm PDF đã tải được ghi trong `catalog.yaml` và `sources.yaml`; EB 10 là xe buýt.
Trước khi đưa nội dung vào RAG, cần kiểm tra khả năng trích xuất văn bản từng PDF.

## Thu thập hướng dẫn sử dụng HTML

Sau khi cập nhật khảo sát bằng `scripts.collect_manual_pdfs discover`, chạy từ
`app/team-4.1`:

```bash
.venv/bin/python -m scripts.collect_manual_html
```

Script chọn năm lớn nhất theo số cho mỗi `model_name` trong danh sách API và chỉ
thu thập những mẫu có `status: html_only` ở năm đó. Menu API chỉ kèm HTML của
một mục; script gọi tiếp `chapter=<id>` cho các mục còn lại. Phản hồi gốc được
lưu theo từng mục, có thể chạy lại để tiếp tục mục còn thiếu; cache chỉ được dùng
lại khi `content_revision` còn khớp. Mục `status: complete` trong
`manual_html.yaml` nghĩa là mọi mục trong menu đã được lấy hoặc được ghi rõ là
`empty_sections` khi chính API không cung cấp nội dung. Markdown giữ
liên kết ảnh từ nội dung gốc; tệp ảnh chưa được tải về.

Để thu thập một mẫu xe hoặc buộc tải lại nội dung từng mục:

```bash
.venv/bin/python -m scripts.collect_manual_html --model 'EB 8'
.venv/bin/python -m scripts.collect_manual_html --model 'EB 8' --refresh
```

20 bản Markdown hoàn tất đã được ghi vào `catalog.yaml` và `sources.yaml`.
Trước khi index cho chatbot, cần rà bảng, cảnh báo và nội dung phụ thuộc vào ảnh;
đường dẫn ảnh hiện là URL trên cổng OM.
