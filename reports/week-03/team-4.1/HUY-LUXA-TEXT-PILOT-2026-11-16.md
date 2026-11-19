# Huy — OCR chữ hướng dẫn và cảnh báo Lux A2.0

Ngày 2026-11-16. Đây là thử nghiệm local; chưa ingest DB, embedding hay thay index.

Đã xem ảnh và chọn 5 trang PDF: 10, 16, 30, 50, 70 (10 trang sách 18–19,
30–31, 58–59, 98–99, 138–139). Chép trước OCR 10 đoạn ngắn: 5 cảnh báo và
5 hướng dẫn. Có trang chữ kèm hình, số liệu, danh sách bước, hộp cảnh báo. Nguồn
và checksum giữ nguyên như pilot OCR bảng. Chưa có người review độc lập bản chép.

## Thay đổi code

- Thêm `experiments/team-4.1/w03-ocr-luxa/text_pilot.py`: render 300 DPI, loại
  running header/footer và dải chữ dọc theo vùng cố định; so đọc cả body với tách
  hai cột. Giữ crop bbox PDF, TXT, TSV, thời gian và cấu hình OCR từng lượt.
- Thêm `text_gold.json`: đoạn mẫu và số trang sách để review trực tiếp với nguồn.
- Thêm `text-results-20261116.json`: snapshot metric và căn chỉnh; ảnh, TXT/TSV
  đầy đủ vẫn ở processed local. README bổ sung lệnh chạy và giới hạn phép đo.
- Không đổi code ứng dụng, schema, requirements hoặc index.

## Kết quả

Tổng 50 lượt OCR trên 10 nửa trang: mỗi nửa có body PSM3 và 2 cột × PSM3/6.
Chỉ đánh giá nội dung 10 snippet (821 ký tự sau NFC/gộp whitespace); không coi đây
là CER toàn bộ trang. Khoảng cách chỉnh sửa tìm đoạn liên tục phù hợp nhất trong
text OCR, bỏ qua chữ thừa ngoài đoạn; không đo hallucination hoặc completeness.

| Cách đọc | Đoạn exact / 10 | Minimum substring CER | Cảnh báo exact / 5 |
|---|---:|---:|---:|
| Cả body, PSM3 | 3 | 1,34% | 1 |
| Hai cột, PSM3 | 4 | 0,97% | 1 |
| Hai cột, PSM6 | 3 | 1,10% | 0 |

PSM3 hai cột là ứng viên tốt nhất trong mẫu development này, chưa phải kết luận
cho toàn cuốn. CER cảnh báo của cấu hình này là 1,31%, hướng dẫn là 0,55%.

## Đối chiếu và lỗi còn lại

- Trang 19: cảnh báo trẻ/người/vật nuôi khóa cửa từ trong xe và bước bật 2 ngàm
  thay pin khớp đoạn mẫu; chưa review toàn bộ trang.
- Trang 30: TXT thô giữ từ “không” ở đầu cảnh báo nhưng viết thường thay “Không”,
  “đang” thành “dang”, “và” thành “va”. Không gọi đây là mất từ phủ định. Đoạn căn
  chỉnh có thể bỏ ký tự đầu để đạt khoảng cách tối thiểu; phải xem TXT thô.
- Trang 59: câu giảm tốc dưới 3km/h khớp; cảnh báo khi lên/xuống dốc có sai
  hoa/thường và ký hiệu từ icon. Không tự xóa icon rồi kết luận cảnh báo đã đạt.
- Trang 98: “50 m” thành “5O m”, trong khi 15 km/h giữ đúng. Đây là lỗi số liệu
  cần review, không đổi O thành 0 hàng loạt.
- Trang 139: câu đóng nắp nhiên liệu khớp; cảnh báo tràn nhiên liệu sai dấu “và”.

Crop cột theo tỷ lệ cố định của Lux A2.0, chưa tự nhận layout. Chưa xác minh đầy đủ
thứ tự đọc, chữ trong hình, hay nội dung ngoài 10 snippet. Gold chưa được review độc
lập. Không dùng điểm thấp để coi các cảnh báo an toàn đã được nghiệm thu.

## Quyết định và bước tiếp

Chưa chạy OCR cả 108 trang để phát hành corpus. Giữ columns_psm3 làm cấu hình ứng
viên, bổ sung kiểm bất đồng chữ/số và tập đoạn được người review, sau đó kiểm trên
trang mới chưa dùng chọn cấu hình. Kết quả có thể dùng lập kế hoạch OCR và review;
chưa là nguồn facts hay hướng dẫn khách hàng đã được xác minh.

Đã chạy script thực tế và Ruff/whitespace checks. Commit riêng phần code, gold,
kết quả mẫu và tài liệu này; không đưa các thay đổi API/catalog/eval có sẵn vào cùng.
