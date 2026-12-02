# W05 — Vận hành: luật đổi → hợp đồng bị ảnh hưởng → phụ lục sửa đổi

Thiết kế: `docs/superpowers/specs/2026-11-29-w05-law-change-impact-design.md`. Mã: `src/rag/watch/`, API
`ui/w05_api.py`, trang `/thay-doi-luat` (mục "Thay đổi luật" ở menu trái trang chính; mã giao diện `contract-studio/src/ChangeDesk.tsx`, `src/w05/`). Mọi lệnh chạy từ `app/team-4.2`.
**Máy mới / clone mới:** làm theo [W05_CHAY_MAY_KHAC.md](W05_CHAY_MAY_KHAC.md) trước (bundle kho luật cần sửa đường dẫn).

## 1. Chuỗi xử lý và cổng tự động

```
vbpl.vn / phát lại ──► [phát hiện] ──► văn bản luật (qua cổng thì tự áp dụng; không thì giữ cho Admin)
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
| Văn bản luật | phát hiện → đang phân tích → đã áp dụng / **cần Admin xử lý** → đã rollback hoặc từ chối | Qua cổng thì tự áp dụng; mục bị giữ cần Admin áp dụng tay với digest đã xem hoặc từ chối |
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

### Chế độ trình diễn (nút "Cập nhật luật" chạy trong ~10 giây)

Chạy thật luồng cập nhật luật mất ~12 phút (embedding, LLM đề xuất gói, đồ thị, soát lại). Để thuyết trình, chạy thật
MỘT lần trước (server tắt, vì cần khóa kho vector):

```powershell
.venv/Scripts/python.exe scripts/w05_present_prepare.py --owner user_demo      # ra data/team-4.2/w05-present
.venv/Scripts/python.exe scripts/w05_present_prepare.py --rollback-only            # dựng sẵn bản rollback (~2 phút)
$env:W05_PRESENT_DIR='data/team-4.2/w05-present'; .venv/Scripts/python.exe ui/server.py
```

`before/` = bản demo (6 hợp đồng lao động mẫu của `--owner`), `after/` = cùng bản đó sau khi đã chạy thật phát lại
NĐ 293/2025: văn bản luật tự áp dụng qua cổng, **đề xuất cập nhật gói lương vùng giữ lại cho Admin duyệt tay**
(`present.json`: tóm tắt + thời gian chạy thật). Hợp đồng User tải lên ở bản "trước" được chép sang bản "sau" và tính
ảnh hưởng (chỉ rule). Luồng trình bày gợi ý:

1. `user_demo`: hỏi chat "Lương tối thiểu vùng I hiện nay là bao nhiêu?" (trả lời theo NĐ 74/2024: 4.960.000).
2. Contract Studio: tải `docs/demo/HDLD_mau_nhan_vien_kho_luong_5_trieu.txt`, bật "Lưu hợp đồng", soát, trả lời vùng
   lương = Vùng I → lương 5.000.000 đạt.
3. `admin_demo` (cửa sổ khác): `/admin` → **Cập nhật luật**; `/thay-doi-luat` → mục Gói luật chờ duyệt → ghi chú →
   **Duyệt** (~20 giây, chạy thật).
4. `user_demo`: dải báo / chuông "Luật mới ảnh hưởng" → hợp đồng vừa tải **Cần sửa** (Điều 4 lương 5.000.000 < 5.310.000);
   hỏi lại câu ở bước 1 → trả lời theo NĐ 293/2025: 5.310.000 từ 01/01/2026. Server khởi động luôn ở bản "trước". Trên `/admin`, nút
**Cập nhật luật** hiện các bước rồi chuyển server sang bản "sau" (chép bản mẫu ra `runs/NNN-after/`, snapshot dùng hard
link); **Đặt lại** quay về bản "trước". **Rollback về r-0001** (sau khi đã duyệt gói) chuyển sang bản `rolledback/`, là kết quả
rollback chạy thật khi chuẩn bị (rollback thật mất 2-10 phút: tạo snapshot, kiểm 22 câu truy xuất, đồng bộ đồ thị); lý do
và người bấm vẫn được ghi vào lịch sử bản phát hành. Chế độ trình diễn chỉ chạy sẵn rollback về bản đầu. Hai bản mẫu không bao giờ bị ghi. Sau khi chạy, User thấy hợp đồng bị ảnh hưởng
ở trang chat, chuông Contract Studio và `/contract-studio/#anh-huong`. Không đặt `W05_PRESENT_DIR` = server bình thường.

### Tài khoản (bắt buộc từ Đợt 1)

App có đăng nhập: trang `/thay-doi-luat` và mọi thao tác duyệt chỉ dành cho **Admin**; API chỉ trả cho User phụ lục và cảnh báo của hợp đồng mình. **Giao diện phụ lục cho User đến cùng hộp thông báo ở Đợt 5**; cho tới lúc đó demo đi theo chuỗi phát hiện → duyệt / áp dụng → hợp đồng bị ảnh hưởng → cảnh báo, và Admin chỉ xem phụ lục (nút tải về), không sửa / duyệt / xuất bản. Không có mật khẩu mặc định. Tạo tài khoản đầu tiên bằng cách đặt trong `.env` (hoặc môi trường) trước khi khởi động server:

```
ADMIN_USERNAME=<tên>   ADMIN_PASSWORD=<mật khẩu, tối thiểu 8 ký tự>
DEMO_USER_USERNAME=<tên>   DEMO_USER_PASSWORD=<mật khẩu>    # tùy chọn: User dùng thử, nhận các hợp đồng demo cũ chưa có chủ
```

Sau đó mở `http://127.0.0.1:8501/login`. Thêm / đặt lại / khóa tài khoản bằng `python ui/manage_users.py ...`; vai trò, biến môi trường, sở hữu hợp đồng và giới hạn đã biết: [PHAN_QUYEN.md](PHAN_QUYEN.md). Người thực hiện ghi trong lịch sử mục là tên tài khoản đăng nhập.

### Server

| Biến | Ý nghĩa |
|---|---|
| `W05_ENABLED=1` | chỉ bật lịch quét demo; release manager và cổng luôn hoạt động |
| `LAW_AUTO_APPLY=1` | tự áp dụng thay đổi qua đủ cổng; đặt `0` để giữ mọi thay đổi cho Admin |
| `W_AUTO_MAX_OPS=40` | số thao tác tối đa mà cổng tự động chấp nhận |
| `W05_DIR` | thư mục W05 (mặc định `data/team-4.2/w05`) |
| `W05_LEGAL_DIR`, `W05_CONTRACTS_DIR` | kho luật / kho hợp đồng thay cho mặc định (demo) |
| `W05_WATCH_EVERY_MIN` | kiểm nguồn tự động theo chu kỳ (phút) trong luồng nền |
| `W05_REPLAY=1` | luồng nền dùng `W05_DIR/replay.json` thay vì vbpl.vn |

Đăng nhập Admin (`/login`), mở `http://127.0.0.1:8501/thay-doi-luat` (hoặc mục "Thay đổi luật" trên `/admin`; link cũ
`/contract-studio/#w05` tự chuyển sang). Trang chỉ gồm phần luật: văn bản luật, gói luật, lỗi nguồn, bản phát hành (nút
**Xem thay đổi**: văn bản mới + nguồn vbpl.vn, quan hệ thay thế / sửa đổi, điều khoản thêm / sửa / bỏ, cổng; giá trị gói cũ
→ mới) + rollback, monitor. Nút **Kiểm nguồn vbpl.vn** chạy luồng thật. Phần hợp đồng (ảnh hưởng, bổ sung dữ kiện, phụ lục)
thuộc chủ hợp đồng ở Contract Studio `#anh-huong`. Phát lại NĐ 293 / 2 văn bản xung đột: CLI
`python -m rag.watch detect --replay <file>`. Tên người thực hiện lấy từ tài khoản đăng nhập.

### CLI

```powershell
$env:PYTHONPATH='src'
.venv/Scripts/python.exe -m rag.watch detect [--replay FILE]
.venv/Scripts/python.exe -m rag.watch loop --every 60 [--replay FILE]
.venv/Scripts/python.exe -m rag.watch items --kind law_change
.venv/Scripts/python.exe -m rag.watch approve <mục> --note "..." [--digest <digest đã xem>]   # luật bị giữ BẮT BUỘC --digest; gói / phụ lục như cũ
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

### Cổng tự động

Mỗi thay đổi đi qua cùng một cổng: dựng bản nháp, so diff/tác động rồi kiểm bốn lớp: trạng thái thao tác (không `pending`, không xung đột hay thiếu luật đích), truy xuất/rule, hợp lý nguồn (text và Điều đọc được), và ngưỡng `W_AUTO_MAX_OPS`. Qua đủ cổng thì công bố snapshot và tạo release cùng bước. Không qua thì nằm ở hàng **cần Admin xử lý**; `CURRENT` và `RELEASE` không đổi.

`LAW_AUTO_APPLY=0` là chế độ duyệt tay: mọi mục đều được giữ. Admin xem diff, tác động và digest; chỉ áp dụng khi gửi đúng digest, vì snapshot nguồn có thể đã đổi trong lúc chờ. Nếu con trỏ `CURRENT` lệch `RELEASE`, dừng ghi, kiểm tra mục ngoại lai trong Monitor rồi rollback hoặc dựng lại qua cổng; không tự nhận thay đổi ngoài cổng.

## 5. Bản phát hành và rollback

Bản phát hành = snapshot luật + bộ gói (`W05_DIR/packs/<set>/`) + (đồ thị dựng theo snapshot). Con trỏ `W05_DIR/RELEASE`.
Snapshot mà bản phát hành dùng được **ghim** (không bị dọn).

Rollback tạo **bản phát hành mới** mang nội dung bản đích (snapshot mới chép kho của bản đích + bộ gói của bản đích),
vì chỉ mục chat chỉ nhận snapshot mới hơn. Sau đó: đồng bộ đồ thị, dựng lại chỉ mục chat, chạy 22 câu truy xuất cố
định và so với kết quả của snapshot đích — khớp mới tính là xong. Mục ảnh hưởng → "đã thay"; brief/phụ lục chưa xuất
bản → từ chối (lý do ghi rollback).

## 6. Sao lưu, chép gói đã duyệt về repo

- Sao lưu: `W05_DIR/` (workflow.sqlite, packs/, regression/, RELEASE), `legal/snapshots/` + `legal/archive/` + `legal/CURRENT` +
  `legal/raw/`, `contracts/`.
- Gói đã duyệt chỉ nằm ở `W05_DIR/packs/<set>/`. Muốn đưa vào repo: so `W05_DIR/packs/<set>/<gói>/` với
  `src/rag/rules/packs/<gói>/`, chép file, chạy `pytest tests/test_rules_*.py`, commit kèm mã mục `pack_change-…`.

## 7. Lưu trữ lịch sử kho luật

Áp dụng từ Đợt 0 (an toàn dữ liệu). Mã: `src/rag/legal/snapshots.py`.

**Snapshot đã phát hành không bị xóa.** `cleanup` giữ 3 snapshot `published` mới nhất ở dạng đầy đủ (`legal/snapshots/<id>/`).
Các bản `published` cũ hơn được **nén gzip** rồi mới dọn thư mục; không bao giờ xóa dữ liệu đã công bố. Ngoại lệ không bị
nén: snapshot đang công bố (`CURRENT`), snapshot đã **ghim** (bản phát hành đang dùng) và snapshot đang được truy vấn
(`in_use`). Staging `failed` quá 7 ngày vẫn bị xóa thật (chưa bao giờ công bố).

**Bố cục lưu trữ:**

```
legal/archive/<snapshot_id>.sqlite.gz         # catalog.sqlite của snapshot, nén gzip
legal/archive/<snapshot_id>.sqlite.gz.sha256  # sha256 của catalog.sqlite gốc
```

Mỗi bản nén được giải nén thử và so sha256 với bản gốc **trước khi** thư mục snapshot bị dọn. Nén lỗi (hoặc không khớp)
thì giữ nguyên thư mục gốc, ghi cảnh báo log, thử lại ở lần dọn sau. Snapshot còn file phụ `catalog.sqlite-wal` /
`catalog.sqlite-shm` (chỉ có khi kho bật WAL) bị **bỏ qua vòng đó**, không nén; người đọc thật được bảo vệ bằng
`in_use` (lease của runtime), không phải bằng kiểm tra file phụ. Dòng trong `snapshots/index.sqlite` được giữ (lịch sử);
`removed_at` nghĩa là thư mục đã dọn, không phải dữ liệu đã mất.

**Truy vấn / khôi phục.** Khi cần một snapshot đã nén (`store()`, `service()`, `restore()`), hệ thống tự giải nén
`<id>.sqlite.gz` về `legal/snapshots/<id>/catalog.sqlite`, kiểm sha256 rồi dùng; lần `cleanup` sau sẽ dọn lại thư mục (dùng archive có sẵn, không nén lại) nếu
bản đó vẫn nằm ngoài 3 bản mới nhất. Archive hỏng (sha256 lệch hoặc gz lỗi) thì báo `FileNotFoundError` "archive hỏng", không
dùng dữ liệu sai.

**Dung lượng: chưa đo.** Chưa có số đo tỉ lệ nén trên dữ liệu thật nên không ghi ước tính. Cách đo: sau lần `cleanup`
đầu tiên chạy `ls -l data/team-4.2/legal/archive/` và so với kích thước `catalog.sqlite` của các snapshot trước khi dọn.
Chưa có ngưỡng dung lượng và chưa có cơ chế dọn archive mồ côi (cố ý: không xóa gì).

**Đã mất trước thay đổi này.** Trước Đợt 0, `cleanup` xóa hẳn thư mục snapshot cũ. Trên kho app đã có bản bị xóa trước
thay đổi này: `legal/snapshots/index.sqlite` (kiểm ngày 01/12/2026) có 14 dòng đánh dấu `removed_at` (11 `published` +
3 `failed`). Các bản đó **không khôi phục được** (không có archive); chỉ còn dòng lịch sử trong index. Kho khác có thể
có số khác.

**Docker (giới hạn đã biết, chưa xử lý).** `scripts/docker_prepare_data.py` (`src/rag/legal/portable.py`) chỉ chép snapshot
đang công bố, đánh dấu `removed_at` cho các snapshot còn lại và **không chép `legal/archive/`**. Trong image, snapshot cũ
không truy vấn lại được (store báo đã dọn, không có archive). Việc chép archive vào kho di động là việc làm tiếp.

### Cứng hóa server (cùng đợt)

- **CORS:** chỉ cho nguồn khai báo, mặc định `http://127.0.0.1:5173,http://localhost:5173` (Vite dev). Đổi bằng biến môi
  trường `CORS_ORIGINS` (phân tách dấu phẩy), đọc lúc nạp module nên cần khởi động lại server. Đặt `CORS_ORIGINS` rỗng thì dùng lại mặc định (không phải từ chối tất cả). Chỉ cho phương thức
  GET/POST/DELETE/OPTIONS và header `Content-Type`. Giao diện cùng nguồn (`:8501`) không cần CORS; chỉ khi đặt sau reverse
  proxy / Docker với nguồn khác mới phải đặt `CORS_ORIGINS`.
- **Debug:** server chạy `debug=False`; lỗi không bắt trả 500 không kèm traceback.
- **`/doc`:** chỉ phục vụ file nguồn trong `raw/` (`<data_dir>/raw/`, và `data/team-4.2/raw/` theo thư mục chạy). Hợp đồng
  (`contracts/`), file upload luật (`legal/uploads/`) và mọi file ngoài `raw/` không được phục vụ. Hệ quả: tài liệu có bản
  gốc chỉ nằm ngoài `raw/` sẽ không mở được bản gốc (xem nội dung chunk thay thế).
- **`/api/ingest` nhận URL:** chỉ `http`/`https` tới địa chỉ công khai. Từ chối đường dẫn cục bộ, URL có `user@`, và host
  phân giải ra địa chỉ riêng/loopback/link-local/reserved/multicast/unspecified. **Chưa chặn:** chuyển hướng HTTP (một
  máy chủ công khai có thể trả 3xx về địa chỉ nội bộ), DNS rebinding (phân giải lúc kiểm khác lúc tải), và dải CGNAT
  `100.64.0.0/10`. Không nên coi đây là chặn SSRF kín. Tiền tố `HTTP://` / `HTTPS://` viết hoa bị từ chối (chỉ nhận chữ thường).
- **Upload trùng tên:** không ghi đè file đã có trong `raw/`. Cùng nội dung (sha256) thì dùng lại file cũ; khác nội
  dung thì lưu thành `<tên>_<sha8>.<đuôi>` (8 ký tự đầu sha256), tên hiển thị `source` vẫn là tên upload gốc. **Hệ quả đã biết:** `/doc` và `/api/doc_content` tìm theo
  `source`, nên "Xem file gốc" của tài liệu thứ hai cùng tên sẽ mở file của tài liệu đầu (sẽ xử lý khi tách Admin ở Đợt 1).
- **Discovery:** từ chối ứng viên không còn xóa file text trong `raw/` (file có thể do văn bản khác dùng chung); file mồ
  côi có thể còn lại trong `raw/`.

## 7b. Chỉ mục luật (Đợt 3)

Mã: `src/rag/temporal/index.py`, `src/rag/temporal/wiring.py`, `src/rag/index/vector_v2.py`, `src/rag/index/manifest.py`.

- **Chỉ dense, không BM25.** Đường hỏi đáp luật không còn BM25 (không dựng, không nạp); bộ tìm là dense -> lọc hiệu lực
  trước khi xếp hạng -> rerank. `legacy_search` (đường tài liệu thường) vẫn dùng pipeline chính, còn BM25.
- **`LEGAL_DENSE=0` bị bỏ.** Không còn chế độ chỉ BM25, nên lần khởi động đầu cần `legal/vector-v2` đã điền sẵn: chạy
  `migrate` TRƯỚC khi bật server. **Quên migrate (hoặc thiếu khóa embed):** chat luật báo chưa sẵn sàng
  (`LEGAL_NOT_READY`, `/api/legal/status` báo `unavailable`) trong lúc runtime đầu embed cả kho ở luồng nền (tốn thời gian và
  chi phí API), và mọi thay đổi luật (upload, review, crawl, CLI) bị giữ `index_not_ready` mà Admin không vượt được. Docker và
  bundle máy khác phải mang theo `legal/vector-v2` hoặc chạy `migrate` với khóa embed.
- **Vector khóa theo nội dung** ở `data/team-4.2/legal/vector-v2/` (uuid5 của model + sha256 văn bản được embed): các phiên
  bản cùng nội dung dùng chung một vector, đổi một Điều chỉ embed phần chữ mới. Thư mục `legal/vector` cũ KHÔNG bị xóa
  (xóa tay khi chắc chắn không quay lại).
- **Điền `vector-v2`:**

```powershell
$env:PYTHONPATH='src'
.venv/Scripts/python.exe -m rag.index.vector_v2 migrate --dry-run   # chỉ đếm khóa thiếu; không gọi embedder, không cần khóa API
.venv/Scripts/python.exe -m rag.index.vector_v2 migrate [--snapshot ID]   # build rồi kiểm manifest; cache embedding trả vector, chỉ phần chưa có mới gọi API
```

  Mặc định là snapshot của bản phát hành hiện hành. In: số chunk, số khóa duy nhất, số khóa đã có, số khóa cần embed
  (dry-run: cận trên, cache embedding có thể phủ một phần). Đo bằng HashEmbedder (`tests/test_vector_v2_migration.py`):
  sửa 1 Điều trong 20 luật thì lần build thứ hai chỉ embed đúng các khóa mới, tỉ lệ dùng lại khóa > 95%.
- **Manifest** `legal/manifests/<snapshot_id>.json` (không chứa văn bản): danh sách chunk + khóa, diff so với snapshot cha;
  còn nguyên khi thư mục snapshot đã nén. Chỉ kiểm dense (đủ 100% khóa).
- **Chuẩn bị rồi mới chuyển.** Chỉ mục của snapshot nháp được dựng TRƯỚC cổng truy xuất (cổng nay cần dense của bản
  nháp), rồi mới công bố. Mục bị giữ vì chỉ mục chưa dựng được cần **Admin áp dụng tay** (không tự áp dụng lại).
- **`degraded`.** Holder runtime báo `degraded` khi không dựng được chỉ mục / không đọc được RELEASE và tự thử lại
  (`next_retry_at`), không hạ xuống chế độ kém hơn. `index_status` hiện chỉ có qua `/api/legal/status` (Admin) tới Đợt 5.
- **Nén snapshot:** snapshot bị bản phát hành ghim cũng được nén khi nằm ngoài 3 bản mới nhất (xem mục 7); vẫn đọc và rollback được.
- **Cache probe cũ** (không có `method`) tự bị bỏ qua.
- **Khóa Qdrant cục bộ:** CLI và server không dùng chung kho Qdrant cục bộ cùng lúc (khóa thư mục). Dừng server, hoặc dùng
  Qdrant server, khi chạy CLI crawl/build/`migrate`.
- **Đồ thị luật:** publish chỉ ghi phần bị ảnh hưởng (dấu vân tay + sao chép phía máy chủ). Cypher sao chép chưa chạy trên
  Neo4j thật: chạy `test_publish_delta_equals_full_publish` với `NEO4J_TEST_URI` một lần.

## 8. Giới hạn đã biết

Xem `reports/week-05/team-4.2/han_che/tung.md`.
