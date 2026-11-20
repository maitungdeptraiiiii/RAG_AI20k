# Lux A2.0 — quét và sửa gộp toàn cuốn

Đã quét đủ 108 trang của bản review-ready. Giữ nguyên PDF và OCR thô, dựng lại
bản đọc sau đối chiếu; không ghi DB/index hoặc sửa code agent. Các thay đổi có
sẵn ở API/catalog/eval không nằm trong commit này.

## Các lỗi đã sửa

- Nhiệt độ “CAO” bị đọc 52°C: ảnh nguồn trang PDF55 là **32°C**.
- Hướng dẫn radio PDF101: đúng là **nút 3** và **97.5**, không phải nút 5 / 975.
- Mã dầu PDF78: phục hồi **LL01 5W-30**, không đổi I/O theo regex toàn cuốn.
- Nhiều tham chiếu trang đọc nhầm 3 thành 5, thêm 2 từ hình mũi tên hoặc mất dấu:
  đối chiếu crop nguồn trước khi sửa từng trường hợp.
- PDF35: chép lại danh sách chú giải đồng hồ/LCD bị mất và chữ rác từ biểu tượng.
- PDF72: đối chiếu bảng áp suất ở crop 500 DPI, giữ rõ thứ tự cột mũi tên, nhóm
  kích thước, biểu tượng tải và ô trống. Chỉ chú giải vị trí, không tự suy loại trục.
- PDF39/40/57/84: sửa bước bị mất số, khôi phục danh sách dụng cụ; PDF62 sửa câu
  cảnh báo cản tầm nhìn. PDF85 tách glyph trong hình khỏi hướng dẫn sáu bước.
- PDF3: sửa lỗi gộp hai cột thành một dòng bằng tọa độ từng token, thay vì chép lại
  riêng cả trang. Logic mới chạy lại cho tất cả vùng có đủ bằng chứng hai cột.
- PDF89: nối câu bị tách và loại glyph rác lẫn trong chữ.

## Cách kiểm

Bộ quét đọc mọi trang, tìm bất đồng số, số/chữ nhập nhằng, dấu bước hỏng và token
Latin lạ. Đã render và nhìn trực tiếp **64 crop nghi vấn mức cao** từ PDF gốc:
34 mục sửa, 3 mục được phủ bằng bản chép nguồn theo phần, 27 mục giữ nguyên vì
nguồn xác nhận bản đang chọn (engine đối chứng thường đọc “ở” thành số 8). Ngoài
ra đối chiếu ảnh nguyên trang 3, 35, 39, 57, 62, 72, 84, 85, 89 để sửa bố cục/
thứ tự và nhóm văn bản. Không tự coi mọi chỉ báo là lỗi.

Mỗi quyết định có trang, bbox, old/new hoặc trạng thái giữ nguyên. Ảnh crop có thể
dựng lại từ sweep_decisions.json bằng render_sweep_proofs.py. Correction theo nguồn
nằm riêng, không che việc một phần kết quả đã được trợ lý đọc và sửa thủ công.

Kiểm cuối:

- Đủ 108 trang; SHA256 nguồn giữ nguyên, link review hợp lệ, bbox nằm trong PDF.
- 428 TSV đọc đúng, không rò field TSV vào text, không có lỗi quote cũ.
- Không còn chỉ báo mức cao chưa đối chiếu trong bộ quy tắc hiện tại; vẫn có chỉ
  báo phụ về tên hãng, chữ tiếng Anh/UI và những bất đồng đã xác nhận là báo nhầm.
- Các regression số, đơn vị, thứ tự bước và lỗi ghép cột đã kiểm tra đạt.
- 16 đoạn mẫu sau xử lý/đối chiếu vẫn khớp; không dùng điểm này đại diện cả sách.
- Ruff và kiểm whitespace đạt.

## Mở kết quả

Tiếp tục dùng cùng đường dẫn:

`data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/review-ready/READY.md`

Text mới ở pages/pdf-NNN/reviewed.txt, nhật ký ở review-log.json. Ghi chú của Huy
trong READY.md từng trang được giữ khi dựng lại. SWEEP.md/sweep.json là bảng chỉ
báo, sweep-proofs/ có ảnh đối chiếu. Bản raw vẫn ở text.txt và page.json; model OCR
và dependency được cài riêng /tmp, không đụng requirements hoặc .env của app.

Đánh giá: đã xử lý các vấn đề được xác nhận trong lượt quét, phù hợp để Huy review
lại trên một bản cập nhật thống nhất. Chưa kiểm từng chữ toàn cuốn, chưa có người
review độc lập, chưa nghiệm thu để nhập facts hay phục vụ RAG. Sơ đồ cầu chì PDF107
vẫn bị giới hạn bởi độ phân giải ảnh nguồn; không đoán nhãn bên trong. Các artifact
lớn nằm local trong processed, không nằm trong Git.
