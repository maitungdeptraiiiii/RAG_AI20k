# Review OCR theo trang — 2026-11-16

Bổ sung: [đối chiếu kỹ toàn bộ chữ/bảng toàn bộ218 trang Lux SA; sơ đồ218 chưa xác minh số liệu](detailed-lux-sa/README.md).
Bổ sung 2026-11-17: [Fadil đã đối chiếu nguồn 214/214 trang, gồm kiểm lại hình 52/172/174; chờ duyệt độc lập](detailed-fadil/README.md).
Các thống kê dưới đây lưu kết quả lượt quét trước; phạm vi review mới ghi riêng.

**Kết luận: chưa đạt để đưa toàn bộ OCR vào facts/RAG.** Đã quét tự động từng
trang của Fadil và Lux SA2.0, tìm thấy lỗi thật về thứ tự cột và số trong hướng dẫn
an toàn. Không có phép đo character accuracy hoặc duyệt độc lập toàn bộ nội dung.
Lux A giữ bản review-ready trước đó, không quét lại trong đợt này.

| Sách | Đã quét tự động | Trang còn nghi vấn | Số nghi vấn | Sửa đối chiếu ảnh nguồn |
|---|---:|---:|---:|---:|
| Fadil | 214/214 | 112 | 255 | 17 phép thay chính xác |
| Lux SA2.0 | 218/218 | 59 | 120 | 16 phép thay chính xác |

Nghi vấn không đồng nghĩa lỗi thật; không có nghi vấn cũng không chứng nhận đúng.
Hai engine có thể cùng sai hoặc bỏ sót chữ, dấu, ký hiệu, đơn vị và bảng.

## Những lỗi đã xác nhận và sửa

- Fadil: 36 trang được sửa cách nhận đường chia ba cột cạnh khung cảnh báo, tránh
  ghép các câu ở ba cột thành một dòng. PDF41 (trang in39) sửa thêm nhãn CẢNH BÁO,
  CHÚ Ý, “tấm đệm”, “kẹt”, “Lưu ý” và chữ hoa sai giữa câu.
- Lux SA: PDF44 sửa 15 → 13 tuổi; PDF46/48 sửa 15 → 13kg; PDF48 sửa nhóm III
  56 → 36kg. PDF31 sửa tham chiếu trang37/39; các lỗi số thứ tự, hàng ghế và mã
  ISO/R3 được sửa ở đúng dòng đã đối chiếu.
- Các sửa tự động từ lớp chữ PDF chỉ áp dụng cho token số ở cùng vị trí hình học;
  từ chối lớp chữ mâu thuẫn. Không lấy số của engine thứ hai làm đáp án mặc định.

33 phép thay nguồn có doc_id + SHA PDF + trang + số lần khớp, tách riêng theo sách:
[fadil-corrections.json](fadil-corrections.json),
[lux-sa-corrections.json](lux-sa-corrections.json).
[35 quyết định crop nguồn](source-crop-decisions.json) ghi cả những chỗ đã xem nhưng
chưa áp dụng. Không tự thay mọi lần xuất hiện của một số trong cuốn sách.

## Phạm vi xem ảnh thực tế

Quét thuật toán: đủ432 trang. Xem bố cục bằng ảnh contact sheet: Fadil PDF1–72,
chỉ đánh giá bố cục; không coi là đọc từng chữ. Xem ảnh toàn trang Fadil41 và đối
chiếu một phần text. Đối chiếu 35 crop được ghi rõ trong file quyết định nguồn.
**Chưa xem từng chữ trên ảnh của toàn bộ432 trang.** Các crop/bố cục chưa xem
không được đánh dấu đã review. [pages.csv](pages.csv) có một dòng cho mỗi trang,
ghi phạm vi thực tế và trạng thái chờ duyệt độc lập.

## Mở bản sau sửa để đối chiếu PDF

Các bundle dưới đây nằm local, không nằm trong Git:

- [Fadil — review-v5](../../../../data/team-4.1/processed/ocr/fadil-2019-caec6dfd/review-v5/READY.md).
- [Fadil PDF41](../../../../data/team-4.1/processed/ocr/fadil-2019-caec6dfd/review-v5/pages/pdf-041/READY.md).
- [Lux SA — review-v4](../../../../data/team-4.1/processed/ocr/lux-sa2-0-2019-459e41a8/review-v4/READY.md).
- [Lux SA PDF44](../../../../data/team-4.1/processed/ocr/lux-sa2-0-2019-459e41a8/review-v4/pages/pdf-044/READY.md).
- [Ảnh crop nghi vấn](../../../../data/team-4.1/processed/ocr/review-proofs/):
  items.json chứa doc_id, trang và tọa độ nguồn; issue-NN.png dùng để đối chiếu,
  không phải bằng chứng tất cả ảnh đã được xem.

Mỗi READY trang có ảnh nguồn, text sau sửa và liên kết raw. page.json phân biệt
changes, resolved_issues và issues đang chờ. [pending-issues.json](pending-issues.json)
lưu375 nghi vấn còn lại. Ưu tiên số an toàn, bước thao tác, bảng và các trang raw
có cảnh báo coverage/low_text dù queue số không có vấn đề. Header/footer vẫn có
thể lẫn vào nội dung; chưa có nghiệm thu cấu trúc bảng/hình toàn bộ.

## Thay đổi code và kiểm tra

Thêm module `src/ingestion/ocr/review.py`, CLI `scripts/review_ocr.py`, tests và
hướng dẫn trong app/docs/OCR.md. Đọc lại TSV, lớp chữ PDF và ảnh; xuất output mới,
không ghi đè OCR gốc. Identity bao gồm SHA code, helper, nguồn, raw run và corrections.

- 22 unit tests contract/review pass; Ruff pass. Tests kiểm logic, không đo độ đúng OCR.
- Audit lại raw: đủ214+218 trang; checksum artifact, nguồn, tọa độ và link pass.
- Kiểm source identity, code SHA, link và sự có mặt của các replacement mới trên
  đủ432 trang output pass. Tổng hợp ở [summary.json](summary.json).
- Chưa ingest vào DB/index; cần giải quyết queue và review nguồn trước khi dùng
  làm dữ kiện. Bản cũ/raw giữ nguyên để đối chiếu.

Tái chạy từ app/team-4.1: `python -m scripts.review_ocr --source <PDF> --bundle
<shared-v1> --output <thư-mục-mới> --corrections <file-theo-sách>`. Cần thư mục mới
khi code/helper hoặc corrections đổi; xem app/docs/OCR.md cho chi tiết.
