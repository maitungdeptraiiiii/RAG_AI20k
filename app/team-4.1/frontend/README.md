# Frontend — Trợ lý VinFast

Khung giao diện React + TypeScript + Vite, lấy cảm hứng từ chatbot tham khảo, biến tấu tông trắng/xanh, thẻ chức năng và màn hình chào. Hiện dùng CSS thuần cho khung đầu tiên; chưa thêm Tailwind/shadcn khi chưa cần component phức tạp.

## Chạy local

Cài Node.js 22 LTS trở lên, sau đó từ thư mục này:

```bash
npm install
npm run dev
```

Mở địa chỉ Vite in trong terminal. Kiểm tra TypeScript và build bằng `npm run build`.

## Phạm vi

- Sáu nút chức năng, nhập/gửi tin nhắn, menu bắt đầu lại, đóng/mở/thu nhỏ cửa sổ.
- Máy tính: widget góc phải. Điện thoại: giao diện toàn màn hình.
- Chưa gọi API, chưa có dữ liệu xe hoặc kết quả tư vấn. Mọi thao tác chỉ ở trình duyệt và phản hồi thông báo chưa tích hợp backend, không tạo đăng ký thật.
- Có script nhúng/iframe; chưa lưu hội thoại khi tải lại trang.
- Font tải từ Google Fonts; khi offline dùng font sans-serif hệ thống.

Điểm bắt đầu: `src/main.tsx` (giao diện/tương tác), `src/styles.css` (giao diện responsive). UI Streamlit hiện tại và backend được giữ nguyên.

## Website và widget

Website: `/#home`, `/#vehicles`, `/#compare`, `/#consult`. Chỉ chatbot: `/?view=widget`.
Chat dùng chung trong `src/main.tsx`, website trong `src/website.tsx`. Form nhu cầu chỉ tương tác local, chưa gửi/lưu hay đề xuất thật. Hội thoại trang tư vấn và widget độc lập, có thể reset khi chuyển trang. Website responsive cho điện thoại, chưa phải app native.

Nhúng sau khi host frontend ở gốc tên miền (thay địa chỉ ví dụ):

```html
<script src="https://YOUR-HOST/widget.js" defer></script>
```

Script tạo nút mở iframe và xác minh origin/source của thông điệp đóng. CSP của trang chủ cần cho phép script/frame từ host frontend; host frontend cần cho phép iframe qua X-Frame-Options/frame-ancestors.
