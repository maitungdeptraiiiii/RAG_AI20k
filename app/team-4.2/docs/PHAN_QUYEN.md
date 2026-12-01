# Phân quyền, đăng nhập và tài khoản (User / Admin)

Mức demo: đủ để hai người dùng khác nhau không thấy hợp đồng của nhau và để tách việc quản lý kho luật khỏi việc
soát hợp đồng. Chưa phải hệ thống phân quyền cho môi trường công khai (xem "Giới hạn đã biết").
Mọi lệnh chạy từ `app/team-4.2`. Mã: `ui/access.py` (tài khoản, phiên, bảng chính sách), `ui/manage_users.py` (dòng lệnh).

## 1. Hai vai trò

| Vai trò | Làm được | Không làm được |
|---|---|---|
| **User** | Contract Studio: tải lên và soát hợp đồng **của mình**, hồ sơ nhiều văn bản, bổ sung văn bản, hỏi đáp trên hợp đồng; chat hỏi đáp luật (kho luật + tài liệu thường Admin đã đánh dấu "dùng cho User"); API trả cảnh báo và **phụ lục** của hợp đồng mình, nhưng **giao diện phụ lục dành cho User chưa có**: nó đến cùng hộp thông báo ở Đợt 5 (trang Thay đổi luật chỉ dành cho Admin) | Nạp / xóa tài liệu, duyệt kho luật, duyệt văn bản luật hay gói luật; xem hợp đồng của người khác; xem danh sách tài liệu thường chưa đánh dấu |
| **Admin** | Quản lý kho luật và tài liệu (`/upload`, `/review`, `/admin`), trang **Thay đổi luật** (xem bản tự áp dụng; xử lý hàng **cần Admin xử lý** bằng áp dụng tay với digest hoặc từ chối; rollback; đóng cảnh báo), đánh dấu tài liệu "dùng cho User", xem phụ lục của mọi người (chỉ đọc: giao diện chỉ còn nút tải về, ghi thì server trả 403) | **Không đọc nội dung hợp đồng** của User (cố ý, theo thiết kế); không sửa / duyệt phụ lục của User |

Mỗi tài khoản có đúng một vai trò. Một người cần cả hai thì dùng hai tài khoản.

## 2. Đăng nhập và cookie

- Trang đăng nhập: `/login` (sau khi đăng nhập: User vào `/`, Admin vào `/admin`). Chưa đăng nhập mở trang nào cũng bị chuyển về `/login?next=<đường dẫn>`; gọi API thì nhận `401 {"error": ...}`.
- Cookie phiên `rag_session`: ký bằng khóa bí mật, `HttpOnly`, `SameSite=Lax`, sống 12 giờ; cờ `Secure` bật khi đặt `COOKIE_SECURE=1`. Cookie chỉ chứa tên đăng nhập và số đợt phiên; **vai trò được tra lại từ kho tài khoản ở mỗi request**, nên đổi vai trò / khóa tài khoản có hiệu lực ngay.
- Đăng xuất (hoặc đổi mật khẩu, khóa tài khoản) làm cookie cũ vô hiệu phía server.
- Tên đăng nhập không phân biệt hoa thường (chuẩn hóa về chữ thường), 3–32 ký tự `a-z 0-9 _ . -`; không dùng `system`, `scheduler`. Mật khẩu tối thiểu 8 ký tự.
- Sai mật khẩu 5 lần liên tiếp (cùng địa chỉ + tên) thì bị chặn tạm 5 phút. Thông báo lỗi luôn chung chung ("Sai tên đăng nhập hoặc mật khẩu"), không cho biết tên có tồn tại hay không.
- Mật khẩu chỉ lưu dạng băm; **không có mật khẩu mặc định** ở bất kỳ đâu (mã, Docker, `.env.example`).

## 3. Biến môi trường

| Biến | Tác dụng | Mặc định |
|---|---|---|
| `ADMIN_USERNAME` | Tên tài khoản Admin đầu tiên, tạo lúc khởi động cùng `ADMIN_PASSWORD`. Thiếu một trong hai: không tạo, app vẫn chạy nhưng không ai đăng nhập được cho tới khi có tài khoản (tạo bằng `manage_users.py` hoặc đặt biến rồi khởi động lại). Đã có tài khoản cùng tên thì bỏ qua, **không đổi mật khẩu** | không có |
| `ADMIN_PASSWORD` | Mật khẩu của tài khoản trên (tối thiểu 8 ký tự). Chỉ đặt trong `.env` / môi trường của bạn, không commit | không có |
| `DEMO_USER_USERNAME` | Tên một User dùng thử (tùy chọn), tạo cùng `DEMO_USER_PASSWORD`; đồng thời là người nhận các hợp đồng cũ chưa có chủ (mục 5) | không có |
| `DEMO_USER_PASSWORD` | Mật khẩu của User dùng thử (tối thiểu 8 ký tự) | không có |
| `SESSION_SECRET` | Khóa ký cookie, **tối thiểu 32 ký tự**; ngắn hơn thì server từ chối khởi động (báo lỗi, không in giá trị). Đổi giá trị = mọi người phải đăng nhập lại | trống: tự sinh 32 byte ngẫu nhiên, lưu ở `<AUTH_DIR>/session.key` một lần |
| `AUTH_DIR` | Thư mục chứa `users.sqlite`, `session.key`, danh sách tài liệu dùng cho User | `<data_dir>/auth` (trong Docker: nằm trong volume dữ liệu) |
| `COOKIE_SECURE` | `1` = cookie chỉ gửi qua HTTPS. Đặt khi chạy sau HTTPS | trống (tắt) |
| `CORS_ORIGINS` | Các Origin được phép gửi POST / PUT / PATCH / DELETE từ trang khác, cách nhau dấu phẩy (dev Vite). Cùng Origin với Host luôn được | `http://127.0.0.1:5173, http://localhost:5173` |
| `ALLOWED_HOSTS` | Nếu đặt: chỉ nhận request có Host nằm trong danh sách (cách nhau dấu phẩy), khác thì 400 | trống: không kiểm Host |

Mẫu: `.env.example` (gốc app) và `docker/.env.example`; để trống thì tài khoản tương ứng không được tạo.

## 4. Tạo, đặt lại, khóa tài khoản

Lần đầu: đặt `ADMIN_USERNAME` / `ADMIN_PASSWORD` (và tùy chọn `DEMO_USER_*`) trong `.env` rồi khởi động. Về sau dùng dòng lệnh (thao tác thẳng vào kho tài khoản, không cần server đang chạy; có hiệu lực ngay):

```powershell
.venv/Scripts/python.exe ui/manage_users.py create <tên> <admin|user>   # hỏi mật khẩu 2 lần, không nhận qua đối số
.venv/Scripts/python.exe ui/manage_users.py set-password <tên>          # đặt lại mật khẩu; cookie cũ của tài khoản đó hết hiệu lực
.venv/Scripts/python.exe ui/manage_users.py disable <tên>               # khóa: đăng nhập và cookie đang có đều bị từ chối
.venv/Scripts/python.exe ui/manage_users.py enable <tên>
.venv/Scripts/python.exe ui/manage_users.py list
```

Mật khẩu cũng đọc được từ biến `NEW_PASSWORD` (dùng khi chạy không tương tác). Thư mục tài khoản theo `AUTH_DIR`.

Trong Docker (dữ liệu nằm trong volume của container):

```bash
docker compose exec app python ui/manage_users.py create alice user
docker compose exec app python ui/manage_users.py set-password admin
docker compose exec app python ui/manage_users.py list
```

Không có terminal tương tác (script) thì thêm `-T` và truyền mật khẩu qua biến: `docker compose exec -T -e NEW_PASSWORD=... app python ui/manage_users.py create alice user`.

## 5. Sở hữu hợp đồng và hợp đồng cũ

- Hợp đồng mới tải lên thuộc về User đang đăng nhập. Chỉ chủ mới đọc / sửa / soát / hỏi đáp được; người khác (kể cả Admin) nhận **404** như thể hợp đồng không tồn tại. Danh sách hợp đồng, hồ sơ nhiều văn bản, phụ lục và cảnh báo W05 đều lọc theo chủ.
- Hợp đồng tạo **trước khi có đăng nhập** chưa có chủ nên không hiện cho ai. Ở lần đầu dựng kho hợp đồng sau khi nâng cấp, hệ thống gán chúng cho `DEMO_USER_USERNAME` (nếu biến đó đặt và tài khoản tồn tại, là User, chưa khóa). Không đặt thì chúng nằm chờ, không mất; tạo User dùng thử, đặt `DEMO_USER_USERNAME` rồi khởi động lại server để nhận (gán một lần mỗi lần server dựng kho hợp đồng).

## 6. Tài liệu "dùng cho User"

Chat hỏi đáp luật của User luôn có kho luật có phiên bản. **Tài liệu thường** (nạp qua `/upload`) mặc định chỉ Admin thấy; ở trang chính, danh sách tài liệu của Admin có ô **"Dùng cho User"**: đánh dấu thì tài liệu đó mới vào chế độ Think và danh sách của User. Bỏ đánh dấu thì rút lại ngay. Danh sách lưu ở `<AUTH_DIR>/user_visible_docs.json`.

## 7. Tóm tắt chính sách route

Mọi route đều phải khai báo trong `access.POLICY` (mặc định-từ-chối): thêm route mà quên khai báo thì server không khởi động; test kiểm tra không có mục thừa.

| Nhóm | Ai vào được | Ví dụ |
|---|---|---|
| Công khai | Mọi người | `/login`, `/api/auth/login`, `/api/health`, `/contract-studio/assets` (tệp tĩnh) |
| Cả hai vai trò | User và Admin | `/` (chat), `/api/chat`, `/api/info` (User chỉ nhận thông tin kho luật), `/api/auth/me`, `/api/auth/logout`, `/api/w05/items`, `/api/w05/alerts` (đã lọc theo vai trò) |
| Chỉ Admin | Admin | `/admin`, `/upload`, `/review`, `/thay-doi-luat`, `/api/ingest`, `/api/legal/*`, `/api/admin/docs/{id}/user-visible`, thao tác quản lý trên `/api/w05/*` (detect, releases, rollback, đóng cảnh báo) |
| Chỉ User | User | `/contract-studio/`, `/contracts`, `/api/contracts/*`, `/api/contract-studio/*`. Route theo hợp đồng / hồ sơ còn kiểm chủ: không phải chủ hoặc không tồn tại thì 404 |

Phụ lục W05 (`/api/w05/items/{id}...` loại `amendment`): API cho phép User thao tác trên phụ lục của hợp đồng mình (giao diện cho User đến cùng hộp thông báo ở Đợt 5; đến lúc đó demo đi theo chuỗi phát hiện văn bản luật → duyệt / áp dụng → hợp đồng bị ảnh hưởng → cảnh báo); Admin chỉ GET, ghi thì 403. Các mục khác (văn bản luật, gói luật...) chỉ Admin.

Mã trạng thái: chưa đăng nhập 401 (API) hoặc 302 `/login?next=...` (trang); sai vai trò 403 (API) hoặc 302 về trang của vai trò đó.

## 8. Giới hạn đã biết

Đây là mức demo; các điểm sau đã biết và chưa xử lý:

- Chống đoán mật khẩu nằm **trong bộ nhớ của từng tiến trình** (mất khi khởi động lại; nhiều tiến trình đếm riêng) và tính theo địa chỉ client. **Sau reverse proxy mọi người dùng chung một địa chỉ IP** nên dùng chung bộ đếm; chưa có tùy chọn tin `X-Forwarded-For`. Chưa có giới hạn tải cho việc thử liên tục với nhiều tên lạ.
- Kiểm Host là tùy chọn: chỉ có tác dụng khi đặt `ALLOWED_HOSTS`. Kiểm Origin (chống CSRF) luôn bật cho phương thức ghi.
- `SESSION_SECRET` chỉ đặt trong `.env` sẽ **không có tác dụng nếu khởi động bằng `uvicorn server:app`** thay vì `python ui/server.py` (lệnh sau nạp `.env` và dựng kho tài khoản trước khi đọc khóa; lệnh trước thì biến phải có sẵn trong môi trường tiến trình). Khi đó cookie ký bằng khóa tự sinh.
- Phiên hết hạn **giữa chừng**: các lời gọi API của trang chat (`/`) và Contract hỏi đáp chuyển về `/login?next=...` khi gặp 401; các trang khác (Contract Studio React, `/upload`, `/review`) có thể chỉ báo lỗi, tải lại trang để được chuyển.
- `ui/legal_api.py` (duyệt kho luật, nạp văn bản luật) vẫn lấy `by` / `reviewer` từ nội dung request, chưa thay bằng danh tính phiên đăng nhập (chỉ Admin vào được, hiện có một Admin).
- Trả lời dữ kiện còn thiếu cho mục ảnh hưởng (impact) hiện chỉ Admin làm được; sẽ xem lại ở Đợt 4 / 5.
- `/doc/...` và `/api/doc_content/...` mở cho cả User: User biết tên tệp thì đọc được tài liệu thường chưa đánh dấu trong `raw/`. Dấu "dùng cho User" chỉ quyết định tài liệu nào được dùng để trả lời, không chặn tải tệp.
- Chặn đoán mật khẩu tính theo cặp (địa chỉ IP, tên đăng nhập): sai 5 lần thì tài khoản đó bị khóa 300 giây (kẻ lạ có thể khóa tài khoản người khác nếu cùng IP). Sau NAT của Docker mọi máy chung một IP nên cũng chung bộ đếm.
- Đăng xuất tăng "đợt phiên" của tài khoản: đăng xuất ở một thẻ / trình duyệt sẽ đăng xuất mọi phiên của tài khoản đó. Khi demo, dùng tài khoản riêng cho mỗi trình duyệt.
- Thư mục `contract-studio/dist/` không nằm trong git: mỗi máy phải `npm run build` (trong `contract-studio/`) sau khi clone hoặc đổi mã giao diện; thiếu thì `/contract-studio/` không có giao diện. Image Docker đã build sẵn.
- Admin không đọc được nội dung hợp đồng là chủ ý; hệ thống không có chế độ "đăng nhập thay" để hỗ trợ User.
- Tệp tài khoản (`users.sqlite`, `session.key`) chỉ được chặn quyền (chmod 600/700) trên hệ điều hành hỗ trợ; trên Windows dựa vào quyền thư mục của người dùng.
- Không có đăng ký tự phục vụ, quên mật khẩu qua email, xác thực hai bước hay nhật ký đăng nhập riêng.
