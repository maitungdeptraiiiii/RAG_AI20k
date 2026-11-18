# Lux A — đối chiếu toàn bộ trang nguồn, hoàn tất 2026-11-18

Đã mở trực tiếp **108/108 trang PDF** ở mức render2.1x và đối chiếu bản chữ
`reviewed.txt`. Các bảng nhạy cảm được đọc theo hàng/cột; xem thêm crop áp suất
lốp và bánh xe bên dưới. Đây là lượt đối chiếu của trợ lý, **chờ bạn duyệt độc lập**;
không phải số đo độ chính xác từng ký tự hoặc xác nhận thông số đời/phiên bản xe.

Lỗi đường dữ liệu đã xác định: snapshot cũ dùng `text.txt` trước đối chiếu thay
vì `reviewed.txt`. Bản mới chọn rõ tên bản chữ, phát lại corrections theo trang,
kiểm mọi hash trước khi xuất. Bản OCR thô và các snapshot cũ được giữ nguyên.

- [Mở trang review local](../../../../../data/team-4.1/processed/ocr/lux-a2-0-2019-f7c8429f/source-review-v2/REVIEW.html).
- [PDF nguồn](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf).
- [PDF25: bản chữ](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-025.txt), [mở đúng PDF25](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=25).
- [Nhật ký108 trang](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/review-log.json), [719 sửa đổi theo trang](corrections.json),
  [21 bất thường nguồn](source-anomalies.json), [kiểm chứng](checks.json).
- [Crop áp suất lốp PDF72](072-table.png), [crop header bánh xe PDF94](094-table.png),
  [crop chữ lặp trong nguồn PDF73](073-heat.png).

Các sửa đổi đáng chú ý: phục hồi nhãn nút PDF6–7; giữ đúng phạm vi và mã phê
chuẩn ghế trẻ em PDF23–25; sửa mức tối thiểu1lít ở PDF33; nối lại thứ tự cột
EBD ở PDF46, ngăn chứa ở PDF60/62 và các bước mở nắp nhiên liệu PDF70;
phục hồi bước mở nắp ca pô PDF76 và đoạn cổng sạc/ắc quy/cầu chì bị mất PDF86;
giữ nguyên ○/● và lịch tháng/km trong PDF80–81. Lặp ngữ cảnh bảng tiếp PDF81
được đánh dấu biên tập, không giả là heading gốc của trang đó.

PDF107: mục lục bên trái đọc được nhưng sơ đồ cầu chì bên phải có độ phân giải
quá thấp để xác minh định mức/nhãn. Vẫn loại **cả trang vật lý107** khỏi retrieval.
PDF108 trắng, không tạo chunk. Các nguồn bất thường như tốc độ mở gương20/40kmh,
“khoảng cách10km/h”, câu tải trọng và header bánh xe được giữ nguyên kèm cảnh báo.
Không tự suy/sửa chúng thành hướng dẫn hoặc facts. Mọi `facts_eligible=false`.

## Kiểm chứng hiện tại

Dùng [Data Quickstart](../../../../../app/team-4.1/docs/DATA-QUICKSTART.md) và
[ghi chú sửa PR58](../../../../../app/team-4.1/docs/PR58-REVIEW-FIXES.md).
Runtime kiểm checksum manifest, từng transcript và ảnh tham chiếu. Các verifier
riêng của lượt thử đã bỏ; giữ nhật ký/corrections để truy xuất bằng chứng nguồn.
Bản chép có mô tả icon/hình trong ngoặc; đó là biên tập, không phải nguyên văn.

## Từng trang để bạn kiểm thủ công

| PDF | Bản chữ | Số sửa đổi theo trang | Trạng thái |
|---:|---|---:|---|
| [1](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=1) | [pdf-001.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-001.txt) | 0 | Đã đối chiếu; chờ bạn duyệt |
| [2](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=2) | [pdf-002.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-002.txt) | 4 | Đã đối chiếu; chờ bạn duyệt |
| [3](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=3) | [pdf-003.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-003.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [4](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=4) | [pdf-004.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-004.txt) | 1 | Đã đối chiếu; chờ bạn duyệt |
| [5](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=5) | [pdf-005.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-005.txt) | 0 | Đã đối chiếu; chờ bạn duyệt |
| [6](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=6) | [pdf-006.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-006.txt) | 17 | Đã đối chiếu; chờ bạn duyệt |
| [7](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=7) | [pdf-007.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-007.txt) | 1 | Đã đối chiếu; chờ bạn duyệt |
| [8](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=8) | [pdf-008.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-008.txt) | 1 | Đã đối chiếu; chờ bạn duyệt |
| [9](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=9) | [pdf-009.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-009.txt) | 0 | Đã đối chiếu; chờ bạn duyệt |
| [10](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=10) | [pdf-010.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-010.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [11](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=11) | [pdf-011.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-011.txt) | 9 | Đã đối chiếu; chờ bạn duyệt |
| [12](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=12) | [pdf-012.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-012.txt) | 13 | Đã đối chiếu; chờ bạn duyệt |
| [13](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=13) | [pdf-013.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-013.txt) | 11 | Đã đối chiếu; chờ bạn duyệt |
| [14](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=14) | [pdf-014.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-014.txt) | 15 | Đã đối chiếu; chờ bạn duyệt |
| [15](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=15) | [pdf-015.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-015.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [16](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=16) | [pdf-016.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-016.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [17](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=17) | [pdf-017.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-017.txt) | 4 | Đã đối chiếu; chờ bạn duyệt |
| [18](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=18) | [pdf-018.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-018.txt) | 11 | Đã đối chiếu; chờ bạn duyệt |
| [19](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=19) | [pdf-019.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-019.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [20](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=20) | [pdf-020.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-020.txt) | 12 | Đã đối chiếu; chờ bạn duyệt |
| [21](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=21) | [pdf-021.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-021.txt) | 3 | Đã đối chiếu; chờ bạn duyệt |
| [22](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=22) | [pdf-022.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-022.txt) | 6 | Đã đối chiếu; chờ bạn duyệt |
| [23](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=23) | [pdf-023.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-023.txt) | 0 | Đã đối chiếu; chờ bạn duyệt |
| [24](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=24) | [pdf-024.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-024.txt) | 0 | Đã đối chiếu; chờ bạn duyệt |
| [25](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=25) | [pdf-025.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-025.txt) | 1 | Đã đối chiếu; chờ bạn duyệt |
| [26](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=26) | [pdf-026.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-026.txt) | 6 | Đã đối chiếu; chờ bạn duyệt |
| [27](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=27) | [pdf-027.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-027.txt) | 7 | Đã đối chiếu; chờ bạn duyệt |
| [28](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=28) | [pdf-028.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-028.txt) | 14 | Đã đối chiếu; chờ bạn duyệt |
| [29](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=29) | [pdf-029.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-029.txt) | 6 | Đã đối chiếu; chờ bạn duyệt |
| [30](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=30) | [pdf-030.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-030.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [31](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=31) | [pdf-031.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-031.txt) | 10 | Đã đối chiếu; chờ bạn duyệt |
| [32](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=32) | [pdf-032.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-032.txt) | 13 | Đã đối chiếu; chờ bạn duyệt |
| [33](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=33) | [pdf-033.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-033.txt) | 14 | Đã đối chiếu; chờ bạn duyệt |
| [34](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=34) | [pdf-034.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-034.txt) | 10 | Đã đối chiếu; chờ bạn duyệt |
| [35](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=35) | [pdf-035.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-035.txt) | 1 | Đã đối chiếu; chờ bạn duyệt |
| [36](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=36) | [pdf-036.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-036.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [37](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=37) | [pdf-037.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-037.txt) | 2 | Đã đối chiếu; chờ bạn duyệt |
| [38](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=38) | [pdf-038.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-038.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [39](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=39) | [pdf-039.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-039.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [40](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=40) | [pdf-040.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-040.txt) | 13 | Đã đối chiếu; chờ bạn duyệt |
| [41](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=41) | [pdf-041.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-041.txt) | 10 | Đã đối chiếu; chờ bạn duyệt |
| [42](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=42) | [pdf-042.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-042.txt) | 3 | Đã đối chiếu; chờ bạn duyệt |
| [43](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=43) | [pdf-043.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-043.txt) | 7 | Đã đối chiếu; chờ bạn duyệt |
| [44](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=44) | [pdf-044.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-044.txt) | 4 | Đã đối chiếu; chờ bạn duyệt |
| [45](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=45) | [pdf-045.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-045.txt) | 9 | Đã đối chiếu; chờ bạn duyệt |
| [46](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=46) | [pdf-046.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-046.txt) | 3 | Đã đối chiếu; chờ bạn duyệt |
| [47](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=47) | [pdf-047.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-047.txt) | 16 | Đã đối chiếu; chờ bạn duyệt |
| [48](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=48) | [pdf-048.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-048.txt) | 14 | Đã đối chiếu; chờ bạn duyệt |
| [49](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=49) | [pdf-049.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-049.txt) | 7 | Đã đối chiếu; chờ bạn duyệt |
| [50](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=50) | [pdf-050.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-050.txt) | 12 | Đã đối chiếu; chờ bạn duyệt |
| [51](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=51) | [pdf-051.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-051.txt) | 4 | Đã đối chiếu; chờ bạn duyệt |
| [52](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=52) | [pdf-052.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-052.txt) | 6 | Đã đối chiếu; chờ bạn duyệt |
| [53](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=53) | [pdf-053.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-053.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [54](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=54) | [pdf-054.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-054.txt) | 7 | Đã đối chiếu; chờ bạn duyệt |
| [55](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=55) | [pdf-055.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-055.txt) | 9 | Đã đối chiếu; chờ bạn duyệt |
| [56](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=56) | [pdf-056.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-056.txt) | 3 | Đã đối chiếu; chờ bạn duyệt |
| [57](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=57) | [pdf-057.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-057.txt) | 12 | Đã đối chiếu; chờ bạn duyệt |
| [58](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=58) | [pdf-058.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-058.txt) | 12 | Đã đối chiếu; chờ bạn duyệt |
| [59](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=59) | [pdf-059.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-059.txt) | 4 | Đã đối chiếu; chờ bạn duyệt |
| [60](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=60) | [pdf-060.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-060.txt) | 9 | Đã đối chiếu; chờ bạn duyệt |
| [61](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=61) | [pdf-061.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-061.txt) | 12 | Đã đối chiếu; chờ bạn duyệt |
| [62](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=62) | [pdf-062.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-062.txt) | 6 | Đã đối chiếu; chờ bạn duyệt |
| [63](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=63) | [pdf-063.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-063.txt) | 1 | Đã đối chiếu; chờ bạn duyệt |
| [64](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=64) | [pdf-064.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-064.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [65](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=65) | [pdf-065.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-065.txt) | 11 | Đã đối chiếu; chờ bạn duyệt |
| [66](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=66) | [pdf-066.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-066.txt) | 6 | Đã đối chiếu; chờ bạn duyệt |
| [67](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=67) | [pdf-067.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-067.txt) | 16 | Đã đối chiếu; chờ bạn duyệt |
| [68](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=68) | [pdf-068.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-068.txt) | 4 | Đã đối chiếu; chờ bạn duyệt |
| [69](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=69) | [pdf-069.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-069.txt) | 1 | Đã đối chiếu; chờ bạn duyệt |
| [70](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=70) | [pdf-070.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-070.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [71](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=71) | [pdf-071.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-071.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [72](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=72) | [pdf-072.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-072.txt) | 1 | Đã đối chiếu; chờ bạn duyệt |
| [73](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=73) | [pdf-073.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-073.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [74](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=74) | [pdf-074.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-074.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [75](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=75) | [pdf-075.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-075.txt) | 2 | Đã đối chiếu; chờ bạn duyệt |
| [76](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=76) | [pdf-076.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-076.txt) | 12 | Đã đối chiếu; chờ bạn duyệt |
| [77](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=77) | [pdf-077.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-077.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [78](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=78) | [pdf-078.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-078.txt) | 11 | Đã đối chiếu; chờ bạn duyệt |
| [79](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=79) | [pdf-079.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-079.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [80](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=80) | [pdf-080.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-080.txt) | 7 | Đã đối chiếu; chờ bạn duyệt |
| [81](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=81) | [pdf-081.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-081.txt) | 3 | Đã đối chiếu; chờ bạn duyệt |
| [82](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=82) | [pdf-082.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-082.txt) | 9 | Đã đối chiếu; chờ bạn duyệt |
| [83](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=83) | [pdf-083.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-083.txt) | 12 | Đã đối chiếu; chờ bạn duyệt |
| [84](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=84) | [pdf-084.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-084.txt) | 9 | Đã đối chiếu; chờ bạn duyệt |
| [85](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=85) | [pdf-085.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-085.txt) | 6 | Đã đối chiếu; chờ bạn duyệt |
| [86](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=86) | [pdf-086.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-086.txt) | 11 | Đã đối chiếu; chờ bạn duyệt |
| [87](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=87) | [pdf-087.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-087.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [88](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=88) | [pdf-088.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-088.txt) | 14 | Đã đối chiếu; chờ bạn duyệt |
| [89](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=89) | [pdf-089.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-089.txt) | 7 | Đã đối chiếu; chờ bạn duyệt |
| [90](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=90) | [pdf-090.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-090.txt) | 6 | Đã đối chiếu; chờ bạn duyệt |
| [91](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=91) | [pdf-091.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-091.txt) | 7 | Đã đối chiếu; chờ bạn duyệt |
| [92](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=92) | [pdf-092.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-092.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [93](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=93) | [pdf-093.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-093.txt) | 0 | Đã đối chiếu; chờ bạn duyệt |
| [94](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=94) | [pdf-094.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-094.txt) | 0 | Đã đối chiếu; chờ bạn duyệt |
| [95](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=95) | [pdf-095.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-095.txt) | 0 | Đã đối chiếu; chờ bạn duyệt |
| [96](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=96) | [pdf-096.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-096.txt) | 0 | Đã đối chiếu; chờ bạn duyệt |
| [97](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=97) | [pdf-097.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-097.txt) | 9 | Đã đối chiếu; chờ bạn duyệt |
| [98](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=98) | [pdf-098.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-098.txt) | 15 | Đã đối chiếu; chờ bạn duyệt |
| [99](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=99) | [pdf-099.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-099.txt) | 9 | Đã đối chiếu; chờ bạn duyệt |
| [100](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=100) | [pdf-100.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-100.txt) | 8 | Đã đối chiếu; chờ bạn duyệt |
| [101](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=101) | [pdf-101.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-101.txt) | 3 | Đã đối chiếu; chờ bạn duyệt |
| [102](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=102) | [pdf-102.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-102.txt) | 4 | Đã đối chiếu; chờ bạn duyệt |
| [103](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=103) | [pdf-103.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-103.txt) | 6 | Đã đối chiếu; chờ bạn duyệt |
| [104](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=104) | [pdf-104.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-104.txt) | 4 | Đã đối chiếu; chờ bạn duyệt |
| [105](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=105) | [pdf-105.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-105.txt) | 5 | Đã đối chiếu; chờ bạn duyệt |
| [106](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=106) | [pdf-106.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-106.txt) | 4 | Đã đối chiếu; chờ bạn duyệt |
| [107](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=107) | [pdf-107.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-107.txt) | 0 | Sơ đồ chưa xác minh; loại |
| [108](../../../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=108) | [pdf-108.txt](../../../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-108.txt) | 0 | Trang trắng |
