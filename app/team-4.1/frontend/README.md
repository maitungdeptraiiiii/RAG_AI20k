# Chạy frontend local

Backend và dữ liệu phải được chuẩn bị theo `../docs/DATA-QUICKSTART.md`.

Terminal backend, từ `app/team-4.1`:

```bash
source .venv/bin/activate
unset USE_FAKES
python -m uvicorn src.api.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal frontend, từ `app/team-4.1/frontend`:

```bash
npm install
npm run dev
```

Mở URL Vite in ra (thường là http://localhost:5173). Vite proxy `/api` tới
http://127.0.0.1:8000. Không đặt API key trong frontend.

## Kiểm tra thủ công

1. Mở `http://127.0.0.1:8000/api/v1/health`: phải trả `{"status":"ok"}`.
2. Chọn **Khám phá xe**: danh mục lấy từ `/api/v1/catalog/vehicles`.
3. Chọn **Hỏi về xe** trên VF 3: khung chat phải chọn VF 3.
4. Hỏi “Hướng dẫn sạc VF 3”. Trong DevTools → Network, `POST /api/v1/agent/chat`
   phải có `history` mở đầu bằng lượt “Xe của tôi là VF 3.” (mẫu xe không gửi qua filter).
5. Kiểm tra loading, câu trả lời và mở **Nguồn tham khảo**.
6. Gửi câu hỏi tiếp: request kèm tối đa 12 tin lịch sử và cùng session_id.
7. Đổi mẫu xe: bắt đầu hội thoại mới. Thử VF 6 với câu hỏi bảo hành pin.
8. Tắt backend rồi gửi câu hỏi: giao diện phải báo lỗi, giữ lại câu hỏi để gửi lại.
9. Thử kích thước mobile và chế độ `/?view=widget`.

```bash
npm run build
```

Build tạo `dist/`. Khi triển khai cần reverse proxy `/api` tới backend;
proxy trong vite.config.ts chỉ phục vụ môi trường dev.

Danh mục hiện phản ánh dữ liệu API catalog; trang so sánh chỉ hiển thị nhóm xe
và độ phủ tài liệu. Chất lượng nội dung trả lời và dữ liệu catalog do backend cung cấp.
