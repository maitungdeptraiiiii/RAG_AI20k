# Chạy bộ cắt PDF cũ trên ba tài liệu OCR

Đã bổ sung `--ocr-only` vào `app/team-4.1/scripts/audit_pdf_captions.py` để dùng nguyên `FigureProcessor` và `FigureConfig` hiện có với nguồn `source_pdf` trong bundle OCR. Không sửa thuật toán cắt, parser, pipeline ingest, API, database hay index đang phục vụ. Không dùng VLM hoặc API bên ngoài.

## Cách chạy lại

Từ thư mục gốc repository, sau khi có bundle OCR `trial-v6` trên máy:

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.audit_pdf_captions \
  --ocr-only \
  --bundle data/team-4.1/processed/ocr-handoff/trial-v6 \
  --output data/team-4.1/processed/image-spike/ocr-original-cutter-v1
```

Chọn thư mục output mới/rỗng nếu chạy lại. Bundle và PNG là dữ liệu sinh trên máy, không được commit vào Git. Đây là lệnh thử bộ cắt, chưa phải bước nạp ảnh vào DB trong Data Quickstart.

## Số lượng xuất thử

| Tài liệu | Vùng cắt có trong manifest |
|---|---:|
| Fadil | 1.143 |
| Lux SA | 674 |
| Lux A | 777 |
| Tổng | 2.594 |

Đã kiểm đủ 2.594 checksum ảnh trong manifest. Bộ cắt còn tạo 6 PNG không được giữ thành Figure; tổng file PNG trên đĩa là 2.600. Không dùng số lượng này làm chỉ số chất lượng.

## Xem kết quả

Thư mục `data/team-4.1/processed/image-spike/ocr-original-cutter-v1/`:

- `REVIEW.html`: gallery cục bộ để xem nhanh các vùng có trong manifest (đã tạo cho lần chạy này).
- `figures/<doc_id>/fig-NNN-KK.png`: NNN là số trang PDF vật lý, KK là thứ tự vùng cắt trên trang.
- `figures.jsonl`: trang, bbox, SHA256 ảnh và doc_id cho từng vùng cắt.
- `summary.json`: số lượng theo tài liệu, cấu hình và checksum artifact.
- `caption-chunks.jsonl`: rỗng với chế độ OCR; không tự ghép chú thích để đưa vào tìm kiếm.

## Kết luận kiểm tra mẫu

Bộ cắt chạy được nhưng **chưa phù hợp để tự động nạp toàn bộ ảnh kết quả**. Không phải mỗi PNG là một hình minh họa riêng: có vùng dính chữ và vùng chỉ chứa chữ. Chưa đánh giá đầy đủ precision/recall; số vùng cắt không phải số hình hợp lệ.

Các mẫu đã mở xem trực tiếp:

- Fadil, PDF 24, `fig-024-02.png`: hình người ngồi ghế lái rõ, còn dính chữ ở mép.
- Fadil, PDF 185, `fig-185-03.png`: vùng chỉ có chữ, là nhận nhầm hình.
- Lux SA, PDF 25, `fig-025-01.png`: vùng chữ/tiêu đề bị nhận thành hình.
- Lux A, PDF 25, `fig-025-02.png`: cả bảng ghế trẻ em bị nhận thành hình.

Do đó giữ nguyên đường dữ liệu OCR đã kiểm. Các ảnh này chỉ được xuất riêng để đối chiếu, không làm thay đổi câu trả lời chat hoặc dữ liệu của nhóm khác. Caption/callout tự suy ra bị loại khỏi kết quả OCR xuất ra; cả các trang từng bị loại khỏi retrieval cũng chỉ có thể xuất ảnh tham khảo, không được nạp lại vào retrieval qua lệnh này.

## Kiểm tra code

37 tests qua: 4 tests cho inventory/chế độ xuất mới và 33 tests cắt hình PDF/HTML hiện có. Ruff qua. Các tests kiểm tra chọn đúng nguồn, không gọi VLM, không xuất caption OCR và từ chối ghi đè thư mục có dữ liệu.

## Bổ sung lọc ô chữ và ô lưu ý

Script `app/team-4.1/scripts/filter_pdf_crops.py` lọc **sau khi cắt**; không thay bộ cắt cũ. Nó dùng lại tọa độ dòng chữ đã OCR, đối chiếu SHA256 nguồn PDF và ảnh cắt, chuyển đúng tọa độ qua phần đệm 15 pt của ảnh rồi đo phần nét còn lại ngoài vùng chữ. Các đường khung dài không được tính là hình minh họa. Ô cảnh báo có nền tiêu đề/biểu tượng nhỏ được nhận thêm qua tiêu đề OCR hoặc khung chữ. Ảnh nhúng đủ lớn (ví dụ màn hình radio) và cụm biểu tượng được bảo vệ để tránh bỏ nhầm.

Không sửa hoặc xóa PNG gốc, không xóa nội dung cảnh báo khỏi text OCR, không chạy OCR lại, không dùng VLM. Chưa gắn bước này vào ingest/DB/index. Đây là bộ lọc theo quy tắc; gallery giữ lại vẫn có thể còn ô chữ và có thể có hình bị lọc nhầm. Chưa có đánh giá precision/recall đủ để tuyên bố sạch hoàn toàn.

Lệnh chạy trên bộ dữ liệu cục bộ hiện tại, từ gốc repository:

```bash
PYTHONPATH=app/team-4.1 app/team-4.1/.venv/bin/python -m scripts.filter_pdf_crops \
  --bundle data/team-4.1/processed/ocr-handoff/trial-v6 \
  --crops data/team-4.1/processed/image-spike/ocr-original-cutter-v1 \
  --geometry-root data/team-4.1/processed/ocr/fadil-2019-caec6dfd/shared-v1 \
  --geometry-root data/team-4.1/processed/ocr/lux-sa2-0-2019-459e41a8/shared-v1 \
  --geometry-root data/team-4.1/processed/ocr/lux-a2-0-2019-f7c8429f/source-review-v2 \
  --output data/team-4.1/processed/image-spike/ocr-filtered-cutter-v6
```

Các `geometry-root` là output OCR có sẵn trên máy này, chưa được Git phân phối. Tài liệu khác cần geometry từ lượt OCR tương ứng và đúng nguồn; không được lấy geometry ba cuốn này áp sang PDF khác. Nguồn/geometry thiếu hoặc sai checksum làm script dừng. Lệnh hiện dùng cấu hình crop mặc định của bộ cắt cũ (200 DPI, đệm 15 pt), kiểm kích thước ảnh với sai số tối đa 2 pixel do bbox được làm tròn trong manifest.

Kết quả trong `data/team-4.1/processed/image-spike/ocr-filtered-cutter-v6/`:

- `REVIEW.html`: các vùng được giữ sau lọc.
- `REJECTED.html`: các vùng bị đánh dấu chủ yếu chứa chữ, vẫn mở được ảnh gốc.
- `decisions.jsonl`: quyết định, độ phủ chữ, phần nét còn lại và cờ bảo vệ ảnh nhúng.
- `geometry-inputs.jsonl`: checksum các file geometry đã dùng.
- `figures.jsonl`, `rejected-text-panels.jsonl`: hai danh sách chia từ manifest gốc. `image_path` vẫn tương đối với thư mục **crops gốc**, không phải thư mục output lọc; không dùng trực tiếp hai file này để nạp DB.
- `summary.json`: số lượng và fingerprint script/nguồn.

42 tests qua, gồm kiểm ô chỉ chữ bị loại, hình minh họa còn giữ, nhãn số ngắn không làm mất hình và tiêu đề ô ngoài vùng cắt không ảnh hưởng quyết định.

Kết quả lượt cuối: giữ 682 vùng, đánh dấu lọc 1.912 vùng trên tổng 2.594. Fadil giữ 275/lọc 868; Lux A giữ 210/lọc 567; Lux SA giữ 197/lọc 477. Đây là số quyết định của bộ lọc, chưa phải số ảnh đúng theo nhãn người review.

Đã kiểm 9 trường hợp hồi quy thực tế: giữ hình ghế lái Fadil PDF 24, màn hình giờ Fadil PDF 82 và cụm biểu tượng Lux SA PDF 73; lọc vùng chữ Fadil PDF 185, Lux SA PDF 25, bảng Lux A PDF 25, các ô cảnh báo/lưu ý Fadil PDF 20, 135, 155. Danh sách nằm tại `source-regression-checks.json` trong output. Đã xem mẫu ở cả nhóm giữ/lọc khi hiệu chỉnh; chưa kiểm tay từng vùng trong 2.594 vùng. Các thư mục lọc trung gian của lượt hiệu chỉnh này đã xóa; giữ nguyên bộ crop gốc và bản lọc v6.

## Bản v9: vùng chữ còn lọt và ảnh dính chữ ở mép

Theo phản hồi người dùng, bổ sung phân biệt mục lục có dấu chấm dẫn với hình vẽ và bỏ ảnh nút nhỏ trong phép đo phần nét còn lại. Đây chỉ là phép đo để lọc: không xóa nút khỏi tài liệu hay sửa text OCR. Vẫn giữ cụm biểu tượng và màn hình có giá trị minh họa.

Các trường hợp cụ thể:

- `lux-a2-0-2019-f7c8429f#fig-097-02`: mục lục, phải chuyển sang nhóm lọc.
- `lux-sa2-0-2019-459e41a8#fig-084-02`, `#fig-083-03`: đoạn chữ kèm nút nhỏ, phải chuyển sang nhóm lọc.
- `lux-sa2-0-2019-459e41a8#fig-198-01`: vùng gốc chứa cả chữ và sơ đồ xe; giữ riêng sơ đồ xe thay vì bỏ cả vùng.

Bản này render lại PNG từ đúng nguồn PDF: với ảnh nhúng, xét cả vùng hình cũ và lấy đủ khung ảnh (kể cả phần trước đó bị bbox cũ cắt thiếu), dùng phần hình còn lại sau che tọa độ chữ để tìm mép hình, rồi chỉ thêm tối đa 2 pt đệm. Phép che chữ **chỉ dùng để tìm bbox**, không bôi/xóa pixel trên PNG kết quả. Với hình chưa xác định được khung ảnh nhúng, giữ bbox vùng cũ và giảm đệm 15 pt xuống tối đa 2 pt. Giới hạn đệm theo dòng chữ lân cận để tránh lấy một phần chữ bên trên/dưới. Không tuyên bố tất cả vùng đã được tách hoàn hảo; hình vector hoặc nhãn sát mép vẫn cần xem mẫu.

Chạy lại cùng lệnh ở mục trước, đổi `--output` thành:

```text
data/team-4.1/processed/image-spike/ocr-filtered-cutter-v9
```

Khác với v6, **v9 có bộ PNG riêng** tại `figures/<doc_id>/`. `image_path` trong manifest giữ lại nay tương đối với output v9; SHA256 và bbox được cập nhật theo ảnh render mới. `recrops.jsonl` lưu bbox/checksum gốc, bbox render mới và cách xác định vùng, giúp đối chiếu. Gallery `REVIEW.html` dùng PNG mới; `REJECTED.html` tiếp tục trỏ ảnh gốc để xem quyết định lọc. Bản v6 và toàn bộ PNG gốc được giữ nguyên. Hình ghép vector/bitmap được xét theo toàn bộ vùng ban đầu để tránh chỉ giữ logo hoặc mất một phần hình. Chưa thay dữ liệu DB/chat của các nhóm khác.

Kết quả v9: giữ/cắt lại 658 ảnh (Fadil 274, Lux A 192, Lux SA 192); lọc 1.936 vùng. Đã kiểm đủ 658 checksum PNG mới; kiểm đúng ba vùng chữ người dùng nêu bị loại và vùng Lux SA PDF 198 được thu về bbox chỉ chứa sơ đồ (x > 250, y > 200, đủ phần đáy sơ đồ). Bìa Fadil được kiểm giữ trọn phần hình ghép. `source-regression-checks.json` lưu các kiểm tra đó; `COMPARE.html` là trang so sánh mẫu trước/sau của lượt chạy này. 50 tests qua, Ruff qua. Các thư mục hiệu chỉnh v7/v8 đã xóa; bản v6 và crop gốc vẫn giữ. Đây vẫn là lọc theo quy tắc; còn có thể có ô chữ lọt hoặc mép/nhãn chưa hoàn hảo, chưa chứng nhận đã xem tay toàn bộ 658 ảnh.

## Bản v12: kiểm tra lại ảnh sau cắt, tính cả từ OCR ngắn

Năm ca người dùng chỉ ra ở Fadil (`009-01`, `009-02`, `009-03`, `049-05`, `073-02`) là lỗi lọc sót thật: ba ảnh mục lục và hai đoạn văn. Nguyên nhân: bộ đo bỏ qua từ dưới sáu chữ cái, và quyết định giữ dựa vào ảnh cũ có đệm 15 pt chứa nét lân cận; sau khi cắt lại, ảnh chỉ còn chữ nhưng không được kiểm tra lần nữa.

Sửa quy tắc chung, không dùng danh sách loại theo figure_id:

- Tính các từ OCR ngắn (từ hai chữ cái) vào vùng chữ; vẫn không tính nhãn một chữ cái/số thành đoạn văn.
- Kiểm tra lại PNG cuối ở đúng hệ tọa độ pixel đã render. Vùng trở thành đoạn chữ sau cắt bị đưa sang nhóm lọc, không xuất PNG vào nhóm giữ.
- Không tự động giữ ảnh cuối chỉ vì nguồn là bitmap lớn: bitmap cũng có thể chỉ chứa chữ. Cụm biểu tượng được bảo vệ riêng.
- `decisions.jsonl` lưu `initial_decision`, `final_check` và quyết định cuối; `recrops.jsonl` lưu quyết định sau cắt. `summary.json` có `rejected_after_recrop`.

Lệnh ở trên giữ nguyên đầu vào, đổi `--output` sang `data/team-4.1/processed/image-spike/ocr-filtered-cutter-v12`. Xem `REVIEW.html` ở thư mục này thay cho v9; `REJECTED.html` trỏ ảnh gốc để đối chiếu. Các bản trước vẫn được giữ nguyên. Chưa nạp kết quả vào DB/chat, không OCR lại hoặc gọi VLM.

56 tests qua, gồm ca ảnh có hình lân cận nhưng sau cắt chỉ còn chữ, bitmap chỉ chứa văn bản và nhận diện từ OCR ngắn. Đây là kiểm tra chức năng, không phải bằng chứng mọi vùng đều đã được kiểm tay hay precision/recall hoàn hảo.

Bổ sung bảo vệ hình qua vùng tô xám có biến thiên và cụm khung biểu tượng lặp lại; không dùng nền xám phẳng của tiêu đề lưu ý làm bằng chứng hình. Bỏ các bbox OCR cao quá 18 pt khỏi phép che dòng văn bản vì có trường hợp OCR đọc nhầm cả hình người/hành lý thành chữ. Đã kiểm lại mẫu giao diện, hình tải trọng, tay nắm cửa và bảng biểu tượng để tránh chỉ tối ưu việc loại chữ mà làm mất hình thật.

Kết quả v12: giữ 615 ảnh, lọc 1.979 vùng; 35 vùng bị lọc ở bước kiểm tra lại sau cắt. Đã kiểm đủ năm ID người dùng nêu vắng trong nhóm giữ và có trong nhóm lọc, cùng 11 mẫu hình minh họa/giao diện/biểu tượng vẫn được giữ (`source-regression-checks.json`). Đã kiểm checksum và mở kiểm định dạng đủ 615 PNG. Trong quá trình hiệu chỉnh đã xem các ảnh thay đổi quyết định so với v9 để phát hiện bỏ nhầm hình; vẫn chưa chứng nhận xem tay toàn bộ output cuối. Xóa hai thư mục hiệu chỉnh v10/v11 sinh trong lượt này; giữ v9 và bộ cắt gốc để đối chiếu.
