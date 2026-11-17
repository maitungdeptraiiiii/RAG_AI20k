# Plan tính năng còn lại tuần 3 (team 4.1)

Tài liệu này giao cho agent coding thực hiện. Phạm vi chỉ gồm **tính năng**. Phần eval (baseline, gán nhãn W03-01, bộ 40 câu, lệnh eval bốn tầng, ablation) làm sau, không nằm trong plan này.

Plan gốc của tuần: `weeks/week-03/team-4.1-PLAN.md` (bảng ngày 1–5). Thiết kế tool đã chốt: `app/team-4.1/docs/TOOLS-DESIGN-W03.md`.

---

## 0. Quy tắc làm việc (bắt buộc)

1. **Không commit, không push, không tạo branch.** Người dùng tự quản lý git. Xong mỗi task, chỉ soạn sẵn commit message để người dùng tự commit.
2. **Chỉ làm trong phạm vi task.** Thấy việc ngoài phạm vi (refactor, sửa bug lân cận, đổi schema không được nêu) thì ghi lại và hỏi trước, không tự làm.
3. **Chốt thiết kế trước khi code.** Các điểm thiết kế chính đã được người dùng chốt (ghi "Đã chốt với người dùng" trong từng task); làm đúng theo đó. Gặp điểm mới chưa có trong plan, hoặc dữ liệu thật khác giả định, thì hỏi kèm đề xuất rồi mới viết code.
4. **Truy vấn SQL trực tiếp.** Không tải toàn bộ dataset vào bộ nhớ, không dựng lại BM25 mỗi request.
5. **Phép tính do code làm.** LLM chỉ lấy tham số và viết câu trả lời.
6. **Test:**
   - Unit test: `cd app/team-4.1 && .venv/bin/python -m pytest tests/unit -q`. Hiện có 634 test và tất cả phải xanh.
   - Integration test **không** chạy trên URL pooler của Supabase. Pooler bỏ qua `search_path`, nên test sẽ đụng schema `public` và drop bảng thật. Chỉ chạy integration test khi đã có DB test riêng.
   - Frontend: `cd app/team-4.1/frontend && npm run build` (chạy cả `tsc`).
   - Lint: `ruff check .` (từ `app/team-4.1`). Chạy `/simplify` trên diff trước khi bàn giao.
8. **Tuân thủ `app/team-4.1/CLAUDE.md`:**
   - Chỉ sửa trong `app/team-4.1/`, `data/team-4.1/` và `evals/team-4.1/`.
   - Diff nhỏ nhất.
   - Không viết trước cho tương lai, không tạo abstraction cho thứ chỉ có một implementation.
   - Không thêm dependency khi chưa hỏi.
   - Theo pattern của module gần nhất.
7. **Đọc trước khi làm:** `app/team-4.1/CLAUDE.md`, `app/team-4.1/SPEC.md`, `app/team-4.1/docs/ARCHITECTURE.md`, `app/team-4.1/docs/TOOLS-DESIGN-W03.md` (đặc biệt §1.4 quy ước đầu ra và §8 các điểm đã làm khác thiết kế).

### Cách thu thập context

Repo có index CodeGraph (`.codegraph/`). **Dùng nó trước grep/Read:**

- Có MCP: gọi tool `codegraph_explore` với tên symbol hoặc câu hỏi.
- Không có MCP: chạy `codegraph explore "<tên symbol hoặc câu hỏi>"` trong shell.

Mỗi lần gọi trả về source đầy đủ, có đánh số dòng, của các symbol liên quan, kèm call path và danh sách nơi phụ thuộc. Mỗi task bên dưới có sẵn câu truy vấn gợi ý. Chỉ dùng Read/grep cho file không phải code (config, prompt `.md`, migration SQL, frontend nếu chưa được index).

---

## 1. Bản đồ code hiện tại (đọc nhanh)

| Thành phần | File | Ghi chú |
|---|---|---|
| Endpoint chat | `src/api/routes/agent.py` → `AgentChatService.answer` (`src/api/agent_service.py`) | Đồng bộ, trả một JSON `AgentChatResponse` |
| Vòng lặp agent | `run_agent` trong `src/agent/loop.py` | Chạy `policy()` trước, sau đó gọi LLM bằng function calling. Kết thúc bằng tool `final_answer` (JSON: `behavior`, `answer`, `figures`) |
| Hậu kiểm hiện có | `parse_answer` (`src/generation/citation.py`) | Chỉ kiểm marker `[n]`. Câu trả lời không có citation thì chuyển thành abstain. **Chưa kiểm con số** (`evidence.py` cũ đã bị xóa) |
| Registry tool | `src/tools/registry.py` | `READ_TOOLS` gồm 6 tool. `draft_request` là tool ghi duy nhất, chưa đưa cho agent và MCP |
| Tool | `src/tools/vehicle_info.py`, `purchase.py`, `locations.py`, `search_docs.py` | Trả `ToolResult(status, result, sources, missing_fields, warnings)` (`src/domain/tools.py`) |
| Query DB | `src/storage/repositories/vehicle_queries.py`, bảng trong `src/storage/tool_models.py` | Bảng `specs` có `attribute`, `value_num`, `unit`, `test_cycle` |
| Trace | `_save_trace` trong `agent_service.py` → bảng `traces` (migration `0006`) | `trace_id` được sinh bằng `uuid4()` **lúc lưu** và **không trả về client** |
| Response API | `AgentChatResponse` (`src/api/schemas/__init__.py`), dựng trong `to_response` | Đã có `figures`, `vehicle_images`, `locations`, `steps`. **Chưa có kết quả tool dạng có cấu trúc** cho UI |
| Review / yêu cầu | `src/review/service.py` (`create_request`, `set_contact`), `src/tools/draft_request.py` | `DraftRequestInput.kind` gồm `warranty_request` và `test_drive_request` |
| MCP | `src/mcp_server.py` | Dùng `mcp.server.lowlevel.Server`, chưa dùng FastMCP. Chưa có test |
| Frontend | `frontend/src/` (React 19 + Vite, không có thư viện UI) | `api.ts` gọi `fetch`. `chat-page.tsx` là trang chat. `markdown.tsx` render bảng markdown. `locations.tsx` và `vehicle-images.tsx` là mẫu tham khảo cho các component thẻ |
| Prompt agent | `configs/prompts/agent.v9.md`, chọn trong `configs/base.yaml` | Sửa prompt thì tăng version (v10), không sửa đè v9 |

---

## 2. Thứ tự task

```
T1 nền (trace_id + tool_outputs) ──┬─> T2 kiểm tra con số
                                   ├─> T4 thẻ UI so sánh / lăn bánh / trả góp
                                   └─> T6 nút phản hồi
T3 filter_vehicles (độc lập)
T7 streaming (làm sau T1–T4, T6)
T5 xác nhận lái thử: HOÃN, không làm
T8 MCP FastMCP + test (độc lập, nhỏ)
```

---

## T1. Nền: trả `trace_id` và kết quả tool có cấu trúc trong response

**Bối cảnh.** UI hiện chỉ nhận chữ (`answer`) và vài loại thẻ riêng (hình, ảnh xe, địa điểm). Kết quả tính của tool (bảng so sánh, các khoản phí, lịch trả góp) không tới được UI, nên UI chỉ có thể hiển thị bảng markdown do LLM tự viết lại, dễ sai số. `trace_id` cũng không được trả về, nên nút phản hồi (T6) không biết gắn vào trace nào.

**Mục đích.** Làm phần nền chung cho T2, T4 và T6 (và T5 khi làm sau):
- Sinh `trace_id` ở đầu request, dùng nó để lưu trace và trả về trong response.
- Thêm trường `tool_outputs` vào response, chứa kết quả tool **do code tính**, đúng như tool trả về.

**Thu thập context.**
- `codegraph_explore "AgentChatService.answer _save_trace to_response AgentChatResponse"`
- `codegraph_explore "run_agent _table_result ToolResult evidence markers"`: xem kết quả tool bảng được nối vào messages và evidence ra sao (khoảng dòng 620–770 trong `loop.py`).
- Xem `location_cards` / `ctx.locations` làm mẫu: đây là cách `find_location` đã đưa dữ liệu có cấu trúc lên UI.

**Thiết kế đề xuất.**
- `AgentChatService.answer`: tạo `trace_id = str(uuid4())` ngay đầu hàm, truyền vào `_save_trace` và `to_response`. Thêm `trace_id: str` vào `AgentChatResponse`.
- Trong `run_agent`: mỗi lần tool bảng trả `status == "ok"`, ghi `{"tool", "call_id", "arguments", "result"}` vào danh sách mới `AgentResult.tool_outputs`. Chỉ ghi các tool `get_vehicle_info`, `estimate_on_road_cost`, `estimate_installment` và `filter_vehicles`. `find_location` đã có thẻ riêng.
- `to_response` chỉ trả `tool_outputs` khi `behavior == "answer"`, giống cách đang làm với `locations`.
- Giới hạn kích thước để response không phình to, ví dụ tối đa 4 output.

**Đã chốt với người dùng: gửi `result` và `warnings`, kèm map nguồn rút gọn.**
- Mỗi phần tử `tool_outputs` có dạng `{"tool", "call_id", "arguments", "result", "warnings", "sources": {ref: {title, source_uri, effective_date, valid_to}}}`.
- Không gửi `quote` và các trường nội bộ khác của `ToolSource` (`doc_id`, `chunk_id`, `locator`, `generated`…).
- Lý do: mỗi dòng trong `result` (giá, từng khoản phí, ưu đãi, màu) có `ref` trỏ tới nguồn, nhưng citations chỉ chứa nguồn mà LLM trích bằng `[n]`. Có map rút gọn thì dòng nào LLM không trích vẫn có link nguồn trên UI.

**Xong khi.**
- Response có `trace_id`, và trace trong DB có đúng `trace_id` đó.
- Response có `tool_outputs` khi agent gọi tool tính toán.
- Có unit test cho `to_response` và `answer` (xem `tests/unit/test_api_agent_service.py`). Fake trong `src/api/fakes.py` được cập nhật tương ứng.

---

## T2. Kiểm tra con số trong câu trả lời có nguồn

**Bối cảnh.** Plan ngày 3 yêu cầu: "Kiểm tra con số trong câu trả lời có nguồn, chỉ gắn cảnh báo và yêu cầu LLM sửa, không xóa cả câu như `evidence.py`." `evidence.py` cũ đã bị xóa và chưa có cơ chế thay thế. Hiện LLM có thể viết sai giá, phí hoặc thông số mà không bị phát hiện, vì `parse_answer` chỉ kiểm marker.

**Mục đích.** Phát hiện con số trong `final_answer` không có trong bằng chứng, cho LLM sửa đúng một lần, và nếu vẫn sai thì gắn cảnh báo cho người dùng thấy. Không xóa nội dung.

**Thu thập context.**
- `codegraph_explore "run_agent FinalAnswer parse_answer config.max_total_tokens over_budget"`: đoạn xử lý `final` nằm khoảng dòng 480–530 của `loop.py`. Xem thêm cách loop ép `final_answer` khi gần chạm trần token.
- `codegraph_explore "Citation ToolSource RetrievedChunk Answer"`: xem nguồn chứa số ở đâu (`chunk.text`, `ToolSource.quote`, và `result` của tool. Số tính ra như tiền trả hằng tháng **chỉ có trong `result`**, không có trong `sources`).
- Đọc `git show 7b8a5f6 -- app/team-4.1/src/agent/evidence.py` để xem cách làm cũ và tránh lặp lại lỗi xóa cả câu.

**Thiết kế đề xuất.**
- Tạo module mới `src/agent/number_check.py`, viết thành hàm thuần để dễ test:
  - `extract_numbers(text) -> list[Num]`: bắt số kiểu Việt Nam (`1.234.567`, `1,5`, `326 triệu`, `1,2 tỷ`, `15%`, `210 km`, `18,64 kWh`) và chuẩn hóa về `Decimal` kèm đơn vị nếu có. Bỏ qua marker `[n]`, số thứ tự đầu dòng và năm đứng riêng (1900–2100), trừ khi đi kèm đơn vị.
  - `evidence_numbers(evidence, tool_outputs)`: gom tất cả số trong chunk text, quote của nguồn bảng và giá trị số trong `result` của tool (duyệt đệ quy).
  - `check(answer, pool) -> list[Unmatched]`: so khớp theo quy tắc dung sai đã chốt bên dưới.
- **Quy tắc dung sai (đã chốt với người dùng): theo độ chính xác LLM viết ra, không theo phần trăm.**
  - Đổi đơn vị không cần dung sai: chuẩn hóa về cùng đơn vị rồi so bằng nhau. Ví dụ `326.000.000` và `326 triệu` là một.
  - Làm tròn: làm tròn số nguồn tới đúng số chữ số mà LLM viết. Ra cùng giá trị thì khớp. Ví dụ nguồn `6.843.217`, LLM viết `6,84 triệu` thì khớp; nguồn `18,64 kWh`, LLM viết `18,6 kWh` thì khớp.
  - Số có giá trị từ 100 trở lên, sau khi quy về đơn vị gốc, phải được viết với **ít nhất 3 chữ số có nghĩa**. Ví dụ `7 triệu` cho nguồn `6.843.217` không đạt và bị báo.
  - Không dùng dung sai phần trăm, vì `329 triệu` so với `326 triệu` chỉ lệch 0,9% và sẽ lọt.
  - Số LLM tự tính, như chênh lệch hay 30% của giá, không có trong nguồn nên bị báo. Đây là hành vi mong muốn, vì phép tính phải do code làm.
- **Phạm vi (đã chốt với người dùng):** kiểm tra `behavior` là `answer` **và** `abstain`, bỏ qua `clarify`.
  - Lý do: `abstain` vẫn có thể kèm số liệu đã tìm thấy, có marker `[n]`.
  - `clarify` chỉ có số gợi ý để hỏi lại, ví dụ "trả trước 20% hay 30%?".
- Trong `run_agent`, sau khi nhận `final` (khi `behavior` là `answer` hoặc `abstain`):
  - Nếu có số không khớp và còn ngân sách (token và deadline), gửi thêm một lượt LLM. Tin nhắn liệt kê các số chưa có nguồn và yêu cầu sửa hoặc bỏ đúng những số đó, rồi gọi lại `final_answer`.
  - Kiểm lại kết quả mới. Còn số sai thì vẫn giữ câu trả lời và thêm cảnh báo.
- Thêm `warnings: list[str]` vào `AgentResult` và `AgentChatResponse`, và bước trace `{"type": "number_check", "unmatched": [...], "repaired": bool}`.
- Config mới trong `configs/base.yaml`: `number_check.enabled`, `number_check.max_repairs: 1`.

**Hiển thị cảnh báo (đã chốt với người dùng):** dưới câu trả lời có một dòng chung, ví dụ "⚠ Một số con số chưa đối chiếu được với nguồn: 329 triệu, 7 triệu". Không đánh dấu từng số trong câu trả lời.

**Xong khi.**
- Unit test cho `extract_numbers` phủ các định dạng ở trên.
- Unit test cho `check`:
  - `6,84 triệu` khớp `6.843.217`.
  - `7 triệu` không khớp vì dưới 3 chữ số có nghĩa.
  - `329 triệu` không khớp `326.000.000`.
  - `18,6 kWh` khớp `18,64`.
  - Câu `clarify` không bị kiểm tra.
- Unit test cho loop dùng LLM giả: (a) số đúng thì không có lượt sửa; (b) số sai được sửa thành đúng thì không có cảnh báo; (c) sửa mà vẫn sai thì có cảnh báo và giữ nguyên câu trả lời; (d) hết ngân sách thì không sửa, chỉ gắn cảnh báo.
- `llm_calls` và usage tính cả lượt sửa.

---

## T3. `filter_vehicles` lọc theo số chỗ và quãng đường

**Bối cảnh.** `filter_vehicles` (`src/tools/vehicle_info.py`) đã nhận `seats_min` và `range_km_min` nhưng chỉ trả cảnh báo "Chưa có bảng thông số để lọc theo …". Use case "tư vấn chọn xe theo nhu cầu" cần lọc được theo hai tiêu chí này.

**Mục đích.** Lọc thật bằng bảng `specs` trong SQL, không lọc trong Python trên toàn bộ dữ liệu.

**Thu thập context.**
- `codegraph_explore "filter_vehicles cheapest_prices VehicleQueries.specs FilterVehiclesInput"`
- Kiểm tra dữ liệu thật trước khi code: thuộc tính số chỗ và quãng đường tên là gì, đơn vị gì, `test_cycle` nào, phủ được bao nhiêu mẫu xe. Gợi ý truy vấn (chạy trên snapshot active, chỉ đọc):
  ```sql
  SELECT attribute, unit, test_cycle, count(DISTINCT model)
  FROM specs WHERE batch_id IN (<batch của snapshot active>)
  GROUP BY 1,2,3 ORDER BY 4 DESC;
  ```
  Cách lấy batch của snapshot thì xem cách `VehicleQueries.specs` lọc theo snapshot.
- Xem phần chuẩn hóa thuộc tính và đơn vị phía server trong `TOOLS-DESIGN-W03.md` §1.5.

**Thiết kế đề xuất.**
- Thêm query `models_matching_specs(snapshot_id, seats_min, range_km_min, test_cycle)` vào `vehicle_queries.py`. Query trả về model hoặc phiên bản thỏa điều kiện, kèm giá trị và `test_cycle` dùng để so.
- Mẫu xe không có dữ liệu thuộc tính được đưa vào danh sách `unknown`, không bị loại im lặng, và có cảnh báo đi kèm.
- Quãng đường của các mẫu chỉ so được khi cùng `test_cycle`, giống quy tắc đang dùng trong `get_vehicle_info`. Trả về `test_cycle` đã dùng trong phần `assumptions`.

**Đã chốt với người dùng.**
- Lọc theo **phiên bản**, rồi gom lên mẫu xe. Mẫu xe đạt nếu có ít nhất một phiên bản đạt. Kết quả ghi rõ phiên bản nào đạt.
- **Nếu bảng `specs` chưa có hoặc thiếu nhiều dữ liệu số chỗ và quãng đường thì phải làm thêm phần ingest. Việc này ngoài phạm vi task: dừng lại và báo người dùng, không tự làm.**

**Xong khi.**
- Có unit test trên `FakeStore` / `tool_fixtures.py`.
- Câu "xe 7 chỗ dưới 1 tỷ chạy trên 400 km" trả về danh sách đúng theo dữ liệu thật, có ghi giả định về `test_cycle`.

---

## T4. Thẻ UI: so sánh xe, phí lăn bánh, lịch trả góp

**Phụ thuộc:** T1 (`tool_outputs`).

**Bối cảnh.** Plan ngày 3 yêu cầu UI có bảng so sánh, bảng phí từng khoản và lịch trả góp. Hiện các bảng này chỉ có khi LLM tự viết bảng markdown, nên không bảo đảm đúng số. Dữ liệu chuẩn nằm trong `result` của tool:
- `get_vehicle_info` có `comparison` khi hỏi từ hai xe trở lên.
- `estimate_on_road_cost` có danh sách các khoản, `total_known_vnd`, `complete` và `not_included`.
- `estimate_installment` có lịch trả và `assumptions`.

**Mục đích.** Render các bảng này từ `tool_outputs`, không parse từ chữ của LLM.

**Thu thập context.**
- `codegraph_explore "get_vehicle_info compare estimate_on_road_cost estimate_installment installment_schedule"`: dùng để biết **chính xác cấu trúc `result`** của từng tool. Đây là nguồn sự thật cho type ở frontend.
- Đọc `frontend/src/locations.tsx`, `vehicle-images.tsx`, `chat-page.tsx`, `main.tsx`, `api.ts` và `styles.css` để theo đúng mẫu component, class CSS và cách gắn thẻ dưới tin nhắn.

**Thiết kế đề xuất.**
- Tạo file mới `frontend/src/tool-cards.tsx` với ba component: `ComparisonTable`, `OnRoadCostTable` và `InstallmentSchedule`.
  - `OnRoadCostTable` phải hiện rõ các khoản `not_included` ("chưa có nguồn, chưa tính") và nhãn "Tổng đã biết" khi `complete == false`.
  - `InstallmentSchedule` hiện tóm tắt (trả trước, số tiền vay, lãi suất người dùng nhập, kỳ hạn, tháng đầu, tổng lãi). Lịch đầy đủ thu gọn được, vì 60 dòng là dài.
  - Mỗi bảng có dòng giả định lấy từ `assumptions`.
  - Dòng nào có `ref` thì gắn link nguồn, tra trong map `sources` của chính `tool_output` đó (xem T1).
- Thêm type cho `tool_outputs` trong `api.ts`. Chỉ khai báo các trường thật sự dùng.
**Đã chốt với người dùng:** giữ bảng markdown của LLM. Thẻ hiện thêm bên dưới câu trả lời. **Không** nâng prompt lên v10 trong task này: đổi prompt phải chạy lại eval, mà eval làm sau.

Hạn chế đã biết: cùng thông tin có thể xuất hiện hai lần (bảng của LLM và thẻ). Số sai trong bảng của LLM sẽ được T2 bắt.

**Xong khi.** `npm run build` pass. Chạy app (`docker-compose` hoặc `uvicorn` cộng `npm run dev`, xem `docs/QUICKSTART.md`) với ba câu dưới đây, mỗi câu hiện đúng thẻ và số khớp với `result`:
- "So sánh VF 3 và VF 5"
- "Lăn bánh VF 5 ở Hà Nội bao nhiêu"
- "Trả góp VF 3 trả trước 30%, 5 năm, lãi 9%"

---

## T5. Bước xác nhận trước khi tạo yêu cầu lái thử. **HOÃN, KHÔNG LÀM**

> Người dùng quyết định chưa làm T5, vì đây chỉ là chức năng mô phỏng. Phần dưới giữ lại để tham khảo khi làm sau. Agent **không** thực hiện task này.
>
> Ghi chú cho lần làm sau:
> - Hướng đã nghiêng về phương án (b): code tự gắn cờ `confirm_test_drive`, LLM không tham gia.
> - `requests_write` hiện chỉ bắt "đăng ký / tạo yêu cầu / gửi yêu cầu". Câu "Tôi muốn lái thử VF 5" không khớp, nên cần thêm hàm nhận diện ý định lái thử.
> - Endpoint ghi vào DB và chưa có rate limit.

**Phụ thuộc:** T1.

**Bối cảnh.**
- Plan ngày 3 yêu cầu "bước xác nhận trước khi tạo yêu cầu lái thử".
- Backend đã có `DraftRequest` (tool ghi, `kind="test_drive_request"`) và `ReviewService.create_request`, cùng `set_contact` và endpoint `POST /reviews/{id}/contact` (xem `src/api/routes/tools.py`).
- Tool ghi **không** được đưa cho agent, và `draft_request` không nằm trong `READ_TOOLS`. Đây là chủ ý: LLM không được tự ghi.

**Mục đích.** Người dùng nói muốn lái thử thì UI hiện thẻ xác nhận (mẫu xe, tỉnh hoặc thành phố, ngày mong muốn, họ tên, số điện thoại). Chỉ khi người dùng bấm xác nhận thì backend mới tạo yêu cầu. LLM không bao giờ tự tạo yêu cầu.

**Thu thập context.**
- `codegraph_explore "DraftRequest requests_write ReviewService.create_request set_contact DraftRequestInput"`
- `codegraph_explore "call_tool admin_actor set_contact review_action"` (`src/api/routes/tools.py`)
- Đọc `docs/design/REVIEW-AND-UPDATES.md` và `docs/design/AGENT-TOOLS.md` để hiểu luồng review và token liên hệ.

**Thiết kế đề xuất (cần chốt với người dùng).**
- Agent nhận ra ý định lái thử, nhưng không ghi. Có hai cách:
  - (a) Thêm tool đọc `propose_test_drive` trả về bản đề xuất (model đã chuẩn hóa, tỉnh, ngày) vào `tool_outputs`.
  - (b) Dùng `requests_write` để code tự gắn cờ `action: "confirm_test_drive"` vào response.
- UI hiện thẻ xác nhận cho người dùng sửa và nhập liên hệ.
- Khi bấm xác nhận, gọi một endpoint mới, ví dụ `POST /api/v1/test-drive-requests`. Endpoint validate lại phía server, tạo request qua `ReviewService`, gắn liên hệ, trả `review_id`, và ghi trace gắn `trace_id` của lượt chat.
- Số điện thoại và họ tên không đi vào LLM và trace (đã có `mask_payload`; kiểm tra lại).

**Cần hỏi người dùng.** Chọn cách (a) hay (b)? Endpoint mới hay dùng lại `POST /tools/draft_request`? Có cần rate limit không?

**Xong khi.**
- Có unit test endpoint: không xác nhận thì không tạo; dữ liệu sai thì 422; PII bị mask trong trace.
- Trên UI có đủ luồng: hỏi, thẻ xác nhận, bấm xác nhận, thấy mã yêu cầu.

---

## T6. Nút phản hồi gắn trace

**Phụ thuộc:** T1 (`trace_id` trong response).

**Bối cảnh.** Plan ngày 3 yêu cầu "nút phản hồi gắn trace". Phản hồi người dùng sẽ là nguồn để tìm failure case cho ngày 4.

**Mục đích.** Người dùng bấm 👍/👎 (kèm ghi chú tùy chọn) dưới mỗi câu trả lời. Phản hồi được lưu vào DB, gắn với `trace_id`.

**Thu thập context.**
- Đọc `migrations/versions/0006_agent_tools.py` (bảng `traces`) và migration mới nhất `0012_location_search.py` để theo đúng cách viết migration.
- `codegraph_explore "record_trace trace FakeStore store traces"`

**Thiết kế đề xuất.**
- Migration `0013_feedback.py`: bảng `feedback(id, trace_id → traces, rating smallint CHECK (rating IN (-1,1)), comment text NULL (≤1000), created_at)`.
- Endpoint `POST /api/v1/feedback {trace_id, rating, comment}`: trả 404 nếu không có trace. Comment cũng qua `mask_text` trước khi lưu.
- Thêm method vào store thật và `FakeStore`.
- UI: thêm hai nút dưới tin nhắn. Bấm 👎 thì hiện ô ghi chú. Nút đang chọn được đánh dấu.

**Đã chốt với người dùng:** mỗi trace có tối đa một phản hồi.
- Bảng có `UNIQUE(trace_id)`. Gửi lại thì ghi đè (upsert, cập nhật `rating`, `comment` và thời điểm).
- Không giữ lịch sử người dùng đổi ý.
- Vì cho gửi lại, UI không khóa hẳn nút sau khi gửi mà cho chọn lại.

**Xong khi.**
- Migration upgrade và downgrade chạy được trên DB test (**không phải pooler production**).
- Có unit test endpoint và test mask.
- Bấm nút trên UI thì có dòng mới trong bảng `feedback`.

---

## T7. Streaming

**Phụ thuộc:** nên làm sau T1–T4 và T6, vì T7 đổi cách response được gửi.

**Bối cảnh.** `/agent/chat` hiện đồng bộ và có thể chạy tới 45 giây (`total_timeout_s`). Người dùng không thấy gì trong lúc chờ. Câu trả lời cuối là đối số JSON của tool `final_answer`, và còn qua hậu kiểm (marker, con số ở T2), nên không thể đẩy từng token ra ngay một cách an toàn.

**Mục đích.** Người dùng thấy tiến trình thật (đang tìm tài liệu, đang tra giá, đang tính trả góp…) và nhận câu trả lời ngay khi xong.

**Thu thập context.**
- `codegraph_explore "run_agent agent_chat AgentChatService.answer chat openai_compat"`: xem LLM client có hỗ trợ stream không, và loop có chỗ nào để gắn callback.
- `frontend/src/api.ts` (hàm `ask`, có `AbortController` và timeout).

**Thiết kế đề xuất.**
- Thêm tham số `on_event: Callable[[dict], None] | None` vào `run_agent`. Gọi nó ở các điểm: bắt đầu lượt LLM, bắt đầu và kết thúc mỗi tool (tên tool, không gửi đối số chứa PII), bắt đầu hậu kiểm.
- Endpoint mới `POST /api/v1/agent/chat/stream` trả SSE (`text/event-stream`). Các event `status` mang tiến trình. Event cuối `final` mang đúng JSON `AgentChatResponse`, nên tái dùng toàn bộ `to_response`. Lỗi thì gửi event `error`.
- Giữ nguyên `/agent/chat` đồng bộ cho eval và test.
- UI đọc stream bằng `fetch` + `ReadableStream` (POST nên không dùng được `EventSource`). Hiện dòng trạng thái, rồi thay bằng câu trả lời.
- Trace vẫn ghi đúng một lần cho mỗi request, kể cả khi client ngắt giữa chừng.

**Đã chốt với người dùng:** **chỉ stream trạng thái tiến trình, không stream từng chữ.**
- Lý do: câu trả lời cuối còn qua hậu kiểm (marker, kiểm tra con số ở T2, có thể có lượt LLM sửa). Stream từng chữ thì người dùng thấy nội dung trước khi được kiểm tra.

**Xong khi.**
- Có unit test endpoint SSE bằng `TestClient` đọc stream và LLM giả: thứ tự event đúng, event cuối khớp schema.
- Trên UI thấy trạng thái đổi theo từng tool.

---

## T8. MCP: chuyển sang FastMCP và thêm test

**Bối cảnh.** Plan ghi "FastMCP, `mcp==1.12.4`", và `requirements.txt` cũng ghi chú FastMCP, nhưng `src/mcp_server.py` lại dùng `mcp.server.lowlevel.Server`. Tiêu chí ngày 2 "MCP server liệt kê và gọi được sáu tool" chưa có test nào chứng minh.

**Mục đích.** Làm code khớp plan (hoặc ghi rõ lý do không đổi), và có test tự động cho phần list và call.

**Thu thập context.**
- Đọc `src/mcp_server.py`. `codegraph_explore "run_tool create_server READ_TOOLS ToolDefinition build_real"`
- Xem API FastMCP trong package đã cài: `.venv/lib/python3.11/site-packages/mcp/server/fastmcp/`. Lưu ý: FastMCP sinh schema từ chữ ký hàm, còn ở đây schema phải lấy từ `input_model.model_json_schema()` vì đó là nguồn schema duy nhất.

**Thiết kế đề xuất.**
- Trước hết kiểm tra FastMCP 1.12.4 có cho đăng ký tool với `inputSchema` tự cung cấp không.
  - Nếu không, hoặc phải nhân đôi schema, thì **giữ lowlevel**: ghi lý do vào `TOOLS-DESIGN-W03.md` §8 và sửa chú thích trong `requirements.txt`. Báo người dùng trước khi quyết định.
- Dù chọn cách nào cũng thêm `tests/unit/test_mcp_server.py`, dùng runtime fake (`FakeToolRuntime` trong `src/api/fakes.py`) và client in-memory của `mcp`:
  - `list_tools` trả đủ 6 tên trong `READ_TOOLS`.
  - Gọi được từng tool.
  - Gọi `draft_request` thì bị từ chối.
  - Trace có `endpoint: "mcp"`.

**Xong khi.** Test MCP xanh. Tài liệu và code khớp nhau.

---

## 3. Bàn giao sau mỗi task

Báo cho người dùng:
1. Các file đã đổi và lý do.
2. Kết quả `pytest tests/unit` (số test pass/fail). Nếu đổi frontend thì kèm kết quả `npm run build`.
3. Những gì đã kiểm trên app thật và những gì **chưa kiểm**.
4. Các quyết định đã hỏi và câu trả lời của người dùng. Chỗ nào làm khác thiết kế thì ghi thêm vào `TOOLS-DESIGN-W03.md` §8.
5. Commit message soạn sẵn. Không tự commit.
