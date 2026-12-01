# Tách User / Admin, cổng cập nhật luật tự động, đánh giá lại và thông báo (thiết kế)

Ngày: 2026-12-01. Người làm: Tùng. Hướng đã duyệt (01/12, trong hội thoại): giữ kiến trúc, nâng cấp W05 thành **cổng
duy nhất** cập nhật kho luật; làm đủ yêu cầu §2–§8 của đề bài, không cắt phần nào; **bỏ bước duyệt thủ công** — thay đổi
luật tự áp dụng khi qua kiểm tra tự động (xem §3).
Nối tiếp: `2026-11-29-w05-law-change-impact-design.md` (W05), `2026-12-01-w05-discovery-search-design.md` (tìm văn bản
trên vbpl; làm sau đợt 2, kèm 5 điểm sửa đã nêu trong hội thoại).

## 1. Vì sao

Phân tích 4 hướng (01/12, đọc code, chưa chạy thử trừ 4 điểm đã tự kiểm) cho thấy:
- Không có đăng nhập, phân quyền hay chủ sở hữu hợp đồng; "người thực hiện" là chữ do trình duyệt gửi.
- Chỉ W05 có cổng kiểm; upload luật, `/review`, CLI `crawl/build/import-supplement` phát hành thẳng vào kho phục vụ.
- Phiên bản kho luật cũ bị **xóa thật** (`SnapshotManager.cleanup`, giữ 3 bản): trái yêu cầu bảo toàn lịch sử.
- Kết quả kiểm tra hợp đồng bị **ghi đè** mỗi lần (`Contract.concept_check`).
- Chat, soát hợp đồng và W05 không đọc chung một con trỏ phiên bản; BM25 và vector có thể lệch nhau.
- `/doc/...` đọc được file hợp đồng đã lưu; ô URL khi nạp tài liệu đọc được file cục bộ trên máy chủ.

## 2. Mục tiêu / không làm

**Mục tiêu**
- G1. Hai khu vực User / Admin, phân quyền **phía server**, mặc định từ chối.
- G2. Mọi thay đổi kho luật đi qua một cổng; thay đổi chưa qua cổng không bao giờ tới người dùng.
- G3. Không xóa phiên bản luật cũ; truy vấn "luật tại ngày D" và so sánh hai phiên bản.
- G4. BM25 và vector cùng phản ánh đúng một phiên bản đang phục vụ; kiểm trước khi chuyển.
- G5. Xác định hợp đồng có thể bị ảnh hưởng, ghi lại; phân biệt "có thể bị ảnh hưởng" với "đã đánh giá lại và xác nhận có vấn đề".
- G6. Mỗi lần đánh giá là một bản ghi mới, ghi rõ phiên bản luật và dữ liệu truy xuất; không ghi đè.
- G7. Thông báo cho User khi đăng nhập; trạng thái đã đọc tách khỏi trạng thái đánh giá lại.
- G8. Admin có giao diện riêng: thay đổi, văn bản và phiên bản, diff, tác động, trạng thái, index, lịch sử, rollback.

**Không làm**: đăng nhập qua bên thứ ba; viết lại kho thành cơ sở dữ liệu hai chiều thời gian; tách Admin thành tiến trình
riêng (bộ nhớ đệm sẽ cũ); bước duyệt thủ công mặc định (§3); tự kết luận hợp đồng vi phạm chỉ vì luật đổi.

## 3. Quy trình cập nhật luật (đổi so với đề bài §3)

Đề bài §3 yêu cầu Admin duyệt; chủ dự án quyết định **bỏ duyệt thủ công**: văn bản mới tự áp dụng. Thay bằng cổng tự động:

```
nguồn (vbpl / Admin upload / CLI) → change set → dựng bản nháp → diff + tác động (chạy thử) → cổng tự động
        → qua: phát hành + release + đồ thị + BM25/vector → tìm hợp đồng ảnh hưởng → thông báo
        → không qua: giữ ở hàng "cần Admin xử lý", KHÔNG áp dụng
```

Cổng tự động (không qua = giữ lại, không tự áp dụng):
1. Mọi thao tác đã `auto_accepted`; có thao tác `pending` / xung đột / không tìm thấy luật đích ⇒ giữ.
2. Cổng truy xuất 22 câu (BM25 + dense) và cổng rule hiện có.
3. Kiểm hợp lý nguồn: text rỗng, mất quá nửa số Điều, không đọc được Điều ⇒ giữ (đã có `source_error`).
4. Kiểm số lượng: bản nháp làm đổi quá `W_AUTO_MAX_OPS` thao tác ⇒ giữ (mặc định 40; chặn lỗi đọc câu chỉ dẫn kiểu
   "Điều 17 NĐ 54/2026 bãi bỏ cả Điều 4 NĐ 95/2024").
5. Gói rule do LLM đề xuất: tự áp dụng nếu qua cổng rule; gắn nhãn "tự động, chưa người xem" ở trang Admin và thông báo.

Admin không phải duyệt, nhưng luôn thấy: danh sách đã tự áp dụng kèm diff, tác động, nút **Rollback** (có sẵn); hàng "cần
Admin xử lý" cho mục bị giữ (áp dụng tay hoặc từ chối). Công tắc `LAW_AUTO_APPLY=0` đưa mọi thay đổi về chế độ duyệt tay
(dùng lại state machine W05 hiện có). Nguyên tắc "chưa qua cổng thì không tới User" giữ nguyên.

Upload của Admin (3 bước nhập và xác nhận hiểu văn bản) vẫn là bước nhập liệu; bước 3 gọi cùng cổng thay vì phát hành thẳng.
`/review` và CLI tạo change set rồi qua cổng. `adopt_external` không còn là đường chấp nhận: ghi ngoài cổng bị chặn và báo.

## 4. Các đợt (làm tuần tự, mỗi đợt một subagent, test trước, một nhánh `feat/team-4.2/user-admin-split`)

### Đợt 0 — An toàn trước
- `cleanup` không xóa bản đã phát hành: ghim tất cả; bản cũ nén (zip/zstd) sang `legal/archive/` sau khi kiểm checksum;
  vẫn đọc lại được cho truy vấn lịch sử. Chính sách đĩa ghi trong tài liệu.
- Không `unlink` file `raw/` đang được snapshot nào tham chiếu (discovery).
- `/doc`, `/api/doc_content`: chỉ phục vụ `raw/` (danh sách trắng), không `rglob` toàn bộ dữ liệu.
- `/api/ingest`: bỏ nhánh "chuỗi không phải http = đường dẫn cục bộ"; URL http chặn địa chỉ nội bộ; tên file upload không đè file cũ.
- `Starlette(debug=False)`; CORS bỏ `*` (chỉ cùng nguồn + cổng dev Vite).

### Đợt 1 — User / Admin, đăng nhập, sở hữu
- `ui/access.py`: người dùng cục bộ (SQLite `auth/users.sqlite`), mật khẩu `hashlib.scrypt`, cookie phiên ký
  (`SessionMiddleware`, thêm `itsdangerous` vào `pyproject.toml`); admin và user mẫu tạo từ biến môi trường lần đầu chạy,
  **không có mật khẩu mặc định trong image**. Tên `system`, `scheduler` bị cấm. `/api/auth/login|logout|me`.
- Bảng chính sách theo (method, mẫu route), **mặc định từ chối**; test fail nếu có route chưa phân loại. Bọc route mới
  ở `server.py`, thứ tự middleware: CORS → xác thực → W05-ready. Công khai: đăng nhập, `/api/health`, tài nguyên tĩnh.
- Phân loại: ADMIN = `/upload`, `/review`, `/thay-doi-luat`, `/api/legal/*`, `/api/w05/*` (trừ phần của User ở §7),
  `/api/ingest*`, `/api/index`, `/api/discard`, `/api/ingest_reports`, `/extracted`, `/api/page_image`; USER = hợp đồng,
  contract-studio, chat, dossier, versions; `/api/info` cho cả hai (User chỉ thấy phần không nhạy cảm).
- Sở hữu: `Contract.owner_id` (`models.py`, `store.py` `_dump/_load`, `copy_for_version` kế thừa); mọi route `{cid}`
  kiểm chủ sở hữu, không phải chủ ⇒ 404; `GET /api/contracts` trả hợp đồng của người đăng nhập, không còn nhận danh sách id từ trình duyệt;
  `contract_id` trong `handle_chat` được kiểm; dossier `did`, bản nháp phụ lục cũng có chủ. Hợp đồng cũ chưa có chủ ⇒ gán cho
  user demo hoặc ẩn khỏi User. Hợp đồng chỉ-trong-phiên được báo rõ là không nhận thông báo (§7).
- Danh tính thay thế chữ do client gửi (`by`, `reviewer`, `actor`). PII unmask khóa theo (user, session).
- UI: `/login`, `/admin` (trang chủ Admin); `index.html` và `contracts.js` ẩn "Nạp tài liệu", "Duyệt kho luật", "Thay đổi luật" cho
  User, thay bằng chuông thông báo (đợt 5); `App.tsx`, `W05Alerts.tsx`, `main.tsx` bỏ liên kết `/thay-doi-luat` cho User;
  localStorage đặt tiền tố theo user. Giữ URL `/upload`, `/review`, `/thay-doi-luat` (có test) nhưng bắt buộc Admin.
- Chat của User chỉ dùng kho luật (ngăn xếp có phiên bản). Tài liệu thường nạp qua `/api/ingest` chỉ Admin nạp được và
  không vào câu trả lời luật của User trừ khi Admin đánh dấu "dùng cho User" (mặc định không).

### Đợt 2 — Cổng duy nhất, một phiên bản phục vụ
- Release manager luôn bật (không phụ thuộc `W05_ENABLED`); con trỏ `RELEASE` là phiên bản phục vụ duy nhất: chat, soát
  hợp đồng, đồ thị, `/api/info`, W05 đều đọc từ đó. Ghi `release_id` + `legal_snapshot_id` vào QALog và mỗi lần kiểm.
- `apply_change(change_set, source, actor)` trong `rag.watch`: dựng bản nháp → **diff mức phiên bản điều khoản** giữa bản
  nháp và bản đang phục vụ (gồm thay đổi phụ do `build_all` kéo theo) → **tác động chạy thử** (dùng bộ so khớp §6, không ghi) → cổng
  §3 → phát hành → release → đồng bộ đồ thị → dựng lại index. Diff và tác động lưu cùng mục, có digest; nếu `CURRENT` đã dịch
  trong lúc chờ thì dựng lại, digest khác ⇒ về hàng "cần Admin xử lý".
- `SnapshotManager.publish` yêu cầu bản ghi qua cổng (item id, digest); `write` thành nội bộ. Khởi động / migration là
  "release hệ thống" có ghi lịch sử. CLI `crawl/build/import-supplement` tạo change set (không phát hành thẳng).
- Bản nháp chờ xử lý không bị `mark_interrupted` / `cleanup` xóa; lưu change set dạng serialize để dựng lại.
- Sửa W05: `changes_between` so phiên bản điều khoản giữa hai snapshot thay vì so op-id (lỗi pending→approved); publish lệch
  `CURRENT` trước khi tạo release phải an toàn (tạo release trong cùng bước, lỗi giữa chừng thì hoàn lại).
- Trạng thái mục thay đổi (mở rộng state machine W05): `detected → analyzing → applied | held → (admin áp dụng | từ chối) → rolled_back`;
  mỗi chuyển có audit.

### Đợt 3 — BM25 + Vector nhất quán, giữ lịch sử
- Điểm vector khóa theo nội dung: `uuid5(model, task, sha256(index_text))`, thư mục mới `legal/vector-v2` điền từ cache embedding;
  mỗi runtime giữ ánh xạ hash → chunk_id; tìm kiếm mở rộng qua ánh xạ. Thư mục cũ giữ đến khi kiểm xong. Điểm khoảng
  33k → khoảng 14k, đổi văn bản chỉ tốn embedding cho phần mới.
- `build_id` tính cả nội dung thao tác (`new_text`, `old_phrase`, đích) để không tái dùng điểm vector với văn bản đã đổi
  (lỗi "vector cũ dưới chunk id cũ"). Đổi một lần toàn bộ build_id: làm **sau** bước khóa theo nội dung.
- Manifest mỗi snapshot `index_manifest.json`: model, chunker, (chunk_id, text_sha, văn bản, điều, hiệu lực, trạng thái),
  đếm, diff so với snapshot cha (thêm / đổi / rời khỏi chỉ mục hoạt động). Trước khi chuyển: số BM25 khớp manifest và dense phủ 100%.
- Chuẩn bị rồi mới chuyển: dựng runtime cho bản nháp đã qua cổng, kiểm, phát hành, chuyển con trỏ. Một đường duy nhất cho W05, upload, review.
- Dense lỗi ⇒ giữ runtime hybrid cũ và đánh dấu `degraded` + tự thử lại, không chuyển sang BM25-only im lặng. Reindex chạy đầu
  tiên trong hook, trước các bước phụ. Holder theo dõi `RELEASE` để thấy ghi từ tiến trình khác.
- Lịch sử: kho lịch sử = catalog theo snapshot (nén, không xóa); chỉ mục hoạt động = runtime của release đang phục vụ.
  Chính sách ngày / trạng thái: giữ như nay (gắn nhãn `needs_review`, hạ điểm); ngày hiệu lực không xác định không còn rơi về 1900-01-01
  mà đánh dấu "không rõ" và không khớp mọi ngày lịch sử.
- Đo chi phí (không chạy embedding thật trong test; dùng `HashEmbedder`).

### Đợt 4 — Đánh giá bất biến, ảnh hưởng, đánh giá lại
- Kho `evaluation_runs` chỉ thêm (SQLite riêng, hoạt động cả khi W05 tắt): `run_id, contract_id, family_id, version, owner_id,
  trigger, parent_run_id, check_day, day_source, release_id, legal_snapshot_id, pack_set_id, catalog_version, law_graph_build_id,
  facts_sig, user_facts, report_json, created_at`; `run_refs(run_id, rule_key, status, unit_uid, quote, pid, law_version_id)`.
  `concept_check` còn là bộ nhớ đệm của lần mới nhất; mọi đường kiểm (tay, trả lời câu hỏi, studio, W05) ghi một run mới.
  Nhập kết quả cũ thành run `import`. Run gắn **một** release lấy lúc bắt đầu (dùng `packs_root_override`), không đọc lại sau khi chạy.
- Bảng `legal_changes` (mã thay đổi, release, thao tác, văn bản nguồn / đích, điều, hiệu lực, văn bản trước / sau, cách áp dụng
  (tự động / tay), thời điểm) và `impact_links` (thay đổi ↔ hợp đồng + điều khoản hợp đồng + quy tắc, tín hiệu, mức, run trước / sau,
  đánh giá).
- Đánh giá: `possibly_affected, needs_reevaluation, needs_rule_update, needs_facts, needs_human_review, confirmed_issue,
  no_adverse_change, evaluation_failed, not_in_force, withdrawn`. `confirmed_issue` chỉ khi có run sau, gói rule đã mã hóa thay
  đổi, áp dụng đúng ngày và FAIL ở quy tắc liên kết; khớp theo neo hay chỉ theo văn bản dừng ở `needs_human_review`. Không có
  trạng thái nào tự kết luận vi phạm.
- So khớp (theo độ mạnh, không tự là kết luận): căn cứ của run trước → neo / nguồn giá trị của gói → văn bản hợp đồng trích
  văn bản / điều đổi → concept trong nhật ký thao tác → một bước quan hệ (REFERS_TO, hướng dẫn, quan hệ văn bản) → chỉ loại hợp đồng
  (hợp đồng chưa từng kiểm, dùng đơn vị dữ kiện đã trích nếu có). Hợp đồng hết hạn ⇒ `not_in_force`, không báo gấp.
- Đánh giá lại: hai run mới trên **cùng dữ kiện và ngày**, một với gói cha (trước), một với gói mới (sau); ngày theo ngày
  hiệu lực của thay đổi, ghi lý do chọn ngày, nhãn "nhìn về tương lai" nếu ngày chưa tới; căn cứ pháp lý dựng từ lịch sử điều khoản
  của đúng snapshot của release (không cần Neo4j). Tự động chỉ chạy bằng rule (không gọi LLM); khái niệm mới cần gắn nhãn LLM ⇒ `needs_reevaluation`, User bấm kiểm lại.
- Sửa lỗi W05 trước khi dựng lên trên: `info` lẫn "không vấn đề" với "chưa đổi" và với FAIL giữ nguyên; baseline bị ghi đè khi kiểm tay;
  gói-only không tìm ứng viên mới; rollback đóng hết cảnh báo; `_packs_catalog` `lru_cache` không vô hiệu; cảnh báo không đóng khi
  kết quả cải thiện / hợp đồng bị xóa / có phiên bản mới; thay đổi sau gộp vào mục mở với `check_day` lớn nhất.
- Xóa hợp đồng ⇒ xóa run của hợp đồng đó (riêng tư), giữ bản ghi `legal_changes`.

### Đợt 5 — Thông báo và giao diện Admin
- Bảng `notifications(id, user_id, release_id, family_id, kind, created_at, delivery_status, attempts, error, read_at)`,
  duy nhất theo (user, release, family, kind); tạo trong cùng giao dịch với `impact_links` (outbox). `read_at` không bao giờ đổi
  `assessment`. API: `GET /api/notifications[?unread=1]`, `/count`, `/{id}`, `POST /{id}/read|unread`, `/read-all`;
  `GET /api/contracts/{cid}/runs[/{run_id}]`; `POST /api/impact-links/{id}/reevaluate`. Liên kết sâu
  `/contract-studio/?contract=&run=&unit=&notification=`.
- User: hộp thông báo hiện khi đăng nhập (chuông + số chưa đọc + danh sách): hợp đồng, điều khoản liên quan, nội dung thay đổi và
  căn cứ, trạng thái (cần đánh giá lại / đã đánh giá lại), nút mở hợp đồng và kết quả; nội dung nêu rõ đây là thông báo
  **có thể** ảnh hưởng, không kết luận vi phạm. Tái dùng `ImpactTable`, `Outcome`/`Badge`, `W05Alerts`. Thông báo gửi khi áp
  dụng thay đổi ("có thể bị ảnh hưởng"), cập nhật khi đánh giá lại xong.
- Admin (`/admin`, tông giống các trang hiện có): tổng quan (đã tự áp dụng / cần xử lý / lỗi nguồn / index / thông báo); thay đổi
  (diff mức điều khoản, tác động, trạng thái, nhãn tự động, Rollback); văn bản và phiên bản (danh sách, quan hệ, lịch sử điều khoản,
  xem "tại ngày D", so sánh hai ngày hoặc hai release); hàng "cần xử lý"; trạng thái BM25 / vector và manifest, nút dựng lại;
  hợp đồng bị ảnh hưởng (mã, tên, điều khoản tham chiếu; không hiện dữ kiện chi tiết); lịch sử phát hành và audit toàn cục.
  Trang `/thay-doi-luat` hiện tại trở thành mục con của `/admin`.
- API Admin mới: danh sách văn bản / phiên bản / hiệu lực, tại-ngày, so sánh, danh sách snapshot, danh sách job, audit toàn cục.

## 5. Dữ liệu / API / quyền (tóm tắt thay đổi)

| Nơi | Thay đổi |
|---|---|
| `src/rag/contracts` | `Contract.owner_id`; kho run bất biến |
| `src/rag/legal` | `publish` cần bản ghi qua cổng; cleanup → archive; manifest; build_id có nội dung thao tác |
| `src/rag/index`, `src/rag/temporal` | điểm vector theo hash nội dung, ánh xạ hash → chunk; dense lỗi ⇒ degraded |
| `src/rag/watch` | `apply_change`, diff mức phiên bản, tác động chạy thử, cổng tự động, `legal_changes`, `impact_links`, `notifications`, sửa lỗi §4 đợt 4 |
| `ui/` | `access.py` (đăng nhập, chính sách), bọc route, ownership, API Admin / thông báo / runs, `/admin`, `/login` |
| `contract-studio/` | chuông thông báo, hộp thông báo, trang Admin, bỏ liên kết Admin ở User |
| `docker/`, `docs/` | biến môi trường tài khoản, không mật khẩu mặc định, hướng dẫn |

## 6. Kiểm chứng

- Mỗi đợt viết test trước (đỏ → xanh), chạy test liên quan (không chạy cả bộ vì RAM / đĩa); cuối cùng một reviewer opus đọc cả nhánh.
- Test bắt buộc: mọi route đã phân loại (fail nếu thiếu); User gọi route Admin ⇒ 403/404 phía server; không phải chủ ⇒ 404;
  cleanup không xóa snapshot (kiểm trên bản sao); `/doc` không trả file hợp đồng; ingest từ chối đường dẫn cục bộ; thay đổi
  không qua cổng không tới User; thay đổi giữ lại không đổi phiên bản phục vụ; BM25 và vector cùng một tập chunk với manifest
  (`HashEmbedder`); sửa văn bản sửa đổi với cùng trạng thái thì vector đổi theo (tái hiện lỗi chunk id cũ); mỗi lần kiểm tạo
  run mới và run cũ còn nguyên; `read_at` không đổi `assessment`; hợp đồng hết hạn ⇒ `not_in_force`; rollback không đóng cảnh báo
  của luật vẫn còn.
- Chạy thật trên dữ liệu demo sạch (`w05-trinh-bay`): đăng nhập Admin và User, phát lại NĐ 293 tự áp dụng, User thấy thông báo, đánh giá lại, rollback.
- Giới hạn tài nguyên: ổ C chỉ còn khoảng 16 GB và RAM ~2,5 GB trống lúc đo; không dựng embedding thật trong test; không chạy
  server song song với nhiều Neo4j / Qdrant.

## 7. Quyết định tôi tự đặt (chủ dự án sửa được)

1. Bỏ duyệt thủ công, thay bằng cổng tự động + giữ lại mục không qua cổng; công tắc `LAW_AUTO_APPLY=0` quay về duyệt tay. Sai thì mất gì: một thay đổi đọc sai nhưng qua cổng sẽ phục vụ User đến khi Admin thấy và rollback; ngưỡng `W_AUTO_MAX_OPS` và cổng 22 câu là lưới an toàn.
2. Gói rule do LLM đề xuất cũng tự áp dụng khi qua cổng rule, gắn nhãn "chưa người xem". Sai thì: ngưỡng sai phục vụ đến khi rollback.
3. Phụ lục hợp đồng do chủ hợp đồng làm (outline, nháp, kiểm, xuất bản, tải); Admin chỉ xem.
4. Một Admin, không cần hai người; mật khẩu băm scrypt, cookie phiên ký; tài khoản tạo sẵn, không tự đăng ký.
5. Giữ mọi snapshot đã phát hành, nén sang `legal/archive/`; mỗi bản nén ước 60–100 MB (chưa đo); chưa nén là ~350 MB.
6. Đánh giá lại tự động chỉ dùng rule, không gọi LLM.
7. Hợp đồng cũ chưa có chủ gán cho user demo; hợp đồng chỉ-trong-phiên không nhận thông báo.
8. Admin thấy mã / tên hợp đồng và tham chiếu điều khoản, không thấy dữ kiện chi tiết.
9. Ngày hiệu lực không xác định không còn rơi về 1900-01-01.
10. Tài liệu thường nạp qua `/api/ingest` không vào câu trả lời luật của User theo mặc định.

## 8. Để người làm tự quyết
Tên hàm / bảng cụ thể, định dạng nén snapshot, lược đồ chi tiết các bảng, bố cục trang Admin trong khung tông hiện có.
