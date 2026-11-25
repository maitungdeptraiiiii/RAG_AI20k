# Thiết kế bộ tool tuần 3

Căn cứ: [plan tuần 3](../../../weeks/week-03/team-4.1-PLAN.md), mục Nhóm 3 ngày 2–3 (6 tool, truy vấn SQL
trực tiếp, hàm lõi dùng chung cho agent và MCP), cùng các quyết định chủ dự án chốt ngày 2026-11-16.
Đã duyệt và triển khai ngày 2026-11-16 (xem mục 8: các điểm làm khác thiết kế).

## 0. Quyết định đã chốt

| # | Quyết định |
|---|---|
| 1 | Gộp `get_promotions` và `get_vehicle_features` vào `get_vehicle_info` |
| 2 | Khách không nêu rõ mẫu xe hoặc đời xe (mẫu có nhiều đời) thì **hỏi lại**, không tự chọn |
| 3 | `check_warranty`, `maintenance_schedule`: giữ nguyên, chưa làm |
| 4 | `draft_request`: giữ nguyên, chưa làm |
| 5 | Schema `promotions`: giữ nguyên |
| 6 | Dependency `mcp==1.12.4` đã có trong `requirements.txt` |
| 7 | Trả góp: mặc định cách tính dư nợ giảm dần, ghi vào `assumptions`; công thức và số mặc định sẽ đổi sau, nên đặt riêng một chỗ (`src/tools/costs.py`) |
| 8 | Màu khi tính lăn bánh và trả góp: **hỏi lại**, không mặc định màu cơ bản |

## 1. Kiến trúc chung

### 1.1 Đọc database đúng cách

| Hiện tại (sai) | Thiết kế mới |
|---|---|
| Mỗi request đọc `vehicles.yaml` | Đầu request chạy **một** truy vấn: `SELECT snapshot_id, catalog FROM snapshots WHERE status='active'` |
| `dataset()` tải toàn bộ 10 bảng dữ kiện của snapshot lên RAM | Không tải gì trước. Mỗi tool gọi hàm repository riêng, có `WHERE` |
| Tool lọc bằng Python (`facts()` rồi `if r["model"] == …`) | Lọc trong SQL: `model`, `line_key`, `version_key`, ngày hiệu lực |
| `search_docs` (registry) dựng lại BM25 mỗi lần gọi | Dùng retriever đang phục vụ (`LiveRetrievers` + rerank), như `/agent/chat` |

**Phạm vi snapshot**, dùng chung trong mọi truy vấn:

```sql
batch_id IN (SELECT batch_id FROM snapshot_documents WHERE snapshot_id = :snapshot_id)
```

**Thông tin nguồn để trích dẫn** (tiêu đề, URL, thời điểm thu thập): join `fact_batches.document_meta`
ngay trong truy vấn, không tải bảng `documents` riêng.

### 1.2 Phân tầng

```
src/storage/repositories/vehicle_queries.py   SQL theo tool, trả list[dict]; không có logic nghiệp vụ
src/tools/vehicles.py                          Hàm thuần: xác định xe/đời/phiên bản, chọn giá, so sánh
src/tools/costs.py                             Hàm thuần: phí lăn bánh, lịch trả góp
src/tools/<tool>.py                            Hàm lõi run(args, ctx) → ToolResult: gọi query + hàm thuần
src/tools/registry.py                          Đăng ký tool cho agent và /tools
src/mcp_server.py                              FastMCP bọc chính các hàm lõi ở trên
```

Hàm thuần nhận dòng đã truy vấn, nên test được bằng fixture, không cần DB.

### 1.3 `ToolContext`

- Thêm `snapshot_id`, `catalog` (lấy từ snapshot), `store` (repository).
- **Bỏ** `dataset` nạp sẵn. `check_warranty`, `maintenance_schedule`, `draft_request` (chưa làm, mục 0)
  vẫn cần `dataset`: đổi thành thuộc tính **nạp khi được gọi lần đầu**, hành vi của 3 tool này giữ nguyên.

### 1.4 Quy ước đầu ra (mọi tool)

- `ToolResult` như hiện nay: `status` (`ok` / `need_info` / `no_data` / `conflict`), `result`, `sources`,
  `missing_fields`, `warnings`.
- Thêm `result.assumptions: list[str]`, gồm các mặc định đã dùng (vd. "giá tại ngày 16/11/2026",
  "màu cơ bản"). **Không** dùng mặc định cho mẫu xe và đời xe (quyết định 2).
- Mọi con số tính toán (chênh lệch, tổng phí, lịch trả góp) đều do **code** tính, LLM chỉ đọc lại.
- Mọi tham số có `description` trong schema.

### 1.5 Chuẩn hóa phía server

| Đầu vào | Cách chuẩn hóa |
|---|---|
| Mẫu xe | `name_key` + alias trong catalog của snapshot; không khớp thì thử tên đời xe ("VF 8 All New" → VF 8 + đời `vf-8-all-new`) |
| Đời xe | Khớp `line_key`/`line_name`, hoặc phần đuôi duy nhất ("All New") |
| Phiên bản | Khớp `version_key`/`version_name`/alias, **trong phạm vi mẫu xe đã xác định** |
| Tỉnh/thành | Bảng alias một chỗ (`src/tools/provinces.py`): "HN", "Hà Nội", "ha noi" → `hanoi` |

## 2. Bộ tool

### Tổng quan

| # | Tool | Trạng thái | Đưa cho agent | Đưa lên MCP |
|---|---|---|---|---|
| T1 | `search_docs` | Sửa | Có (bản riêng của loop, đã có) | Có |
| T2 | `get_vehicle_info` | Sửa + gộp 2 tool | Có | Có |
| T3 | `filter_vehicles` | Sửa (thay `list_vehicles`) | Có | Có |
| T4 | `estimate_on_road_cost` | Sửa | Có | Có |
| T5 | `estimate_installment` | **Mới** | Có | Có |
| T6 | `find_location` | Sửa nhỏ | Có | Có |
| — | `check_warranty`, `maintenance_schedule`, `draft_request` | Giữ nguyên, chưa làm | Không | Không |
| — | `document_versions`, `get_promotions`, `get_vehicle_features` | **Bỏ** | — | — |

### T1. `search_docs`

- **Bản trong `/agent/chat`** (`loop.py`: lọc theo xe người dùng nêu, hình minh họa): giữ nguyên.
- **Bản registry** (cho `/tools` và MCP): bỏ `ToolRuntime.retriever()` dựng BM25 mỗi lần gọi; dùng retriever
  đang phục vụ (`LiveRetrievers["hybrid_rrf"]` + rerank), được truyền vào `ToolRuntime` từ `real.py`.
- Đầu vào giữ nguyên `SearchDocsInput`.

### T2. `get_vehicle_info` (gộp giá, màu, ưu đãi, mô tả, thông số)

**Đầu vào**

| Tham số | Kiểu | Mô tả |
|---|---|---|
| `vehicles` | list (1–4) of `{model, line?, version?}` | Xe cần tra. Từ 2 xe trở lên thì trả thêm so sánh |
| `include` | list của `prices` / `colors` / `promotions` / `features` / `specs`; mặc định `["prices"]` | Nhóm thông tin cần lấy; chỉ truy vấn nhóm được yêu cầu |
| `sections` | list của `exterior` / `interior` / `safety` / `performance` / `overview` | Dùng khi có `features`. Mặc định 4 mục đầu; đời xe chỉ có `overview` thì trả `overview` kèm cảnh báo |
| `attributes` | list[str], tùy chọn | Dùng khi có `specs` |
| `date_context` | như hiện tại | Ngày khách nêu (đặt cọc, hoá đơn…). Ngày tra giá và ưu đãi luôn là hôm nay, do server đặt |

**Xác định từng xe** (hàm thuần, theo quyết định 2):
1. Không xác định được mẫu xe → `need_info`, `missing_fields: ["vehicles[i].model"]`, kèm danh sách mẫu.
2. Có `version` → lấy đời xe theo phiên bản.
3. Có `line` → khớp đời xe; không khớp → `need_info` kèm danh sách đời.
4. Không có cả hai, mẫu có **nhiều đời** → `need_info`, `missing_fields: ["vehicles[i].line"]`, kèm danh sách đời.
   Mẫu chỉ có một đời thì dùng đời đó.
5. Gom mọi xe còn thiếu thông tin vào **một** lần `need_info`, để agent hỏi lại đúng một câu.

**Truy vấn** (mỗi nhóm một hàm, đều trong phạm vi snapshot):

| Nhóm | SQL |
|---|---|
| Đời xe | `SELECT DISTINCT line_key, line_name FROM vehicle_versions WHERE model = :m` |
| `prices` | `vehicle_versions JOIN prices USING (version_key)` (cùng snapshot) `WHERE model = :m AND line_key = :l [AND version_key = :v]`; rồi chọn giá theo ngày bằng `select_prices` hiện có |
| `colors` | `WHERE model = :m AND (line_key = :l OR line_key IS NULL)` |
| `promotions` | như trên, thêm `valid_from <= :at AND (valid_to IS NULL OR valid_to >= :at)` |
| `features` | `vehicle_sections WHERE model = :m AND line_key = :l AND section IN (:sections) ORDER BY section, seq` |
| `specs` | `WHERE model = :m AND (version_key IN (:keys) OR version_key IS NULL) [AND attribute IN (:attrs)]` |

**So sánh** (khi ≥ 2 xe, code tính):
- Giá: giá niêm yết thấp nhất và cao nhất mỗi xe; chênh lệch so với xe đầu tiên (VND).
- Màu: số màu, phụ phí màu nâng cao.
- Thông số: chỉ so khi **cùng thuộc tính, cùng đơn vị, cùng chu trình đo**; khác thì ghi lý do không so được.
- Ưu đãi **không** trừ vào giá; chỉ liệt kê.

**Đầu ra**

```json
{"vehicles": [{"model": "VF 8", "line_key": "vf-8-all-new", "line_name": "VF 8 All New",
               "versions": [{"version_key": "…", "version_name": "…", "prices": [{"list_price_vnd": 899000000, "vat_included": true, "ref": "…"}]}],
               "colors": [...], "promotions": [...], "features": {"interior": {"ref": "…", "paragraphs": ["…"]}}, "specs": [...]}],
 "comparison": {"prices": [...], "colors": [...], "specs": [...]} ,
 "assumptions": ["giá tại ngày 16/11/2026"]}
```

**Cảnh báo cố định** (khi có dữ liệu liên quan): màu không có tên; ưu đãi không ghi hạn; mô tả là của trang
đại lý, có thể khác theo phiên bản; không trừ ưu đãi vào giá.

### T3. `filter_vehicles` (thay `list_vehicles`)

| Tham số | Mô tả |
|---|---|
| `group` | Nhóm xe (SUV, MPV…), tùy chọn |
| `budget_min_vnd`, `budget_max_vnd` | Khoảng giá niêm yết, tùy chọn |
| `seats_min`, `range_km_min` | Cần bảng `specs`; **hiện bảng rỗng** nên tool trả `unsupported_criteria` và cảnh báo, không lọc sai |

- **SQL:** giá niêm yết thấp nhất đang hiệu lực theo từng mẫu + đời (`MIN(list_price_vnd) GROUP BY model, line_key`),
  lọc khoảng giá ngay trong SQL; nhóm xe lấy từ catalog của snapshot.
- **Đầu ra:** danh sách `{model, group, line_name, from_price_vnd, version_name, ref}`, sắp theo giá.
  Mẫu chưa có giá **không** bị loại; xếp cuối, ghi `from_price_vnd: null`.
- **Cảnh báo:** danh mục không xác nhận xe đang bán hay còn hàng (giữ từ `list_vehicles`).

### T4. `estimate_on_road_cost`

| Tham số | Mô tả |
|---|---|
| `model`, `line?`, `version` | Thiếu `version` thì `need_info` kèm danh sách phiên bản và giá (quyết định 2 áp dụng cho đời xe) |
| `province` | **Bắt buộc**; thiếu thì `need_info`. Chuẩn hóa phía server (mục 1.5) |
| `color_group` | `basic` / `advanced`. Thiếu thì `need_info` kèm hai nhóm và phụ phí (quyết định 8). Đời xe không có màu nâng cao thì không cần hỏi |
| `date_context` | Như hiện tại; ngày tính luôn là hôm nay, do server đặt |

- **Bỏ tham số `vehicle_class`** (khách không biết khái niệm này). Server suy ra từ nhóm xe trong catalog;
  nếu `fee_rules` có nhiều loại khớp thì `need_info` kèm lựa chọn có mô tả dễ hiểu.
- **SQL:** giá như T2; phụ phí màu từ `colors`; `fee_rules WHERE region IN (:province, '*') AND` hiệu lực tại `:at`.
- **Tính bằng code:** từng khoản phí; tổng các khoản **đã có nguồn**; danh sách khoản **chưa có nguồn**
  (`not_included`); `complete = not not_included`.
- **Không** trừ ưu đãi.
- **Hiện `fee_rules` rỗng** (Dương nạp ở ngày 3): tool trả giá + phụ phí màu và liệt kê đủ 5 khoản phí
  chưa có nguồn. Đây đúng là cách xử lý trong mục rủi ro của plan.

### T5. `estimate_installment` (mới)

| Tham số | Mô tả |
|---|---|
| `model`, `line?`, `version` | Như T4 |
| `color_group` | Như T4 (thiếu thì hỏi lại) |
| `down_payment_percent` hoặc `down_payment_vnd` | Bắt buộc một trong hai; thiếu thì `need_info` |
| `term_months` | 6–96, bắt buộc |
| `annual_interest_rate_percent` | **Bắt buộc, do người dùng nhập.** Tool không bao giờ tự đưa lãi suất; thiếu thì `need_info` |
| `method` | `declining_balance` (gốc chia đều, lãi tính trên dư nợ giảm dần; mặc định, ghi vào `assumptions`) hoặc `annuity` (trả đều mỗi kỳ). Công thức đặt riêng trong `costs.py` để thay sau (quyết định 7) |

- **Tính bằng code:** khoản vay = giá xe + phụ phí màu − trả trước; lịch trả từng tháng (gốc, lãi, tổng, dư nợ);
  tháng đầu, tháng cuối, tổng lãi, tổng phải trả.
- **Đầu ra:** `summary` + `schedule` đầy đủ (tối đa 96 dòng, cho UI vẽ bảng).
- **Cảnh báo cố định:** ước tính theo lãi suất người dùng nhập, không phải tư vấn vay; chưa gồm phí lăn bánh,
  bảo hiểm khoản vay và phí khác của ngân hàng.
- **Nguồn:** chỉ dòng giá; phần tính toán ghi rõ là do hệ thống tính.

### T6. `find_location`

Viết lại (2026-11-16): tìm trên toàn quốc, gần vị trí người dùng hoặc gần một khu vực bất kỳ. Không
dùng geocoding ngoài.

- **Input:** `kinds` (1–4 loại trong một lần gọi), `near_me` hoặc `area` (chữ người dùng viết),
  `vehicle_segment`, `include_unavailable` (trạm sạc), `limit` mỗi loại.
- **Gần tôi:** giao diện gửi `user_location` (vị trí trình duyệt, chỉ khi người dùng bấm "Dùng vị trí
  hiện tại") vào `AgentChatRequest`; tool đọc từ `ToolContext.user_location`. Chưa có vị trí thì
  `need_info: user_location`, response có `needs_user_location: true` để hiện nút. LLM và trace không
  thấy tọa độ.
- **Khu vực** (migration `0012_location_search`):
  - `vn_search_key()` bỏ dấu, là nguồn chuẩn hóa duy nhất; cột sinh `locations.search_text`.
  - View `location_province_names`: mã tỉnh của nguồn → các tên tỉnh ở cuối địa chỉ, gồm tên cũ
    trước sáp nhập. `write_many` refresh view.
  - Tìm tên tỉnh trong `area`; phần còn lại khớp nguyên từ với `search_text` trong tỉnh đó. Tâm khu
    vực là trung vị tọa độ các điểm khớp; sắp mọi điểm theo khoảng cách tới tâm.
  - Không nêu tỉnh mà điểm khớp nằm rải nhiều tỉnh (tỉnh nhiều nhất chiếm dưới 60%) thì hỏi lại tỉnh.
    Không khớp thì hỏi lại khu vực. Chỉ nêu tỉnh thì liệt kê trong tỉnh.
- **Trạm sạc:** mặc định bỏ INACTIVE, OUTOFSERVICE, UNAVAILABLE (BUSY vẫn giữ).
- **Kết quả:** mỗi điểm gồm khoảng cách (đường chim bay), giờ, hotline, trạng thái sạc, link chỉ đường
  Google Maps của nguồn. `/agent/chat` trả mọi điểm thành `locations` (thẻ) dưới câu trả lời.

## 3. Nối vào `/agent/chat`

- `TABLE_TOOLS` = T2, T3, T4, T5, T6. Nhánh safety chỉ có `search_docs` và `find_location`, như thiết kế cũ.
- **Giới hạn theo xe người dùng đã nêu** áp cho T2, T4, T5: mọi `model` trong `vehicles`/`model` phải là mẫu
  người dùng đã nêu (hoặc tên đời của mẫu đó). T3, T6 không cần xe cụ thể.
- Prompt `agent.v9.md`: đổi tên tool theo bảng trên; bỏ `get_promotions`, `get_vehicle_features`; thêm quy tắc
  trả góp (không tự đưa lãi suất) và lăn bánh (nêu rõ khoản chưa có nguồn).
- `ToolRuntime.context()` chỉ chạy một truy vấn snapshot (mục 1.1).

## 4. MCP server

- `src/mcp_server.py`, FastMCP (`mcp==1.12.4`, đã có trong `requirements.txt`).
- Đăng ký T1–T6 bằng **chính các hàm lõi** ở mục 2; không có tool ghi.
- Mỗi lần gọi: dựng context (snapshot active), áp timeout `tools.tool_timeout_s`, ghi trace với
  `endpoint: "mcp"`.
- Chạy: `python -m src.mcp_server` (stdio).

## 5. Ngoài phạm vi tài liệu này

- Kiểm tra số liệu trong câu trả lời của agent (thay `evidence.py`; plan Nhóm 3 ngày 3): làm riêng sau khi
  bộ tool xong.
- Sửa script eval để truyền tool bảng: làm cùng lệnh eval bốn tầng (plan ngày 3).
- Schema `promotions` (quyết định 5); bảng `specs`, `fee_rules` (Nhóm 2).

## 6. Kiểm thử (anh tự chạy)

| Tool | Ca chính |
|---|---|
| T2 | Mẫu nhiều đời không nêu đời → `need_info line`; 2 xe trong đó 1 xe thiếu đời → một `need_info` gom đủ; `include` chỉ truy vấn nhóm được yêu cầu; so sánh thông số khác đơn vị → không so; không lẫn dữ liệu giữa VF 8 và VF 8 All New |
| T3 | Lọc khoảng giá đúng biên; mẫu chưa có giá xếp cuối; tiêu chí số chỗ khi `specs` rỗng → `unsupported_criteria` |
| T4 | Thiếu tỉnh → `need_info`; thiếu nhóm màu khi đời xe có màu nâng cao → `need_info`; `fee_rules` rỗng → đủ 5 khoản trong `not_included`, `complete=false`; màu nâng cao cộng phụ phí |
| T5 | Thiếu lãi suất → `need_info`; lịch dư nợ giảm dần: tổng gốc = khoản vay, dư nợ cuối = 0; kiểu annuity khớp công thức |
| Chung | Không còn đọc YAML trên đường request; mỗi tool chỉ chạy truy vấn có `WHERE` (kiểm qua log SQL) |

## 7. Thứ tự làm đề xuất

1. Repository + `ToolContext` mới (mục 1).
2. T2 → nối agent → sửa prompt.
3. T4, T5, T3, T6.
4. Bỏ `document_versions`, `get_promotions`, `get_vehicle_features`; sửa T1 bản registry.
5. MCP server.

## 8. Đã triển khai: các điểm làm khác hoặc bổ sung so với thiết kế

| Điểm | Lý do |
|---|---|
| Repository tên `VehicleQueries` (`src/storage/repositories/vehicle_queries.py`); hàm tính tiền ở `costs.py`, tool lăn bánh/trả góp ở `purchase.py` | Tách đúng tầng ở mục 1.2 |
| Bộ lọc `doc_ids` của request (route `/tools` có `filters`) được áp lại trên dòng truy vấn (`in_scope`) | Giữ ràng buộc "tool không nới rộng bộ lọc ngoài" mà test cũ đã có |
| `get_vehicle_info` giữ trường `missing_attributes` khi có `attributes` | Như tool cũ |
| `filter_vehicles` chạy hai truy vấn: có lọc giá và không lọc (để biết mẫu `without_price`) | Đơn giản, cả hai đều có WHERE |
| `estimate_on_road_cost` giữ tham số `vehicle_class`, chỉ dùng khi tool trả `need_info` kèm lựa chọn | `fee_rules` đang rỗng, chưa có bảng ánh xạ nhóm xe → loại phí |
| MCP dùng `mcp.server.lowlevel.Server` (cùng gói `mcp==1.12.4`) | Đưa nguyên JSON schema của input model lên MCP, giữ một nguồn schema |
| `scripts/run_tool.py` bỏ nhánh đọc `vehicles.yaml`; `search_docs` dựng qua `build_real` | Không còn đọc YAML trên đường gọi tool |
| `FakeToolRuntime` (USE_FAKES) đọc `vehicles.yaml` **một lần khi khởi tạo** | Chỉ ở chế độ fake |
| `filter_vehicles` lọc `seats_min`/`range_km_min` theo phiên bản bằng `version_specs` (dòng cấp mẫu áp cho mọi phiên bản, dòng của phiên bản được ưu tiên), rồi `cheapest_prices(version_keys=…)` | Một mẫu đạt nếu có ít nhất một phiên bản đạt; tên thuộc tính giả định là `seats` và `range_km`. Thuộc tính chưa có dòng `specs` nào thì vẫn trả `unsupported_criteria`, không lọc |
| Quãng đường được so theo một chu trình duy nhất: chu trình có nhiều mẫu nhất | Ngưỡng của người dùng không gắn chu trình. Mẫu chỉ có chu trình khác thì nằm trong `unknown_specs` |
| Kiểm tra con số (FEATURES-PLAN T2) cấu hình ở `agent.number_check` thay vì mục `number_check` cấp gốc | `AgentConfig` đọc mục `agent`, nên không cần thêm loader riêng |
| Số người dùng nêu (câu hỏi, lịch sử) và đối số tool được tính là nguồn hợp lệ khi kiểm tra con số | Ví dụ "trả trước 30%, 5 năm" do người dùng nêu ra, không phải LLM bịa |
| Bỏ tham số `as_of` khỏi `get_vehicle_info`, `filter_vehicles`, `estimate_on_road_cost`, `estimate_installment` (2026-11-17); ngày tra lấy từ `ToolContext.as_of` (hôm nay) | LLM không biết ngày hiện tại nên tự điền ngày cũ (vd. `2025-02-14`), tool tra giá tại ngày đó và trả `no_data` (trace `a53d56f5`) |
| Bỏ chặn tool bảng (`get_vehicle_info`, `estimate_on_road_cost`, `estimate_installment`) chỉ nhận mẫu người dùng nêu (2026-11-18); chỉ giữ tự điền `model` khi người dùng nêu đúng một mẫu. `search_docs` vẫn giới hạn theo mẫu người dùng nêu | Chặn kế thừa từ `search_docs` (chống lẫn đoạn văn giữa các xe), nhưng tool bảng truy vấn đúng theo `model` nên không lẫn. Chặn làm hỏng tư vấn chọn xe: 8 lần `get_vehicle_info` bị từ chối khi tra xe `filter_vehicles` vừa gợi ý (run W03 `20261118T031844Z`) |
| LLM viết JSON `final_answer` vào text thay vì gọi tool: loop nhận như `final_answer` (bỏ khối ```json nếu có) (2026-11-18) | Trước đây text được đọc theo tiền tố `CLARIFY:`/`ABSTAIN:`, nên câu hỏi lại thành answer không citation rồi thành abstain "không đủ bằng chứng" (run W03 purchase-07, flow-03) |
| `match_version` khớp theo từ khi không khớp nguyên tên ("Eco", "Plus", "1 cầu"); nhiều bản cùng khớp thì vẫn `need_info` | Tên phiên bản trong DB là tên đầy đủ ("VinFast VF 6 Eco"), nên "Eco"/"Plus" luôn bị hỏi lại (flow-02 hỏi lại cùng câu "Giá VF 9 Plus?") |
| Kiểm tra con số: hiểu "nghìn/ngàn/củ/tr"; tính số trong tiêu đề nguồn bảng; bỏ qua số trong tên xe ("VF 3"), số 0 và 1, số đếm ≤ 12 đi với màu/phiên bản/cầu/lần… Không bỏ qua "năm", "chỗ" | 5/7 lần báo trong run W03 là báo nhầm và lượt sửa làm mất thông tin đúng. Thời hạn bảo hành và số chỗ vẫn phải đối chiếu |
| `policy()`: câu nhắc hãng khác mà vẫn có xe VinFast thì không chặn, thêm chỉ dẫn chỉ trả lời phần VinFast; chỉ có hãng khác thì vẫn `outside`. Thêm kia, byd, ford, mitsubishi, suzuki, wuling | explore-03 "VF 5 so với Kia Morning…" bị chặn cả câu |
| Ngày hôm nay vào system prompt (`{today}`), lấy từ `ToolContext.as_of`; `as_of` mặc định theo giờ Việt Nam (`today_vn()`, dùng chung với trang admin xe). Bỏ `SearchDocsInput.as_of` (không được dùng) | LLM không biết ngày hiện tại; server chạy UTC thì 0h–7h sáng giờ Việt Nam vẫn là hôm qua |
