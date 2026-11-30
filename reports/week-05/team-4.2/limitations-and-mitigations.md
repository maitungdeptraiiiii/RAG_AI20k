# W05 — Luật đổi → hợp đồng bị ảnh hưởng → phụ lục: hạn chế và hướng khắc phục

Thiết kế: `app/team-4.2/docs/superpowers/specs/2026-11-29-w05-law-change-impact-design.md`. Vận hành:
`app/team-4.2/docs/W05_VAN_HANH.md`. Nhánh `feat/team-4.2/w05-change-impact`.

## Đã làm

- **Theo dõi nguồn** (`rag.watch.detect`): danh sách theo dõi sinh từ gói luật (neo, nguồn giá trị, nguồn kỳ); tìm trên
  vbpl.vn bằng `discover` chạy trên bản sao kho; chế độ phát lại cho demo; tách **lỗi nguồn** (text rỗng, không ra Điều,
  checksum sai) khỏi thay đổi luật; chống lặp theo (văn bản, checksum) kể cả mục đã từ chối; ghi mỗi lần kiểm.
- **Ba chốt người duyệt**, đều sửa được: văn bản luật (ngày hiệu lực, quyết định từng thao tác chờ / xung đột), đề xuất
  gói luật (từng giá trị, câu trích, ngày áp dụng), phụ lục (brief, dàn ý, nháp). Audit cùng giao dịch với chuyển trạng thái.
- **Cổng regression** chốt trước (`config/gates.yaml`): 22 câu truy xuất cố định cho văn bản luật; bộ mẫu rule + ca lịch
  sử cho gói luật (rule bị chạm chỉ được đổi kết quả từ ngày hiệu lực của văn bản).
- **Bản phát hành** = snapshot luật + bộ gói; **rollback** tạo bản mới mang nội dung bản đích, kiểm lại 22 câu truy xuất.
- **Ảnh hưởng → soát lại → phụ lục**: khớp điều bị đổi với neo / nguồn giá trị, lọc hợp đồng còn hiệu lực, soát lại
  không LLM tại ngày hiệu lực, cảnh báo chỉ khi cần hành động / thiếu dữ kiện; phụ lục do LLM soạn có trích dẫn, kiểm
  tra bằng cách ghép vào bản sao hợp đồng và chạy lại luật.
- **Monitor, CLI, lập lịch, trang `#w05`** trong Contract Studio.

## Hạn chế

| # | Hạn chế | Hậu quả | Hướng khắc phục |
|---|---|---|---|
| 1 | Soát lại tại **một ngày** (ngày hiệu lực của thay đổi, hoặc ngày muộn nhất khi gộp nhiều thay đổi), chưa soát theo khoảng thời gian hợp đồng đang thực hiện (hạn chế #1 W04 vẫn còn) | Vi phạm chỉ tồn tại giữa hai mốc luật có thể không được nêu riêng | Engine soát theo khoảng (W04 V.4) rồi đổi bước soát lại sang dòng thời gian |
| 2 | Đề xuất gói chỉ thêm **kỳ mới cho giá trị luật đã có `periods`**; luật sửa ngưỡng cố định (không theo kỳ) hoặc đổi điều kiện rule thì chỉ báo "căn cứ đổi", người phải sửa YAML tay | Thay đổi kiểu đó không có đề xuất tự động | Mở rộng đề xuất sang `law` cố định có nguồn; đổi điều kiện vẫn để người |
| 3 | Văn bản mới chạm **nguồn giá trị** ở điều khoản không chứa số (vd. DEMO sửa danh mục địa bàn) vẫn sinh đề xuất gói; LLM không tìm thấy số → mục có lỗi tự kiểm, người phải từ chối | Thêm mục rác trong hàng chờ gói luật | Chỉ đề xuất khi điều bị đổi có chứa khóa của miền giá trị (đọc cấu trúc, không regex) |
| 4 | Vùng lương (`wage_region`) không trích được từ hợp đồng, luôn hỏi người dùng | Hợp đồng chưa trả lời vùng sẽ ở "thiếu dữ kiện" | Tra địa bàn theo phụ lục NĐ lương vùng (W04 4.1) |
| 5 | Cổng truy xuất dùng **BM25** (không Dense) và bộ 22 câu viết tay; dựng chỉ mục kho thật ~45 giây mỗi lần | Không đo được suy giảm của nhánh Dense; mỗi lần duyệt văn bản luật mất ~3 phút | Đệm chỉ mục theo snapshot; thêm câu cho từng gói khi có văn bản mới |
| 6 | **Bench agent test 50** là cổng tay, chưa nối vào luồng duyệt | Suy giảm của agent hỏi đáp không chặn tự động | Chạy theo lịch đêm, ghi vào monitor |
| 7 | Rollback đưa mọi mục ảnh hưởng về "đã thay" và từ chối phụ lục chưa xuất bản; **không tự tính lại** ảnh hưởng của các thay đổi trước bản đích | Sau rollback phải tính lại bằng tay nếu bản đích cũng có thay đổi chưa xử lý | Sau rollback chạy `compute_impact` từ bản gốc tới bản đích |
| 8 | Chi phí LLM ghi bằng **số ký tự** vào/ra, không phải token (client `complete()` không trả usage) | Chi phí là ước lượng | Dùng `complete_bounded` có usage hoặc thêm usage vào client |
| 9 | Kiểm tra phụ lục cần câu "Sửa đổi Điều X Hợp đồng lao động như sau" để bộ nhận diện sửa đổi (quy tắc có sẵn) nhận ra; LLM viết khác dạng → kiểm tra trượt | An toàn (không duyệt nhầm) nhưng người phải sửa nháp | Cho bộ nhận diện sửa đổi nhận thêm dạng phổ biến |
| 10 | Gói đã duyệt chỉ nằm trong `W05_DIR/packs/`; **chép về repo là việc tay** | Repo và bộ gói đang chạy có thể lệch | Lệnh xuất diff + PR tự động |
| 11 | W05 chỉ bật trên server khi `W05_ENABLED=1`; trang `#w05` cần server bật W05 | Quên biến môi trường thì trang báo lỗi 404 | Ghi trong README vận hành; cân nhắc bật mặc định sau khi gộp gói về repo |
| 12 | Neo4j không chạy thì bản phát hành vẫn đi tiếp; trạng thái đồng bộ đồ thị được ghi vào bản phát hành và hiện trên tab "Bản phát hành" (đã làm, T12) | Đồ thị có thể lệch snapshot tới khi đồng bộ lại (`python -m rag.legal graph build`) | Nút đồng bộ lại đồ thị trên trang |
| 13 | Người duyệt không sửa được **số hiệu / loại** văn bản luật (quyết định khóa văn bản) | Văn bản vbpl ghi sai số hiệu phải từ chối rồi tải lại bằng luồng Upload | Cho sửa khóa kèm đổi tên mọi tham chiếu, có duyệt |
| 14 | Cổng truy xuất chỉ so `hit` (có/không trong top-k), không so thứ hạng | Thứ hạng tụt trong top-k không bị chặn | Thêm ngưỡng thứ hạng vào gates.yaml |
| 15 | Theo dõi qua vbpl **không tải lại** văn bản đã có trong kho để so checksum; trường hợp "vbpl sửa text văn bản cũ" chỉ tạo được bằng phát lại. Khi đã duyệt thì phần ảnh hưởng xử lý đúng (mỗi Điều đổi là một thay đổi) | Bản sửa text âm thầm của vbpl không được phát hiện | Định kỳ tải lại metadata / checksum các văn bản trong danh sách theo dõi |
| 16 | Luồng upload luật cũ (`/legal`) vẫn công bố thẳng khi W05 bật; W05 chỉ **nhận** snapshot đó thành bản phát hành `external` ở lần duyệt / rollback kế tiếp (không có cổng truy xuất cho bản upload) | Bản upload không qua cổng regression của W05 | Khi bật W05, đưa upload vào hàng chờ `law_change` |
| 17 | Dòng "đã duyệt … ngày" trên phụ lục xuất bản lấy ngày theo **UTC** (`ws.now()` trong `appendix.render_amendment`) | Duyệt từ 0h–7h sáng giờ Việt Nam thì phụ lục ghi lùi một ngày (gặp khi chạy thử 01/12: in "30/11") | Đổi sang giờ Việt Nam (UTC+7) khi định dạng ngày hiển thị; thêm test duyệt lúc 01:00 giờ VN |
