# Cập nhật hai nhánh và khả năng tích hợp tool — 2026-11-09

[Kiến trúc](ARCHITECTURE.md) · [Đặc tả tool](design/AGENT-TOOLS.md) · [Kế hoạch tích hợp](design/TOOL-INTEGRATION-PLAN.md)

## 1. Phạm vi và bằng chứng Git

Đánh giá sau fetch origin, so với mốc đã xem trước đó `4e8afbd`. Local `team4.1` đã pull fast-forward tới `182e2d067d06a00be6d11689fd251434b533d691`. Các sửa tài liệu của lần đánh giá này chưa commit; không phải một phần của commit upstream.

| Remote branch | HEAD khi fetch | Khác biệt riêng |
|---|---|---|
| `origin/team4.1` | `182e2d0` | Merge PR #29, ngày 09/11/2026 14:30:18 +07:00 |
| `origin/feat/team-4.1/w02-multi-vehicle-retrieval` | `182e2d0` | Cùng HEAD với team4.1; ahead/behind = 0/0, diff rỗng |

Không có thay đổi riêng để quy cho nhánh multi-vehicle-retrieval tại thời điểm này. Metadata filter và catalog nhiều xe đã có từ trước `4e8afbd`; tên nhánh mới không chứng minh đã có nhận diện xe, tool calling hoặc agent.

Các commit mới của team4.1:

- `bae4ff1` — refactor pgvector-only, bỏ vinfastvn, cập nhật thiết kế.
- `182e2d0` — merge PR #29.

Diff `4e8afbd..182e2d0`: 36 file, 715 dòng thêm, 1.708 dòng xóa.

## 2. Code đã thay đổi

### Một backend vector, load retriever chỉ đọc

- Xóa `InMemoryVectorStore` production, Protocol `VectorStore` và luồng file `.npz`; test dùng `FakeVectorStore`.
- Xóa `--vector-store`, `--embeddings-cache` khỏi CLI liên quan.
- `scripts.build_index` đọc chunk từ snapshot export, chọn bằng `--snapshot-dir`, không còn `--config` và không tự chọn corpus từ DB.
- `load_retrievers` không gọi indexer hay embed chunk; kiểm tra tập chunk có vector của model/config khớp snapshot. Thiếu → hướng dẫn build_index; thừa → hướng dẫn export snapshot.
- `Snapshot.chunk_config_hash()` kiểm tra snapshot chỉ có một chunk config.
- Dense search vẫn gọi embedding cho câu hỏi; “load chỉ đọc” không có nghĩa dense hoàn toàn offline hoặc mọi search không gọi provider.

Luồng CLI: `collect → ingest/export → build_index → ask/run_retrieval`.

### Indexing ở đường upload

`RealIngestService` đã nhận `VectorIndexer`; sau ingest mới, gọi index rồi reload retriever. Đây là thay đổi runtime, không chỉ tài liệu.

API vẫn tự dựng `FixedSizeChunker`/`IngestionPipeline`; CLI dùng `ingestion/wiring.py` để lấy structured parser/chunker và figure theo config. Việc thống nhất hai đường chưa được giải quyết trong PR này.

### Bỏ nguồn phụ

Xóa collector `scripts/scape/vinfastvn.py`, lệnh `scrape vinfastvn`, test và hướng dẫn tương ứng. CLI còn năm nhóm: locators, brochures, manuals, warranty, sales.

Việc xóa collector không xóa raw cache, chunk hoặc vector đã ingest từ nguồn này. Code `Document` hiện chưa có `source_tier`; upload/ingestion chưa có đầy đủ cơ chế thực thi chính sách official-only trong thiết kế. Cần kiểm kê corpus trước demo, không mặc định dữ liệu cũ đã được làm sạch.

## 3. Thiết kế mới, chưa phải code nghiệp vụ

| Thay đổi | Hệ quả cho tool |
|---|---|
| ADR 0003 accepted và có code | Có thể bọc retrieval thành tool đọc, không làm indexing ngầm |
| ADR 0004 official-only | Giá từ thông báo chính thức, specs từ brochure; không dùng vinfastvn kể cả chunk |
| Thêm `conflict` vào ToolResult | Trả đủ giá trị/nguồn mâu thuẫn; không tự chọn hoặc tính tiếp |
| Bỏ `compare_specs`, thêm `list_vehicles` và `get_vehicle_info` | Catalog thiết kế có 9 tool; so sánh gọi info từng phiên bản; mỗi lần tính riêng vào call budget |
| `specs.test_cycle` | Chỉ so sánh trực tiếp quãng đường cùng chu trình; không xếp WLTP và NEDC như cùng thang đo |
| ADR 0005: hiệu lực mức dòng | Giá/phí có `valid_from`, `valid_to`, `date_basis`, `condition`; ngày đặt cọc/ngày mua/ngày hóa đơn không được đánh đồng |
| Thông báo giá tháng khác nhau là family khác nhau | Lịch sử giá truy dòng theo version_key; không gom tất cả tháng thành các bản sửa cùng family |
| Bỏ `fixed_fees`, gộp mọi khoản vào `fee_rules` | Khi chưa có văn bản phí, chỉ có thể trả giá xe và liệt kê đủ khoản chưa gồm |
| Bảo dưỡng theo mốc cặp km/tháng | Không suy ra chu kỳ vô hạn, không tự kết luận quá hạn khi không biết lần bảo dưỡng trước |
| `review.service.activate_snapshot` là điểm kích hoạt duy nhất | Worker chỉ tạo candidate; publish/rollback qua API, có transaction và audit |
| Gate fail vẫn tạo review item | Admin có thể override có lý do; chỉ reject snapshot khi Admin reject |

`max_tool_calls = 8` là giới hạn số lần gọi mỗi câu, không phải số tool trong catalog. So sánh bốn phiên bản dùng bốn call `get_vehicle_info`.

## 4. Đối chiếu dữ liệu nguồn

Đếm trực tiếp file YAML trong repo:

- `vehicles.yaml`: 19 mẫu; CUV 1, SEDAN 1, SUV 11, MINICAR 3, MPV 2, VAN 1.
- `sales_policy_validity_review.yaml`: 30 văn bản, 264 khoảng; 249 `reviewed`, 15 `rejected`.
- Trong 249 khoảng reviewed vẫn có 3 `end_condition = source_date_malformed`; theo ADR 0005 phải loại và xử lý conflict. Không dùng toàn bộ reviewed như tập giá hợp lệ mặc định.
- Trên toàn bộ 264 khoảng: date_basis gồm invoice 87, deposit 23, booking 6, purchase 14, unspecified 134.

Đây là số metadata/catalog, không phải số dòng đã trích vào bảng SQL hoặc số tài liệu đang có trong DB trên máy. PR này không thêm migration cho prices/specs/warranty/maintenance/snapshot.

## 5. Đánh giá khả năng tích hợp

| Tool | Sẵn sàng làm gì | Điều kiện còn thiếu |
|---|---|---|
| `search_docs` | Cao cho adapter đọc, smoke với BM25/hybrid | Tool contract/registry, agent loop, evidence; vector phải được chuẩn bị; temporal filter chưa có |
| `list_vehicles` | Cao cho danh mục 19 mẫu và nhóm | Output đầy đủ về version, current price, data coverage cần bảng nghiệp vụ; phải thống nhất phạm vi output rút gọn |
| `find_location` | Có dữ liệu/model/storage để phát triển | Repository query, city/geo, citation locator, lịch sử chưa gắn snapshot |
| `get_vehicle_info` | Có thiết kế và nguồn chính thức | Chưa có bảng/model/repository/extractor nghiệp vụ; resolve version và conflict |
| `estimate_on_road_cost` | Có thiết kế, chưa có backend tính đầy đủ | Giá có hiệu lực và văn bản phí; không dùng phí từ nguồn đã bỏ |
| `check_warranty` | Có nguồn sổ chính thức | Trích quy tắc/loại trừ, ngày hiệu lực, component alias và repository |
| `maintenance_schedule` | Có nguồn/thiết kế mốc mới | Bảng mốc đúng xe, provenance và repository |
| `document_versions` | Có quyết định version đích | `doc_family`, snapshot active, retention lịch sử, giá theo dòng |
| `draft_request` | Có thiết kế | Review service, guard, contact flow, audit và idempotency |

**Kết luận:** nền retrieval tốt hơn mốc trước, đủ để bắt đầu tool đọc; chưa đủ để gọi trọn bộ tool từ `/chat`. Route chat, LLMClient và citation hiện chưa có hỗ trợ agent/tool mới. Không chấm phần trăm vì mỗi tool có phụ thuộc khác nhau và chưa chạy benchmark agent.

## 6. Rủi ro tích hợp cần kiểm tra tiếp

1. API/CLI dùng khác chunker/config: query có thể không nhìn thấy bộ chunk structured như mong đợi. Thống nhất wiring trước demo qua UI.
2. Rủi ro suy ra từ code, chưa tái hiện trong lượt này: DB commit trước indexing; nếu embedding upload thất bại, retry cùng file có thể trả `duplicate` và bỏ qua index/reload. Cần test phục hồi sau lỗi provider và bảo đảm retry hoàn tất indexing ở đường ghi.
3. PgVectorStore scope theo chunk config, chưa theo snapshot membership: load chặn vector thừa của snapshot khác cùng config. Không coi đây là cơ chế phục vụ nhiều snapshot đồng thời hoặc pin request đầy đủ.
4. Chưa có official-only gate cho corpus cũ, tool calling, evidence chung, persistence trace, bảng nghiệp vụ hoặc `as_of` trong runtime.
5. Tài liệu đích còn dùng `assets`, schema locator khác code và số migration `0003`–`0005` đã được dùng. Retention bản cũ trong candidate vẫn cần thống nhất để truy vấn lịch sử.
6. Schema tool giá cần nhận các loại ngày mà `need_info` hỏi lại; hiện chỉ ghi `as_of`, nên phải thống nhất input cho ngày đặt cọc/hóa đơn trước triển khai.

## 7. Thứ tự làm tiếp

1. Chốt ToolResult bốn trạng thái, evidence không giả doc_id, filter/quyền do server áp đặt.
2. Tích hợp search_docs → agent → citation → chat trên branch riêng; không đặt tool vào ingestion pipeline.
3. Thêm list_vehicles phần danh mục đã thống nhất; find_location khi có query và provenance.
4. Data/storage triển khai extractor + schema + validity/conflict, rồi get_vehicle_info và tool tính toán; review service trước tool ghi.
5. Test multi-tool, multi-vehicle, khác test_cycle, giá nhiều điều kiện, nguồn conflict, lỗi embedding, quyền ghi và deadline.

## 8. Kiểm chứng lượt đánh giá

- Fetch origin và pull team4.1 fast-forward thành công; hai remote branch cùng `182e2d0` khi so sánh.
- Ruff: pass.
- Unit: **438 passed**, 1 cảnh báo deprecation của Starlette/AnyIO; chạy ngoài sandbox vì TestClient từng treo trong sandbox.
- Alembic script head: `locations_v1` (kiểm tra đồ thị migration, không xác nhận DB đang ở head).
- Không chạy DB integration, migration, ingest hoặc gọi LLM/embedding thật trong lượt này. ADR 0003 có ghi kết quả integration upstream; không coi đó là lần chạy lại trên máy này.
- Chỉ sửa tài liệu; giữ nguyên các file local ngoài phạm vi cập nhật. Không commit/push trong lượt này.
