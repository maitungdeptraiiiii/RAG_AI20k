# Đề xuất tích hợp tool vào agent

**Status:** Proposed · Cập nhật 2026-11-09 · Đối chiếu code tại `182e2d0` (thay bản đánh giá `4e8afbd`).

**Đã triển khai tiếp từ đề xuất này:** nhánh `feat/team-4.1/w02-agents-tools`.
Xem [báo cáo code, migration, workflow và cách vận hành](../AGENT-TOOLS-IMPLEMENTATION.md).
Các nhận xét “chưa có” bên dưới mô tả baseline `182e2d0`, không phải hiện trạng của nhánh tool.

[Kiến trúc](../ARCHITECTURE.md) · [Đặc tả tool](AGENT-TOOLS.md) · [Data contract](../DATA-CONTRACT.md) · [Cập nhật hai nhánh](../BRANCH-UPDATE-2026-11-09.md)

Phân tích ưu/nhược điểm từng tool, lựa chọn module và database theo giai đoạn: [TOOL-CATALOG-AND-DATABASE.md](TOOL-CATALOG-AND-DATABASE.md). Các mở rộng schema trong tài liệu đó là đề xuất để review, chưa phải migration đã triển khai.

Đây là đề xuất để chia việc và thống nhất hợp đồng trước khi triển khai. Những tên file, model và phương thức mới dưới đây chưa có trong code. Không tạo sẵn toàn bộ cấu trúc; chỉ thêm phần có caller production trong lát cắt đang triển khai.

## 1. Kết luận và vị trí tích hợp

Có thể phát triển tool ngay, bắt đầu bằng `search_docs`. Bản `182e2d0` thuận lợi hơn: vector chỉ ở pgvector; `load_retrievers()` chỉ đọc, không embed chunk hay ghi DB; thiếu/thừa vector báo lỗi rõ ràng. Dense vẫn gọi embedding cho câu hỏi khi search. Chưa thể nối đủ chín tool vào `/chat` mà chỉ sửa registry: hiện thiếu agent loop, client LLM hỗ trợ tool call, bộ nguồn/citation dùng chung và dữ liệu nghiệp vụ.

Hai remote branch `team4.1` và `feat/team-4.1/w02-multi-vehicle-retrieval` cùng trỏ `182e2d0` tại lần fetch của bản đánh giá này; nhánh retrieval chưa có commit riêng. Không coi tên nhánh là bằng chứng đã có agent/tool hoặc cơ chế nhận diện xe mới.

Tool được gọi khi phục vụ câu hỏi. Không thêm agent vào `IngestionPipeline.ingest()`, vì pipeline đó chịu trách nhiệm file local → parse → chunk → ghi dữ liệu.

```text
Chuẩn bị dữ liệu:
collector → ingestion → PostgreSQL / snapshot → indexing

Hỏi đáp hiện tại:
/chat → retriever.search → generator.generate → Answer

Hỏi đáp đích:
/chat → agent → chọn tool → chạy tool → tích lũy bằng chứng
             ↑                         │
             └─────────────────────────┘
       → final của agent → kiểm tra → Answer + trace
```

Không gọi `answer_question()` bên trong `search_docs`. Tool chỉ trả dữ liệu gốc; agent viết câu trả lời cuối một lần.

## 2. Mức sẵn sàng của chín tool

| Tool | Có thể tái sử dụng | Còn thiếu / phạm vi nên làm |
|---|---|---|
| `search_docs` | `Retriever.search`, `SearchFilter`, metadata của snapshot | Adapter kết quả sang `ToolResult`; nguồn/citation; ràng buộc truy vấn |
| `list_vehicles` | `vehicles.yaml`: 19 mẫu, nhóm, alias | Làm được phần danh mục; phiên bản, `has_current_price`, coverage nghiệp vụ cần bảng thật. Không dùng `false`/rỗng để che việc backend chưa có |
| `find_location` | Bảng `locations`, `Location`, `LOCATION_GROUPS` | Repository truy vấn đọc; chính sách xác định thành phố; nguồn locator không có `doc_id`; lịch sử chưa được snapshot hóa |
| `get_vehicle_info` | Catalog mẫu; brochure và thông báo giá chính thức trong manifest | Chưa có `vehicle_versions`, `prices`, `specs` trong migration/repository; cần resolve alias/version, hiệu lực giá và conflict |
| `estimate_on_road_cost` | Đặc tả phép tính | Chưa có bảng giá/phí; thuế phí chờ văn bản nhà nước. Khi có giá nhưng chưa có phí, chỉ trả giá và đủ năm nhóm khoản chưa gồm |
| `check_warranty` | Manifest đã có sổ bảo hành chính thức | Trích quy tắc, ngày hiệu lực, nhóm linh kiện, loại trừ; chưa có bảng quy tắc |
| `maintenance_schedule` | Đặc tả nghiệp vụ | Lịch có cấu trúc, đơn vị, quy tắc lặp và provenance được xác minh |
| `document_versions` | `Document.version`, `effective_date` | `doc_family`, truy vấn lịch sử, snapshot membership; không dùng thứ tự ngày tải để giả lập lịch sử |
| `draft_request` | Đặc tả review | Review service, persistence, quyền ghi, contact flow, chống tạo trùng |

Chỉ đưa tool đã có backend thật vào schema gửi cho LLM. Fixture dùng trong test; không đăng ký tool trả số liệu giả trong ứng dụng. Với tool đã hoạt động nhưng thiếu dữ liệu cho một truy vấn cụ thể, trả `no_data`.

Đặc tả mới bỏ `compare_specs`: so sánh bằng nhiều lần gọi `get_vehicle_info` với cùng thuộc tính. Chỉ so sánh trực tiếp quãng đường khi cùng `test_cycle`. Bỏ nguồn vinfastvn.vn và bảng `fixed_fees`; phí đường bộ/TNDS/đăng kiểm cùng lệ phí nằm trong `fee_rules` khi có văn bản nhà nước. Chỉ nguồn chính thức theo ADR 0004; việc xóa collector chưa tự loại dữ liệu phụ đã ingest trước đó.

## 3. Cấu trúc module đề xuất

```text
src/
├── domain/
│   ├── tools.py                   ToolResult, ToolSource, ToolError
│   ├── agent.py                   AgentRequest, AgentContext, AgentAnswer
│   └── ports.py                   Tool và client tool-calling khi có caller
├── tools/
│   ├── registry.py                Allowlist tool, schema, validate và dispatch
│   ├── search_docs.py             Tool đầu tiên
│   ├── locations.py               Khi repository đọc và nguồn đã thống nhất
│   └── ...                        Các tool còn lại khi đủ backend
├── agent/
│   ├── loop.py                    LLM turn → tool call → kết quả → final
│   ├── policy.py                  Giới hạn phạm vi, quyền ghi
│   ├── budget.py                  Deadline, số bước, token, chi phí
│   └── evidence.py                Nguồn chung và citation xuyên nhiều tool
├── generation/llm/
│   └── openai_compat.py           Giữ complete(); thêm phương thức tool-calling
├── storage/repositories/
│   ├── documents.py               Tái sử dụng
│   ├── locations.py               Bổ sung query có tham số
│   └── ...                        Repository nghiệp vụ khi có bảng
└── api/
    ├── deps.py                    Khai báo service agent
    ├── real.py                    Khởi tạo và truyền dependency
    └── routes/chat.py             Gọi agent, không tự chạy retrieval trước
```

Đây là các module trong cùng ứng dụng, không cần microservice hoặc framework agent mới.

## 4. Hợp đồng tool

### 4.1 Input và kết quả

Mỗi tool có một input Pydantic với `extra='forbid'`, mô tả trường và giới hạn hợp lệ. Registry sinh JSON schema từ model đó, không duy trì schema viết tay song song.

Theo `AGENT-TOOLS.md` mới, có bốn kết quả nghiệp vụ:

- `ok`: có kết quả, kèm nguồn và cảnh báo nếu cần.
- `need_info`: thiếu dữ kiện người dùng, kèm `missing_fields`.
- `no_data`: dữ kiện đủ nhưng backend không có dữ liệu hỗ trợ.
- `conflict`: cùng khóa/điều kiện hiệu lực có các giá trị mâu thuẫn; trả đủ giá trị và nguồn, không chọn hoặc tính tiếp. Conflict một thuộc tính có thể nằm trong payload `ok` của phần còn lại.

Nhiều mức giá mà văn bản cho phép người mua lựa chọn không tự động là conflict: giữ khoảng, `date_basis`, điều kiện và hỏi lại đúng ngày nếu cần. Final/post-check phải chặn việc chọn một giá mâu thuẫn chỉ vì giá đó có mặt trong nguồn.

`invalid_input`, `not_permitted`, `timeout`, `internal` là lỗi thực thi; không đổi mọi lỗi thành `no_data`. Trường bắt buộc bị thiếu hoặc JSON không hợp lệ có thể bị chặn ngay tại validation; không cần chạy tool để báo lại cùng lỗi.

Hợp đồng gọi theo thiết kế: `tool.run(args, ctx) -> ToolResult`. Repository/retriever được truyền khi khởi tạo tool. Tool không import FastAPI, Streamlit hoặc client LLM.

Phần phép tính có thể là hàm thuần. Toàn bộ tool đọc DB hoặc tạo review item thì có I/O; yêu cầu thực tế là tách phần tính toán khỏi I/O và không để LLM tự thực hiện nghiệp vụ.

### 4.2 Context đáng tin cậy

`AgentContext`/`ToolContext` do server dựng cho một request: `trace_id`, tập dữ liệu/snapshot đã cố định, deadline và quyền được xác nhận. Không đưa credential, quyền Admin hoặc quyền ghi thành tham số để LLM tự chọn.

Filter từ API/UI là ràng buộc ngoài. Filter do tool call sinh chỉ được thu hẹp ràng buộc này; không được mở rộng tập `doc_ids`, đổi phạm vi xe bị khóa hoặc truy cập dữ liệu ngoài quyền.

Trong bản thử nghiệm, có thể cố định snapshot export và retriever gắn với snapshot đó cho cả request. Không gọi lại bộ chọn dữ liệu hiện hành ở mỗi tool call để rồi trộn các phiên bản. Locator hiện độc lập snapshot: phải công bố riêng thời điểm/hash dữ liệu; chưa được hứa rollback đồng bộ với tài liệu.

### 4.3 Nguồn và citation

`ToolSource` cần có `ref`, vị trí nguồn, trích đoạn, URL nguồn và metadata thời gian/xuất xứ thực có. Không tự gán nguồn `official` khi metadata chưa xác nhận.

Nguồn chunk có `doc_id`, `chunk_id` và trang/mục. Nguồn locator hiện chỉ có `source`, `entity_id`, `content_hash`, `source_url`, `retrieved_at`. Cần thống nhất một trong hai cách trước khi đưa `find_location` lên chat:

1. Mở rộng hợp đồng evidence và API để chấp nhận nguồn locator/table không có `doc_id`.
2. Gắn locator vào mô hình document/version đúng thiết kế đích.

Không tạo `doc_id` hoặc `RetrievedChunk` giả để đi qua parser citation hiện tại. Nếu chọn cách 1, `doc_id` có thể optional trong model nguồn mới, nhưng `Citation` hiện tại cũng phải được mở rộng tương ứng. Một ref locator có thể chứa source/entity/hash; ref đó không tự tạo khả năng lưu lịch sử vì bảng đang upsert.

`agent/evidence.py` cấp marker toàn cục theo request. Hai tool không được tự đánh lại `[1]`. Cùng ref và phiên bản dữ liệu được gộp thành cùng nguồn. Nguồn trỏ URL, thời điểm và bằng chứng; giá trị tính toán còn phải đối chiếu với kết quả có cấu trúc của tool.

## 5. Lát cắt đầu tiên: search_docs

Input đầu tiên chỉ khai báo khả năng thực có: `query`, `model`, `model_year`, `doc_types`, `language`, `vehicle_group`, `top_k` nếu cần. Không nhận rồi âm thầm bỏ qua `as_of` khi backend chưa hỗ trợ lịch sử.

Luồng:

1. Validate input và hợp nhất với ràng buộc của request.
2. Ánh xạ sang `SearchFilter` hiện có (`doc_types` của tool sang `doc_type` của filter).
3. Gọi retriever được inject; giai đoạn đầu dùng hybrid theo thiết kế hoặc BM25 trong test.
4. Trả chunk gốc, score, nguồn, vị trí, metadata xuất xứ thực có.
5. Đánh dấu mô tả hình `figure_vlm` là AI sinh, chưa xác minh; không dùng làm nguồn duy nhất cho số liệu hoặc quy trình.

Dense có thể trả hit dù câu không có đáp án. Không diễn giải `hits != []` thành đủ bằng chứng. Không đặt tùy tiện ngưỡng confidence chung cho BM25, cosine và RRF. Chốt chính sách lọc từ dữ liệu dev; final vẫn phải kiểm tra hỗ trợ phát biểu và biết abstain.

Điều kiện vận hành sau ADR 0003: `ingest → build_index → load/search`. `build_index` đọc đúng snapshot export, không còn nhận `--config`; dùng `--snapshot-dir` khi chọn corpus. Không còn `--vector-store`/`--embeddings-cache`. Thiếu vector phải khắc phục ở đường ghi, không tự gọi indexer trong tool. `load_retrievers` còn chặn vector thừa cùng chunk config ngoài snapshot; chưa đồng nghĩa đã có bảng snapshot active hoặc hỗ trợ nhiều snapshot cùng config chạy đồng thời.

Ví dụ kết quả theo hợp đồng (minh họa, không phải dữ liệu xe thật):

```json
{
  "status": "ok",
  "result": {"hits": [{"ref": "chunk-ref", "text": "Nội dung nguồn", "rank": 1}]},
  "sources": [{
    "ref": "chunk-ref", "doc_id": "document-id", "title": "Tên tài liệu",
    "locator": "trang 12", "quote": "Trích đoạn nguồn",
    "source_uri": "https://example.test/manual.pdf"
  }],
  "missing_fields": [],
  "warnings": []
}
```

JSON trên minh họa nhóm trường tối thiểu; contract chính thức cần chốt các trường bắt buộc với owner agent/API.

## 6. Thay đổi phía LLM và API

### 6.1 Client LLM

`LLMClient.complete(prompt)` hiện chỉ trả `LLMResponse.text`. `_text()` còn báo lỗi khi content rỗng, trong khi một turn chỉ gọi tool có thể không có text. Không ép tool call qua parser text này.

Đề xuất giữ `complete()` cho baseline/VLM hiện tại và thêm phương thức dành cho agent, chẳng hạn `complete_with_tools(messages, tools, ...) -> AgentTurn`, khi agent loop có caller. `AgentTurn` giữ text optional, danh sách call có ID/tên/arguments, model, usage và finish reason.

Agent phải lưu assistant tool-call message và gửi từng kết quả tool với call ID tương ứng. JSON lỗi hoặc tool ngoài allowlist không được thực thi. Đặc tả mới yêu cầu các lần `get_vehicle_info` so sánh xe có thể chạy song song trong cùng lượt LLM; mỗi call vẫn tính riêng vào budget. Nếu lát cắt đầu thực thi tuần tự thì công bố rõ giới hạn, chưa coi là đã hoàn thành yêu cầu song song; chỉ song song tool đọc khi có context ổn định, không song song tool ghi.

Client hiện timeout 60 giây và retry 3 lần, chưa phù hợp tổng budget agent 45 giây. Agent cần truyền deadline còn lại xuống HTTP/DB, giới hạn retry và tính mọi lượt LLM vào budget. Chỉ timeout bên ngoài một thread không bảo đảm thao tác I/O đã dừng.

### 6.2 Composition và endpoint

`api/real.py` khởi tạo retriever/repository → tool instances → registry → agent. `api/deps.py` cung cấp agent cho route. Agent giữ dependency dùng chung; context, messages và evidence là riêng từng request.

Bản mới đã thêm `VectorIndexer` ở `RealIngestService`, trước reload retriever. API vẫn dựng `FixedSizeChunker`/`IngestionPipeline` trực tiếp; CLI dùng wiring structured/figure, nên khoảng lệch cấu hình vẫn còn. Cần thống nhất wiring và xử lý retry sau lỗi embedding trước demo qua UI. Không đưa indexer vào đường tool đọc để bù cho sự lệch này.

`routes/chat.py` đổi từ hai lời gọi search/generate sang một lời gọi agent. `trace_id` được tạo trước loop và giữ nguyên tới response; không tạo UUID thứ hai sau khi trace đã lưu.

Giữ những trường `Answer` mà UI/evaluation đang dùng. Nguồn bảng/locator và `steps`/`stop_reason` cần thỏa thuận schema và renderer. `context` có thể chỉ chứa chunk đã truy xuất; không ép mọi kết quả bảng vào đó.

Các trường request hiện có `method`, `top_k`, `filters` cần được chốt: `method/top_k` có thể cấu hình tool search; không còn dùng để buộc route retrieval trước agent. `session_id`/history chỉ thêm cùng luồng thực sự sử dụng.

Khi chuyển chính thức, `/chat` có một đường agent. Baseline RAG giữ trong eval; không thêm fallback ngầm hoặc selector hai pipeline vào API. Trong quá trình phát triển, tích hợp trên branch riêng và chỉ đổi route khi lát cắt end-to-end đã chạy.

## 7. Ràng buộc cho các tool tiếp theo

- `find_location`: đọc `LOCATION_GROUPS` để ánh xạ mã; bổ sung query có tham số vào repository. Chưa có cột city chuẩn nên không viết SQL giả định cột đó tồn tại. Nếu chưa xác minh được thành phố, thu hẹp bản đầu theo tọa độ/loại điểm hoặc công bố rõ giới hạn. Trạng thái điểm chỉ đúng tại lúc thu thập.
- `list_vehicles`: ưu tiên tiếp sau search; thống nhất output danh mục tối thiểu trước khi đăng ký. Catalog hiện có 19 mẫu, không phải danh sách cam kết đang bán. Phần phiên bản/coverage/giá hiện hành chưa có backend thì báo giới hạn, không suy ra từ tên file hoặc mặc định không có dữ liệu.
- `get_vehicle_info`: thay cho `compare_specs`. Repository trả model có kiểu và provenance từ thông báo giá/brochure chính thức; hàm tính nhận model, trả kết quả xác định. LLM không sinh SQL tùy ý. `test_cycle` khác nhau hoặc không rõ thì không xếp hạng quãng đường trực tiếp. Thiếu bảng thật thì chưa đăng ký capability đầy đủ.
- Tool thời gian: ADR 0005 đã chốt `doc_family` cho bản sửa cùng văn bản; thông báo giá mỗi tháng là family riêng. Giá có `valid_from`, `valid_to`, `date_basis`, `condition`; không còn giả định mọi hiệu lực đều suy ra từ ngày tài liệu. Dữ liệu validity có 264 khoảng: 249 reviewed, 15 rejected; trong 249 reviewed còn 3 `source_date_malformed` phải loại. Cần triển khai repository và chốt retention lịch sử trong snapshot; chưa có code `as_of`/snapshot active.
- `draft_request`: chỉ gọi review service; quyền ghi xác nhận bằng code từ yêu cầu người dùng; contact đi qua form riêng. Thêm idempotency khi retry/request lặp để không tạo nhiều bản nháp. Lưu trạng thái và audit trong transaction.

## 8. Chia việc và thứ tự PR

| Phần việc | Người phụ trách phù hợp | Kết quả bàn giao |
|---|---|---|
| Tool contract, input schema, search_docs, registry | Owner tool | Tool thực thi độc lập LLM; schema, fixture và test |
| Function calling, loop, policy, budget, evidence | Owner agent/generation | Agent gọi được tool, final có nguồn, xử lý lỗi/giới hạn |
| Bảng nghiệp vụ, version, repository | Owner data/storage | Backend truy vấn và provenance có thể kiểm chứng |
| Wiring, request/response, UI citation | Owner API/UI | Chat end-to-end, hiển thị nguồn mới |

Thứ tự tích hợp:

1. Chốt contract cùng agent/API, nhất là nguồn không có doc_id và context đáng tin cậy.
2. Làm một lát cắt end-to-end: `search_docs` thật + agent loop + citation + route trên branch tích hợp. Có fake LLM để test deterministic.
3. Thêm `list_vehicles` phần danh mục đã thống nhất, rồi `find_location` khi có query đọc và renderer nguồn tương ứng.
4. Thêm `get_vehicle_info` và tool bảng khi bảng thật đã sẵn sàng; mỗi lần thêm kèm hiệu lực mức dòng, conflict, phép tính và provenance.
5. Thêm tool ghi sau review/idempotency; hoàn thiện trace persistence và evaluation theo milestone.

Không cần đợi đủ chín tool mới tích hợp; cũng không xây toàn bộ agent framework để chỉ phục vụ một tool.

## 9. Tiêu chí nghiệm thu

- Schema gửi LLM khớp input Pydantic, input lỗi không chạy tool.
- Tool trả đúng `ok/need_info/no_data/conflict`; lỗi backend không biến thành câu trả lời bịa; không tính từ giá trị conflict.
- Không vượt filter/quyền do server thiết lập.
- Nhiều tool dùng marker không trùng/sai; nguồn bảng/locator không dùng chunk giả.
- Request giữ một tập dữ liệu ổn định; nếu nguồn chưa version hóa phải công bố giới hạn.
- Câu thiếu bằng chứng abstain, câu thiếu dữ kiện clarify; hit retrieval không tự được coi là đáp án.
- Tool tính toán đúng giá trị và khoản thiếu; mô tả hình không trở thành số liệu đã xác minh.
- Giá xét đúng `date_basis` và khoảng nguồn ghi; bỏ rejected/malformed; phân biệt quyền chọn chính sách với mâu thuẫn thật. So sánh quãng đường xét `test_cycle`.
- Agent dừng đúng deadline, call limit, loop limit; provider tool-only turn được xử lý.
- Tool ghi có guard và chống tạo trùng.
- Có test đơn vị bằng retriever/repository/LLM fake; integration với DB cho query và transaction; smoke thật trước khi chuyển `/chat`.
- Khi triển khai code, chạy Ruff và bộ unit test theo quy tắc team. Tài liệu đề xuất này không thay đổi hành vi ứng dụng.
