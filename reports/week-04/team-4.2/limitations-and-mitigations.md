# W04 — Tú: bộ hồ sơ demo, kịch bản, Contract Studio

Phân công gốc: `app/team-4.2/docs/phan_cong_w04/tu.md` (D1–D5). Người làm thực tế: Tú (nhận lại phần này ngày 22/11).
Chi tiết từng mục (mã trong ngoặc): `app/team-4.2/docs/superpowers/notes/w04-rule-engine/han_che_va_loi_ton_dong.md`, các mục "Hồ sơ nhiều văn bản", T, U.

## Đã làm

- **Hồ sơ mẫu ba miền** trong `app/team-4.2/tests/fixtures/rete/`:
  - lao động: a1 (một HĐ + 3 phụ lục theo thời gian), b1–b5 (nhiều HĐ của một NLĐ: giới hạn số lần ký, ngoại lệ, chuyển loại HĐ, kết luận tự rút lại khi bổ sung HĐ bị sót, thử việc lại cùng công việc);
  - vay: 7 hợp đồng; thuê nhà: 10 hợp đồng + hồ sơ r1;
  - thêm consumer (6) và commercial (4).
- **Kịch bản demo** theo bước (tải → bổ sung văn bản → trả lời câu hỏi → đổi ngày soát) cho a1, b1/b2, b3/b4, r1.
- **Contract Studio**:
  - soát hồ sơ nhiều văn bản tải lên (`#ho-so`): nhận diện loại, người dùng xác nhận, ra kết quả rule xuyên văn bản;
  - **bổ sung văn bản** (phụ lục hoặc HĐ khác → phiên bản mới, so với bản trước, bản cũ chỉ đọc). Chạy thật với hồ sơ b4: phụ lục nâng lương đổi đúng 1/55 mục; thêm HĐ bị sót thì tính lại 3/55 rule.

## Hạn chế

| # | Hạn chế | Hậu quả | Mã |
|---|---|---|---|
| 1 | **Giao diện "Bổ sung văn bản" chưa thử trên trình duyệt**, chưa chạy với PDF/DOCX thật | Có thể còn lỗi giao diện chưa ai thấy | U.11, T.6 |
| 2 | Bản nháp (văn bản đã đọc, dữ kiện đã trích) chỉ giữ trong **bộ nhớ server** | Khởi động lại server là mất nháp, người dùng phải tải lại | T.3, U.7 |
| 3 | Ghi đĩa khi công bố phiên bản **không trọn gói** | Lỗi giữa chừng có thể để lại hợp đồng dở dang trên đĩa | U.8 |
| 4 | Màn hồ sơ chỉ hiện **rule xuyên văn bản**; chỉ gói lao động khai cách tách đối tượng | Hồ sơ thuê / vay / mua bán tải lên ra 0 đối tượng; lương tối thiểu theo kỳ phải xem ở màn từng hợp đồng | T.1, T.5 |
| 5 | Trả lời câu hỏi trên một phiên bản chỉ chạy lại rule của hợp đồng đó | Bảng "So với bản trước" và rule liên hợp đồng không cập nhật theo câu trả lời | U.4, U.3 |
| 6 | UI chưa dùng dữ liệu gộp "một điều khoản vi phạm nhiều quy định" và "đạt chỉ vì có mặt"; chưa có chỗ sửa loại hợp đồng nhận diện sai | Báo cáo trên UI còn dòng trùng / dòng "đạt" gây nhiễu; sửa loại phải qua API | S.15, R.7 |
| 7 | Hồ sơ vay, thuê, tiêu dùng, thương mại là bộ lẻ, **chưa có kịch bản**; dòng thời gian a1 chưa so với gold | Demo theo bước chỉ có miền lao động và r1 | R.3, 7.10 |
| 8 | Bảng đối chiếu phiên bản không kèm lời văn căn cứ luật, mục mâu thuẫn không liệt kê các giá trị xung đột | Người xem phải mở cây giải thích mới biết vì sao | U.6 |

Xem thêm: H.4–H.6, T.4, T.7, U.2, U.9, U.10, R.2.

## Định hướng khắc phục

| Ưu tiên | Việc | Sửa # | Cần quyết |
|---|---|---|---|
| 1 | Chạy thử giao diện trên trình duyệt với b4 và một PDF thật, ghi lỗi | 1 | — |
| 2 | Lưu nháp ra đĩa; công bố phiên bản ghi vào thư mục tạm rồi đổi tên một lần | 2, 3 | — |
| 3 | UI dùng `shared_clauses` / `presence_only` để gộp và ẩn; thêm ô chọn lại loại hợp đồng | 6 | — |
| 4 | Trả lời câu hỏi thì tính lại cả rule liên hợp đồng và bảng so sánh | 5 | — |
| 5 | Viết kịch bản cho một hồ sơ vay và một hồ sơ thuê; so dòng thời gian a1 với gold | 7 | — |
| 6 | Khai cách tách đối tượng cho gói thuê / vay khi có rule xuyên văn bản có căn cứ | 4 | Phụ thuộc phần luật (Tuấn) |
| 7 | Bảng đối chiếu kèm câu luật và các giá trị xung đột | 8 | — |
