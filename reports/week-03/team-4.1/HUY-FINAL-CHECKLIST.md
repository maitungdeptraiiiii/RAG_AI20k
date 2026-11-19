# Huy — kiểm cuối phần OCR/corpus

Cập nhật **2026-11-18**. Bản được kiểm: corpus `corpus-trial-36e7f694708a`,
39 tài liệu, 16.128 đoạn, config `69ca658c`.

**Phần kỹ thuật đã kiểm đạt để bàn giao bản thử. Huy chỉ cần kiểm mẫu 3 trang
bên dưới và xác nhận nhận bàn giao kèm ngoại lệ.** Đây là kiểm mẫu có chủ đích,
không phải chứng nhận toàn bộ OCR đúng từng ký tự hoặc duyệt facts cho production.

## 1. Huy cần kiểm: 3 trang, khoảng 5–10 phút

Mở PDF và bản chữ cạnh nhau, chỉ đối chiếu các dòng được nêu. Dùng **số trang
PDF**, không dùng số trang in trong sách. Nếu trình xem không tự nhảy theo link,
nhập số trang PDF thủ công.

- [ ] **Lux A — PDF 25, trang sách 48–49:** [PDF gốc](../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=25) · [Bản chữ](../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-025.txt).
  Ở bảng Isofix bên trái, hàng Nhóm I phải là **9 kg tới 18 kg**, ghế
  Britax Römer Duo Plus, mã **E1 04 301 133**. Hàng đầu bên phải là
  **9 kg tới 25 kg**, mã **E2 04 10 450**. Hai hàng phải giữ riêng.
  Tên `Bitrax` ở đoạn đầu là cách viết trong nguồn, đã ghi cảnh báo.

- [ ] **Lux SA — PDF 149, trang sách 149:** [PDF gốc](../../../data/team-4.1/raw/manuals/pdf/lux-sa2-0-2019-459e41a8.pdf#page=149) · [Bản chữ](../../../app/team-4.1/resources/ocr/lux-sa2-0-2019-459e41a8/pdf-149.txt).
  So hàng đầu khối lốp bên phải của hai bảng: **AWD là 2,4 / 240**,
  **RWD là 2,5 / 250** (bar / kPa). Kiểm hai bảng còn tách riêng và các ô
  trống vẫn trống; không tự điền giá trị từ bảng còn lại.

- [ ] **Fadil — PDF 196, trang sách 194:** [PDF gốc](../../../data/team-4.1/raw/manuals/pdf/fadil-2019-caec6dfd.pdf#page=196) · [Bản chữ](../../../app/team-4.1/resources/ocr/fadil-2019-caec6dfd/pdf-196.txt).
  Hàng Bugi phải là **○ / ○ / ○ / ●**, hàng bộ lọc không khí (A/C) là
  **● / ● / ● / ●**. Nguồn có cả chữ **“thời gian theo tháng”** và nhãn
  **“Năm (1)”**; bản chữ giữ cả hai, đã cảnh báo, chưa suy ra lịch bảo dưỡng
  thống nhất từ chỗ mâu thuẫn này.

Nếu thấy khác, chỉ cần ghi **mẫu xe + trang PDF + dòng sai + chữ/số trong PDF**
vào cuối file. Không cần sửa raw OCR, chạy script hay tự tìm nguyên nhân.

## 2. Tùy chọn nếu muốn thêm độ tin cậy

Ba trang này cũng đã được trợ lý mở lại từ PDF gốc trong lượt kiểm cuối.
Không cần kiểm thêm để hoàn tất lượt kiểm mẫu tối thiểu ở mục 1.

| Trang | PDF / bản chữ | Điểm đối chiếu |
|---|---|---|
| Lux A PDF 94, sách 186–187 | [PDF](../../../data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf#page=94) · [Chữ](../../../app/team-4.1/resources/ocr/lux-a2-0-2019-f7c8429f/pdf-094.txt) | `130/4.500` kW/vòng/phút; `300/1.500` Nm/vòng/phút; offset `30 / 33 / 44` mm. Giữ header Loại 1/Loại 2 đúng nguồn, chưa suy phiên bản. |
| Lux SA PDF 163, sách 163 | [PDF](../../../data/team-4.1/raw/manuals/pdf/lux-sa2-0-2019-459e41a8.pdf#page=163) · [Chữ](../../../app/team-4.1/resources/ocr/lux-sa2-0-2019-459e41a8/pdf-163.txt) | Bugi `○ / ○ / ●`; nước làm mát `100.000 km hoặc 36 tháng`; giữ ô gộp. |
| Fadil PDF 204, sách 202 | [PDF](../../../data/team-4.1/raw/manuals/pdf/fadil-2019-caec6dfd.pdf#page=204) · [Chữ](../../../app/team-4.1/resources/ocr/fadil-2019-caec6dfd/pdf-204.txt) | `1399 cm³`, `73 kW / 6200`; mô-men MT/CVT `120 / 128 N•m` cùng `4400` vòng/phút. |

## 3. Phần đã tự kiểm — Huy không cần chạy lại

| Hạng mục | Kết quả |
|---|---|
| Code sau dọn gọn | 160 unit test đạt; các helper baseline không import hai script đã xóa |
| PostgreSQL trên **corpus cuối** | 4 integration test đạt; import/đọc lại đủ 39 tài liệu, 16.128 đoạn; import lại không nhân đôi; từ chối public schema, provenance thiếu và nội dung DB bị sửa |
| API trial | 18/18 trường hợp tìm đúng trang/mục; provenance trả về khớp artifact. Smoke có lọc tài liệu, chưa đo chất lượng câu trả lời/router |
| Toàn bộ bản chữ OCR | 540/540 file trong Git khớp bản dùng để dựng corpus, hash khóa đầu vào và số bản ghi review; dựng lại gói OCR giống từng byte |
| Nguồn native | 36/36 checksum nguồn khớp bản đã chọn |
| Gói bàn giao | ZIP kiểm CRC/SHA, giải nén vào thư mục sạch và đọc lại khớp corpus/eval; không cần OCR lại để import |
| Kiểm mẫu ảnh nguồn lần cuối | Đã mở lại đủ 6 trang ở mục 1–2, không phát hiện sai khác mới ở các dòng nêu trên |
| Ngoại lệ | Không có chunk từ sơ đồ Lux A PDF107 hoặc Lux SA PDF218; caption hình ứng viên còn lỗi không nằm trong corpus thử |

Bằng chứng: [kiểm cuối](corpus-handoff-20261118/final-review-checks.json),
[kết quả API](corpus-handoff-20261118/http-smoke.json),
[đóng gói](corpus-handoff-20261118/package-checks.json),
[biên bản dọn gọn](corpus-handoff-20261118/cleanup-checks.json).
So hash và test không phải phép đo độ đúng chữ OCR trên 540 trang.

## 4. Ngoại lệ giữ nguyên khi bàn giao

- **Sơ đồ quá mờ:** Lux A PDF107 và Lux SA PDF218 tiếp tục loại khỏi retrieval.
  Không cần Huy cố đọc lại ảnh mờ; muốn xử lý cần nguồn rõ hơn.
- **Mâu thuẫn trong nguồn:** giữ nguyên văn và cảnh báo, không tự chọn một giá
  trị làm facts. Chi tiết đã có trong hồ sơ review; Huy không phải giải quyết
  toàn bộ mâu thuẫn để bàn giao bản thử.
- **Hình không chú giải:** tìm được ngữ cảnh/vị trí chưa đồng nghĩa tìm được
  nội dung hình. Caption ghép sai giữ riêng, chưa tính yêu cầu này đã đạt.
- **Phối hợp:** Nhóm 1 chốt registry/alias/phiên bản cho nguồn trùng hoặc khác
  checksum; Nhóm 2 xác minh dữ kiện và hiệu lực; Nhóm 3 tích hợp agent và eval.
  Gói hiện tại còn `facts_eligible=false`, `independent_approval=pending`.

### Đối chiếu Nhóm 1 ngày 2026-11-18

Đã đọc `origin/feat/team-4.1/w03-document-registry` tại commit
`8f4f9165199625c6ea1b0af601ad787938b5aad8` đang có trên máy. **Schema, catalog
DB, API tài liệu và luồng candidate → review → publish đã có. Huy có thể tiếp
tục bước tích hợp; không còn phải chờ xây các thành phần này từ đầu.**

Đã chạy 29 unit test registry/sync/catalog/documents đạt. Schema mới nhận đủ
39 tài liệu và 16.128 đoạn của Huy; cả 39 ID/checksum có bản khớp trong manifest
Nhóm 1. Đây là kiểm offline, chưa chứng minh gói OCR chạy xuyên suốt trong
DB/agent của Nhóm 1.

Việc còn phải làm trước khi chốt tích hợp:

1. Adapter **đã có trên nhánh Huy**: bật `REVIEWED_OCR=1`, pipeline chung nhận
   bản chữ trong Git theo SHA PDF. Sau merge Nhóm 1 vẫn cần kiểm workflow
   registry/publication kết hợp; không coi thử nghiệm trên nhánh Huy là đã merge.
2. Preparer chung đã chuẩn hóa `Lux A2.0` → `LUX A2.0`,
   `Lux SA2.0` → `LUX SA 2.0` theo catalog hiện có.
   Có **19 tài liệu lệch metadata năm**: gói Huy giữ null, manifest Nhóm 1 có năm.
   Cần xét provenance trước khi hòa giải; không tự điền năm hoặc ghi đè registry
   chỉ vì lệnh dry-run cho phép update.
3. Ingest/export/index/agent đã kiểm trên **một chunk config chung** bằng DB
   riêng, dùng embedding/LLM giả local. Embedding provider thật và phát hành
   vẫn theo quickstart và workflow owner. Gói trial `69ca658c` chưa tự
   trở thành snapshot serving của Nhóm 1. Giữ nguyên gói đã đo, xuất phiên bản
   mới nếu thay mapping/metadata/config; không activate bộ phục vụ trong lượt rà soát.

Các đầu vào VF5 BCO3/Herio trùng hoặc VF8NP/VF WILD khác checksum vẫn đi qua
quy trình xác minh phiên bản; sự tồn tại của workflow không tự duyệt các bản đó.
[Bằng chứng đối chiếu](corpus-handoff-20261118/registry-compatibility.json).
Lượt này không sửa code Nhóm 1 hoặc ghi DB phục vụ.

## 5. Thử dữ liệu OCR trên giao diện

**Đường dùng chung cho người khác:** theo [Data Quickstart](../../../app/team-4.1/docs/DATA-QUICKSTART.md),
bật `REVIEWED_OCR=1` rồi chạy các lệnh prepare/ingest/build_index hiện có;
backend 8000/frontend 5173. Không cần copy `processed/ocr` hoặc ZIP. Phạm vi
đã thu hẹp về **chỉ thêm OCR**: không tự đổi catalog, lọc nhóm nguồn, tìm thêm
manifest HTML hoặc loại Markdown cũ. Các nhóm khác theo luồng cũ của owner.
[Kiểm phạm vi và hồi quy](corpus-handoff-20261118/ocr-only-scope-checks.json).
Khi bật OCR cần index chung phiên bản mới, không dùng kết quả eval trial cũ.

**Đường trial giữ để đối chứng:**

Bản chat OCR riêng dùng `http://127.0.0.1:5174`, backend cổng 18092,
snapshot `ocr-trial-8f892cc9a343`, đúng 3 cuốn/1.310 đoạn đã review.
[Lệnh khởi động và câu thử](../../../app/team-4.1/docs/OCR.md#thử-chat-trên-đúng-ba-cuốn-đã-ocr).
Port 5173/8000 là ứng dụng chính; sau khi ingest/index theo quickstart nó dùng
corpus chung có cả OCR, không tự lấy dữ liệu từ schema trial.

Huy đã cho phép đưa `main.py`, `routes/catalog.py` và test catalog vào Git.
Phần frontend dùng route catalog chung đã được đưa vào bản bàn giao; không
còn phụ thuộc ba file local ngoài commit.

Đã kiểm BM25/search, proxy/catalog, chat dùng LLM giả và trace PostgreSQL thật;
chưa gọi thử LLM ngoài do chờ xác nhận gửi đoạn trích đến provider.
Đây là môi trường BM25 + agent để thử OCR, chưa phải tích hợp registry Nhóm 1
hoặc kết quả hybrid/eval. [Bằng chứng](corpus-handoff-20261118/ocr-chat-checks.json).

## 6. Ghi nhận của Huy

Người kiểm: …

Ngày kiểm: …

- [ ] Đã kiểm mẫu 3 trang ở mục 1 và không thấy sai khác ở các dòng yêu cầu.
- [ ] Đồng ý nhận bàn giao **corpus thử kèm ngoại lệ mục 4**.

Lỗi/ghi chú nếu có: …

Sau xác nhận này có thể bàn giao bản thử cho Nhóm 3 theo
[hướng dẫn bàn giao](corpus-handoff-20261118/README.md). Việc phát hành vào
`/agent/chat` và duyệt facts là bước phối hợp riêng; các checkbox ở file này
không tự thay trạng thái trong DB/index hoặc biến mọi trang thành đã duyệt.
