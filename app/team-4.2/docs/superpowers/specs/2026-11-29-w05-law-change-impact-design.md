# W05 — Luật đổi → hợp đồng bị ảnh hưởng → phụ lục sửa đổi (thiết kế)

Ngày: 2026-11-29, **cập nhật 30/11 theo code đã làm** (các điểm khác bản đầu: §14). Người làm: Tùng (toàn bộ).
Phân khối trên tracker/báo cáo theo tên thành viên (§11). Vận hành: `docs/W05_VAN_HANH.md`. Giới hạn: §15.
Yêu cầu gốc: `weeks/week-05/README.md`. Nối tiếp: `2026-11-22-rete-rule-engine-design.md`, `2026-11-26-contract-versions-design.md`.

## 1. Ý định

Tuần 5 yêu cầu agent phát hiện thay đổi, tạo nội dung có bằng chứng, có chốt người duyệt/chỉnh/từ chối, monitor,
regression gate, audit và rollback. Ta làm điều đó trên **một chuỗi duy nhất có ý nghĩa nghiệp vụ**:

> vbpl.vn đăng văn bản mới sửa/thay luật mà gói luật dùng → người duyệt văn bản → hệ thống tính hợp đồng nào bị
> chạm → đề xuất sửa gói luật (nếu ngưỡng đổi) → người duyệt → soát lại hợp đồng → hợp đồng nào chuyển sang vi phạm
> thì soạn nháp phụ lục sửa đổi có trích dẫn → người chỉnh/duyệt → xuất bản.

Luồng dữ liệu của W05 = bước 1–5; luồng sáng tạo = bước 6. Một demo phủ cả 6 mục nghiệm thu T4.2-W05-01…06.

## 2. Mục tiêu / không làm / phản mục tiêu

**Mục tiêu**
- G1. Phát hiện văn bản mới liên quan tới gói luật, theo chu kỳ, không cảnh báo lặp.
- G2. Ba chốt duyệt: văn bản luật, sửa gói luật, nháp phụ lục — đều cho **sửa**, không chỉ duyệt/từ chối.
- G3. Cổng regression chặn công bố khi chất lượng tụt quá ngưỡng chốt trước.
- G4. Mỗi lần công bố là một **bản phát hành** nhất quán (snapshot luật + phiên bản gói luật + bản dựng đồ thị); rollback
  về bản trước và chứng minh bằng truy xuất.
- G5. Audit đủ: ai, lúc nào, hành động, diff, phiên bản, lý do.
- G6. Monitor một trang: lỗi nguồn/parse, độ tươi, hàng chờ, regression, thiếu trích dẫn, latency, chi phí, lỗi công cụ.

**Không làm tuần này**
- Sửa engine soát theo khoảng thời gian thực hiện (hạn chế #1 W04). Thay bằng: soát lại tại ngày luật mới có hiệu lực.
- Một hợp đồng nhiều loại (N.3). Dashboard xu hướng (bonus — chỉ làm nếu dư thời gian).
- Tự động hóa phát hiện ngoài vbpl.vn.

**Phản mục tiêu** (chạy được nhưng vẫn là thất bại)
- Tự ghi số liệu luật vào gói luật không qua người duyệt, hoặc số không có câu trích.
- Nháp phụ lục bị nạp vào hợp đồng như văn bản đã ký.
- Cảnh báo cho mọi hợp đồng mỗi lần crawl ("báo động giả") — người dùng sẽ tắt nó.
- Thêm regex/heuristic mới để khớp hay trích (nguyên tắc dự án: ưu tiên cách tổng quát).

## 3. Ràng buộc và hiện trạng (trước W05)

- Ngưỡng số mà engine so nằm trong **YAML gói luật** (`rules[].law`, có `periods[].source`), không đọc từ kho luật. Kho luật
  chỉ cấp căn cứ văn bản (`AnchorLawBasis`). ⇒ luật đổi mà YAML không đổi thì kết quả engine không đổi.
- Khái niệm có `anchors: [{pid, role}]` (pid theo `rag.legal.keys.provision_id`) và `value_sources: [{document_key}]`.
- Kho luật: `SnapshotManager` (`legal/snapshots.py`) — staging → validate → công bố qua `CURRENT`, có `reason`/`actor`.
  **Không có rollback.**
- Phát hiện văn bản: `legal/discovery.py` (từ seed, xác nhận bằng nội dung). Chạy tay.
- Thao tác sửa đổi: `legal/operations.py` (`auto_accepted` / `pending` + lý do), `legal/status.py` (xung đột cùng ngày,
  lệch ngày vbpl). Diff Điều: `legal/upload/diff.py`.
- Soát hợp đồng: `bridge/check.check_contract(..., rules_only=True, day=...)` chạy lại rule từ oplog, **không gọi LLM**,
  tại ngày bất kỳ. So trước/sau: `contracts/versions.compare_results`.
- Gói luật nạp được từ thư mục khác: `load_pack(pack_id, root=...)`, `packs_for_kind(kind, root=...)`.
- Kết quả soát lưu ở `Contract.concept_check` (`result`, `checked_at`, `facts_sig`) — **chưa ghi snapshot luật / phiên bản gói**.
- Kho luật đang chạy: `app/team-4.2/data/team-4.2/legal` (snapshot `s20261123194403-83cf3b`, 128 văn bản, có đủ chuỗi
  NĐ 38/2022, 74/2024, 293/2025 ⇒ kịch bản phát lại §5.1 dùng được dữ liệu thật). `data/team-4.2/legal` ở gốc repo là kho
  cũ (11/11), không dùng.
- Kho hợp đồng hiện 1–2 hợp đồng ⇒ cần bộ hợp đồng demo.
- Bench: rule engine (`rules/bench`, quyết định), agent 60 câu (test 50 đóng băng, tốn LLM).

## 4. Các hướng đã xét

| Hướng | Cách | Đổi lại | Kết luận |
|---|---|---|---|
| A. Chỉ khớp neo | điều bị sửa → `anchors`/`value_sources` → rule → hợp đồng có kết quả trên rule đó → "cần soát lại" | nhanh, giải thích được; không biết kết quả mới | quá yếu: không có hành động cụ thể |
| B. Soát lại tất cả | chạy lại toàn bộ mọi hợp đồng trên snapshot mới, so trước/sau | tốn LLM; vẫn hụt khi ngưỡng ở YAML chưa sửa | loại |
| **C. Kết hợp** | A khoanh ứng viên → nếu chạm nguồn ngưỡng thì **đề xuất sửa gói luật** chờ duyệt → soát lại ứng viên bằng `rules_only` → chỉ hợp đồng chuyển vi phạm mới sinh brief phụ lục | thêm một chốt duyệt và một bước LLM đề xuất YAML | **chọn** (người dùng duyệt 29/11) |

Nội dung luồng sáng tạo đã chọn: **phụ lục sửa đổi hợp đồng** (thay vì báo cáo soát hay bản tin), vì nó nối liền
hai luồng và có bước kiểm tra khách quan (chạy lại engine trên hợp đồng đã ghép phụ lục).

## 5. Luồng chi tiết

Ví dụ xuyên suốt: khái niệm `wage.minimum_regional` (labor `concepts.yaml`, r1 `threshold`, giá trị luật `min_wage`
theo kỳ 38/2022 → 74/2024 → 293/2025). Demo phát lại: NĐ 293/2025 thay NĐ 74/2024 (§10).

### 5.1 Bước 1 — Phát hiện (`watch`)
- **Danh sách theo dõi** = luật gốc trong `data/team-4.2/legal/seeds.yaml` ∪ mọi `document_key` xuất hiện trong
  `anchors[].pid`, `value_sources[]`, `periods[].source` của mọi gói (nguồn dạng pid cắt về `document_key`). Sinh tự
  động, không khai tay.
- Job chạy `discovery` trên danh sách đó. Mỗi văn bản tìm thấy và **chưa có trong snapshot hiện hành** ⇒ một mục
  `law_change` trạng thái `detected`. Khóa chống lặp: `(document_key, checksum text)`; đã có mục cùng khóa (ở bất kỳ
  trạng thái nào, kể cả `rejected`) ⇒ không tạo lại.
- **Lỗi nguồn ≠ thay đổi**: tải lỗi, checksum sai, text rỗng, `parse_structure` không ra Điều nào, hoặc bản tải lại
  của văn bản đã có **mất quá nửa số Điều** ⇒ mục `source_error` (không vào luồng duyệt luật; người bỏ qua được; đếm ở
  monitor). Văn bản đã có mà checksum
  đổi ⇒ `law_change` kèm diff Điều (`diff_articles`) — người duyệt phân biệt "vbpl sửa text" với "văn bản mới".
- Mỗi lần chạy ghi một dòng `watch_run` (bắt đầu, kết thúc, số văn bản kiểm, số mới, số lỗi, latency) ⇒ độ tươi; số
  lần gặp lại văn bản đã có mục (trùng, không tạo lại) ghi vào metric `watch.duplicates`.
- **Chế độ phát lại** cho demo: chạy job trên một snapshot demo đã rút sẵn một văn bản thật (vd. NĐ 293/2025 và các
  thao tác của nó) ⇒ job "phát hiện" văn bản đó từ bản đã tải. Không bịa văn bản luật.
- Lập lịch: `python -m rag.watch detect` / `loop --every <phút>` + luồng nền tùy chọn trong server
  (`W05_WATCH_EVERY_MIN`, `W05_REPLAY=1`). Đủ cho bonus "lập lịch chạy tự động trong môi trường demo".

### 5.2 Bước 2 — Duyệt văn bản luật (chốt 1) + cổng regression
- Mục `law_change` mở ra: metadata, quan hệ (sửa/thay văn bản nào), danh sách thao tác (`auto_accepted`/`pending` + lý do
  tiếng Việt như luồng upload), cảnh báo xung đột/lệch ngày từ `status.py`, diff Điều nếu là bản sửa text.
- Người duyệt: **sửa** (tên, ngày ban hành, ngày hiệu lực; nhận/bỏ từng thao tác `pending` hoặc **xung đột**),
  **duyệt**, hoặc **từ chối** (bắt buộc lý do). Số hiệu / loại văn bản không sửa được (quyết định `document_key`).
  - Ngày hiệu lực sửa tay áp vào **thao tác** đang mang ngày chung của văn bản (bản sửa của người, cơ chế
    `supersede_operation` sẵn có); thao tác có ngày riêng giữ nguyên.
  - Quyết định nhận/bỏ áp vào mọi thao tác, kể cả thao tác máy đã tự nhận (ghi thẳng `review_status` + người duyệt).
- Lúc bấm duyệt, danh sách thao tác được **tính lại trên kho hiện hành** (văn bản khác có thể vừa được duyệt và gây xung
  đột cùng ngày); còn thao tác `pending` / xung đột chưa quyết định ⇒ không duyệt được.
- Duyệt ⇒ `SnapshotManager.stage` dựng snapshot **staging** (chưa công bố) ⇒ **cổng truy xuất** (§6) ⇒ đạt thì
  `publish` và tạo **bản phát hành** mới (§7); không đạt hoặc kho đổi giữa chừng ⇒ `discard` staging, mục `blocked` kèm
  lý do và báo cáo, `CURRENT` không đổi. Từ `blocked` sửa rồi duyệt lại.

### 5.3 Bước 3 — Tính ảnh hưởng (không LLM)
Đầu vào: bản phát hành cũ và mới.
1. **Điều khoản bị đổi** = đích của thao tác mới (sửa, bổ sung, bãi bỏ) + văn bản bị thay/hết hiệu lực cả văn bản, kèm
   ngày hiệu lực của từng thay đổi.
2. **Khớp gói luật**, hai đường:
   - `anchor`: pid bị đổi và pid neo có quan hệ tổ tiên/hậu duệ theo cấp `d<điều>.k<khoản>.<điểm>` (sửa `d90` chạm neo
     `d90.k2`; sửa `d90.k2.a` chạm neo `d90`). So theo cấu trúc khóa pid, không dùng regex mới — tách pid bằng hàm sẵn có
     trong `rag.legal.keys` (thêm hàm nếu thiếu).
   - `value_source`: văn bản mới **sửa hoặc thay** một `document_key` có trong `value_sources` / `periods[].source` ⇒
     ngưỡng có thể đã đổi.
3. **Rule bị chạm** = mọi rule của khái niệm khớp (giữ đường khớp để giải thích).
4. **Hợp đồng ứng viên** = hợp đồng **đã lưu** (mỗi họ lấy phiên bản `ready` mới nhất) có kết quả soát lưu sẵn trên ít
   nhất một rule bị chạm **và còn hiệu lực vào ngày thay đổi có hiệu lực** (ngày ký + `term_months`; không xác định thời
   hạn coi như còn hiệu lực; ký sau ngày đổi cũng tính). Không đọc được thời hạn ⇒ vẫn là ứng viên, gắn "không rõ thời
   hạn". Hợp đồng chưa từng soát ⇒ danh sách "chưa soát"; đã hết hạn ⇒ danh sách "đã hết hạn"; hai danh sách lưu vào
   bản phát hành và hiện ở monitor.
5. Hợp đồng chưa có mục `impact` đang mở ⇒ tạo mục mới (rule bị chạm, đường khớp, ngày cần soát = max(ngày hiệu lực sớm
   nhất, ngày ký)). Đã có mục đang mở ⇒ **gộp** thay đổi mới vào mục đó (ngày soát = ngày muộn hơn), không tạo mục / brief
   trùng.

Kết quả soát ghi thêm `release_id` (bản phát hành luật đã dùng). `stale` của kết quả đã lưu có lý do `facts` (dữ kiện đổi)
và `release` (bản phát hành đổi; kết quả soát trước W05 coi như soát trên `r-0001`).

### 5.4 Bước 4 — Đề xuất sửa gói luật (chốt 2)
Chỉ khi có khớp `value_source`.
- LLM (một lời gọi mỗi rule bị chạm) nhận: tên giá trị luật, đơn vị, khóa `by` và miền của nó (vd. vùng I–IV), kỳ
  hiện có, text văn bản mới. Trả JSON: kỳ mới `{valid_from, source, values}`, mỗi giá trị kèm **câu trích nguyên văn**.
- **Tự kiểm** trước khi tới người duyệt.
  - **Lỗi** (mục vẫn tạo, chặn nút duyệt tới khi sửa): câu trích không có nguyên văn trong văn bản (`quote_ok`); số không
    có trong câu trích (`quantity.grounded`, không regex mới); thiếu / thừa khóa của miền; kỳ mới không sau kỳ gần nhất;
    YAML ghép vào không nạp được.
  - **Cảnh báo** (không chặn): ngày áp dụng khác ngày hiệu lực của văn bản (người duyệt được sửa khi vbpl ghi sai);
    chạy thử cổng rule (§6) dự báo sẽ chặn.
  - Kèm **diff YAML thật** (`concepts.yaml` + `pack.yaml`, bộ gói hiện hành so với bản ghép thử).
  - LLM lỗi ⇒ mục vẫn tạo với đề xuất trống, người nhập tay.
- Người duyệt thấy diff YAML cạnh câu trích; **sửa** trực tiếp từng giá trị/ngày, duyệt, hoặc từ chối.
- Duyệt ⇒ dựng **phiên bản gói** mới (`version` tăng: `0.1` → `0.2`) dưới dạng bản sao thư mục gói trong kho W05
  (§7), kèm cổng rule (§6). Không sửa file trong `src/rag/rules/packs` lúc chạy; việc chép ngược vào repo là thao tác tay
  của người làm (commit), ngoài luồng. Ghép YAML bằng `ruamel.yaml` (giữ chú thích).
- Sửa sau khi đã duyệt ⇒ mục về `proposed`, phải duyệt lại.
- Khớp chỉ qua `anchor` (căn cứ đổi, ngưỡng không đổi) ⇒ không có đề xuất gói; sang bước 5 luôn.

### 5.5 Bước 5 — Soát lại ứng viên (không LLM)
- Với mỗi `impact`: `check_contract(..., rules_only=True, day=<ngày thay đổi có hiệu lực>)` trên bản phát hành mới (gói
  mới nếu có). So với kết quả lưu bằng `compare_results`.
- Phân loại:
  - **Cần hành động**: có rule chuyển sang vi phạm (hoặc vi phạm mới) ⇒ **cảnh báo** + tạo brief phụ lục (`draft_brief`).
  - **Để biết**: căn cứ đổi, kết quả không đổi ⇒ ghi lại, **không cảnh báo**.
  - **Thiếu dữ kiện**: kết quả UNKNOWN do thiếu dữ kiện (vd. vùng lương) ⇒ cảnh báo kèm câu hỏi gợi ý của engine;
    người dùng trả lời thì chạy lại bước này.
- Cảnh báo không lặp: cùng (hợp đồng, quy định) còn cảnh báo mở thì không tạo thêm, kể cả khi mục đã chuyển sang bản
  phát hành khác; đóng cảnh báo rồi mới có thể báo lại.
- Bản phát hành mới (luật hoặc gói) ⇒ mục `impact` đang mở **chuyển sang bản mới và soát lại**; chỉ rollback mới chuyển
  mọi mục sang `stale` và từ chối brief / phụ lục chưa xuất bản.

### 5.6 Bước 6 — Nháp phụ lục (chốt 3, luồng sáng tạo)
Trạng thái: `brief → outline → draft → checked → approved → published`, nhánh `rejected` từ mọi bước có người.
- **Brief** (máy tạo, người sửa): hợp đồng, rule vi phạm, giá trị hợp đồng hiện tại, giá trị luật cũ / mới, ghi chú của
  người. Người **bỏ** điểm cần sửa (không thêm quy định ngoài các rule vi phạm).
- **Bằng chứng** (máy lấy, chỉ xem): dữ kiện hợp đồng kèm câu trích; câu luật **mới** (Điều của văn bản mới chứa giá trị
  mới) và câu luật **cũ** (sửa một điều khoản ⇒ phiên bản điều khoản ngay trước ngày sửa; thay cả văn bản ⇒ Điều của văn
  bản cũ chứa giá trị cũ).
- **Outline** (LLM đề xuất, người sửa/thêm/xóa/đổi thứ tự): danh sách "Điều khoản phụ lục: sửa điều X của hợp đồng
  thành …", mỗi mục gắn rule và bằng chứng.
- **Nháp** (LLM viết theo outline đã duyệt, người sửa trực tiếp): văn bản phụ lục; mỗi điều mở đầu dạng "Sửa đổi Điều X
  Hợp đồng lao động như sau: …" và có trích dẫn (câu hợp đồng bị sửa + câu luật trong bằng chứng, kiểm bằng `quote_ok`).
  Điều thiếu trích dẫn hợp lệ ⇒ đánh dấu, đếm vào monitor.
- **Kiểm tra** (máy): ghép nháp vào **bản sao trong bộ nhớ** của hợp đồng bằng luồng "Bổ sung văn bản"
  (`copy_for_version` + `append_appendix`, thêm câu "Phụ lục này có hiệu lực kể từ ngày <ngày soát>"), trích dữ kiện phụ
  lục, chạy rule tại ngày hiệu lực. **Đạt** khi đủ cả: nhận ra ít nhất một điều khoản hợp đồng bị sửa; mọi quy định của
  brief không còn FAIL và không UNKNOWN (mâu thuẫn / thiếu dữ kiện = chưa chứng minh được); không có FAIL mới; mọi điều
  có trích dẫn hợp lệ. Không đạt ⇒ giữ `draft`, hiện lý do. Bản sao không bao giờ ghi vào kho hợp đồng.
- **Duyệt / từ chối** (lý do bắt buộc khi từ chối). Chỉ `checked` mới duyệt được. **Xuất bản** là thao tác riêng
  (`POST …/publish`, có người thực hiện) từ `approved`; tải về (`.md`, nhãn "Nội dung do AI soạn, đã duyệt bởi …, ngày …")
  chỉ cho mục đã xuất bản và chỉ đọc.
- **Chạy lại khi sửa**: sửa brief ⇒ outline, nháp, kiểm tra về chưa làm; sửa outline ⇒ nháp và kiểm tra về chưa làm;
  sửa nháp ⇒ kiểm tra chạy lại; sửa sau `approved` ⇒ về `draft`.
- Phụ lục **không bao giờ** tự thành phiên bản hợp đồng. Người dùng tải bản đã ký lên qua "Bổ sung văn bản" như thường.

## 6. Cổng regression

Ngưỡng chốt trong `src/rag/watch/config/gates.yaml` (có `version`, ghi vào mọi báo cáo); cùng thư mục: `probes.yaml`
(22 câu truy xuất cố định) và `history_cases.yaml` (ca lịch sử lương vùng).
- **Cổng rule** — chạy khi duyệt **gói luật**: bộ mẫu `tests/fixtures/rete` + ca lịch sử, so bộ gói cũ / ứng viên (engine
  `network`). Rule bị chạm chỉ được đổi kết quả (trạng thái hoặc ngưỡng) ở ca có ngày **≥ ngày hiệu lực của văn bản**
  (metadata, không phải ngày người duyệt nhập); đổi ở ngày đã qua hoặc ở rule khác ⇒ **chặn**. Tự kiểm (§5.4) chạy thử
  cổng này để báo trước.
- **Cổng truy xuất** — chạy khi duyệt **văn bản luật**: 22 câu (BM25 trên chỉ mục có phiên bản, top-5, `article_id` kỳ
  vọng tại ngày cho trước) trên snapshot hiện hành và staging. Câu không liên quan văn bản vừa đổi mà đổi `hit` ⇒ chặn;
  câu liên quan không `hit` ⇒ chặn. Kết quả của snapshot gốc được đệm theo (snapshot, version cổng). Cùng bộ này kiểm
  rollback (§7). Duyệt văn bản luật không chạy cổng rule (bộ gói không đổi thì rule không thể đổi).
- **Bench agent test 50**: không chạy tự động mỗi lần công bố (tốn LLM); chạy tay trước demo, ngưỡng tụt ≤ 2 câu so với
  run6 (`evals/team-4.2/results/w04-agent-vs-baseline/run6-…`). Báo cáo ghi rõ là cổng tay.
- Báo cáo regression: `report.json` + `REPORT.md` dưới `W05_DIR/regression/<mục>-<lần duyệt>/`.

## 7. Bản phát hành, rollback, lưu trữ

- **Bản phát hành** `release`: `{release_id, legal_snapshot_id, pack_set_id, packs: {pack_id: version}, gate_report,
  created_at, actor, reason, parent_release_id, rolled_back_to, notes}`. `notes` ghi thêm sau khi tạo: `graph`
  (`graph_build_id` + trạng thái đồng bộ Neo4j), `impact` (chưa soát / hết hạn / số thay đổi), `verification` (kết quả
  kiểm truy xuất của rollback). `RELEASE` (con trỏ) chỉ ra bản hiện hành; `CURRENT` của kho luật khớp `legal_snapshot_id`.
- **Bộ gói**: `W05_DIR/packs/<set_id>/<pack_id>/…` (bản sao đầy đủ). Bản đầu = chép từ `src/rag/rules/packs`. Mọi chỗ
  nạp gói đọc `packs_root()`, đặt theo bản phát hành hiện hành (`ReleaseManager.activate`). Server đọc lại `RELEASE` trước
  mọi request API hợp đồng / studio / hồ sơ và trước mỗi lần soát, nên bản do CLI tạo cũng được nhận; snapshot luật đổi
  thì dựng lại chỉ mục chat.
- **Rollback** (lệnh CLI + nút trên màn hình duyệt, cần lý do): tạo **bản phát hành mới** có nội dung của bản đích —
  snapshot luật **mới** chép nguyên kho của snapshot đích (`SnapshotManager.restore`), bộ gói của bản đích — rồi công bố.
  Không trỏ `CURRENT` lùi về snapshot cũ, vì `RuntimeHolder` của chat chỉ nhận snapshot có `seq` lớn hơn (không bao giờ
  lùi) và đồ thị luật khóa theo snapshot id. Sau đó đồng bộ lại đồ thị (`sync_legal_graph`), dựng lại chỉ mục chat
  (`reindex`), chạy bộ truy xuất cố định và so với kết quả của snapshot đích; khớp mới coi là rollback xong (lệch ⇒ bản
  phát hành mang cờ "rollback chưa đạt", CLI trả mã 1). Ghi audit `release:<id>` (người, bản cũ → mới, đích, lý do,
  kết quả kiểm). Mục ảnh hưởng ⇒ `stale`; brief / phụ lục chưa xuất bản ⇒ từ chối; kết quả soát gắn `release_id` khác bản
  hiện hành ⇒ `stale`.
- **Ghim snapshot**: `cleanup` chỉ giữ 3 snapshot gần nhất; mọi snapshot mà một bản phát hành tham chiếu được ghim
  (`SnapshotManager.pin`) để rollback luôn còn đích.
- **Kho W05**: một SQLite `W05_DIR/workflow.sqlite`: `watch_runs`, `items` (mọi mục duyệt: `law_change`,
  `source_error`, `pack_change`, `impact`, `amendment`; trạng thái, payload JSON, phiên bản nội dung — sửa với phiên bản
  cũ ⇒ 409), `audit` (item_id hoặc `release:<id>`, actor, action, from_state, to_state, diff, content_version, reason,
  at), `releases`, `alerts`, `metrics`. Ghi trạng thái + audit trong cùng một giao dịch. Bảng trạng thái:
  `rag.watch.store.TRANSITIONS`.
- **Bật trên server**: chỉ khi `W05_ENABLED=1` (kèm `W05_DIR`, `W05_LEGAL_DIR`, `W05_CONTRACTS_DIR`); tắt thì server đọc
  gói trong repo như trước.

## 8. Monitor và màn hình duyệt

- **Trang W05 trong Contract Studio** (UI chính): tab "Chờ duyệt" lọc theo loại; mỗi mục có diff, bằng chứng, nút sửa /
  duyệt / từ chối (lý do), lịch sử audit. Tab "Bản phát hành" có rollback. Tab "Monitor".
- **Monitor** (số từ bảng `metrics` + `watch_runs`): lần kiểm nguồn gần nhất (đỏ nếu quá 2 chu kỳ); lỗi nguồn; số mục
  chờ theo loại và tuổi mục lâu nhất; cổng gần nhất; điều phụ lục thiếu trích dẫn; số lần phát hiện trùng; văn bản luật
  chờ quyết định xung đột; hợp đồng chưa soát / hết hạn của lần tính ảnh hưởng gần nhất; LLM: số lời gọi, lỗi theo loại
  (`timeout` / `token_limit` / `bad_output` / `api`), độ trễ trung vị, **số ký tự** vào/ra (client không trả token).
  Agent hỏi đáp W04 cũng ghi `timeout` thay vì `tool_failure` khi hết giờ.
- **Cảnh báo** hiện ở đầu trang W05 (tóm tắt) và trên trang soát hợp đồng (cảnh báo của hợp đồng đó); chỉ loại "cần
  hành động" và "thiếu dữ kiện"; mỗi cảnh báo có nút tới mục liên quan; đóng được khi đã xử lý.
- Trang có: diff từng Điều (văn bản sửa text), diff YAML (đề xuất gói), sửa brief (bỏ điểm) / dàn ý (thêm, xóa, đổi thứ
  tự, chọn quy định) / nháp, câu luật cũ và mới, bảng bản phát hành kèm audit rollback và trạng thái đồ thị.

```
Chờ duyệt (4)                               [Luật] [Gói luật] [Ảnh hưởng] [Phụ lục]
● NĐ …/2026 thay NĐ 293/2025        phát hiện 30/11   2 thao tác chờ
● labor 0.1→0.2: min_wage kỳ 2026-01-01       diff YAML + 4 câu trích
● HĐLĐ demo-03 — phụ lục sửa Điều 5           outline đã sửa, chờ kiểm tra
○ Monitor: kiểm nguồn 10' trước · 0 lỗi · cổng: đạt · 3 HĐ bị ảnh hưởng
```

## 9. Thay đổi cần trên mã hiện có

- `SnapshotManager`: `stage` (dựng + kiểm, chưa công bố), `publish(id)` (cha phải là snapshot hiện hành, không thì
  `StaleStagingError`), `discard`, `restore(id)` (snapshot **mới** mang kho của snapshot cũ), `pin` (cleanup không xóa).
  `write` giữ hành vi cũ.
- `Contract.concept_check`: thêm `release_id`; `last_concept_check` trả `stale_reasons`. `contracts_api.CONFIG` thêm
  `release_id`, `prepare`; `ContractStore.ids()`.
- Chỗ nạp gói (`packs_for_kind`, `load_pack`, `load_packs`, catalog, bench) đọc `packs_root()` khi không truyền `root`.
- Agent: `rag.agent.errors.failure_reason` (nhãn `timeout` / `output_limit` / `tool_failure`).
- Không đổi lõi rule engine.

## 10. Dữ liệu demo

- **Bản phát hành nền của demo**: snapshot luật không có NĐ 293/2025 (và các thao tác/quan hệ của nó) + bộ gói mà kỳ
  `2026-01-01 / nghi-dinh:293/2025/NĐ-CP` của `wage.minimum_regional` đã bị gỡ. Nguồn phát lại trả lại đúng NĐ 293/2025.
  Nhờ vậy đề xuất gói của LLM (bước 4) có **đáp án thật** để chấm: kỳ đang có trong `concepts.yaml` của repo.

- 6 hợp đồng lao động demo (sinh từ mẫu, ghi "MẪU DEMO"): `demo-low` (ĐẠT → VI PHẠM), `demo-high` (ĐẠT cả hai),
  `demo-expired` (hết hạn trước ngày hiệu lực, bị bỏ qua), `demo-noregion` (thiếu vùng lương), `demo-indefinite` (không
  xác định thời hạn), `demo-labor-6m` (6 tháng, còn hiệu lực ngày đổi). Dựng: `scripts/w05_demo_setup.py`
  (`rag.watch.demo`).
- Kịch bản conflict: `replay-conflict.json` — 2 văn bản **giả lập, ghi rõ DEMO**, cùng sửa khoản 2 Điều 3 NĐ 293/2025
  cùng ngày (xung đột chỉ được đánh giữa hai văn bản khác nhau). Duyệt văn bản thứ nhất xong, văn bản thứ hai bị chặn tới
  khi người duyệt chọn bỏ / nhận thao tác xung đột.
- Kịch bản regression bị chặn: người duyệt sửa ngày áp dụng của đề xuất gói thành 2025-01-01 (tự kiểm chỉ cảnh báo) ⇒
  cổng rule thấy kết quả các ngày 2025 đổi ⇒ chặn. Sửa lại đúng ⇒ qua.
- Diễn tập toàn chuỗi với LLM thật: `scripts/w05_rehearsal.py`.

## 11. Lịch 5 ngày và phân khối

| Ngày | Việc | Khối (tên trên tracker) |
|---|---|---|
| 1 (30/11) | Kho W05 (bảng, trạng thái, audit); bản phát hành + tách công bố snapshot; `gates.yaml`; bộ truy xuất cố định | Huy (release/rollback), Khánh (gates) |
| 2 (01/12) | Danh sách theo dõi + job phát hiện + chế độ phát lại + phân loại lỗi nguồn; duyệt văn bản luật nối cổng | Khánh |
| 2–3 | Tính ảnh hưởng (khớp pid theo cấp, value_source, lọc hiệu lực); đề xuất gói + tự kiểm + phiên bản gói | Huy (ảnh hưởng), Tùng (gói) |
| 3 (02/12) | Soát lại ứng viên + phân loại cảnh báo; brief/outline/nháp/kiểm tra/duyệt phụ lục | Tùng |
| 4 (03/12) | Màn hình duyệt + monitor + cảnh báo; dữ liệu demo; diễn tập rollback; chạy bench agent tay | Tú/Tuấn (UI, dữ liệu), Khánh (bench) |
| 5 (04/12) | Demo toàn chuỗi, README vận hành, báo cáo W05 + tổng kết khóa, slides (lời văn), cập nhật file hạn chế | cả team |

Thứ tự ưu tiên nếu trễ: bước 1–3 + release/rollback + cổng (bắt buộc nghiệm thu) > bước 6 > bước 4 (thay bằng sửa gói
tay có duyệt) > monitor đầy đủ > lập lịch nền.

## 12. Để người làm tự quyết

Đã chốt khi làm: module `rag.watch`; trang `#w05` trong Contract Studio; phụ lục tải về `.md`; model bước 4/6 = model
của app (`Settings.llm_model`); chu kỳ job mặc định 60 phút; hợp đồng demo sinh từ một mẫu văn bản.

## 13. Kiểm thử

- Đơn vị: khớp pid theo cấp; khóa chống lặp; phân loại lỗi nguồn; chuyển trạng thái hợp lệ/không hợp lệ (sửa sau duyệt về
  `draft`; sửa outline xóa nháp); tự kiểm đề xuất gói; lọc hợp đồng theo hiệu lực.
- Tích hợp: kịch bản phát lại NĐ lương vùng từ phát hiện tới phụ lục đã duyệt; regression chặn; rollback khớp bộ truy
  xuất. Mọi test tích hợp dùng LLM giả (đáp án ghi sẵn); một lần chạy thật trước demo, ghi chi phí.

## 14. Quyết định khi triển khai (khác bản thiết kế đầu)

| # | Bản đầu | Đã làm | Lý do |
|---|---|---|---|
| D1 | khái niệm `wage.min_wage` | `wage.minimum_regional` (giá trị `min_wage`) | tên thật trong gói |
| D2 | `data/team-4.2/w05/gates.yaml` | `src/rag/watch/config/` (gates, probes, history_cases) | `data/` không commit được |
| D3 | rule bị chạm được đổi kết quả | chỉ từ ngày hiệu lực của văn bản; thêm ca lịch sử | bắt lỗi nhập sai ngày; bộ mẫu không có ca lương vùng |
| D4 | duyệt luật chạy cả bench rule | chỉ cổng truy xuất | bộ gói không đổi thì rule không thể đổi |
| D5 | thao tác tính lúc phát hiện | tính lại lúc duyệt | văn bản khác có thể vừa được duyệt |
| D6 | `UploadService`, `write`, `set_current` | `stage` / `publish` / `discard` / `restore` | chỉ mục chat chỉ nhận snapshot mới hơn, không lùi `CURRENT` |
| D7 | ngày áp dụng lệch là lỗi | cảnh báo; sai thật thì cổng rule chặn | người duyệt được sửa khi vbpl ghi sai |
| D8 | một mục mỗi (bản phát hành, hợp đồng); mục cũ `stale` | gộp vào mục đang mở, chuyển bản mới; chỉ rollback mới `stale` | tránh mục / brief trùng (thấy khi diễn tập thật) |
| D9 | một cảnh báo mỗi (bản, hợp đồng, rule) | không lặp khi cảnh báo cùng (hợp đồng, rule) còn mở | chống cảnh báo lặp khi mục chuyển bản |
| D10 | chỉ hợp đồng đã lưu | giữ như bản đầu (code đã sửa theo, `63a26f0`) | hợp đồng chưa lưu mất khi khởi động lại |
| D11 | đạt = hết vi phạm, không vi phạm mới | thêm: không UNKNOWN, nhận ra điều bị sửa, đủ trích dẫn | chưa chứng minh được thì chưa đạt |
| D12 | tải `.docx/.md` | `.md`; xuất bản là `POST` riêng | đủ cho demo; tải về không được đổi trạng thái |
| D13 | W05 luôn bật | `W05_ENABLED=1` | không đổi hành vi server mặc định |
| D14 | token / chi phí | số ký tự vào/ra | client không trả token |
| D15 | hợp đồng `demo-conflict` | `demo-labor-6m` + 2 văn bản giả lập DEMO | xung đột cần 2 văn bản khác nhau |
| D16 | không có mục giới hạn | §15 | |
| D17 | sửa metadata | tên, ngày ban hành, ngày hiệu lực; không sửa số hiệu / loại | hai trường đó quyết định `document_key` |
| D18 | tự kiểm gồm "test của gói qua" (chặn) | chạy thử cổng rule, là cảnh báo | cổng lúc duyệt mới chặn, tránh chặn hai lần |
| D19 | sửa nhãn lỗi agent W04 (hết token, hết giờ) | chỉ còn hết giờ cần sửa | hết token đã thành `OutputError` từ trước |

Danh sách đối chiếu đầy đủ (sai / thiếu / lệch, mã commit): `docs/superpowers/plans/2026-11-30-w05-fix-list.md`.

## 15. Giới hạn

`reports/week-05/team-4.2/limitations-and-mitigations.md`.
