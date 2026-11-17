# Lux A2.0 — bản OCR đã tự kiểm để Huy review lại

Đã hoàn tất xử lý lại 108/108 trang PDF. Đánh giá của trợ lý: **đủ tốt cho lượt
review thủ công tiếp theo**, chưa nghiệm thu OCR từng ký tự cả cuốn, chưa duyệt
facts hay phát hành corpus. Không dùng chỉ số mẫu để khẳng định độ đúng toàn bộ.

## Mở bản mới

`data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/review-ready/READY.md`

Chọn trang PDF rồi bật Markdown Preview: có ảnh nguồn toàn trang, text sau đối
chiếu và link đến raw/nhật ký sửa. Đây là mục lục thay thế bản full-book/REVIEW.md
trước đây. Bản cũ vẫn giữ để so sánh. Source PDF không bị thay đổi.

## Đã sửa gì

1. Trang PDF 1 và 108 là trang đơn; các trang 2–107 là trang đôi. Bản trước chia
   đôi tất cả các trang rồi cắt cột cố định, gây lỗi đáng kể. Bản mới dùng hình học
   trang và layout tự nhiên, tách khối toàn chiều rộng với đoạn hai cột bên dưới.
2. Thêm Tesseract best cho chữ tiếng Việt; dùng PP-OCRv5 Latin chạy local để đối
   chứng dòng, tọa độ và số/mã. Không dùng VLM hoặc LLM để tự sửa số. Giữ raw và
   từng thay đổi; lựa chọn engine vẫn là heuristic, không phải bằng chứng xác minh.
3. Sửa bộ đọc TSV dùng QUOTE_NONE để dấu ngoặc kép trong text không ghép các dòng
   TSV thành một token. Mục lục được ghép nhãn với số trang theo vị trí, không đọc
   hết nhãn rồi mới đến số như bản thử trước.
4. Bảng giữ ranh giới ô, phục hồi nét mảnh và vòng tròn kiểm tra/thay thế từ pixel.
   Icon cảnh báo đỏ không lẫn vào câu. Chữ OCR trong hình giữ riêng có bbox/xref,
   tránh xem logo/nhãn hình không đọc được như câu hướng dẫn.
5. Các chỗ tự đối chiếu ảnh và sửa trực tiếp được ghi ở source_corrections.json.
   Trang 1, 23, 24, 94 có bản chép theo nguồn; bảng ô gộp được ghi chú layout rõ.
   Có correction nhỏ ở trang 2, 16, 80, 95, 106, 107. Không tính chúng là cải thiện
   độ chính xác thuần của engine; không ghi đè raw. Actor là trợ lý, không giả làm
   người review độc lập.

## Đã tự kiểm đến đâu

Đã đối chiếu trực tiếp ảnh nguồn ở PDF 1, 2, 11, 16, 23, 24, 40, 50, 80, 81,
94, 105, 106, 107, 108; kiểm bảng PDF95 với ảnh đã xem ở vòng thử trước. Có 10
đoạn development và 6 đoạn kiểm thêm (hướng dẫn, cảnh báo và số liệu) chép từ ảnh.
Chưa kiểm từng chữ tất cả 108 trang. Các hình không rõ giữ raw/ảnh, không đoán.

| Tập đoạn mẫu | Trước correction trực tiếp theo nguồn | Sau xử lý/đối chiếu |
|---|---:|---:|
| 10 đoạn development, 821 ký tự | 9/10 exact; minimum substring CER 0,24% | 10/10 exact |
| 6 đoạn kiểm thêm, 808 ký tự | 4/6 exact; minimum substring CER 0,50% | 6/6 exact |

Hai đoạn chưa exact trong tập thêm do icon chen vào câu; sau nhận diện icon đỏ
thì khớp. Một câu development được sửa dấu sau khi đối chiếu PDF. Số/đơn vị đã
kiểm ở các chỗ lỗi cũ: 50 m, 5 L, 70 + 3%, 2.330, sáu ô tiêu thụ nhiên liệu và
các số trang mục lục đã nêu. Đây là kiểm điểm cụ thể, không bảo đảm mọi số trong
sách. Metric tìm đoạn gần nhất bỏ qua chữ thừa ngoài đoạn; không đo completeness,
hallucination toàn trang hay độ đúng quan hệ mọi ô bảng.

Kiểm kỹ thuật tự động: đủ 108 trang, đúng SHA256 nguồn; toàn bộ bbox dòng nằm trong
PDF; các link review/ảnh hợp lệ; 428 TSV Tesseract ở bản layout mới đọc được, không
lỗi quote hoặc text TSV rò vào kết quả. Ruff và whitespace check đạt.

## Điểm vẫn cần Huy xem

- PDF107, trang sách 213: sơ đồ cầu chì là ảnh nhúng rất nhỏ, khoảng 131–133 ×
  154–189 pixel mỗi mảnh. Không thể xác nhận nhãn bên trong từ nguồn này. Bản đọc
  chính có chú thích và link ảnh; OCR rác vẫn giữ riêng, không dùng suy định mức.
- Bảng ghế trẻ em, bảng bảo dưỡng, thông số có mã/ô gộp: review bản chép và raw so
  với PDF trước khi nhập facts. Không suy năm xe hay phiên bản từ tên file.
- Còn thể có lỗi dấu/case/ký hiệu trong các đoạn chưa chép chuẩn. Chưa chứng minh
  đủ điều kiện phục vụ RAG hay phát hành; bước này bàn giao cho Huy kiểm lại.

## Code và lưu trữ

Thêm layout_v2.py, hybrid_book.py, table_grid.py, prepare_review.py, audit_bundle.py;
requirements riêng cho experiment, mẫu kiểm thêm, correction có provenance và
snapshot kết quả. Hướng dẫn tái lập trong experiments/team-4.1/w03-ocr-luxa/README.md.
Dependency/model cài riêng /tmp, không đổi requirements app. Không sửa agent/API,
DB, index, .env hoặc các thay đổi có sẵn trong workspace. Không gửi PDF ra dịch vụ
OCR bên ngoài. Fadil/Lux SA2.0 chưa chạy toàn bộ trong lượt này.

Ảnh/TXT/TSV/JSON lớn nằm local trong processed; không nằm trong Git. Commit chứa
code, hướng dẫn, correction và snapshot tổng kết để review. Muốn chuyển máy cần
sao lưu processed hoặc chạy lại theo README; clone Git không chứa bộ ảnh/text này.

## Review lại theo trang Huy đang xem

Đã đối chiếu thêm PDF25 và PDF27 với ảnh gốc (trang sách 48–49 và 52–53).

- PDF25: còn lỗi đáng kể ở mã phê duyệt ghế trẻ em, nhóm cân nặng và liên kết các
  hàng bảng; không coi bản OCR tự động của trang này là đúng. Đã chép lại theo ảnh
  vào reviewed/pdf-025.txt và đăng ký correction cả trang. Giữ đúng cả chỗ PDF viết
  “Bitrax” trong đoạn mở đầu, không sửa tên theo kiến thức bên ngoài.
- PDF27: nội dung hướng dẫn chính đọc được; mất số thứ tự bước 4–5 và thừa ký tự
  “ma”. Đã sửa đúng đoạn theo ảnh gốc, lưu old/new trong source_corrections.json.
- Các tab REVIEW.md mà Huy đang mở là OCR trước đối chiếu nguồn; bản để kiểm tiếp
  là READY.md. prepare_review.py nay thêm banner dẫn từ REVIEW.md sang READY.md,
  giữ nguyên nội dung raw và ghi chú của người dùng.

Đánh giá sau vòng này: phù hợp để đọc và tiếp tục review thủ công; vẫn chưa đủ cơ
sở duyệt hàng loạt để nhập facts/RAG. Việc phát hiện thêm lỗi ở mẫu mới cho thấy
16 đoạn khớp không chứng minh độ đúng toàn cuốn. Các bảng mã/số và cảnh báo vẫn
cần reviewer kiểm, không gán trạng thái toàn bộ “đã duyệt”. Đã chạy lại bộ dựng
review, audit đủ 108 trang, Ruff và whitespace checks sau sửa.
