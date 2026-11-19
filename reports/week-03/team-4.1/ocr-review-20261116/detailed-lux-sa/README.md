# Đối chiếu ảnh nguồn Lux SA — toàn bộ 218 trang

Cập nhật 2026-11-17. Bản mới nhất: **review-v15**.

Đã mở và đối chiếu toàn bộ 218 trang PDF: phần chữ/bảng của **PDF1–217** đã có bản
chép sau sửa; **PDF218 chỉ xác nhận được tiêu đề**, chưa xác minh được số liệu sơ
đồ cầu chì vì ảnh gốc quá nhỏ. Chưa có người duyệt độc lập; chưa chốt toàn bộ nội
dung đủ dùng làm dữ kiện hoặc đưa vào DB/index.

## Mở bản để đối chiếu

[Mục lục review-v15](../../../../../data/team-4.1/processed/ocr/lux-sa2-0-2019-459e41a8/review-v15/READY.md)
liên kết tới ảnh PDF, text sau sửa và nhật ký của từng trang. Các phiên bản cũ và
OCR raw giữ nguyên. Các file pdf-001.txt…pdf-218.txt được lưu trong Git.

| Trang PDF | Sửa quan trọng đã đối chiếu nguồn |
|---|---|
| 10–14 | Khôi phục số chú giải nút điều khiển, các dòng bị mất và trang tham chiếu. |
| 44–52 | Sửa 13/36kg, 13tuổi; phục hồi các cột ghế, nhóm I/II/III, mã ISO và bảng ghế trẻ em. |
| 81–82 | Đã giải quyết 7 marker ký hiệu; dùng tên mô tả trong ngoặc vuông và giữ ảnh ký hiệu gốc. |
| 84–85 | Giữ nút 3giây thay vì5; vị trí tay3giờ/9giờ thay vì5giờ/9giờ. |
| 96/99 | Khoảng cách rửa cảm biến tối thiểu30cm, không phải50cm. |
| 106/112 | Phân biệt giá trị26.5°C trong ảnh ví dụ với dải cài đặt16–32°C viết trong hướng dẫn. |
| 117 | Ổ cắm230V, không phải250V. |
| 134 | Độ dốc33% bị đọc thành55%; giữ nguyên các câu nguồn có cách viết bất thường. |
| 149 | Chép riêng hai bảng AWD/RWD, các ô áp suất khác nhau, bar/kPa và ô trống. |
| 150/152 | Gai lốp mùa hè3mm, không phải5mm; chạy rà lốp300km, không phải500km. |
| 163–165 | Khôi phục ○/● kiểm tra/thay thế, mốc36tháng và các ô gộp lịch bảo dưỡng. |
| 176–177 | Khôi phục các đoạn bị mất về sạc ắc quy, cầu chì và đèn cảnh báo nguy hiểm. |
| 190 | Mô-men350 thay vì550, trục trước1.305kg thay vì1505, chiều cao1.773mm thay vì1.775, cơ sở2.933mm thay vì2.955. |
| 191–192 | Dầu4,75L thay vì475; bình85±2L; offset53/37 thay vì55/57; giữ hai mã kiểu xe và từng chu trình tiêu thụ. |
| 198/201 | Ví dụ giờ23:59 thay vì25:59; đèn chào30giây thay vì50giây. |
| 196/211–217 | Khôi phục tên mục, cấu trúc mục con và số trang bị cắt/mất trong mục lục. |

[review-log.json](../../../../../app/team-4.1/resources/ocr/lux-sa2-0-2019-459e41a8/review-log.json) có đủ218 bản ghi, phạm vi thực tế, baseline và
SHA text trước/sau cho từng trang. PDF1/2 không in số trang; PDF218 không có số
trang in. Không tự suy ra trang in từ thứ tự PDF khi nguồn không có.

## Biểu tượng và các bảng

Tên ký hiệu hoặc nhãn ảnh đặt trong ngoặc vuông là diễn giải reviewer, không phải
chữ nguyên bản. Các nhãn nút, biểu tượng và hình vẫn cần xem cùng ảnh nguồn.
Các giá trị ví dụ hiển thị trên UI không được gán thành thông số xe.

[pending-symbols.json](pending-symbols.json) giữ tên file lịch sử nhưng 7/7 mục đã
có trạng thái source_symbol_compared, có căn cứ, tọa độ và SHA ảnh cắt. Không còn
marker ⟦S81-1⟧…⟦S82-4⟧ trong text mới.

[table-evidence.json](table-evidence.json) ghi ảnh cắt, source SHA, bbox và SHA ảnh
của bảng áp suất149, bảo dưỡng163–165 và thông số190–192. Trang READY tương ứng
có ảnh cắt để đối chiếu. Ảnh local không lưu Git; có thể tái tạo từ đúng PDF và bbox.

Bảng chép Markdown, giữ ô trống/ô gộp, đơn vị và thứ tự cột. Các cột kế thừa từ
trang trước hoặc nhãn vị trí reviewer được ghi rõ. Không tự gán tên trục hay ghép
cấu hình lốp ngoài nguồn ở PDF149. Không gộp các loại bánh, kiểu xe hoặc giá trị
mâu thuẫn giữa các bảng. Việc xác định đời/phiên bản cho structured facts là bước
xác minh riêng, chưa được làm chỉ bằng review OCR này.

## Ngoại lệ còn lại: PDF218

[fuse-evidence.json](fuse-evidence.json) ghi hai ảnh gốc154×217 và155×216pixel,
mỗi ảnh lặp4lần trong PDF, cùng SHA và các vị trí đặt. Không có lớp chữ bảng đủ
để kiểm số cầu chì. Chỉ sửa tiêu đề và giữ sơ đồ gốc, **không suy đoán các giá trị**
hoặc lấy số từ tài liệu khác. Cần bản sơ đồ rõ hơn để xác minh phần này.

## Kiểm tra và tái chạy

[checks.json](checks.json) ghi đối chiếu source SHA, SHA baseline/text sau sửa,
nhật ký correction, cấu trúc cột, các giá trị đã kiểm và liên kết218 trang. Các
kiểm tra kỹ thuật này không phải phép đo độ đúng từng ký tự hoặc duyệt độc lập.
Queue nghi vấn tự động vẫn được giữ bảo thủ; trạng thái đọc ảnh căn cứ review-log.
Câu chữ nguồn bất thường được giữ nguyên và ghi chú, không sửa theo kiến thức ngoài.

`corrections.json` áp dụng theo thứ tự trên **raw shared-v1**, không áp lại lên
các bản review. Đoạn cũ phải khớp chính xác đúng một lần. Từ app/team-4.1:

```bash
python -m scripts.review_ocr --source <PDF-Lux-SA> --bundle <raw-shared-v1> \
  --output <thu-muc-moi> --corrections <detailed-lux-sa/corrections.json>
```

Đợt này sửa dữ liệu, corrections và báo cáo; không đổi thuật toán OCR, không thêm
VLM vào pipeline và không ingest DB/index. Fadil và Lux A giữ nguyên trong lượt này.
