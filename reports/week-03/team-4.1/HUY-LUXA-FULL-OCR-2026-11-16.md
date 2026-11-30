# Lux A2.0 — OCR toàn cuốn để Huy kiểm thủ công

Đã xử lý 108/108 trang PDF Lux A2.0 vào ngày 2026-11-16. Đây là bản OCR nháp
chưa duyệt, không phải 108 trang đã kiểm chất lượng. Chưa OCR toàn bộ Fadil/Lux SA2.0,
chưa ingest, embedding, ghi facts hoặc thay index.

## Mở kết quả

Từ root repo, mở file local:

`data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/full-book/REVIEW.md`

Trong mục lục bấm trang PDF cần kiểm. Mỗi `pages/pdf-NNN/REVIEW.md` có ảnh gốc
toàn trang PDF, text OCR theo cột, text OCR cả vùng và chỗ ghi chú review. Có thể
bật Markdown Preview trong IDE để xem ảnh cạnh nội dung. Nếu ảnh preview khó đọc,
mở ảnh crop 300 DPI cùng thư mục hoặc mở trực tiếp PDF nguồn:

`data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf`

Dùng số **trang PDF** để nhảy đến nguồn. Mỗi trang PDF thường chứa hai trang sách;
đọc số trang in trên ảnh, không suy bằng công thức.

## Ưu tiên kiểm

1. PDF 105–106: số từ giữa đọc theo cột và cả vùng chênh lớn; có khả năng layout
   khác, cần so cả hai TXT và PDF trước khi chọn.
2. PDF 94–95: bảng thông số/tiêu thụ nhiên liệu; các lỗi số, đơn vị và mã phiên bản
   đã ghi nhận trong pilot. OCR theo cột không phục hồi bảng thành dữ kiện xác minh.
3. PDF 16, 30, 50, 70: cảnh báo và hướng dẫn; kiểm phủ định, số, đơn vị và thứ tự đọc.
4. PDF 8, 63, 93, 96, 108: ít chữ, cần xác nhận trang hình/trống hay OCR bỏ sót.
5. Các trang còn lại: chưa review, không mặc định đạt vì không có cờ cảnh báo.

## File trong mỗi trang

- `source.png`: toàn trang PDF ở 110 DPI để đối chiếu bố cục.
- `columns.txt`: bản nháp theo thứ tự trái/cột 0/cột 1, phải/cột 0/cột 1.
- `body.txt`: OCR mỗi nửa trang, chưa tách cột; dùng để đối chiếu phần có thể bỏ sót.
- `native.txt`: text đã có trong PDF, giữ nguyên để tham chiếu.
- `left-body`, `left-column0/1`, `right-body`, `right-column0/1`: mỗi vùng có PNG
  300 DPI, TXT, TSV; TSV giữ box/confidence từng token.
- `page.json`: bbox vùng trong tọa độ PDF, metadata và output OCR. Pixel TSV nhân
  72/300 và cộng gốc bbox tương ứng để về tọa độ PDF.

Có thể ghi lỗi vào phần review cuối REVIEW.md từng trang: vị trí, text OCR, text
đúng nhìn từ PDF và người/ngày kiểm. Chưa sửa trực tiếp TXT/TSV thô để giữ bằng chứng.
Không tự động đổi trạng thái reviewed trong metadata chỉ vì đã mở trang.

## Thay đổi code và kiểm tra

Thêm `experiments/team-4.1/w03-ocr-luxa/full_book.py`: chạy toàn bộ cuốn, 4 subprocess
OCR đồng thời (mỗi process 1 thread), render chỉ trên main thread, checkpoint theo
trang để tiếp tục sau lỗi, sinh mục lục và trang đối chiếu Markdown. Bổ sung README
và snapshot tổng kết `full-book-summary-20261116.json`. Không đổi app/DB/index.

Cấu hình: Tesseract 5.3.4, vie+eng, PSM3, 300 DPI. Crop theo tỷ lệ cố định từ mẫu
Lux A2.0; có thể bỏ nội dung ngoài vùng hoặc làm sai thứ tự trên layout khác. Đây là
lý do giữ cả ảnh full-page, native text và hai cách OCR, không tự chọn kết quả đúng.

Tổng thời gian lệnh: 158,22 giây trong môi trường lần chạy này. Bản theo cột có
44.651 từ, bản cả vùng 44.915 từ; số từ không đo chất lượng. Có 648 lượt OCR,
648 TSV và 756 PNG. Kiểm tra tất cả artifact được liệt kê trong page.json đều tồn
tại, header TSV hợp lệ, đủ 108 trang, các link review/ảnh không hỏng và SHA256 nguồn
khớp. Ruff và whitespace checks đạt. Chưa đối chiếu thủ công toàn bộ nội dung.

Artifact ảnh/text lớn ở processed local, không nằm trong commit. Commit chứa code,
hướng dẫn, báo cáo và snapshot tổng kết nhỏ. Không stage các thay đổi API/catalog/eval
có sẵn. Cần sao lưu thư mục full-book nếu chuyển máy; clone Git không có các ảnh/TXT
này. Có lệnh chạy lại trong README của experiment.
