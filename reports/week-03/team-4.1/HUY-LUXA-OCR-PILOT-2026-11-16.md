# Thử OCR Lux A2.0 — 2026-11-16

## Kết quả

Đã chạy mẫu thành công, chưa OCR toàn bộ 108 trang PDF. Chữ hướng dẫn khôi phục được đáng kể nhưng bảng số liệu chưa đủ tin cậy để nhập facts tự động. Chưa tính CER/WER vì chưa có bản chép chuẩn được review.

Nguồn: `data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf`.

SHA256: `efa0d5f4629810fc376571c66e45ae6357e0f8ab4f58997344cae2182439487d`.

PDF có hai trang sách trên mỗi trang vật lý. Tách trái/phải trước khi render 300 DPI; không ghi đè PDF. Tesseract 5.3.4, model vie+eng từ gói Ubuntu 4.1.0-2, PSM 3, hai thread. Gói tải và giải nén riêng tại /tmp/huy-luxa-ocr, không cài hệ thống, không sửa requirements.

Artifact local: `data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/`: PNG từng nửa trang, TXT OCR, TSV tọa độ/confidence, text trích cũ và run.json chứa cấu hình/thời gian. Artifact nằm trong processed, không mặc định được Git theo dõi.

| Trang PDF | Trang sách | Vai trò | Từ text cũ | Từ OCR |
|---|---|---|---:|---:|
| 6 | 10–11 | Hình khoang lái + chú giải | 235 | 351 |
| 21 | 40–41 | Hướng dẫn chỉnh gương/vô lăng; trang phải gần trống | 23 | 212 |
| 94 | 186–187 | Bảng thông số kỹ thuật | 87 | 396 |

Số từ chỉ thể hiện lượng text, không đo độ đúng. Thời gian sáu lượt OCR: 5.41 giây, chưa gồm render; không suy ra latency toàn corpus.

## Đối chiếu thủ công mẫu

Đã xem ảnh preview trang PDF 21 và 94, đối chiếu TXT OCR.

- Trang sách 40: khôi phục hướng dẫn chỉnh vô lăng theo ba bước và cảnh báo không chỉnh khi lái xe. Vẫn sai dấu như “đang” thành “dang”, có ký hiệu/rác từ dải chữ dọc và icon.
- Trang sách 186: các giá trị 1.997 cm³, 130/4.500, 300/1.500, 227 km/h, chiều dài cơ sở 2.968 mm và khoảng sáng gầm 150 mm xuất hiện trong OCR. Tuy nhiên đơn vị kg bị đọc thành ko, nhãn/đơn vị có lỗi ký tự. Không tự chuẩn hóa rồi coi đã xác minh.
- Trang sách 187: bảng dung tích mất giá trị dầu 5 L trong TXT; 70 thành 7O. Ký hiệu lốp/vành R18 thành R]8, 8J thành 83; thứ tự hàng/cột bảng nhiều tầng bị phá. Đây là lỗi quan trọng cho extractor thông số.
- Trang sách 10–11: OCR tạo text chú giải nhưng icon/số đánh dấu sinh ký tự nhiễu; chưa review thị giác đầy đủ trang này, chưa nghiệm thu mapping hình–chú giải.

## Bước triển khai tiếp theo

1. Cắt bỏ dải chữ dọc/header/footer bằng vùng được kiểm tra, vẫn giữ mapping tọa độ về PDF gốc.
2. Thử cấu hình OCR riêng cho phần chữ và bảng; bảng cần giữ cấu trúc ô/hàng/cột và ảnh gốc để đối chiếu. Không mặc định PSM 3 đủ dùng cho mọi bảng.
3. Lập bản chép chuẩn cho mẫu và kiểm số/đơn vị, cảnh báo an toàn; đo lỗi trước/sau. Không sửa số bằng suy đoán.
4. Chỉ sau khi mẫu đạt mới OCR toàn bộ; xuất theo PDF page + left/right + printed page (khi đọc được), SHA256 nguồn và engine/config. Không suy năm xe từ tên file.

Chưa nhập DB, facts, embedding hoặc thay index. Các giá trị nêu trên chỉ để kiểm OCR, không phải dữ kiện đã được phê duyệt cho tư vấn xe.

## Vòng cải thiện bảng — đã thực hiện

Đã xem ảnh 300 DPI hai nửa trang PDF 94; cắt vùng thân bỏ dải chữ dọc/header/footer,
so PSM 3 và 6; tiếp đó cắt 12 ô mẫu có padding trắng, so PSM 6/7/13. Có 36 lượt
OCR ô, giữ TXT/TSV thô, không sửa chữ bằng đáp án. Tọa độ và bản chép mẫu tại
`experiments/team-4.1/w03-ocr-luxa/gold.json`, script `run.py`, cách chạy trong README.
Đầu ra local tại thư mục pilot `refined/`.

| Chế độ trên ô đã cắt | Ô khớp hoàn toàn | CER tổng |
|---|---:|---:|
| PSM 6 | 8/12 | 11,86% |
| PSM 7 | 8/12 | 11,86% |
| PSM 13 | 10/12 | 11,86% |

Exact-match giữ dấu câu, hoa/thường và khoảng trắng giữa token sau khi gộp whitespace.
CER đo trên 12 ô ngắn do trợ lý chép từ ảnh, chưa review độc lập; không đại diện cả sách.
Đây là mẫu dùng chọn cấu hình, chưa có tập holdout. Không có điểm baseline ô tương ứng
để tuyên bố mức tăng định lượng so với PSM 3 toàn trang ban đầu.

PSM 13 khôi phục đúng `5`, `[L]`, `70 + 3%`, `[kg]`, `1.795`, `30/33/44`,
`2.968`, `150` trong các ô mẫu. Hai ô chưa exact: mã vành `8JX18…` bị đọc thành
ký hiệu rác; mã lốp đúng phần số/chữ nhưng khác khoảng trắng `/ T` và `/T`.
CER không giảm vì lỗi ô vành ở PSM 13 nặng hơn, dù số ô đúng tăng. Không chọn chế độ
riêng theo đáp án từng ô rồi coi đó là một cấu hình đạt.

Cắt thân trang giúp lấy lại 5 L và bỏ nhiễu mép, nhưng vẫn phá hàng/cột, đọc sai
mã lốp/vành; không dùng TXT thân trang để nhập bảng tự động. Mẫu crop ô được đặt
thủ công nên chưa chứng minh pipeline tự phát hiện ô hoặc hiểu header ghép nhiều tầng.

**Quyết định:** chưa chạy cả 108 trang bằng cấu hình hiện tại để coi là dữ liệu đã
xác minh. Có thể dùng PSM 13 làm ứng viên cho ô số một dòng; cần giữ ảnh và kết quả
thô, đánh dấu ô bất đồng giữa chế độ để review. Bước tiếp theo là phát hiện cấu trúc
bảng và thử trên trang chưa dùng để chỉnh cấu hình, đồng thời kiểm chữ hướng dẫn/cảnh
báo trên mẫu riêng. Không suy thông số đúng khi OCR lỗi; chưa ghi DB hay đổi index.

## Vòng nhận diện ô tự động và kiểm tra trang mới — đã thực hiện

Thêm `experiments/team-4.1/w03-ocr-luxa/auto_tables.py`. `find_tables()` của
PyMuPDF hiện tại trả 0 bảng ở trang PDF 94 và 95, nên thử dò khung trên raster:
ngưỡng xám 210, pixel gần trung tính, nét ngang dài hơn 25% chiều rộng nửa trang,
nét dọc phủ hơn 70% chiều cao hàng; OCR PSM 13. Không dùng bbox thủ công trong gold.
Giữ nguyên cấu hình khi sang trang PDF 95 (trang sách 188–189).

- Trang PDF 94: 56 candidate bên trái, 41 bên phải; chưa review toàn bộ, không gọi
  đây là 97 ô đúng. Chưa chứng minh xử lý đủ ô merge và header nhiều tầng.
- Trang PDF 95: bên trái tìm được 12 ô, bên phải 0. Đối chiếu ảnh overlay thấy khớp
  bảng 3 hàng × 4 cột ở trang sách 188, gồm một ô header trống. Đây là kết quả riêng
  một bảng; không đại diện recall bảng toàn corpus.
- OCR trang mới: exact-match **0/12**, CER tổng **29,41%** (NFC, gộp whitespace,
  giữ dấu tiếng Việt/hoa thường/dấu câu; ô trống sinh rác cũng tính lỗi).
- 5/6 ô số còn giữ đúng chuỗi số thập phân nhìn thấy trong text; một ô `11,11`
  thành `HH...`. Đây chỉ là kiểm chuỗi số, không phải 5/6 facts đúng vì đơn vị và
  quan hệ hàng/cột vẫn cần xác minh.
- Đơn vị sai như `Lít/100km` thành `Lit/IOOkm`, `Lit00km`; mã hàng có `S5` bị đọc
  thành `SS`; header tiếng Việt sai dấu. Ô header trống cũng sinh ký tự giả.

Bản chép chuẩn trang mới tại `holdout-gold.json`, do trợ lý xem ảnh và chép, chưa
review độc lập. Kết quả OCR không được sửa theo gold. Trang 95 đã được xem trước để
chọn làm mẫu bảng nhưng chưa dùng chỉnh cấu hình OCR; sau kết quả này, nếu tiếp tục
tune trên trang 95 phải coi nó là development, cần trang mới cho lần kiểm tiếp theo.

Artifact local: pilot `auto/cells.json`, `holdout-evaluation.json`, ảnh `*-detected.png`,
ảnh từng ô và TXT/TSV. cells.json giữ bbox PDF và vị trí trái/phải, không ghi số năm
xe suy đoán. Các file processed không mặc định nằm trong Git; code/gold/README có
thể review trong repo. Đã chạy Ruff cho cả thư mục experiment, không có lỗi.

**Kết luận kiểm tra:** nhận diện khung khả thi trên bảng mẫu trang 188, nhưng PSM 13
không tổng quát sang bảng mới. Chưa chạy full-book hay nối vào production. Bước kỹ
thuật tiếp theo cần phân loại ô rỗng/ô chữ/ô số, kiểm cách loại nét kẻ khỏi crop và
so cấu hình trên development; không dùng whitelist để sửa số đoán mò. Phần năm
xe/phiên bản và nhập facts vẫn phải theo contract và review riêng.

## Làm sạch ô và so nhiều chế độ OCR — đã thực hiện

Code mới `refine_cells.py`: loại nét biên dài, crop sát chữ và thêm padding;
đánh dấu ô trống theo mật độ pixel; chạy PSM 6/7/13, giữ mọi kết quả và chọn theo
confidence token có trọng số độ dài chữ. Chưa có classifier ảnh đáng tin để chọn
engine theo loại ô trước OCR; phân loại text/numeric_or_code sau nhận dạng dùng
cho review. Không whitelist số, không sửa text theo đáp án.

| Trên trang sách 188, 12 ô | Exact-match | CER |
|---|---:|---:|
| Ô tự động, PSM 13 cũ | 0/12 | 29,41% |
| Làm sạch + chọn theo confidence | 4/12 | 9,09% |

Bốn ô exact gồm header trống, hai header chữ và ô `8,39 Lít/100km`. Ô `11,11`
vẫn mất dấu phẩy; đơn vị có 0/O/I lẫn nhau; mã `S5B1` thành `SSBI`. Mã xe có thể
sai dù confidence cao và các mode đồng ý, nên mọi ô chứa số/mã đều được gắn
review_required. Các ô chữ bất đồng hoặc confidence thấp cũng bị gắn cờ; trong lần
chạy này tất cả 12 ô cần review. Không đưa vào facts chỉ vì score cao.

Trang PDF 95 hiện là development vì đã dùng cải thiện; kết quả trên không phải
đánh giá độc lập. Đã xem trang PDF 93 (trang sách 184–185) làm đối chứng không có
bảng: detector trả 0 ô bên trái và 0 bên phải, không chạy OCR giả lên bảng không có.
Đây chỉ là một mẫu âm tính. Chưa chứng minh detector ổn trên mọi hình/tài liệu.

Các thay đổi code đều ở experiments, không đổi đường chat, parser production hay
schema DB. Đã chạy thực nghiệm, Ruff và kiểm whitespace. Có script/gold/hướng dẫn
và báo cáo đầy đủ để tạo commit riêng cho mốc thử nghiệm; raw PDF/PNG/TSV trong
processed không được đưa vào commit. Giữ các thay đổi API/catalog/eval có sẵn ngoài
phạm vi commit này.

Bước tiếp: cần cải thiện dấu thập phân/đơn vị và kiểm bản chép chuẩn độc lập; sau
đó chọn trang mới chưa dùng tune để đánh giá. Chưa có cơ sở nghiệm thu OCR cả cuốn.
