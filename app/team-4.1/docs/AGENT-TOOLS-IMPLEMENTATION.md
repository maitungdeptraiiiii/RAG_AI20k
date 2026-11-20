# Triển khai agent và 9 tool

Ngày: 2026-11-09. Nhánh: `feat/team-4.1/w02-agents-tools`, phát triển từ `182e2d0`.

Đã có backend, agent loop, migration, API và phần giao diện liên hệ cho cả chín tool.
Đường `/chat` thật sử dụng tool calling. Dữ liệu sản xuất được đọc từ snapshot đã phát hành;
không dùng giá, chính sách hay phí giả để lấp chỗ thiếu. Chưa chạy migration hoặc nạp bảng
nghiệp vụ vào database đang sử dụng của team trong lần triển khai này.

[Kiến trúc đích](ARCHITECTURE.md) · [Đặc tả](design/AGENT-TOOLS.md) ·
[Đề xuất ban đầu](design/TOOL-CATALOG-AND-DATABASE.md)

## 1. Những phần đã triển khai

| Tool | Hành vi thực tế | Dữ liệu cần có |
|---|---|---|
| `search_docs` | Tìm BM25/dense/hybrid, giao bộ lọc với phạm vi request, trả nguyên văn chunk và nguồn | Tài liệu/chunk đã đăng ký trong snapshot; dense cần vector đúng model |
| `list_vehicles` | Danh mục, nhóm, alias, phiên bản và coverage dữ liệu; chưa có snapshot thì coverage là `null` | YAML catalog; bảng đã duyệt để biết coverage |
| `get_vehicle_info` | Resolve mẫu/phiên bản; spec cấp mẫu hoặc phiên bản; phân biệt variant/test cycle; giá theo loại ngày và điều kiện | `vehicle_versions`, `specs`, `prices` |
| `estimate_on_road_cost` | Giá và từng khoản phí; Decimal, làm tròn VND; thiếu phí trả `complete=false` | Giá đã duyệt; phí từ văn bản nhà nước |
| `check_warranty` | Chọn sổ tại ngày mua; tính hạn theo tháng lịch/km, ngày kích hoạt khi cần; trả loại trừ | Quy tắc và loại trừ có nguồn |
| `maintenance_schedule` | Tra đúng các cặp mốc km/tháng trong bảng; đến hạn, mốc tiếp theo, thiếu chiều dữ liệu | Các hạng mục/mốc đã duyệt |
| `find_location` | Loại điểm/loại xe; Hà Nội hoặc TP.HCM theo địa chỉ; gần tọa độ theo khoảng cách cầu | Bảng `locations` từ pipeline locator hiện có |
| `document_versions` | Lịch sử phiên bản/hiệu lực theo family hoặc lịch sử giá theo version key | Family và thời gian được người nhập đối chiếu |
| `draft_request` | Tạo nháp lái thử/bảo hành; bảo hành cần kết quả kiểm tra cùng request; chống tạo trùng | Review backend, yêu cầu rõ ràng từ người dùng |

Không có tool `compare_specs`: agent gọi `get_vehicle_info` cho từng xe với cùng thuộc tính.
Các call tra thông tin nhiều xe có thể chạy song song; tool ghi chạy tuần tự.

## 2. Cấu trúc code hiện tại

```text
src/
├── domain/
│   ├── structured.py                 Model bảng đã duyệt, ReviewedBundle, ToolDataset
│   ├── tools.py                      ToolResult, ToolSource, ToolError, ToolContext
│   ├── agent.py                      ToolCall, AgentTurn, HistoryMessage, AgentAnswer
│   └── citations.py                  Citation nhận thêm ref/kind/locator
├── tools/
│   ├── registry.py                   Allowlist, schema, validation, dispatch, guard
│   ├── inputs.py                     Input Pydantic cho 9 tool
│   ├── runtime.py                    Composition dùng chung API/CLI; pin snapshot
│   ├── catalog.py                    Đọc/kiểm tra/hash catalog; resolve alias
│   ├── common.py                     Chọn family hiện hành, scope và nguồn
│   ├── search_docs.py
│   ├── vehicle_info.py               list_vehicles + get_vehicle_info + chọn giá
│   ├── ownership.py                  Bảo hành, bảo dưỡng, chi phí
│   ├── locations.py
│   ├── versions.py
│   └── draft_request.py
├── agent/
│   ├── loop.py                       Tool calling, budget, thực thi, final, trace
│   ├── evidence.py                   Marker chung, kiểm tra citation/số liệu
│   └── policy.py                     Phạm vi, an toàn, injection trong câu hỏi
├── review/service.py                 Contact, trạng thái, revision, audit, publish/rollback
├── storage/
│   ├── tool_models.py                14 bảng mới trên cùng PostgreSQL
│   └── repositories/tool_data.py     Import, snapshot, đọc dataset, locator, trace
├── core/privacy.py                   Mask email, điện thoại, VIN, biển số, CCCD
└── api/routes/tools.py               Tool trực tiếp + contact + Admin review/snapshot/trace

scripts/ingest_tool_data.py            Nhập bundle đã duyệt, đăng ký manifest, tạo snapshot
scripts/run_tool.py                    Gọi tool trực tiếp, không gọi LLM sinh câu trả lời
configs/prompts/agent.v1.md            Prompt cho vòng lặp agent
migrations/versions/0006_agent_tools.py
ui/                                  Chat có history, nguồn locator/bảng và form liên hệ
tests/unit/test_tools.py              Nghiệp vụ trên dữ liệu giả lập
tests/unit/test_agent_tools.py        Vòng lặp LLM theo kịch bản, budget, quyền, evidence
tests/integration/test_agent_tools_postgres.py
```

Gộp ba phép tính trong `ownership.py` và gộp truy vấn vào `tool_data.py` để giữ các phần
cùng dùng chung dữ liệu ở gần nhau. Không thêm framework agent, microservice hoặc dependency.

## 3. Workflow hỏi đáp

```mermaid
flowchart TD
    U[UI gửi câu hỏi, session_id, request_id, history] --> API[POST /api/v1/chat]
    API --> CTX[ToolRuntime: đọc catalog và pin active snapshot]
    CTX --> P[Mask PII và pre-policy]
    P --> L[LLM nhận prompt và schema được phép]
    L -->|tool_calls| R[Registry: validate, guard, kiểm tra budget]
    R --> T[Tool đọc dataset / retriever / locator hoặc tạo nháp]
    T --> E[ToolResult và marker nguồn chung]
    E --> L
    L -->|final| C[Kiểm tra nguồn, số liệu, xung đột]
    C --> TR[Lưu trace đã mask]
    TR --> OUT[Answer / clarify / abstain và form liên hệ nếu có]
```

1. `routes/chat.py` gọi `svc.chat.answer(req)`. `ToolRuntime` dựng context cho request,
   đọc bản active trong transaction `REPEATABLE READ`, rồi giữ nguyên tập đó suốt vòng lặp.
2. LLM nhận tối đa sáu message lịch sử đã mask và schema sinh từ input Pydantic.
   Các message lịch sử không phải bằng chứng và không cấp quyền ghi.
3. Tool chỉ trả dữ liệu và nguồn. `search_docs` không gọi generation hay indexer.
   BM25 dựng từ chunk được đóng băng trong snapshot. Dense chỉ embed câu hỏi; vector chunk
   phải chuẩn bị sẵn. Sai model, thiếu vector hoặc snapshot chỉ có BM25 đều báo lỗi rõ ràng.
4. Tool trả `ok | need_info | no_data | conflict`; lỗi là
   `invalid_input | not_permitted | timeout | internal`. Input thừa field hoặc sai đơn vị/ngày
   không được thực thi. Bộ lọc tool không mở rộng tập tài liệu của request.
5. Mỗi nguồn có `ref`, `kind`, URI, locator và quote. Marker `[n]` được cấp một lần và dùng
   chung qua các tool. Nguồn bảng có `doc_id`; locator/catalog/request không cần ID tài liệu giả.
6. Post-check bỏ marker không tồn tại, bỏ phát biểu thiếu citation hoặc có số không được
   tool/nguồn hỗ trợ, và yêu cầu công khai xung đột. Chỉ có mô tả hình AI sinh thì abstain.
   Đây là kiểm tra cấu trúc và số liệu, chưa chứng minh mọi diễn giải ngữ nghĩa của LLM đều đúng.
7. Lưu trace có model, token, chi phí khi cấu hình đơn giá, tool/args/result tóm tắt,
   snapshot/catalog hash và lý do dừng. Token liên hệ và contact không nằm trong trace LLM.

Giới hạn mặc định: 6 lượt LLM, 8 tool call, cùng call tối đa 2 lần, 10 giây/tool,
45 giây/request, 24.000 token và 1.500 token đầu ra/lượt. Trước khi gọi LLM, code kiểm tra
ngân sách cho prompt và đầu ra tiếp theo; phép ước lượng prompt theo byte UTF-8 khá bảo thủ.
Nếu bật `max_cost_usd`, phải cấu hình cả hai đơn giá trong `agent` theo model đang dùng.
Chi phí này tính các lượt LLM trong agent; chưa cộng embedding/VLM trong pipeline khác.
Timeout SDK/SQL và kiểm tra deadline cùng giới hạn công việc; không dùng cơ chế kill tiến trình.

## 4. Quy tắc nghiệp vụ cần hiểu khi tích hợp

- **Giá:** mỗi dòng có `valid_from/to`, `date_basis`, `condition`, `choice_group` và nguồn.
  `date_context` tách ngày cọc, hóa đơn, booking và mua. Thiếu đúng loại ngày thì hỏi lại.
  Giữ lịch sử dòng giá để tra chính sách cũ theo ngày cọc. Nhiều mức cùng điều kiện là conflict;
  nhiều lựa chọn hợp lệ cần `policy_choice_ref` khi tính chi phí. Không tự lấy giá thấp nhất.
- **Thông số:** cấp phiên bản override cấp mẫu chỉ trên đúng thuộc tính/variant/test cycle.
  Khác chu trình đo được giữ riêng. Số từ hình chỉ được nhập vào bảng sau khi người nhập đối chiếu.
- **Bảo hành:** chọn family tại ngày mua, tính theo ngày kỷ niệm/tháng lịch và giới hạn km.
  Trả `within_limits` cùng điều khoản; đây không phải quyết định chấp thuận bảo hành của hãng.
- **Bảo dưỡng:** chỉ dùng các mốc được nhập; không suy chu kỳ ngoài bảng hoặc biết xe đã làm gì.
  Thiếu km hoặc tháng được đánh dấu kết quả một phần.
- **Lăn bánh:** năm nhóm phí là trước bạ, biển số, đường bộ một năm, TNDS một năm và đăng kiểm.
  `not_included` liệt kê khoản chưa có quy tắc phù hợp. `total_vnd` là tổng phần biết,
  chỉ `complete=true` khi đủ năm nhóm và giá đã xác nhận gồm VAT. Nếu VAT chưa rõ hoặc
  chưa gồm, `not_included` có thêm `vat`. Điều kiện phí chưa được xác minh không tự áp dụng.
- **Địa điểm:** dùng mã loại từ `LOCATION_GROUPS`; thành phố khớp chữ trong địa chỉ nguồn.
  `near_address` chỉ lọc chuỗi, không geocode. Khoảng cách là đường chim bay, không phải quãng đường lái xe.
  Locator đọc bảng hiện tại, chưa đóng băng cùng snapshot tài liệu; mỗi kết quả có hash và ngày thu thập.
- **Lịch sử:** trả phiên bản, mốc thời gian và dòng giá; chưa tự sinh diff nội dung toàn bộ các sổ.
  Ngày hiệu lực không rõ vẫn là `null`; chọn nguồn theo ngày thu thập khi thiếu hiệu lực có cảnh báo.

## 5. Database và vòng đời dữ liệu

Migration mới `0006_agent_tools`, sau `locations_v1`; các migration cũ được giữ nguyên.

| Nhóm | Bảng | Vai trò |
|---|---|---|
| Batch | `fact_batches` | Bundle gốc, checksum nguồn, người duyệt, metadata nguồn đã đóng băng, revision |
| Tra cứu | `vehicle_versions`, `prices`, `specs` | Phiên bản và dữ liệu có kiểu, truy nguồn từng dòng |
| Sở hữu | `warranty_rules`, `warranty_exclusions`, `maintenance_items`, `fee_rules` | Quy tắc đầu vào của phép tính |
| Phát hành | `snapshots`, `snapshot_documents` | Chọn batch theo từng doc; pin catalog, config, model và payload chunk |
| Yêu cầu | `review_items`, `review_revisions` | Trạng thái, contact riêng, khóa phiên bản, nội dung từng revision |
| Theo dõi | `audit_log`, `traces` | Nhật ký thay đổi quản trị và từng lượt hỏi đáp |

Không tạo bảng `vehicles`: YAML hiện có tiếp tục là nguồn catalog. Không tạo `fixed_fees`.
`locations`, `documents`, `chunks`, `chunk_embeddings` tiếp tục dùng bảng hiện có.

```mermaid
flowchart LR
    S[Nguồn hãng / văn bản nhà nước] --> I[Ingestion hiện có: Document và Chunk]
    I --> B[ReviewedBundle: đối chiếu thủ công từng dòng và checksum]
    B --> V[Validate kiểu, ngày, nguồn và model/version]
    V --> F[Batch và bảng typed: append theo batch]
    I --> X[Build vector index khi dùng dense/hybrid]
    F --> C[Candidate snapshot]
    X --> A[Admin activate: kiểm tra vector và nguồn]
    C --> A
    A --> Q[Active snapshot dùng cho request mới]
    Q --> RB[Rollback bằng activate snapshot cũ + audit]
```

Bundle giống nhau có cùng batch ID, import lại không nhân bản. Bundle thay đổi tạo batch mới;
snapshot cũ vẫn trỏ batch/chunk/catalog cũ. Mỗi doc đóng góp batch mới nhất cho candidate.
Publication có khóa transaction và unique index để chỉ có một snapshot active.
Vector giữ theo `(chunk_id, embedding_model)` ở bảng hiện có; không sao chép vector vào mỗi
snapshot. Vì vậy cần giữ chunk/vector cũ để dense hoạt động khi rollback.

Nguồn bảng xe phải là HTTPS của `vinfastauto.com` hoặc subdomain; phí phải từ `.gov.vn`.
Hostname giả dạng và checksum khác bị chặn. Đây là kiểm tra nguồn đã ingest và xác nhận của
người duyệt, không phải thuật toán tự xác minh nội dung của mọi dòng trong PDF.
Synthetic chỉ import với cờ riêng để kiểm thử, không activate cho người dùng.

## 6. Workflow tạo và duyệt yêu cầu

```text
Người dùng yêu cầu rõ ràng
  → draft_request (bảo hành: phải check_warranty trong cùng request)
  → review_items:draft + review_revisions:1 + audit
  → API trả contact_form token một lần; LLM chỉ thấy mã nháp
  → UI gửi họ tên/điện thoại tới endpoint contact riêng
  → Admin đọc bản nháp và submit: in_review
  → Admin approve / reject / edit / cancel
```

- Key chống trùng: `(session_id, request_id, kind)`, xử lý đồng thời bằng advisory lock.
  Retry cùng payload trả cùng mã; khác payload trả conflict. Tối đa một nháp/request.
- Token chỉ lưu SHA-256 trong DB, dùng một lần để bổ sung contact. UI bỏ token sau khi lưu.
  Token được trả ở lần tạo đầu tiên; mất response đầu tiên hiện cần nhân viên hỗ trợ liên hệ.
- Admin gửi `version` hiện tại khi đổi trạng thái; dữ liệu đã thay đổi trả HTTP 409.
- Edit tạo revision mới; sửa bản approved đưa về `in_review`. Reject cần lý do.
- Chấp thuận là trạng thái nội bộ; không có hành động gửi tới hãng hoặc lịch lái thử bên ngoài.

## 7. Các endpoint

Tất cả dưới `/api/v1`.

| Method/path | Mục đích | Quyền |
|---|---|---|
| `POST /chat` | Agent loop | Người dùng |
| `GET /tools` | Xem chín schema | Người dùng |
| `POST /tools/{name}` | Gọi tool trực tiếp để tích hợp/kiểm tra; tạo trace | Người dùng, vẫn áp guard ghi |
| `POST /reviews/{id}/contact` | Bổ sung contact riêng | `X-Contact-Token` một lần |
| `GET /reviews/{id}` | Xem yêu cầu, revision và contact | Admin |
| `POST /reviews/{id}/actions` | submit/approve/reject/cancel/edit | Admin |
| `POST /snapshots/{id}/activate` | Phát hành hoặc rollback, cần lý do | Admin |
| `GET /traces/{id}` | Xem trace đã mask | Admin |

Admin key cấu hình bằng `ADMIN_API_KEYS=actor1=secret1,actor2=secret2`, gửi header `X-API-Key`.
Không cấu hình key thì các route Admin từ chối truy cập. Key không được gửi cho LLM.

`ChatRequest` thêm `session_id`, `request_id`, `history`; client cũ bỏ qua các field này vẫn gọi được.
`ChatResponse` thêm `snapshot_id`, `stop_reason`, `steps`, `warnings`, `actions`.
Citation mới có `kind/ref/locator`; `doc_id/chunk_id` có thể null đối với nguồn không phải chunk.
`actions` chứa token chỉ dành cho UI; client không gửi lại trường này trong history hoặc log.

## 8. Chạy trên máy phát triển

Từ `app/team-4.1`, dùng môi trường Python đã cài dependencies của app.

```bash
# Đọc .env, tạo các bảng mới trong DATABASE_URL đã chọn.
python -m alembic upgrade head

# Xem schema của cả chín tool; không cần DB/provider.
python -m scripts.run_tool --list

# Ingest nguồn bằng CLI hiện có trước, rồi đăng ký các tài liệu đã kiểm tra.
python -m scripts.ingest --manifest ../../data/team-4.1/manifest/manuals.yaml
python -m scripts.ingest_tool_data \
  --manifest ../../data/team-4.1/manifest/manuals.yaml --reviewed-by ten-nguoi-duyet

# Nhập bảng thực đã được đối chiếu với tài liệu trong DB.
python -m scripts.ingest_tool_data --bundle /duong-dan/reviewed.yaml \
  --reviewed-by ten-nguoi-duyet

# Dùng BM25 khi chưa chuẩn bị vector. Đổi sang bản có vector bằng cách bỏ --bm25-only.
# Trước khi phát hành bản có vector: chạy python -m scripts.build_index.
python -m scripts.ingest_tool_data --snapshot --bm25-only --activate \
  --reviewed-by ten-nguoi-duyet --reason 'Da doi chieu nguon va du lieu'

python -m scripts.run_tool list_vehicles --args '{"group":"SUV"}'
python -m scripts.run_tool get_vehicle_info \
  --args '{"model":"VF 9","attributes":["range_km"]}'
python -m scripts.run_tool search_docs --method bm25 \
  --args '{"query":"kiem tra lop xe","model":"VF 9"}'

uvicorn src.api.main:app --reload
streamlit run ui/app.py
```

Đường dẫn manifest là ví dụ cho nhóm manual; dùng đúng manifest đã ingest của nhóm mình.
`--manifest` chỉ đăng ký nguồn để tìm tài liệu, không trích bảng số liệu và không thay batch
nghiệp vụ đã có. Nếu cần nhóm các phiên bản theo family hoặc hiệu lực khác nhau, nhập bundle
với family/ngày đã kiểm tra thay cho việc đoán từ tên file.

Mẫu khung `reviewed.yaml` để đăng ký nguồn (điền checksum/doc thật; chưa có dòng nghiệp vụ):

```yaml
doc_id: thay-bang-doc-id-da-ingest
checksum_sha256: thay-bang-64-ky-tu-hex-cua-tai-lieu
doc_family: family-do-nguoi-duyet-xac-dinh
source_tier: official
reviewed_by: ten-nguoi-duyet
extractor_version: manual-review-v1
valid_from: null
validity_review_status: reviewed
vehicle_versions: []
prices: []
specs: []
warranty_rules: []
warranty_exclusions: []
maintenance_items: []
fee_rules: []
```

Model trường của từng dòng nằm trong `src/domain/structured.py`. Mọi dòng cần
`source_locator`, `source_quote`, `from_image`; không nhập một số khi chưa đối chiếu nguồn.
Người có quyền chạy CLI là người nhập/duyệt bundle. Chưa có UI hiệu chỉnh bảng hoặc extractor
tự động chuyển mọi PDF sang các quy tắc nghiệp vụ này.

API ingestion cũng được sửa để dùng cùng `make_chunker/build_ingestion` với CLI.
Retry upload sau lỗi embedding vẫn chạy phần index còn thiếu dù document đã được lưu;
upload không tự trở thành nguồn chính thức của active snapshot tool.

## 9. Kiểm chứng và phần còn cần dữ liệu thực

Kết quả tại ngày triển khai: **Ruff toàn app đạt, 486 unit test đạt, 40 integration test đạt**.
Sau khi bổ sung guard phân biệt hỏi cách đăng ký và yêu cầu tạo nháp, chạy lại riêng
43 test nghiệp vụ/agent cũng đạt. Form liên hệ được kiểm chứng bằng Streamlit AppTest.
Database tạm được dọn sau kiểm thử; không chạy migration trên database đang dùng của team.

```bash
ruff check .
python -m pytest tests/unit -q
# TEST_DATABASE_URL trỏ database PostgreSQL + pgvector dành riêng cho kiểm thử.
OPENROUTER_API_KEY= LLM_API_KEY= python -m pytest tests/integration -q \
  --ignore=tests/integration/test_openrouter_embedder.py
```

- Ruff toàn app; unit test toàn app; integration test trên PostgreSQL 16 + pgvector tạm,
  mỗi test tạo schema riêng rồi dọn lại.
- Kiểm tra chín tool, schema/input, alias/scope, giá theo ngày cọc/hóa đơn, conflict/lựa chọn,
  tháng lịch/năm nhuận, mốc bảo dưỡng, Decimal, khoản phí còn thiếu và nguồn locator.
- Kiểm tra migration down/up, import lặp, snapshot bất biến, rollback, thiếu vector,
  nguồn synthetic, constraint DB, write guard, concurrent idempotency, contact một lần,
  optimistic locking, revision/audit và API gọi agent thật với LLM theo kịch bản.
- Không gọi LLM/embedding trả phí trong các kiểm thử mới. Kiểm thử provider trực tiếp cần
  khóa riêng và không nằm trong kết quả kiểm thử offline này.

Để sử dụng số liệu thực, team cần đối chiếu và nhập versions/specs/prices, sổ bảo hành,
bảng bảo dưỡng và văn bản phí; sau đó build index và activate snapshot. Thiếu phần nào,
tool trả thiếu dữ liệu hoặc tổng phần biết. Source watch, dashboard Admin, tự động trích bảng,
diff nội dung chính sách và đánh giá end-to-end trên corpus thật vẫn là các hạng mục riêng
trong kiến trúc đích, chưa được coi là đã hoàn thành cùng bộ tool này.
