# W05 — Luật đổi → hợp đồng bị ảnh hưởng → phụ lục sửa đổi (thiết kế)

Ngày: 2026-11-29. Người làm: Tùng (toàn bộ). Phân khối trên tracker/báo cáo theo tên thành viên (§10).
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

## 3. Ràng buộc và hiện trạng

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

Ví dụ xuyên suốt: khái niệm `wage.min_wage` (labor `concepts.yaml`, r1 `threshold`, `law.min_wage` theo kỳ
38/2022 → 74/2024 → 293/2025). Văn bản mới: NĐ thay NĐ 293/2025.

### 5.1 Bước 1 — Phát hiện (`watch`)
- **Danh sách theo dõi** = seed hiện có ∪ mọi `document_key` xuất hiện trong `anchors[].pid`, `value_sources[]`,
  `periods[].source` của mọi gói. Sinh tự động từ gói, không khai tay.
- Job chạy `discovery` trên danh sách đó. Mỗi văn bản tìm thấy và **chưa có trong snapshot hiện hành** ⇒ một mục
  `law_change` trạng thái `detected`. Khóa chống lặp: `(document_key, checksum text)`; đã có mục cùng khóa (ở bất kỳ
  trạng thái nào, kể cả `rejected`) ⇒ không tạo lại.
- **Lỗi nguồn ≠ thay đổi**: tải lỗi, text rỗng, `parse_structure` không ra Điều nào, hoặc số Điều lệch mạnh so với văn
  bản cùng số hiệu đã có ⇒ mục `source_error` (không vào luồng duyệt luật, chỉ hiện ở monitor). Văn bản đã có mà checksum
  đổi ⇒ `law_change` kèm diff Điều (`diff_articles`) — người duyệt phân biệt "vbpl sửa text" với "văn bản mới".
- Mỗi lần chạy ghi một dòng `watch_run` (bắt đầu, kết thúc, số văn bản kiểm, số mới, số lỗi, latency) ⇒ độ tươi.
- **Chế độ phát lại** cho demo: chạy job trên một snapshot demo đã rút sẵn một văn bản thật (vd. NĐ 293/2025 và các
  thao tác của nó) ⇒ job "phát hiện" văn bản đó từ bản đã tải. Không bịa văn bản luật.
- Lập lịch: lệnh CLI chạy một lần + một vòng lặp nền tùy chọn trong server demo (chu kỳ cấu hình được). Đủ cho bonus
  "lập lịch chạy tự động trong môi trường demo".

### 5.2 Bước 2 — Duyệt văn bản luật (chốt 1) + cổng regression
- Mục `law_change` mở ra: metadata, quan hệ (sửa/thay văn bản nào), danh sách thao tác (`auto_accepted`/`pending` + lý do
  tiếng Việt như luồng upload), cảnh báo xung đột/lệch ngày từ `status.py`, diff Điều nếu là bản sửa text.
- Người duyệt: **sửa** (metadata, ngày hiệu lực, chấp nhận/bỏ từng thao tác `pending`), **duyệt**, hoặc **từ chối** (bắt
  buộc lý do). Dùng lại `UploadService` cho phần thao tác nếu khớp; không viết luồng thứ hai.
- Duyệt ⇒ `SnapshotManager.write` dựng snapshot **staging** (chưa công bố) ⇒ chạy **cổng regression** (§6) ⇒ đạt thì công
  bố và tạo **bản phát hành** mới (§7); không đạt ⇒ mục chuyển `blocked`, giữ báo cáo regression, `CURRENT` không đổi.
  `SnapshotManager` hiện công bố ngay trong `write`: cần tách "dựng + validate" khỏi "công bố" (§9).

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
4. **Hợp đồng ứng viên** = hợp đồng có kết quả soát lưu sẵn trên ít nhất một rule bị chạm **và còn hiệu lực vào ngày
   thay đổi có hiệu lực** (ngày ký + `term_months`; hợp đồng không xác định thời hạn coi như còn hiệu lực). Hợp đồng
   không đọc được thời hạn ⇒ vẫn là ứng viên, gắn "không rõ thời hạn".
5. Ghi một mục `impact` cho mỗi (bản phát hành, hợp đồng): rule bị chạm, đường khớp, ngày cần soát.

Để có bước 4, kết quả soát phải ghi thêm `release_id` (§7). Cờ `stale` có thêm lý do "bản phát hành luật đã đổi".

### 5.4 Bước 4 — Đề xuất sửa gói luật (chốt 2)
Chỉ khi có khớp `value_source`.
- LLM (một lời gọi mỗi rule bị chạm) nhận: tên giá trị luật, đơn vị, khóa `by` và miền của nó (vd. vùng I–IV), kỳ
  hiện có, text văn bản mới. Trả JSON: kỳ mới `{valid_from, source, values}`, mỗi giá trị kèm **câu trích nguyên văn**.
- **Tự kiểm** trước khi tới người duyệt (lỗi nào ⇒ mục vẫn tạo, nhưng hiện lỗi và chặn nút duyệt cho tới khi sửa):
  câu trích có thật trong text văn bản; con số có trong câu trích (so sau khi chuẩn hóa số bằng bộ đọc giá trị sẵn có
  `rag.contracts.values` / `quantity`, không regex mới); đủ khóa của miền `by`; `valid_from` = ngày hiệu lực của văn bản
  (hoặc của điều chứa câu trích); YAML ghép vào nạp được (`load_pack`); test của gói qua.
- Người duyệt thấy diff YAML cạnh câu trích; **sửa** trực tiếp từng giá trị/ngày, duyệt, hoặc từ chối.
- Duyệt ⇒ dựng **phiên bản gói** mới (`version` tăng: `0.1` → `0.2`) dưới dạng bản sao thư mục gói trong kho W05
  (§7), kèm cổng regression cho gói (bench rule). Không sửa file trong `src/rag/rules/packs` lúc chạy; việc chép ngược vào
  repo là thao tác tay của người làm (commit), ngoài luồng.
- Sửa sau khi đã duyệt ⇒ mục về `draft`, phải duyệt lại.
- Khớp chỉ qua `anchor` (căn cứ đổi, ngưỡng không đổi) ⇒ không có đề xuất gói; sang bước 5 luôn.

### 5.5 Bước 5 — Soát lại ứng viên (không LLM)
- Với mỗi `impact`: `check_contract(..., rules_only=True, day=<ngày thay đổi có hiệu lực>)` trên bản phát hành mới (gói
  mới nếu có). So với kết quả lưu bằng `compare_results`.
- Phân loại:
  - **Cần hành động**: có rule chuyển sang vi phạm (hoặc vi phạm mới) ⇒ **cảnh báo** + tạo brief phụ lục (`draft_brief`).
  - **Để biết**: căn cứ đổi, kết quả không đổi ⇒ ghi lại, **không cảnh báo**.
  - **Thiếu dữ kiện**: kết quả UNKNOWN do thiếu dữ kiện (vd. vùng lương) ⇒ cảnh báo kèm câu hỏi gợi ý của engine;
    người dùng trả lời thì chạy lại bước này.
- Cảnh báo chỉ sinh **một lần** cho mỗi (bản phát hành, hợp đồng, rule).

### 5.6 Bước 6 — Nháp phụ lục (chốt 3, luồng sáng tạo)
Trạng thái: `brief → outline → draft → checked → approved → published`, nhánh `rejected` từ mọi bước có người.
- **Brief** (máy tạo, người sửa): hợp đồng, rule vi phạm, giá trị hợp đồng hiện tại, giá trị luật mới, điều luật mới.
  Người bỏ/thêm điểm cần sửa.
- **Bằng chứng** (máy lấy, chỉ xem): câu hợp đồng hiện tại (evidence của dữ kiện), câu luật cũ/mới (từ snapshot).
- **Outline** (LLM đề xuất, người sửa/thêm/xóa/đổi thứ tự): danh sách "Điều khoản phụ lục: sửa điều X của hợp đồng
  thành …", mỗi mục gắn rule và bằng chứng.
- **Nháp** (LLM viết theo outline đã duyệt, người sửa trực tiếp): văn bản phụ lục; mỗi điều có trích dẫn (điều luật +
  câu hợp đồng bị sửa). Thiếu trích dẫn ⇒ đánh dấu và đếm vào monitor.
- **Kiểm tra** (máy): ghép nháp vào hợp đồng như một phiên bản tạm bằng luồng "Bổ sung văn bản" (`contracts/versions`),
  chạy rule tại ngày hiệu lực. Đạt khi: mọi vi phạm nêu trong brief hết **và** không vi phạm mới. Không đạt ⇒ chặn duyệt,
  hiện rule nào còn/mới. Phiên bản tạm bị xóa sau kiểm tra, không vào kho hợp đồng.
- **Duyệt / từ chối** (lý do bắt buộc khi từ chối). Chỉ `approved` mới **xuất bản** (tải về .docx/.md, gắn nhãn
  "Nội dung do AI soạn, đã duyệt bởi …, ngày …").
- **Chạy lại khi sửa**: sửa brief ⇒ outline, nháp, kiểm tra về chưa làm; sửa outline ⇒ nháp và kiểm tra về chưa làm;
  sửa nháp ⇒ kiểm tra chạy lại; sửa sau `approved` ⇒ về `draft`.
- Phụ lục **không bao giờ** tự thành phiên bản hợp đồng. Người dùng tải bản đã ký lên qua "Bổ sung văn bản" như thường.

## 6. Cổng regression

Ngưỡng chốt trong file cấu hình có phiên bản (`data/team-4.2/w05/gates.yaml`), ghi `gate_version` vào mọi báo cáo.
Đề xuất ban đầu (quyết định của người làm, chỉnh được trước ngày 2):
- **Bench rule engine** (quyết định, nhanh): chạy trên gói ứng viên; mọi ca đổi kết quả phải nằm trong danh sách "đổi
  dự kiến" sinh từ đề xuất gói (rule bị chạm). Đổi ngoài danh sách ⇒ **chặn**.
- **Bộ truy xuất luật cố định** (~20 câu, `provision_id` kỳ vọng tại ngày cho trước): chạy trên snapshot staging. Câu
  không liên quan tới văn bản mới phải ra đúng như bản phát hành hiện hành; câu liên quan phải ra phiên bản mới. Lệch
  ⇒ **chặn**. Cùng bộ này dùng để kiểm rollback (§7).
- **Bench agent test 50**: không chạy tự động mỗi lần công bố (tốn LLM); chạy tay trước demo, ngưỡng tụt ≤ 2 câu so với
  run6 (`evals/team-4.2/results/w04-agent-vs-baseline/run6-…`). Báo cáo ghi rõ là cổng tay.
- Báo cáo regression: JSON + Markdown dưới `data/team-4.2/w05/regression/<release_id>/`.

## 7. Bản phát hành, rollback, lưu trữ

- **Bản phát hành** `release`: `{release_id, legal_snapshot_id, packs: {pack_id: version}, graph_build_id, gate_report,
  created_at, actor, reason, parent_release_id}`. `RELEASE` (con trỏ) chỉ ra bản hiện hành; `CURRENT` của kho luật luôn
  khớp `legal_snapshot_id` của nó.
- **Phiên bản gói**: `data/team-4.2/w05/packs/<version_set_id>/<pack_id>/…` (bản sao đầy đủ thư mục gói). Bản đầu = bản
  chép từ `src/rag/rules/packs` lúc khởi tạo. Mọi chỗ nạp gói lúc chạy đọc `root` từ bản phát hành hiện hành.
- **Rollback** (lệnh CLI + nút trên màn hình duyệt, cần lý do): tạo **bản phát hành mới** có nội dung của bản đích —
  snapshot luật **mới** chép nguyên kho của snapshot đích (`SnapshotManager.restore`), bộ gói của bản đích — rồi công bố.
  Không trỏ `CURRENT` lùi về snapshot cũ, vì `RuntimeHolder` của chat chỉ nhận snapshot có `seq` lớn hơn (không bao giờ
  lùi) và đồ thị luật khóa theo snapshot id. Sau đó đồng bộ lại đồ thị (`sync_legal_graph`), dựng lại chỉ mục chat
  (`reindex`), chạy bộ truy xuất cố định và so với báo cáo đã lưu của bản đích; khớp mới coi là rollback xong. Ghi audit.
  Kết quả soát hợp đồng gắn `release_id` khác bản hiện hành được đánh dấu `stale`.
- **Ghim snapshot**: `cleanup` chỉ giữ 3 snapshot gần nhất; mọi snapshot mà một bản phát hành tham chiếu được ghim
  (`SnapshotManager.pin`) để rollback luôn còn đích.
- **Kho W05**: một SQLite `data/team-4.2/w05/workflow.sqlite`: `watch_run`, `item` (mọi mục duyệt: `law_change`,
  `source_error`, `pack_change`, `impact`, `amendment_draft`; trạng thái, payload JSON, phiên bản nội dung), `audit`
  (item_id, actor, action, from_state, to_state, diff, content_version, reason, at), `release`, `alert`, `metric`.
  Ghi trạng thái + audit trong cùng một giao dịch.

## 8. Monitor và màn hình duyệt

- **Trang W05 trong Contract Studio** (UI chính): tab "Chờ duyệt" lọc theo loại; mỗi mục có diff, bằng chứng, nút sửa /
  duyệt / từ chối (lý do), lịch sử audit. Tab "Bản phát hành" có rollback. Tab "Monitor".
- **Monitor** (số từ bảng `metric` + `watch_run`): lần kiểm nguồn gần nhất và độ trễ so với chu kỳ; lỗi nguồn/parse; số
  mục chờ theo loại và tuổi mục lâu nhất; kết quả cổng gần nhất; nháp thiếu trích dẫn; latency và số token/chi phí của
  các bước LLM (bước 4, 6); lỗi công cụ (phân biệt lỗi công cụ với hết token/hết giờ — sửa nhãn lỗi W04).
- **Cảnh báo** hiện ở đầu trang và trên thẻ hợp đồng; chỉ loại "cần hành động" và "thiếu dữ kiện"; mỗi cảnh báo có nút
  tới mục liên quan; tắt được khi đã xử lý.

```
Chờ duyệt (4)                               [Luật] [Gói luật] [Ảnh hưởng] [Phụ lục]
● NĐ …/2026 thay NĐ 293/2025        phát hiện 30/11   2 thao tác chờ
● labor 0.1→0.2: min_wage kỳ 2027-07-01       diff YAML + 4 câu trích
● HĐLĐ demo-03 — phụ lục sửa Điều 5           outline đã sửa, chờ kiểm tra
○ Monitor: kiểm nguồn 10' trước · 0 lỗi · cổng: đạt · 3 HĐ bị ảnh hưởng
```

## 9. Thay đổi cần trên mã hiện có

- `SnapshotManager`: tách công bố khỏi `write` (dựng staging → trả id → `publish(id)` sau cổng) và thêm `set_current(id)`
  cho rollback. Giữ hành vi cũ cho các lệnh hiện có (mặc định vẫn công bố ngay).
- `Contract.concept_check`: thêm `release_id`; `last_concept_check` tính `stale` theo cả dữ kiện lẫn bản phát hành.
- Chỗ nạp gói (`packs_for_kind`, `load_pack`, catalog) nhận `root` từ bản phát hành hiện hành.
- Không đổi lõi rule engine.

## 10. Dữ liệu demo

- **Bản phát hành nền của demo**: snapshot luật không có NĐ 293/2025 (và các thao tác/quan hệ của nó) + bộ gói mà kỳ
  `2026-01-01 / nghi-dinh:293/2025/NĐ-CP` của `wage.min_wage` đã bị gỡ. Nguồn phát lại trả lại đúng NĐ 293/2025 đã tải.
  Nhờ vậy đề xuất gói của LLM (bước 4) có **đáp án thật** để chấm: kỳ đang có trong `concepts.yaml` của repo.

- 6–8 hợp đồng lao động demo (sinh từ mẫu, không dữ liệu thật), phủ: ĐẠT trước/VI PHẠM sau theo lương vùng mới; ĐẠT cả
  hai; hết hạn trước ngày hiệu lực (phải bị bỏ qua); không rõ vùng lương (thiếu dữ kiện); không xác định thời hạn.
- Kịch bản conflict: một văn bản có thao tác xung đột cùng ngày với văn bản khác ⇒ mục `pending`, người duyệt chọn.
- Kịch bản regression bị chặn: đề xuất gói cố ý sai một giá trị (người duyệt sửa sai) ⇒ bench rule đổi ngoài danh sách
  dự kiến ⇒ chặn.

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

Tên module (đề xuất `rag.watch`), khung UI cụ thể trong Contract Studio, định dạng tải về phụ lục, model cho bước 4/6
(mặc định model đang dùng cho soát; ghi chi phí), chu kỳ mặc định của job, cách sinh hợp đồng demo.

## 13. Kiểm thử

- Đơn vị: khớp pid theo cấp; khóa chống lặp; phân loại lỗi nguồn; chuyển trạng thái hợp lệ/không hợp lệ (sửa sau duyệt về
  `draft`; sửa outline xóa nháp); tự kiểm đề xuất gói; lọc hợp đồng theo hiệu lực.
- Tích hợp: kịch bản phát lại NĐ lương vùng từ phát hiện tới phụ lục đã duyệt; regression chặn; rollback khớp bộ truy
  xuất. Mọi test tích hợp dùng LLM giả (đáp án ghi sẵn); một lần chạy thật trước demo, ghi chi phí.
