# W05 — Vận hành: luật đổi → hợp đồng bị ảnh hưởng → phụ lục sửa đổi

Thiết kế: `docs/superpowers/specs/2026-11-29-w05-law-change-impact-design.md`. Mã: `src/rag/watch/`, API
`ui/w05_api.py`, trang `/thay-doi-luat` (mục "Thay đổi luật" ở menu trái trang chính; mã giao diện `contract-studio/src/ChangeDesk.tsx`, `src/w05/`). Mọi lệnh chạy từ `app/team-4.2`.
**Máy mới / clone mới:** làm theo [W05_CHAY_MAY_KHAC.md](W05_CHAY_MAY_KHAC.md) trước (bundle kho luật cần sửa đường dẫn).

## 1. Chuỗi xử lý và các chốt người duyệt

```
vbpl.vn / phát lại ──► [phát hiện] ──► văn bản luật (chốt 1: sửa / duyệt / từ chối)
                                          │ staging snapshot ─► cổng truy xuất ─► CHẶN | công bố = bản phát hành mới
                                          ▼
                      [ảnh hưởng]  điều bị đổi ↔ neo + nguồn giá trị của gói ↔ hợp đồng còn hiệu lực
                                          │ nguồn giá trị bị đổi
                                          ▼
                      đề xuất sửa gói (LLM + câu trích; chốt 2) ─► cổng rule ─► CHẶN | bộ gói mới = bản phát hành mới
                                          ▼
                      [soát lại] rules_only tại ngày hiệu lực ─► cần hành động | thiếu dữ kiện | để biết
                                          ▼ cần hành động
                      phụ lục: brief → dàn ý → nháp → kiểm tra (ghép + chạy lại luật) → duyệt (chốt 3) → xuất bản
```

Trạng thái từng loại mục (bảng đầy đủ: `src/rag/watch/store.py` `TRANSITIONS`):

| Loại | Trạng thái | Ghi chú |
|---|---|---|
| Văn bản luật | phát hiện → đã duyệt → đã phát hành / bị cổng chặn; từ chối | Thao tác `pending` hoặc **xung đột** phải được quyết định (nhận/bỏ) trước khi duyệt. Bị chặn: sửa rồi duyệt lại |
| Lỗi nguồn | mở → bỏ qua | Text rỗng, không ra Điều nào, checksum sai — KHÔNG vào luồng duyệt luật |
| Gói luật | đề xuất → đã duyệt → đã phát hành / bị chặn; từ chối | Còn lỗi tự kiểm thì không duyệt được; sửa sau khi duyệt = về đề xuất |
| Ảnh hưởng | mở → cần hành động / thiếu dữ kiện / để biết; đã thay | Tự chuyển sang bản phát hành mới và soát lại; rollback → đã thay |
| Phụ lục | brief → dàn ý → nháp → đã kiểm tra → đã duyệt → đã xuất bản; từ chối | Sửa một bước xóa các bước sau; chỉ "đã kiểm tra" mới duyệt được; chỉ "đã duyệt" mới tải về |

Mọi chuyển trạng thái ghi audit cùng giao dịch: ai, lúc nào, hành động, trạng thái trước/sau, diff nội dung, phiên bản,
lý do (`python -m rag.watch show <mục>` hoặc mục "Lịch sử" trên trang).

## 2. Chạy

### Dữ liệu demo (không đụng kho thật)

```powershell
.venv/Scripts/python.exe scripts/w05_demo_setup.py --legal-dir data/team-4.2/legal --out data/team-4.2/w05-demo
```

Tạo: kho luật thiếu NĐ 293/2025, bộ gói thiếu kỳ lương vùng 2026-01-01, `w05/replay.json` (NĐ 293/2025 thật),
`w05/replay-conflict.json` (2 văn bản **giả lập, ghi rõ DEMO**), 6 hợp đồng lao động mẫu đã soát. Script in lệnh bật
server.

### Server

| Biến | Ý nghĩa |
|---|---|
| `W05_ENABLED=1` | bật W05 (không đặt: server chạy như trước, đọc gói trong repo) |
| `W05_DIR` | thư mục W05 (mặc định `data/team-4.2/w05`) |
| `W05_LEGAL_DIR`, `W05_CONTRACTS_DIR` | kho luật / kho hợp đồng thay cho mặc định (demo) |
| `W05_WATCH_EVERY_MIN` | kiểm nguồn tự động theo chu kỳ (phút) trong luồng nền |
| `W05_REPLAY=1` | luồng nền dùng `W05_DIR/replay.json` thay vì vbpl.vn |

Mở `http://127.0.0.1:8501/thay-doi-luat` (hoặc mục "Thay đổi luật" ở menu trái trang chính `http://127.0.0.1:8501/`;
link cũ `/contract-studio/#w05` tự chuyển sang). Thanh **Kịch bản demo** ở đầu trang dẫn 9 bước: phát lại NĐ 293 →
duyệt văn bản → AI đề xuất gói → thử cổng chặn → duyệt gói → hợp đồng bị ảnh hưởng → phụ lục → 2 văn bản xung đột
(nút "Nạp 2 văn bản xung đột (demo)", không cần CLI) → rollback; mỗi bước tự đánh dấu theo dữ liệu server. Nhập tên người
hiện ở góc phải trước mọi thao tác.

### CLI

```powershell
$env:PYTHONPATH='src'
.venv/Scripts/python.exe -m rag.watch detect [--replay FILE]
.venv/Scripts/python.exe -m rag.watch loop --every 60 [--replay FILE]
.venv/Scripts/python.exe -m rag.watch items --kind law_change
.venv/Scripts/python.exe -m rag.watch approve <mục> --note "..."     # văn bản luật / gói / phụ lục
.venv/Scripts/python.exe -m rag.watch reject <mục> --reason "..."
.venv/Scripts/python.exe -m rag.watch releases
.venv/Scripts/python.exe -m rag.watch rollback r-0001 --reason "..."  # exit 1 nếu kiểm truy xuất lệch
.venv/Scripts/python.exe -m rag.watch monitor
```

Diễn tập toàn chuỗi với LLM thật (khoảng 15 phút, ~25 lời gọi LLM):
`.venv/Scripts/python.exe scripts/w05_rehearsal.py --out data/team-4.2/w05-rehearsal --results ../../evals/team-4.2/results/w05/rehearsal`

## 3. Cổng regression (ngưỡng chốt trước: `src/rag/watch/config/gates.yaml`)

- **Duyệt văn bản luật**: bộ 22 câu truy xuất cố định (`config/probes.yaml`) chạy trên snapshot hiện hành và staging.
  Câu không liên quan văn bản vừa đổi mà đổi kết quả → chặn; câu liên quan không tìm ra phiên bản mới → chặn.
- **Duyệt gói luật**: bộ mẫu `tests/fixtures/rete` + ca lịch sử `config/history_cases.yaml`, so bộ gói cũ/mới. Rule bị
  chạm chỉ được đổi kết quả từ **ngày hiệu lực của văn bản** trở đi; đổi ở ngày đã qua (vd. người duyệt nhập sai ngày)
  hoặc ở rule khác → chặn.
- **Bench agent test 50**: cổng tay trước demo, tụt tối đa 2 câu so với run6.
- Báo cáo mỗi lần: `W05_DIR/regression/<mục>-<lần>/REPORT.md` + `report.json`.

Khi bị chặn: đọc REPORT.md; nếu do dữ liệu nhập sai thì sửa mục rồi duyệt lại; nếu do probes cũ không còn đúng (luật
thật đổi nghĩa câu hỏi) thì sửa `probes.yaml` **và đổi `version` trong gates.yaml**, commit, ghi lý do.

## 4. Cảnh báo, monitor

- Cảnh báo chỉ cho: quy định chuyển sang vi phạm (cần hành động) và thiếu dữ kiện. Cùng hợp đồng + quy định còn cảnh
  báo mở thì không báo lại. "Để biết" (căn cứ đổi, kết quả không đổi) không cảnh báo.
- Monitor (`/thay-doi-luat` → Monitor, hoặc `monitor`): lần kiểm nguồn gần nhất (đỏ nếu quá 2 chu kỳ), lỗi nguồn, hàng chờ theo
  loại + tuổi mục lâu nhất, cổng gần nhất, điều phụ lục thiếu trích dẫn, LLM (lời gọi, lỗi theo loại: timeout /
  token_limit / bad_output / api, độ trễ trung vị, ký tự vào/ra — client không trả token nên không ghi token).

## 5. Bản phát hành và rollback

Bản phát hành = snapshot luật + bộ gói (`W05_DIR/packs/<set>/`) + (đồ thị dựng theo snapshot). Con trỏ `W05_DIR/RELEASE`.
Snapshot mà bản phát hành dùng được **ghim** (không bị dọn).

Rollback tạo **bản phát hành mới** mang nội dung bản đích (snapshot mới chép kho của bản đích + bộ gói của bản đích),
vì chỉ mục chat chỉ nhận snapshot mới hơn. Sau đó: đồng bộ đồ thị, dựng lại chỉ mục chat, chạy 22 câu truy xuất cố
định và so với kết quả của snapshot đích — khớp mới tính là xong. Mục ảnh hưởng → "đã thay"; brief/phụ lục chưa xuất
bản → từ chối (lý do ghi rollback).

## 6. Sao lưu, chép gói đã duyệt về repo

- Sao lưu: `W05_DIR/` (workflow.sqlite, packs/, regression/, RELEASE), `legal/snapshots/` + `legal/CURRENT` +
  `legal/raw/`, `contracts/`.
- Gói đã duyệt chỉ nằm ở `W05_DIR/packs/<set>/`. Muốn đưa vào repo: so `W05_DIR/packs/<set>/<gói>/` với
  `src/rag/rules/packs/<gói>/`, chép file, chạy `pytest tests/test_rules_*.py`, commit kèm mã mục `pack_change-…`.

## 7. Giới hạn đã biết

Xem `reports/week-05/team-4.2/han_che/tung.md`.
