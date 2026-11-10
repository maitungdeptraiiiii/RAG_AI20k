# Danh mục tool, cấu trúc và database đề xuất

**Status:** Proposed · 2026-11-09 · Đối chiếu code `182e2d0`.

**Đã triển khai tiếp từ đề xuất này:** đủ chín tool, migration `0006_agent_tools`, review và snapshot.
[Báo cáo implementation](../AGENT-TOOLS-IMPLEMENTATION.md) là tài liệu hiện trạng của nhánh
`feat/team-4.1/w02-agents-tools`; phần dưới giữ lại phân tích/thiết kế ban đầu để đối chiếu.

[Đặc tả tool](AGENT-TOOLS.md) · [Kế hoạch tích hợp](TOOL-INTEGRATION-PLAN.md) · [Mô hình dữ liệu đích](DATA-MODEL.md) · [ADR nguồn](../adr/0004-structured-tables-official-only.md) · [ADR hiệu lực](../adr/0005-versioning-and-validity.md)

Tài liệu này là đề xuất để review, không phải migration hoặc code đã triển khai. Giữ hướng chín tool trong đặc tả; các bổ sung về date_context, evidence, batch trích xuất và snapshot bên dưới cần thống nhất với owner data/agent/API trước khi code. Không sửa migration đã merge và không tạo bảng khi chưa có extractor/caller thật.

## 1. Bộ tool cần thiết và thứ tự triển khai

| Tool | Giá trị / ưu điểm | Nhược điểm / giới hạn | Ưu tiên |
|---|---|---|---|
| `search_docs` | Dùng lại BM25/dense/hybrid; bằng chứng trang/mục; phủ câu hỏi hướng dẫn và chính sách | Có hit chưa chắc có đáp án; không thay cho phép tính; dễ lẫn phiên bản nếu chưa có temporal filter | P0, làm trước |
| `list_vehicles` | Đưa lựa chọn rõ ràng, giảm tên xe do LLM tự đoán; YAML hiện có 19 mẫu | Danh mục không chứng minh đang bán; đầy đủ version/coverage cần bảng khác | P0, phần danh mục |
| `find_location` | Trả địa chỉ/liên hệ, lọc loại điểm; có bảng locations | Không có dữ liệu live; thành phố và nguồn citation chưa đồng nhất với thiết kế; chưa có lịch sử | P1 |
| `get_vehicle_info` | Một hợp đồng tra một xe/phiên bản; tái dùng để so sánh nhiều xe, giữ nguồn từng thuộc tính | Cần resolve version, extract bảng, chuẩn đơn vị; nhiều xe tốn nhiều call; dữ liệu khác test_cycle không so trực tiếp | P1 khi bảng sẵn sàng |
| `check_warranty` | Code kiểm tra giới hạn theo sổ tại ngày mua/kích hoạt, có điều khoản | Còn trong giới hạn không bảo đảm được chấp thuận; loại trừ có thể cần nhân viên xác nhận | P2 |
| `maintenance_schedule` | Lấy mốc và hạng mục từ bảng thật; không để LLM suy ra chu kỳ | Thiếu km hoặc số tháng có thể thiếu điều kiện đến trước; không biết lịch sử bảo dưỡng; không ngoại suy ngoài bảng | P2 |
| `estimate_on_road_cost` | Breakdown, tính toán chính xác và dễ test | Cần giá đúng điều kiện, tỉnh/loại xe, nguồn phí; chưa đủ phí thì chỉ là kết quả một phần | P2, phụ thuộc nguồn |
| `document_versions` | Giải thích thay đổi và lịch sử giá/chính sách, hỗ trợ audit | Cần version/family/hiệu lực và retention thực; không lấy ngày crawl thay ngày hiệu lực | P2 khi versioning có code |
| `draft_request` | Tạo nháp có bằng chứng vào luồng nhân viên duyệt | Tool ghi: quyền, PII, idempotency, revision và audit; không có review backend thì chưa đăng ký | P3 |

P1/P2 có thể đổi thứ tự theo backend sẵn sàng. Registry chỉ quảng bá capability thật; không đăng ký stub hoặc tool trả fixture trong môi trường sử dụng.

Không thêm `compare_specs`: gọi `get_vehicle_info` cho từng phiên bản với cùng attributes và context. Không expose `execute_sql`, scraper, approve/publish, activate_snapshot hoặc gọi API ngoài tùy ý thành tool của agent người dùng. Những thao tác quản trị đi qua service/route Admin.

## 2. Các lựa chọn kiến trúc

| Quyết định | Đề xuất | Ưu / đánh đổi |
|---|---|---|
| RAG hay tool SQL cho số liệu | RAG tìm văn bản; tool bảng lấy số liệu và tính | Giữ giải thích tự nhiên và phép tính kiểm chứng được; phải duy trì extractor bảng |
| Tool một xe hay tool so sánh riêng | Giữ get_vehicle_info cho một xe | Ít logic trùng, dùng được cho tra cứu đơn; nhiều xe tốn nhiều call và cần ghép nguồn |
| Một tool tổng hợp lớn hay các tool nghiệp vụ | Chín tool theo mục đích; helper resolve/chọn giá dùng chung | Trace rõ và test từng nghiệp vụ; cần input/schema rõ để agent chọn đúng |
| Catalog YAML hay thêm bảng vehicles | YAML hiện tại là nguồn duy nhất ở giai đoạn đầu | Không thêm migration/sync hai chiều; chỉ chuyển sang DB khi có luồng Admin sửa danh mục thật |
| Cột có kiểu hay một JSONB chứa mọi số liệu | Giá/phí/bảo hành/mốc dùng cột có kiểu; JSONB cho payload linh hoạt | Truy vấn/constraint tốt hơn; thêm thuộc tính phải có quy ước, tránh generic JSON không kiểm soát |
| Tiện ích tính toán có gọi LLM không | Không; code tính, repository đọc | Tất định, test offline; chi phí nằm ở agent/retrieval chứ không trong phép tính |

## 3. Ranh giới module

```text
src/
├── domain/
│   ├── tools.py              ToolResult, ToolSource, ToolError
│   ├── structured.py         Model dòng nghiệp vụ, thêm khi extractor dùng
│   └── ports.py              Tool.run và interface đang có caller
├── tools/
│   ├── registry.py           Allowlist, schema từ input model, validate, dispatch
│   ├── search_docs.py
│   ├── list_vehicles.py
│   ├── vehicle_info.py
│   ├── locations.py
│   ├── warranty.py
│   ├── maintenance.py
│   ├── on_road_cost.py
│   ├── versions.py
│   └── draft_request.py
├── storage/repositories/
│   ├── documents.py          Hiện có
│   ├── locations.py          Thêm query đọc có tham số
│   ├── vehicle_info.py       Queries cho danh mục phiên bản/specs/prices
│   ├── warranty.py
│   ├── maintenance.py
│   └── current.py            Chọn dữ liệu theo snapshot và hiệu lực
├── agent/
│   ├── loop.py               LLM turn, thực thi call và final
│   ├── evidence.py           Cấp marker nguồn chung cho request
│   ├── policy.py             Quyền/phạm vi, guard tool ghi
│   └── budget.py             Deadline, lượt gọi, token, chi phí
└── review/                   Service ghi nháp, duyệt và audit
```

Đây là bản đồ trách nhiệm, không phải scaffold cần tạo ngay. Helper resolve tên/phiên bản và chọn giá có một implementation dùng chung khi nhiều tool cần; không copy logic vào từng tool, cũng không cần framework/plugin loader động.

Luồng đọc: `/chat → agent → registry → tool → retriever/repository → ToolResult → agent final`.

Luồng dữ liệu: `collector → ingestion/extractor → validate/review → DB/index → snapshot`. Không gắn tool hỏi đáp vào `IngestionPipeline.ingest()`.

## 4. Hợp đồng chung

### Input và context

- Input Pydantic có extra=forbid, giới hạn list/top_k, đơn vị và ngày rõ ràng; JSON schema sinh từ model này.
- Context do server dựng: trace_id, tập dữ liệu/snapshot, catalog hash, deadline và quyền. Không nhận Admin key, quyền ghi hay snapshot tùy ý từ LLM.
- Tool call chỉ được thu hẹp filter của request. Tool không sinh SQL tùy ý; repository dùng query có tham số.
- Không gọi indexer từ search_docs. Sau ADR 0003, vector phải được chuẩn bị trước; dense vẫn embed câu hỏi khi search.

### Output

Giữ `status = ok | need_info | no_data | conflict`, `result`, `sources`, `missing_fields`, `warnings`. Mỗi tool có payload có kiểu trước khi serialize vào result. Các lỗi invalid_input/not_permitted/timeout/internal không bị đổi thành no_data.

Conflict là mâu thuẫn cùng khóa và cùng điều kiện/hiệu lực. Trả đủ giá trị/nguồn, không tự chọn và không đưa vào phép tính phụ thuộc. Nhiều chính sách hợp lệ mà văn bản cho phép chọn là lựa chọn nghiệp vụ, không tự động là conflict.

### Evidence

Đề xuất mở rộng model nguồn có `kind = chunk | table | locator | catalog`, ref ổn định, title, source_uri, locator, quote, retrieved_at và thông tin thời gian thực có. doc_id/chunk_id optional theo kind, được validate ở biên; nguồn table có doc_id, locator/catalog không cần doc_id giả.

- Chunk: ref theo chunk_id, giữ trang/mục và nhãn figure_vlm khi có.
- Dòng bảng: ref theo bảng/row_id/batch, có đoạn nguồn và khoảng hiệu lực.
- Locator hiện tại: ref source/entity/content_hash, URL và ngày ghi nhận; hash không tự tạo lịch sử lưu trữ.
- Catalog: file/path/hash/entry; đây là metadata team quản lý, không dùng làm chứng cứ giá hoặc bảo hành chính thức.

Marker được cấp toàn cục trong request. Cùng nguồn/phiên bản được gộp, không đánh lại [1] ở mỗi tool. Cần mở rộng Citation/renderer hiện tại cùng lúc; không ép nguồn bảng/locator thành RetrievedChunk giả.

## 5. Database: dùng lại trước, mở rộng khi cần

### 5.1 Những phần chưa cần migration

search_docs tái sử dụng documents/chunks/chunk_embeddings; giữ figures/icons đang có, không thêm assets trùng chức năng khi chưa quyết định chuyển đổi.

list_vehicles phần danh mục đọc vehicles.yaml. Không có backend giá/coverage thì phải công bố phần chưa hỗ trợ, không mặc định `has_current_price=false` để người dùng hiểu nhầm đã kiểm tra.

find_location bản đầu đọc locations hiện có và ánh xạ type_codes qua LOCATION_GROUPS. Có thể lọc loại điểm và tọa độ mà chưa đổi schema. Không giả định có cột city/kind/version/doc_id như DDL đích. Lọc thành phố chỉ triển khai khi có cách xác định đã kiểm chứng; chưa cần PostGIS cho một lát cắt truy vấn nhỏ.

### 5.2 Bảng nghiệp vụ khi bắt đầu get_vehicle_info và tính toán

Mỗi dòng nguồn có row_id, doc_id FK, source_locator, source_quote/raw_value phù hợp, from_image; chỉ publish dữ liệu hợp lệ. Giá trị đọc từ ảnh phải qua duyệt trước khi vào tập dữ liệu tính toán. Dòng có cùng khóa nhưng khác giá trị không bị unique constraint ghi đè mất bằng chứng.

| Bảng | Các cột nghiệp vụ chính | Ràng buộc/query |
|---|---|---|
| vehicle_versions | version_key, model, version_name | version_key chuẩn do mapping được duyệt; mỗi tài liệu có thể ghi lại cùng phiên bản |
| prices | version_key, list_price_vnd bigint, vat_included nullable, valid_from, valid_to nullable, date_basis, condition, notes | Giá > 0; valid_to null hoặc >= valid_from; index version_key/valid_from; không unique theo version_key vì có nhiều nguồn/điều kiện |
| specs | model, version_key nullable, attribute, variant nullable, test_cycle nullable, value_num/value_text/value_list, unit, raw_value | Đúng một value_* có dữ liệu; index model/version_key/attribute; không gộp các test_cycle khác nhau |
| warranty_rules | model, component_group, max_months, max_km, limit_logic, clause_ref, clause_text | Ít nhất một giới hạn; giới hạn phù hợp limit_logic; giữ điều khoản nguồn |
| warranty_exclusions | model, component_group nullable, condition_key, clause_ref, clause_text | Nhóm null chỉ khi nguồn áp dụng chung; các loại trừ không tự xác minh được trả cho người xem |
| component_aliases | alias, component_group | Ban đầu reference được team duyệt; nếu cùng alias khác nghĩa theo mẫu phải scope theo model, không tự chọn |
| maintenance_items | model, item, milestone_km, milestone_months, action, raw_value | action inspect/replace/note; cần ít nhất một mốc trừ note; giữ ô bảng và chú thích |
| fee_rules | fee_type, region, vehicle_class, calc, rate/amount_vnd, valid_from/to, condition | rate_of_price có rate, fixed_vnd có amount; có nguồn nhà nước trước migration; không dùng float để tính tiền |

Không tự tạo bảng master vehicles song song YAML. version_key giữa các brochure và thông báo giá phải có mapping được team duyệt; quan hệ giữa các dòng nguồn theo khóa logic này không phải FK tới một dòng tùy ý trong vehicle_versions. Nếu quản lý version/alias bằng DB sau này, chuyển nguồn danh mục sang đó bằng một migration và một đường đọc chính thức.

### 5.3 Tái trích cùng tài liệu và tính bất biến

Đề xuất bổ sung khi có extractor bảng: không ghi đè dòng nguồn cũ chỉ vì đã sửa parser hoặc mapping. doc_id không đổi khi bytes tài liệu không đổi; do đó snapshot chỉ giữ doc_id chưa đủ để tái lập fact đã sửa.

Một cách triển khai cụ thể để review:

- `fact_batches(batch_id PK, doc_id FK, fact_kind, extractor_version, input_digest, quality_status, created_at)`.
- Mọi bảng fact có batch_id FK; batch chỉ chứa dữ liệu của doc_id tương ứng. Bảo đảm cặp doc_id/batch_id nhất quán bằng composite FK hoặc kiểm tra tại write boundary.
- input_digest bao gồm phiên bản mapping và checksum validity đã duyệt; cùng tài liệu nhưng đổi cách diễn giải phải ra batch khác.
- `snapshot_fact_batches(snapshot_id, doc_id, fact_kind, batch_id)` chọn đúng một batch cho mỗi loại fact của mỗi tài liệu; unique(snapshot_id, doc_id, fact_kind).
- Row ID chứa batch/version trích hoặc có khóa tương đương, nên re-extract không đổi dữ liệu mà snapshot cũ tham chiếu.

Ưu: sửa extractor không phá audit/rollback. Nhược: thêm hai bảng, lưu nhiều lần trích và query thêm join. Chỉ thêm khi tool bảng thực sự dùng; search/catalog/locator bản đầu không phụ thuộc cơ chế này. Đây là mở rộng đề xuất so với DATA-MODEL hiện tại, không phải schema đã được chấp thuận.

### 5.4 Snapshot và dữ liệu thời gian

Thiết kế dự kiến: snapshots, snapshot_documents và quan hệ batch ở trên khi cần. Snapshot lưu chunk_config_hash, embedding_model, parent_snapshot_id, trạng thái, kết quả eval; lưu catalog/config hash và giữ được bản catalog/config tương ứng để tái lập.

- Candidate giữ các bản tài liệu cũ còn cần cho lịch sử và thêm bản mới; “hiện hành tại as_of” do query chọn. Không loại bản cũ khỏi mọi tập truy vấn rồi vẫn hứa trả lịch sử trong active snapshot.
- doc_family gom bản sửa cùng văn bản; thông báo giá các tháng là các family riêng theo ADR 0005.
- Giá/phí lọc theo khoảng từng dòng và đúng loại ngày; nguồn không rõ ngày thì giữ cảnh báo, không biến ngày crawl thành bằng chứng áp dụng tại ngày mua.
- Partial unique index trên status=active chỉ bảo đảm tối đa một active; service kích hoạt phải dùng transaction/lock để giữ đúng một bản active sau bootstrap và ghi audit.
- Vector có thể nằm cùng DB cho nhiều snapshot, nhưng truy vấn phải giới hạn đúng membership/config/model. Factory hiện chặn vector thừa cùng config; phải thay bằng cơ chế scope truy vấn và kiểm tra đủ vector khi triển khai nhiều snapshot, không chỉ xóa check lỗi.

### 5.5 Locator: hai mức cam kết

MVP giữ bảng locations upsert hiện tại, kết quả có data_as_of/content_hash và cảnh báo dữ liệu ghi nhận tại thời điểm tải. Chưa cam kết lịch sử hoặc rollback cùng tài liệu.

Khi cần cam kết lịch sử: thêm `location_observations` bất biến theo source/entity/content_hash/lần thu thập, giữ payload/provenance; snapshot tham chiếu observation ID (hoặc batch locator) cụ thể. Không xóa bảng locations ngay; có thể giữ làm projection hiện hành rồi chọn một đường truy vấn chính thức cho tool. Gán city bằng dữ liệu có căn cứ và lưu match_basis/needs_review; phân loại được duyệt phải hết hiệu lực khi nội dung địa điểm thay đổi.

### 5.6 Review và trace khi agent/tool ghi hoạt động

| Bảng | Vai trò |
|---|---|
| review_items | kind, state, current_rev, actor/session, contact tách biệt, optimistic lock, request idempotency |
| review_revisions | Payload/evidence mỗi revision, không ghi đè bản đã duyệt |
| audit_log | Actor, hành động, target, revision, diff, reason; chỉ append |
| traces | Request/snapshot/catalog/prompt/model, bước đã mask, usage, latency, stop_reason |

Idempotency của tạo yêu cầu dùng client_request_id ổn định qua retry, scope theo session/actor và kind; không chỉ dùng trace_id mới sinh mỗi request. Contact không vào prompt/trace/log. Chuyển trạng thái và audit trong cùng transaction; tool chỉ tạo draft, không approve/publish.

## 6. Quy tắc nghiệp vụ phải chốt trước khi code

### Giá và chi phí

Đề xuất input date_context chứa các ngày đã biết: invoice_date, deposit_date, booking_date, purchase_date; as_of vẫn dùng cho thời điểm truy vấn. Nếu một policy phụ thuộc loại ngày chưa có, trả need_info cho đúng trường. Đây là bổ sung so với input chỉ có as_of trong đặc tả hiện tại.

Chọn dòng đúng snapshot/batch, version và khoảng hiệu lực. Chỉ áp quy tắc thay thông báo không có valid_to trong cùng ngữ cảnh chính sách đủ tương đồng; không để giá mới vô tình xóa quyền chọn theo ngày đặt cọc. Ngữ cảnh chưa đủ để quyết định thì nêu các lựa chọn hoặc hỏi lại.

Chỉ trích validity được reviewed và có ngày nguồn hợp lệ; source_date_malformed vẫn phải loại dù gắn reviewed. Quyền lựa chọn được nguồn cho phép khác với mâu thuẫn thật. Không cộng tiền từ giá conflict; thiếu phí thì output có not_included và cờ/diễn đạt kết quả chưa đầy đủ.

### Bảo hành

Chọn đúng sổ tại ngày mua/ngày bắt đầu mà sổ quy định. Tính ngày hết hạn theo lịch và quy tắc nguồn, không chỉ kiểm tra floor(months_used) <= max_months vì có thể cho dư ngày cuối hạn. Test ngày biên, cuối tháng, năm nhuận và giới hạn km. Các loại trừ chưa xác minh phải hiện trong conditions_to_confirm; kết quả trong giới hạn không phải quyết định chấp thuận hồ sơ.

### Bảo dưỡng

Giữ các cặp mốc km/tháng của nguồn và điều kiện nào đến trước. Nếu thiếu một chiều, nói rõ kết quả mới dựa trên chiều đã biết hoặc hỏi thêm khi ảnh hưởng kết luận. Trả mốc vừa chạm để không làm người dùng hiểu nhầm có thể chờ mốc sau; không suy ra xe quá hạn khi không biết đã làm bảo dưỡng chưa. Không tự ngoại suy ngoài bảng hoặc biến note thành chu kỳ.

### Thông số và địa điểm

Khác test_cycle hoặc không biết chu trình thì không xếp hạng quãng đường trực tiếp. Không ghép tên mẫu giống nhau thành cùng phiên bản. Không gọi một showroom là xưởng hoặc dùng trạm xe máy cho ô tô chỉ vì cùng tọa độ. Thông tin giờ mở cửa/trạng thái chỉ nêu những gì nguồn có.

## 7. Lược đồ quan hệ đích

```mermaid
erDiagram
    documents ||--o{ chunks : has
    chunks ||--o{ chunk_embeddings : embedded
    documents ||--o{ fact_batches : extracted
    fact_batches ||--o{ vehicle_versions : produces
    fact_batches ||--o{ prices : produces
    fact_batches ||--o{ specs : produces
    fact_batches ||--o{ warranty_rules : produces
    fact_batches ||--o{ maintenance_items : produces
    fact_batches ||--o{ fee_rules : produces
    snapshots ||--o{ snapshot_documents : includes
    documents ||--o{ snapshot_documents : member
    snapshots ||--o{ snapshot_fact_batches : pins
    fact_batches ||--o{ snapshot_fact_batches : selected
    review_items ||--o{ review_revisions : revisions
    review_items ||..o{ audit_log : audited
    snapshots ||..o{ traces : context
```

Sơ đồ rút gọn: bảng loại trừ, icon/figure và quan sát locator được mô tả riêng ở trên. Quan hệ audit/trace nét đứt là tham chiếu logic, không ngụ ý FK bắt buộc cho mọi loại target.

## 8. Migration và nghiệm thu theo giai đoạn

1. **Tool đọc đầu tiên:** contract + registry + search_docs + agent/citation. Không migration cho catalog; find_location thêm query trước khi quyết định sửa schema.
2. **Tool bảng:** extractor thật → model/fact batch khi cần → vehicle_versions/prices/specs → repository → get_vehicle_info. Kiểm chứng alias/version, giá theo ngày và conflict trên dữ liệu thật trước so sánh.
3. **Bảo hành/bảo dưỡng/phí:** chỉ thêm bảng tương ứng khi có nguồn và extractor; tool không cần chờ tất cả các nhóm còn lại.
4. **Phát hành/lịch sử:** snapshot membership bất biến, batch selection, scope vector, activate/rollback và test replay. Không hứa temporal query khi giai đoạn này chưa xong.
5. **Tool ghi:** review/revision/audit/idempotency và trace persistence; thêm draft_request sau khi guard/contact hoạt động.

Các số migration 0003–0005 đã được dùng. Chọn revision mới sau head thực tế, không ghi đè DDL cũ. Migration dữ liệu cần backfill có căn cứ, không mặc định mọi corpus cũ là official hoặc passed.

Nghiệm thu gồm: đúng schema và status; không vượt filter/quyền; không gọi tool ghi do nội dung nguồn; nguồn xuyên nhiều tool không trùng marker; phép tính đúng và không dùng conflict; so sánh đúng chu trình; ngày biên đúng; retry không tạo trùng; re-extract/rollback không đổi kết quả cũ; missing embedding không làm tool tự indexing. Đây là tiêu chí cho implementation sau này, chưa phải kết quả test của tài liệu.
