# Trang "Thay đổi luật" cho trình bày demo — thiết kế

Ngày 01/12/2026. Người duyệt: Tùng. Liên quan: `2026-11-29-w05-law-change-impact-design.md` (luồng W05),
`docs/W05_VAN_HANH.md` (vận hành).

## 1. Mục đích

Trang W05 dùng để **trình bày demo** chuỗi luật đổi → hợp đồng bị ảnh hưởng → phụ lục. Người trình bày đi vào **từ
trang chính** `http://127.0.0.1:8501/` (trang chat), không qua Contract Studio. Toàn bộ kịch bản demo phải làm được
trên giao diện, không cần mở PowerShell giữa buổi.

Hiện trạng: trang nằm ở `/contract-studio/#w05`, chỉ có link nhỏ từ đầu Contract Studio; tông kem + navy của Studio,
chữ nhỏ, hiện mã kỹ thuật; bước "2 văn bản xung đột" phải chạy lệnh CLI; nút quay lại về Studio; không có gì cho
người xem biết đang ở bước nào.

## 2. Mục tiêu / ngoài phạm vi / không được xảy ra

Mục tiêu:
1. Menu trái trang chính có mục **"Thay đổi luật"** (cùng kiểu với "Duyệt kho luật", "Soát hợp đồng") → `/thay-doi-luat`.
2. Trang `/thay-doi-luat` theo tông trang chính / trang Duyệt kho luật (`ui/review.html`), có **thanh kịch bản demo**,
   nút nạp dữ liệu demo, báo tiến trình bước chạy lâu, chữ dễ đọc thay mã kỹ thuật.
3. Mọi đường cũ vào W05 (`/contract-studio/#w05`, link đầu Studio, dải cảnh báo trên trang hợp đồng) dẫn tới trang mới.

Ngoài phạm vi: nút "dựng lại demo từ đầu" (xóa dữ liệu, 1–2 phút — làm bằng lệnh trước buổi trình bày); đổi logic
luồng duyệt / cổng / phụ lục ở server; giao diện điện thoại; đăng nhập.

Không được xảy ra: trang lệch tông trang chính; phải dùng CLI giữa demo; hỏng test có sẵn (`w05.test.ts`,
`tests/test_w05_api.py`); Docker image thiếu trang mới.

## 3. Cách làm (đã chọn A)

| | Cách | Đánh đổi |
|---|---|---|
| **A (chọn)** | Trang riêng `/thay-doi-luat` = entry Vite thứ hai trong `contract-studio/`, dùng lại `live/w05.ts` + phần chi tiết của `ChangeDesk.tsx`, làm lại vỏ và tông | Vẫn build chung Vite với Studio; bù lại giữ nguyên phần đã chạy ổn trong diễn tập + test |
| B | HTML + JS thuần như `review.html` | Viết lại ~600 dòng, mất test, rủi ro trước demo |
| C | Chỉ thêm nút trỏ `/contract-studio/#w05` | Vẫn tông Studio, không có kịch bản — không đúng ý "không qua Studio" |

## 4. Thiết kế

### 4.1 Đường vào và route
- `ui/index.html`: thêm nút "Thay đổi luật" ngay dưới "Soát hợp đồng", cùng class, icon nét mảnh (lucide-style
  `refresh`/`scale`), `onclick="location.href='/thay-doi-luat'"`.
- Server: `GET /thay-doi-luat` (và `/thay-doi-luat/`) trả `contract-studio/dist/thay-doi-luat.html`; chưa build → 503
  cùng thông điệp như Studio. Asset vẫn ở `/contract-studio/assets/` (đã mount sẵn).
- Vite: `build.rollupOptions.input = { main: index.html, w05: thay-doi-luat.html }`; entry mới
  `src/w05-main.tsx` + CSS riêng `src/w05.css` (Inter, không kế thừa font/nền của `index.css`).
- Studio: `main.tsx` gặp `#w05` → `location.replace('/thay-doi-luat')`; link "Thay đổi luật" ở đầu `App.tsx` và
  nút trong `W05Alerts` (trang hợp đồng) → `/thay-doi-luat`.
- Docker: `Dockerfile` chép thêm `contract-studio/thay-doi-luat.html`; `.dockerignore` mở file này.

### 4.2 Tông (lấy từ `ui/review.html`)
Nền trang `#f7f7f8`; header trắng cao 56px, viền dưới `neutral-200`, trái: "← Quay lại chat" (về `/`) + tiêu đề
"Thay đổi luật · luật mới → hợp đồng → phụ lục" chữ 15px đậm; thẻ trắng viền `#e5e5e5` bo 16px; tab dạng viên, tab
đang chọn nền đen chữ trắng; chip bo tròn 11.5px; chữ Inter 14px, mực `#0d0d0d`, phụ `#525252`; nút chính nền đen;
màu trạng thái dùng bộ good/warning/critical của review.html. Không dùng navy `#1E3A5F`, nền kem, chữ có chân, chữ
"Contract Studio".

### 4.3 Bố cục
```
┌ ← Quay lại chat   Thay đổi luật · …                 [Người trình bày: ____] ┐
├──────────────────────────────────────────────────────────────────────────────┤
│ Kịch bản demo  ①Phát hiện ✓ ─ ②Duyệt văn bản ✓ ─ ③AI đề xuất gói ● ─ … ─ ⑨Rollback │
│ Bước tiếp theo: Mở "Gói luật", đổi ngày áp dụng sang 2025 để thấy cổng chặn [Mở] │
├──────────────────────────────────────────────────────────────────────────────┤
│ [Chờ duyệt] [Cảnh báo 4] [Hợp đồng bị ảnh hưởng] [Bản phát hành] [Monitor]       │
│ ┌ danh sách ─────────┐ ┌ chi tiết mục đang chọn ─────────────────────────────┐ │
│ │ Văn bản luật       │ │ (chưa chọn: gợi ý bước tiếp theo, không để trống)   │ │
│ │  NĐ 293/2025 …  ●  │ │                                                     │ │
│ └────────────────────┘ └─────────────────────────────────────────────────────┘ │
│ ⏳ Đang duyệt văn bản luật — chạy cổng truy xuất 22 câu, thường ~3 phút · 74 s  │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 4.4 Thanh kịch bản demo
Hàm thuần `demoSteps(items, releases, packAudit)` trong `live/w05.ts` trả 9 bước `{id, label, done, hint, target}`;
bước hiện tại = bước đầu chưa xong. Bấm một bước → mở mục / tab tương ứng (`target`).

| # | Bước | Xong khi | Bấm vào |
|---|---|---|---|
| 1 | Phát hiện luật mới | có `law_change` mà `payload.document.discovered_via != "demo"` | nút "Phát lại NĐ 293 (demo)" |
| 2 | Duyệt văn bản luật | mục đó `published` | mở mục |
| 3 | AI đề xuất gói luật | có `pack_change` | mở mục |
| 4 | Thử cổng chặn (tùy chọn) | lịch sử của `pack_change` có `to_state = blocked` | mở mục |
| 5 | Duyệt gói luật | có `pack_change` `published` | mở mục |
| 6 | Hợp đồng bị ảnh hưởng | có ít nhất một `amendment` (chỉ sinh từ "cần hành động"); gợi ý ghi thêm "còn N hợp đồng thiếu dữ kiện" | tab Hợp đồng bị ảnh hưởng |
| 7 | Phụ lục sửa đổi | có `amendment` `published` | mở phụ lục đang làm dở gần nhất |
| 8 | Hai văn bản xung đột | mọi `law_change` có `discovered_via = "demo"` đều `published` (và có ít nhất 2) | nút "Nạp 2 văn bản xung đột (demo)" |
| 9 | Rollback | có bản phát hành `reason` bắt đầu `rollback:` | tab Bản phát hành |

Bước 4 bắt đầu xong khi bước 5 xong mà chưa từng bị chặn → hiện "đã bỏ qua", không chặn bước sau.

### 4.5 Nút demo và API
- "Phát lại NĐ 293 (demo)" → `POST /api/w05/detect {replay: true}` (như cũ).
- "Nạp 2 văn bản xung đột (demo)" → `POST /api/w05/detect {replay: "conflict"}` → server đọc
  `W05_DIR/replay-conflict.json`. `replay` chỉ nhận `true` / `"main"` (replay.json) / `"conflict"`; giá trị khác → 400;
  file không có → 400 "Chưa có dữ liệu phát lại …".
- "Kiểm nguồn vbpl" (thật) chuyển vào menu "Thêm" ở góc phải, không đứng cạnh nút demo, tránh bấm nhầm khi trình bày.

### 4.6 Bước chạy lâu
Khi một thao tác đang chạy: dải dưới header ghi tên thao tác, việc server đang làm, thời gian thường gặp (từ diễn
tập 30/11) và số giây đã chạy, cập nhật mỗi giây; các nút thao tác khóa. Bảng thời gian (`BUSY_HINT` trong
`live/w05.ts`): duyệt văn bản luật ~3 phút (cổng truy xuất 22 câu + dựng lại chỉ mục), duyệt gói ~20 s (cổng rule +
soát lại hợp đồng), AI dàn ý / AI viết nháp ~20 s mỗi bước, kiểm tra phụ lục ~10 s, rollback ~2 phút, phát lại ~5 s.
Lỗi hiện trong thẻ đỏ có nút đóng, không mất ở lần bấm sau.

### 4.7 Dễ đọc
- Danh sách: tiêu đề mục là chính; mã mục (`amendment-0010`) chữ nhỏ xám. Trạng thái tiếng Việt (bảng sẵn có).
- Tab mới **Hợp đồng bị ảnh hưởng**: bảng `Hợp đồng | Quy định | Trước | Sau | Tình trạng | Phụ lục`, kết quả
  PASS/FAIL/UNKNOWN → Đạt / Vi phạm / Chưa xác định; hàng thiếu dữ kiện có ô nhập ngay trong hàng ("Trả lời và soát
  lại"); hàng cần hành động có nút "Mở phụ lục". Tên quy định: `label` server có thì dùng (brief phụ lục đã có),
  không có thì hiện `rule_key`.
- Hợp đồng hiện theo mã (`demo-low`; mục ảnh hưởng không mang tên file, mã demo đã đọc được — quyết của người viết
  spec). Tab ảnh hưởng hiện mục "cần hành động / thiếu dữ kiện / để biết"; mục "đã thay" chỉ hiện khi tick "Hiện cả
  mục đã xử lý".
- Khung chi tiết khi chưa chọn mục: gợi ý bước tiếp theo của kịch bản + nút "Mở".
- Mục văn bản luật demo (998/999) có chip "Văn bản giả lập".
- Ô "Người thực hiện" đổi tên "Người trình bày", nhớ trong localStorage như cũ; trống thì các nút báo cần nhập tên.

### 4.8 Giữ nguyên
Toàn bộ API khác, bảng `ACTIONS`/`WAITING`, các khối chi tiết (văn bản luật, gói luật + diff YAML, phụ lục 4 bước,
rollback + kiểm truy xuất, monitor) — chỉ đổi lớp/tông, không đổi hành vi. Server tắt W05 → trang hiện một thẻ
"Server chưa bật W05 (W05_ENABLED=1)" thay vì lỗi rời rạc.

## 5. Kiểm chứng
- pytest: `/thay-doi-luat` trả HTML khi có dist, 503 khi không; detect `replay:"conflict"` tạo 2 mục; `replay:"x"` → 400;
  mục "Thay đổi luật" có trong `ui/index.html` và trỏ `/thay-doi-luat`; Dockerfile/.dockerignore có file entry mới.
- `npm test` (tsx): `demoSteps` cho từng trạng thái của kịch bản (rỗng, sau bước 2, bị chặn, bỏ qua bước 4, sau rollback),
  nhãn Đạt/Vi phạm, `BUSY_HINT` có đủ thao tác; `npm run check`, `npm run build`.
- Chạy thật trên demo mới dựng: đi đủ 9 bước trên giao diện, chụp màn hình trang chính (có mục mới) và trang W05 ở
  vài bước; so tông với `/review`.

## 6. Để người làm quyết
Icon cụ thể, chữ gợi ý từng bước, cách vẽ thanh kịch bản (chấm nối hay danh sách ngang), có tách `ChangeDesk.tsx`
thành nhiều file hay không.
