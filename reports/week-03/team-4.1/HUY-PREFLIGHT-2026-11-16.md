# Huy — kiểm tra trước triển khai tuần 3, ngày 2026-11-16

## Phạm vi và bằng chứng

Nhánh: `feat/team-4.1/w03-corpus-pipeline`. Kiểm tra local bằng công cụ sẵn có; chưa sửa code, cài thư viện, OCR, ghi DB, embedding hoặc kích hoạt index/snapshot. Chưa truy vấn DB; số liệu sau không đại diện corpus đang phục vụ.

Đã chạy `python -m scripts.prepare_ingest --no-rebuild-profiles` từ app/team-4.1 bằng .venv. Exit 1 do còn đầu vào chưa đạt. Báo cáo máy sinh tại `data/team-4.1/processed/ingest_ready/REPORT.md`, chi tiết `report.json`, lineage `provenance.jsonl`. Các artifact này là dữ liệu local, có thể không được Git theo dõi.

## Kết quả đầu vào

- 104 mục catalog được công cụ xét: 43 file hiện diện, 61 mục missing_file; 39 ready, 3 needs_ocr, 1 duplicate. Có 40 mục qua kiểm kỹ thuật nếu tính cả bản trùng; không tương đương 40 tài liệu độc lập.
- Manifest khách hàng chỉ có 22 tài liệu: President, một manual khác và 20 sổ bảo hành.
- 15 hồ sơ vinfastvn qua kiểm kỹ thuật nhưng không thuộc manifest khách hàng mặc định.
- 30 mục sales thiếu file ở đường resolver mong đợi. Không tải/nạp toàn bộ: cần lọc chương trình ô tô còn hiệu lực theo yêu cầu tuần 3.
- 9 brochure thiếu file, ngoài phạm vi; không cần tải để làm thông số tuần này.
- Bản President `president-2020-f51c35b5` trùng checksum với `vinfast-president-2020-manual-vi`; giữ định danh canonical, không ingest cả hai.
- Không thấy checksum_mismatch trong kết quả lần này.

**Chưa dùng documents.yaml hiện tại làm toàn bộ corpus mới.** Có 15 file HDSD HTML trong `processed/manuals/html/` nhưng preflight chỉ xét hai workflow legacy HTML VF3/VF6. Các PDF được báo thiếu không chứng minh xe đó chưa có nguồn HTML. Cần đối chiếu manifest HTML từng xe và bổ sung đường bàn giao trước khi ingest lại toàn bộ.

## Ba tài liệu OCR

Số trang dưới đây là thứ tự trang vật lý PDF, không phải số trang in trên sách. Năm trong doc_id là định danh hiện hữu, chưa phải xác minh năm xe.

| doc_id | Trang | Trung vị từ/trang | Trang dưới 30 từ | Trang không có text |
|---|---:|---:|---:|---:|
| fadil-2019-caec6dfd | 214 | 11.0 | 192 | 4 |
| lux-a2-0-2019-f7c8429f | 108 | 25.0 | 67 | 1 |
| lux-sa2-0-2019-459e41a8 | 218 | 17.0 | 180 | 0 |

Tổng 540 trang. Cả ba file có sẵn, checksum khớp manifest. Đường dẫn `data/team-4.1/raw/manuals/pdf/<doc_id>.pdf`; URL và SHA256 đầy đủ trong provenance/report của preflight.

Chưa thấy dependency OCR trong requirements, không tìm thấy executable tesseract qua PATH. Chưa chạy OCR hoặc kết luận chất lượng OCR. Chuẩn bị mẫu 3 loại cho mỗi cuốn: trang chữ, bảng thông số, trang có hình; chọn trang cụ thể sau khi xem PDF. Khi triển khai giữ nguyên nguồn, checksum, thứ tự trang; xuất OCR riêng, không ghi đè PDF. Kiểm kỹ số, dấu thập phân, đơn vị và liên kết hàng/cột; không dùng VLM.

## Baseline hình HTML bằng parser hiện có

Chạy trực tiếp `read_figures` trên 15 file HTML local. Đây là hình parser nhận diện và bảng chú giải gắn được, **không phải số chunk đã index hoặc độ chính xác tìm kiếm**. Chưa review thị giác mẫu, chưa đo cải thiện spike.

| HDSD | Hình nhận diện | Có bảng chú giải |
|---|---:|---:|
| vinfast-ec-van-2026-manual-vi | 110 | 17 |
| vinfast-herio-green-2026-manual-vi | 237 | 21 |
| vinfast-lac-hong-900lx-2026-manual-vi | 223 | 28 |
| vinfast-limo-green-2026-manual-vi | 194 | 32 |
| vinfast-minio-green-2026-manual-vi | 141 | 20 |
| vinfast-nerio-green-2026-manual-vi | 230 | 1 |
| vinfast-vf-e34-2024-manual-vi | 252 | 1 |
| vinfast-vf-mpv7-2026-manual-vi | 199 | 34 |
| vinfast-vf2-2026-manual-vi | 141 | 19 |
| vinfast-vf3-2026-manual-vi | 181 | 32 |
| vinfast-vf5-2026-manual-vi | 244 | 21 |
| vinfast-vf6-2026-manual-vi | 273 | 41 |
| vinfast-vf7-2026-manual-vi | 267 | 41 |
| vinfast-vf8-2026-manual-vi | 289 | 42 |
| vinfast-vf9-2026-manual-vi | 294 | 39 |

Tổng: 3275 hình, 389 có bảng chú giải (11.9%). Không đồng nhất số này với 2.915 hình/374 chunk trong bản rà soát cũ vì khác phép đo và phạm vi.

Ưu tiên review VF e34 và Nerio Green (mỗi tài liệu chỉ một hình có bảng chú giải), rồi VF6 làm mẫu có nhiều chú giải. Phân biệt chú thích trực tiếp và ngữ cảnh heading/đoạn xung quanh; không khẳng định nội dung ảnh chỉ từ heading. Bước sau cần lấy mẫu đối chiếu nguồn trước khi thay parser.

## Git và bước tiếp theo

Các thay đổi đã có trước khi kiểm tra: main.py, manifest/vinfastvn.yaml; file untracked catalog.py, smoke_ui_rag.py, test_catalog_api.py và hai thư mục draft eval tuần 2. Chưa sửa, stage hay commit các thay đổi đó. Báo cáo này là file mới riêng cho Huy.

1. Review PDF và chốt trang mẫu OCR cho ba cuốn; thử công cụ OCR rồi mới chạy 540 trang.
2. Đối chiếu 15 manifest HTML với đường dẫn file hiện có để lập tập corpus đầy đủ; không tự coi PDF thiếu là cần tải lại.
3. Review mẫu hình ở VF e34, Nerio Green và VF6; ghi nguồn, chú giải và ngữ cảnh riêng.
4. Chốt metadata với Nhóm 1 trước khi nối DB; bàn giao nguồn OCR cho Dương khi có.
5. Sau kiểm chất lượng mới ingest/build index; phối hợp người tích hợp kích hoạt snapshot cuối và dùng cùng index cho phục vụ/eval.
