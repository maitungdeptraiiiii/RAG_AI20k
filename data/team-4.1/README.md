# data — Team 4.1

[Trang team](../../teams/team-4.1/README.md) · [Quy chuẩn chung](../README.md)

Pipeline ingestion đã có trong `app/team-4.1/`; xem
[hướng dẫn chạy](../../app/team-4.1/docs/INGESTION.md).

- `manifest/sources.yaml`: nguồn thật theo model `Document`; đã có hướng dẫn ứng phó khẩn cấp và sổ bảo hành VinFast VF 3, kèm URL và SHA256 đã kiểm tra.
- `raw/<doc_id>.pdf` hoặc `.md`: tài liệu gốc/cache, không commit.
- `raw/vinfastvn/`: HTML gốc và Markdown do scraper trang xe `vinfastvn.py` tạo.
- `processed/vinfast_cars/car_urls.json`: danh sách trang xe lấy từ API sản phẩm khi tự discovery hoặc chạy `--list-urls`.
- `processed/vinfast_cars/<slug>/sections.json` và `sections.md`: nội dung từng xe, kèm bảng giá, khuyến mại, bảng và link ảnh thông số.
- `raw/vinfast_locators/`: JSON gốc do scraper địa điểm `locators.py` tải từ CDN.
- `raw/vinfast_locators/*.meta.json`: nguồn, số dòng, checksum và ngày tải locator.
- `processed/vinfast_locators/ingest/<run_id>/`: JSONL đã chuẩn hóa, dòng bị từ chối và report ingest vào bảng `locations`.
- `processed/chunks.jsonl`: chunk đúng contract, không commit.
- `processed/snapshot.json`: checksum nguồn, cấu hình và ID snapshot, không commit.

## Thu thập toàn bộ trang xe từ vinfastvn.vn

Chạy từ root repo trong terminal VS Code (Linux/macOS):

```bash
cd app/team-4.1
source .venv/bin/activate

# Chỉ xem và lưu danh sách URL, chưa tải trang xe
python -m scripts.scrape vinfastvn --list-urls

# Tự lấy danh sách URL rồi crawl toàn bộ trang xe API trả về
python -m scripts.scrape vinfastvn

# Hoặc chỉ crawl một trang cụ thể
python -m scripts.scrape vinfastvn https://vinfastvn.vn/vinfast-vf-2/
```

Nếu chưa activate, gọi `.venv/bin/python` thay cho `python` từ `app/team-4.1/`.
Cách chuẩn bị môi trường và activate trên Windows nằm trong
[README của app](../../app/team-4.1/README.md#setup).

Scraper đọc WooCommerce Store API, lấy trường `permalink`, đọc đủ các trang và loại
URL trùng. Mỗi trang xe được lưu thành:

```text
raw/vinfastvn/vinfastvn-<slug>.html
raw/vinfastvn/vinfastvn-<slug>.md
processed/vinfast_cars/<slug>/sections.json
processed/vinfast_cars/<slug>/sections.md
```

Ví dụ `<slug>` là `vinfast-vf-2`. `--out PATH` chỉ đổi thư mục processed; raw vẫn nằm
trong `DATA_DIR/raw/vinfastvn/`. Nội dung gồm giá và điều kiện, khuyến mại, đoạn văn,
bảng thông số/nội thất/an toàn và link ảnh thông số. Các trang Green có bố cục một mục
Tổng Quan vẫn giữ được heading con, dòng ngắn và bảng; phần tính phí/trả góp được bỏ.
Thông số trong ảnh chưa OCR, ảnh chưa được tải thành file riêng. Scraper đánh dấu
`official_vinfast_domain: false`; cần đối chiếu giá/thông số với nguồn chính thức.

Kết quả ngày 06/11/2026: **15/15 URL**, có 15 HTML và 15 Markdown. Xem
[danh sách URL](processed/vinfast_cars/car_urls.json),
[thư mục raw](raw/vinfastvn/) và
[báo cáo kiểm tra](processed/vinfast_cars/crawl-report.json).
Báo cáo này được tổng hợp sau lần chạy, CLI chưa tự tạo/cập nhật `crawl-report.json`.
Các artifact bị gitignore nên chỉ có trên máy đã crawl. Lỗi request/parsing làm CLI
dừng; file đã hoàn thành vẫn được giữ. Chạy lại sẽ tải và ghi lại các trang được chọn.
Thu thập trang xe chưa tự thêm vào manifest hay ingest vào DB.

## Ingest tài liệu PDF/Markdown

Nạp hai tài liệu VF 3 đã có trong `raw/` (chạy từ `app/team-4.1/`, sau khi cấu hình
`DATABASE_URL` và chạy migration):

```bash
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/sources.yaml
```

Trên máy chưa có PDF, thêm `--fetch` để tải từ URL trong manifest và kiểm tra checksum.
`manifest/sample.yaml` vẫn là bộ mẫu Theon riêng dùng chung cho team.

## Ingest địa điểm locator

Nạp locator bằng CLI riêng (từ `app/team-4.1/`), không dùng manifest PDF/Markdown:

```bash
python -m scripts.ingest_locations --input ../../data/team-4.1/raw/vinfast_locators/vinfast-locators-2540.json --dry-run
python -m scripts.ingest_locations --input ../../data/team-4.1/raw/vinfast_locators/vinfast-locators-2540.json
```

Thay tên file theo generation thực tế. Cần chạy migration và cấu hình `DATABASE_URL`
trước khi nạp thật; xem [hướng dẫn locator](../../app/team-4.1/docs/LOCATIONS.md).

Chỉ commit manifest và dữ liệu test nhỏ không nhạy cảm. Fixture contract là dữ liệu
giả lập, không dùng làm kết quả thực nghiệm thật. Không sửa artifact của team khác
nếu chưa thống nhất; sản phẩm phát triển liên tục qua 5 tuần.
