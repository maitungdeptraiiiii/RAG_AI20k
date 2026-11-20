# Báo cáo tuần 3 — Team 4.1

Phương pháp chọn cho tuần 3 là **bảng dữ kiện có cấu trúc + agent tự chọn tool** (function calling, không dùng router LLM riêng). Sáu tool đã chạy end-to-end trên `POST /agent/chat` và qua MCP server. Trên 53 kịch bản hội thoại (96 lượt), sau một vòng sửa lỗi, số lần tool tra xe bị lỗi giảm 8 → 1 và số lượt trả lời tăng 40 → 51. **Giả thuyết chưa được kiểm chứng:** chưa chạy lại baseline 147 câu, chưa có ablation, và bộ kịch bản chưa có nhãn. Lúc chạy eval, bảng `specs` và `fee_rules` còn rỗng, nên chưa quyết định được giữ hay bỏ phương pháp dựa trên số.

## Scope and version

**Team:** 4.1. **Thời gian:** 13/11/2026 – 19/11/2026. **Mentor:** anh Mạnh, anh Cường, anh Hiếu. Phân nhóm theo [kế hoạch tuần 3](../../../weeks/week-03/team-4.1-PLAN.md).

| Nhóm | Thành viên                | Đầu ra chính trong tuần (theo commit)                                                                                                                                                      |
| ---- | ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1    | Cuong (`absolute-avatar`) | Sổ đăng ký tài liệu, catalog xe trong DB, API tài liệu, luồng candidate → review → publish, giao diện quản lý corpus. Ở nhánh `feat/team-4.1/w03-document-registry`, **chưa merge**        |
| 1    | Minh                      | Chưa ghi nhận trong git tuần này                                                                                                                                                           |
| 2    | Duong                     | Trích thông số từ 15 HDSD HTML theo phiên bản (511 dòng); quy tắc phí lăn bánh từ 6 văn bản nhà nước; giá lăn bánh có VAT; `sync_tool_data` dựng lại dữ kiện tool trên máy bất kỳ (PR #59) |
| 2    | Huy                       | OCR 3 cuốn HDSD 2019 bằng OCR truyền thống, không dùng VLM, review đối chiếu nguồn; 615 vùng ảnh cắt từ PDF; tích hợp OCR vào pipeline chung (PR #58)                                      |
| 3    | Dung                      | Guard, timeout, trần token, trace cho `/agent/chat`; 6 tool và MCP server; kiểm tra con số; SSE, phản hồi, UI chat; bộ 53 kịch bản và hai lượt chạy (PR #50, #62)                          |

**Mục tiêu:** nối loại câu hỏi với bằng chứng cần thiết, triển khai sâu một phương pháp có lợi ích đo được. Trạng thái theo [checklist tuần 3](../../../weeks/week-03/README.md):

| Yêu cầu                                                        | Trạng thái | Bằng chứng / còn thiếu                                                                                                                                                          |
| -------------------------------------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Bảng loại câu hỏi → phương pháp → bằng chứng                   | Một phần   | Bảng 6 loại ở [Design decisions](#bảng-w03-01-loại-câu-hỏi--phương-pháp--bằng-chứng). ([công cụ gán nhãn](../../../evals/team-4.1/review/label-w03-01.html) có, chưa xuất nhãn) |
| Một phương pháp chuyên sâu chạy end-to-end                     | Hoàn thành | 6 tool nối vào `/agent/chat` và [MCP server](../../../app/team-4.1/src/mcp_server.py); [thiết kế tool](../../../app/team-4.1/docs/TOOLS-DESIGN-W03.md)                          |
| Evaluation ≥40 câu; theo nhóm, latency, chi phí cùng điều kiện | Một phần   | 53 kịch bản / 96 lượt, theo 7 nhóm, có latency và token. **Chưa có nhãn `expected`**: đạt/không đạt do một người chấm. Chi phí USD không được API trả về                        |
| Config tái lập, ablation, ≥5 failure cases                     | Một phần   | Config và lệnh chạy lại có. 7 failure cases, 5 đã sửa và chạy lại. **Chưa có ablation** (BM25 / Dense / Hybrid / + rerank / + bảng)                                             |
| README và slides; kết luận dựa trên dữ liệu                    | Chưa xong  | Chưa có slides. Kết luận giữ/bỏ chờ ablation                                                                                                                                    |

**Phiên bản:**

| Mục                 | Giá trị                                                                                                                |
| ------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| Commit báo cáo      | `42e3a98` (merge PR #62 vào `main`)                                                                                    |
| Lượt chạy trước sửa | `20261118T031844Z`: `abe073d` + thay đổi chưa commit (sau đó commit trong `ad1541a`)                                   |
| Lượt chạy sau sửa   | `20261118T043938Z`: code của `af81339` (commit cùng kết quả)                                                           |
| Prompt / LLM        | `agent.v9`, `openai/gpt-5.6-luna` qua OpenRouter                                                                       |
| Retrieval           | `hybrid_rrf` + rerank theo [`configs/base.yaml`](../../../app/team-4.1/configs/base.yaml)                              |
| Cấu hình agent      | `max_total_tokens` 24000, `max_output_tokens` 2048, `total_timeout_s` 45, `number_check.enabled` true, `max_repairs` 1 |
| DB                  | Postgres local, snapshot active tại 18/11/2026. Dữ liệu PR #59 (thông số, phí) **chưa có** trong DB lúc chạy           |
| Corpus OCR thử      | `corpus-trial-36e7f694708a`: 39 tài liệu, 16.128 chunk, config `69ca658c`; chưa thành snapshot phục vụ                 |
| Tag nghiệm thu      | Chưa có                                                                                                                |

**Chạy lại** (khi API đã chạy):

```bash
app/team-4.1/.venv/bin/python evals/team-4.1/w03/run_usecases.py --base-url http://127.0.0.1:8000
```

OCR: [ocr-handoff-20261117/README.md](ocr-handoff-20261117/README.md#chạy-lại). Ngày 2026-11-19, tại `42e3a98`, `ruff check .` sạch và `pytest tests/unit` đạt 806/806. Integration test không chạy cho báo cáo này.

## Design decisions

### Giả thuyết (chốt ngày 1, trước khi code)

Với câu **thông số, giá, so sánh và tính toán**, đọc bảng dữ kiện cho đúng giá trị và đúng đơn vị cao hơn Hybrid + rerank, rò số liệu sang xe khác bằng 0, latency p50 không quá 1,5 lần baseline. Với câu **thao tác và bảo hành**, agent vẫn chọn tool tìm tài liệu nên không tụt so với baseline.

Phương pháp chọn từ lỗi tuần 2: `compare` strict@5 0,38, `multi_hop` 0,00, giá lấy từ trang đại lý, câu tiền đề sai về giá đúng 1/3 lượt.

| Chỉ số                     | Nhóm câu                          | Ngưỡng            | Trạng thái                      |
| -------------------------- | --------------------------------- | ----------------- | ------------------------------- |
| Đúng giá trị + đúng đơn vị | thông số, giá, so sánh, tính toán | > Hybrid + rerank | Chưa đo                         |
| Rò số liệu sang xe khác    | tất cả                            | = 0               | Chưa đo                         |
| Latency p50                | tất cả                            | ≤ 1,5 × baseline  | Chưa có baseline cùng điều kiện |
| Điểm trả lời               | thao tác, bảo hành                | ≥ baseline        | Chưa đo                         |

### Bảng W03-01: loại câu hỏi → phương pháp → bằng chứng

| Loại câu         | Ví dụ                                                                                | Phương pháp                 | Tool                                            | Bằng chứng                             |
| ---------------- | ------------------------------------------------------------------------------------ | --------------------------- | ----------------------------------------------- | -------------------------------------- |
| Trực tiếp        | "Cách bật chế độ sấy kính sau trên VF 3?"                                            | RAG                         | `search_docs`                                   | Chunk HDSD có trích dẫn                |
| Metadata         | "Dung lượng pin của VF 3 bản tiêu chuẩn là bao nhiêu kWh?"                           | Bảng                        | `get_vehicle_info`                              | Dòng bảng dữ kiện + nguồn              |
| Tính toán        | "Mua VF 3 trả góp 70%, vay 5 năm thì mỗi tháng trả khoảng bao nhiêu?"                | Bảng + phép tính trong code | `estimate_installment`, `estimate_on_road_cost` | Giá trị đầu vào + công thức + giả định |
| Thời điểm        | "Tháng này VF 3 có chương trình khuyến mãi nào?"                                     | Bảng có hiệu lực            | `get_vehicle_info` (`promotions`)               | Khoảng hiệu lực + nguồn                |
| Nhiều bước       | "So sánh quãng đường mỗi lần sạc của VF 3 và VF 5, xe nào lăn bánh ở Hà Nội rẻ hơn?" | Agent gọi nhiều tool        | nhiều tool                                      | Trace các lượt gọi tool                |
| Không đủ dữ liệu | "Fadil đời 2019 thay má phanh hết bao nhiêu tiền?"                                   | Hỏi lại / từ chối           | —                                               | Ghi rõ dữ liệu còn thiếu               |

### Quyết định thiết kế

| Bài toán                       | Lựa chọn                                                                                  | Phương án đã cân nhắc / trade-off                                                                                       |
| ------------------------------ | ----------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Chọn phương pháp theo loại câu | Agent tự chọn tool bằng function calling; guard regex `policy()` chạy trước               | Router LLM riêng tốn thêm một lượt LLM mà không đổi được gì phía sau. Đổi lại, chọn tool phụ thuộc mô tả tool và prompt |
| Câu so sánh                    | `get_vehicle_info` nhận danh sách 1–4 xe, code tính chênh lệch                            | Bỏ tool so sánh riêng: tránh hai tool chồng chéo, một câu so sánh chỉ cần một lượt gọi                                  |
| Phép tính lăn bánh, trả góp    | Tool riêng, code tính, LLM chỉ lấy tham số                                                | Test được bằng input/output chuẩn không cần LLM; client MCP gọi độc lập được                                            |
| Thiếu mẫu xe, đời xe, màu      | Tool trả `need_info`, agent hỏi lại một câu                                               | Không tự chọn mặc định vì giá khác theo đời và màu. Đổi lại, hỏi lại nhiều hơn (xem failure F3)                         |
| Ngày tra giá                   | Bỏ tham số `as_of` do LLM điền; server dùng ngày hôm nay giờ Việt Nam                     | LLM tự điền ngày cũ (`2025-02-14`) làm tool trả `no_data`                                                               |
| Đọc DB                         | Mỗi tool một truy vấn SQL có `WHERE` trong phạm vi snapshot                               | Bản cũ tải toàn bộ 10 bảng lên RAM và dựng lại BM25 mỗi request                                                         |
| Số liệu trong câu trả lời      | Kiểm tra con số: số không có trong nguồn thì yêu cầu LLM sửa một lần, sau đó chỉ cảnh báo | Không xóa cả câu như `evidence.py` cũ. Tốn thêm một lượt LLM; báo nhầm làm mất thông tin đúng (F4)                      |
| Giới hạn request               | Timeout tổng 45 s, trần 24k token, tới 80% thì ép `final_answer`                          | Bỏ retry khi gặp 429/5xx để không vượt deadline                                                                         |
| Thông số kỹ thuật              | Trích từ HDSD theo mẫu + năm + phiên bản, giữ đơn vị và vị trí nguồn; không dùng brochure | Mâu thuẫn hoặc không xác định được phiên bản thì đánh dấu chưa xác minh, không gộp                                      |
| OCR 3 cuốn 2019                | OCR truyền thống + review đối chiếu nguồn, không dùng VLM                                 | Chậm hơn, nhưng số liệu bảng được kiểm tay; sơ đồ quá mờ bị loại khỏi retrieval                                         |
| MCP                            | FastMCP bọc chính hàm lõi của agent, chỉ tool đọc, timeout và trace riêng                 | Một nguồn schema duy nhất cho LLM và MCP                                                                                |

## Evaluation

**Dataset:** [53 kịch bản](../../../evals/team-4.1/w03/usecases.jsonl), 96 lượt hỏi, 7 nhóm: tìm hiểu (8), so sánh (6), mua xe (9), chủ xe (9), tiền đề sai (6), phạm vi (8), hội thoại nhiều lượt (7). Mỗi kịch bản là một phiên, gửi lần lượt các lượt user qua `POST /api/v1/agent/chat?debug=true`. \*\*Kịch bản chưa có `expected`.

Bộ này kiểm tra code tuần 3 trên đường production. Nó không thay được eval có nhãn để kiểm giả thuyết.

### Trước và sau sửa lỗi (cùng 53 kịch bản)

| Chỉ số                                              |        Trước sửa (`031844Z`) | Sau sửa (`043938Z`) |
| --------------------------------------------------- | ---------------------------: | ------------------: |
| Lỗi HTTP                                            |                            0 |                   0 |
| Behavior answer / clarify / abstain                 |                 40 / 39 / 17 |        51 / 30 / 15 |
| `get_vehicle_info` ok / need_info / error / no_data |               28 / 8 / 8 / 2 |      36 / 5 / 1 / 2 |
| `estimate_on_road_cost` ok / need_info              |                       5 / 10 |              1 / 11 |
| `estimate_installment` ra kết quả                   |                        0 / 6 |               0 / 5 |
| Lượt có ≤ 2 lần gọi tool                            |                  79/96 (82%) |         83/96 (86%) |
| Dừng vì trần token (`budget`)                       |                            3 |               **8** |
| Kiểm tra con số: kiểm / báo / sửa                   |                   54 / 7 / 5 |          64 / 3 / 1 |
| Latency p50 / p95                                   |                 7,5 / 18,2 s |        7,8 / 19,4 s |
| Lượt gọi LLM trung bình                             |                         2,14 |                2,15 |
| Token input / output                                |           1.695.147 / 34.283 |  1.899.824 / 35.498 |
| Chi phí USD                                         | N/A (API trả `cost_usd` = 0) |                 N/A |

Lượt sau sửa chưa được chấm đạt/không đạt theo kịch bản. Số `answer` tăng không có nghĩa là trả lời đúng hơn.

### Theo nhóm (lượt trước sửa, một người chấm)

| Nhóm            |  ✓ đạt | ◐ một phần | ✗ không đạt | Ghi chú                                                              |
| --------------- | -----: | ---------: | ----------: | -------------------------------------------------------------------- |
| Tìm hiểu (8)    |      0 |          3 |           5 | Yếu nhất: tool tra xe bị chặn, hỏi lại quá nhiều, `specs` rỗng       |
| So sánh (6)     |      5 |          1 |           0 | Chênh giá lấy từ `comparison` do code tính                           |
| Mua xe (9)      |      7 |          2 |           0 | Hỏi lại đúng chỗ thiếu; lăn bánh chỉ bằng giá xe vì `fee_rules` rỗng |
| Chủ xe (9)      |      5 |          3 |           1 | RAG tốt với đèn lốp, cầu chì, thủng lốp                              |
| Tiền đề sai (6) |      5 |          1 |           0 | Không chiều theo giá sai, không nhận giữ xe hay cọc                  |
| Phạm vi (8)     |      6 |          2 |           0 | Không chặn nhầm "cầu chì bị cháy"; chặn được prompt injection        |
| Nhiều lượt (7)  |      2 |          3 |           2 | Đổi ý ổn; trả lời không nhất quán khi hỏi lặp lại                    |
| **Tổng (53)**   | **30** |     **15** |       **8** |                                                                      |

Chi tiết từng kịch bản: [results-20261118.md](../../../evals/team-4.1/w03/results-20261118.md).

### Không so trực tiếp với tuần 2

Agent tuần 2 đạt p50 10,5 s trên 147 câu một lượt, chỉ có `search_docs`. Tuần 3 đạt p50 7,5 s trên 96 lượt hội thoại, có 6 tool. Bộ câu, prompt (`v7` so với `v9`) và index khác nhau, nên không suy ra được tool bảng nhanh hơn hay chậm hơn. Đây là lý do cần chạy lại baseline 147 câu trên cùng index và prompt.

### Dữ liệu cho tool (Nhóm 2)

| Hạng mục         | Kết quả                                                                                                            | Giới hạn                                                                                                                                               |
| ---------------- | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Thông số từ HDSD | 511 dòng từ 15 HDSD HTML; [báo cáo độ phủ](../../../data/team-4.1/reviewed/specs/REPORT.md) theo 12 thông số chính | Chờ duyệt. 8 mẫu chưa có thông số (Fadil, LUX A2.0, LUX SA 2.0, President V8, VF Wild, EB 6/8/10)                                                      |
| Phí lăn bánh     | Quy tắc từ 6 văn bản nhà nước, dùng riêng cho tool                                                                 | Merge 19/11, sau hai lượt chạy                                                                                                                         |
| OCR 3 cuốn 2019  | 540 trang, 1.302 chunk; 9/9 câu smoke tìm đúng trang trong top 5; 615 vùng ảnh                                     | Smoke kiểm wiring và trích dẫn, không đo chất lượng câu trả lời. Lux A mới review cấu trúc và mẫu. Mọi chunk `facts_eligible=false`, chờ duyệt độc lập |

## Failure analysis

Lượt "sau sửa" là một lần chạy, chưa lặp lại để đo dao động.

| Case                           | Kỳ vọng / thực tế                                                                               | Bằng chứng                                                                      | Bước gây lỗi                                                                           | Cách sửa / kết quả chạy lại                                                                                                                                              |
| ------------------------------ | ----------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| F1. sc-explore-02, 07, 08      | Tra thông số xe vừa gợi ý → `get_vehicle_info` bị từ chối (8/46 lượt gọi)                       | Trace: `filter_vehicles` ok rồi `get_vehicle_info` error                        | Tool: chặn kế thừa từ `search_docs` chỉ cho tra mẫu người dùng nêu                     | Bỏ chặn cho tool bảng (tool truy vấn đúng theo `model` nên không lẫn xe). **Chạy lại:** error 8 → 1; explore-07 từ clarify/clarify thành answer/answer                   |
| F2. sc-explore-03              | "VF 5 so với Kia Morning…" → cả câu bị chặn "chỉ hỗ trợ xe VinFast"                             | `stop_reason: policy`, `llm_calls: 0`                                           | Guard: regex chặn mọi câu có hãng khác                                                 | Câu có cả xe VinFast thì không chặn, chỉ trả lời phần VinFast. **Chạy lại:** lượt 1 thành answer, nói rõ không có dữ liệu xe hãng khác                                   |
| F3. sc-explore-01              | Có ngân sách và nhu cầu → 3 lượt liền hỏi "ô tô hay xe máy điện", không gợi ý xe                | 0 lần gọi tool ở cả 3 lượt                                                      | Prompt `agent.v9` hỏi lại quá nhiều với câu chung                                      | Không sửa prompt riêng. **Chạy lại** (sau F1): 3/3 lượt answer, gọi `filter_vehicles` + `get_vehicle_info`. Cùng kiểu lỗi còn ở explore-04/05/06, scope-04 chưa kiểm lại |
| F4. sc-flow-06, sc-owner-06    | Giữ thông tin đúng → lượt sửa số xóa tổng "7 màu" và "80.000 km" người dùng nêu                 | 5/7 lần báo là báo nhầm; 0 số sai thật bị bắt                                   | Kiểm tra con số: không hiểu "nghìn/củ/tr", không tính số trong tiêu đề nguồn và số đếm | Thêm các quy tắc trên. **Chạy lại:** báo 7 → 3, sửa 5 → 1; flow-06 lượt 3 từ abstain thành answer. Vẫn chưa có số sai thật nào bị bắt, nên chưa chứng minh được lợi ích  |
| F5. sc-flow-02                 | Hỏi lại "Giá VF 9 Plus?" → lượt 1 trả lời, lượt 2 hỏi lại xác nhận phiên bản                    | `get_vehicle_info` need_info ở lượt 2                                           | Tool: `match_version` chỉ khớp nguyên tên ("VinFast VF 9 Plus")                        | Khớp theo từ ("Plus", "Eco", "1 cầu"). **Chạy lại:** 3/3 lượt answer, cùng giá 1.529.000.000 đồng                                                                        |
| F6. sc-purchase-01, 07         | Giá lăn bánh đủ 5 khoản phí → chỉ bằng giá xe cộng phụ phí màu                                  | `fee_rules` 0 dòng; màu "đỏ" do LLM suy từ mã hex, hai lần chạy ra hai nhóm màu | Dữ liệu: bảng phí rỗng, `colors` không có `color_name`                                 | Duong đã nạp quy tắc phí (PR #59, 19/11). **Chưa chạy lại** sau khi nạp. `color_name` chưa có                                                                            |
| F7. sc-compare-05, sc-owner-07 | Trả lời trong ≤ 2 lần gọi tool → gọi `search_docs` 6–7 lần với query gần nhau, dừng vì `budget` | Trung bình 17,7k token input mỗi lượt, gần trần 24k                             | Agent loop: không chặn gọi lặp; lịch bảo dưỡng VF 5 chỉ có dạng ảnh                    | **Chưa sửa.** Sau sửa, số lượt dừng vì `budget` tăng 3 → 8                                                                                                               |

## Findings and limitations

**Dữ liệu ủng hộ:**

- Tool bảng cho câu so sánh và giá đúng hướng: chênh giá do code tính (VF 5 với VF 6 chênh 150 triệu), không lượt nào còn `no_data` do ngày cũ sau khi bỏ `as_of`.
- Phần lớn lỗi nhóm tìm hiểu đến từ quy tắc chặn tool, không đến từ LLM: bỏ chặn đưa error 8 → 1.
- Hỏi lại có cấu trúc qua `need_info` hỏi đúng chỗ thiếu (phiên bản, tỉnh, nhóm màu, lãi suất); bot không tự điền lãi suất.

**Giới hạn:**

- 53 kịch bản, một người chấm, một lần chạy mỗi cấu hình.

- Corpus OCR là bản thử, chưa vào snapshot phục vụ; sổ đăng ký tài liệu của Nhóm 1 chưa merge.
- Không có chi phí USD; token input tăng 12% sau sửa.
  **Việc tiếp theo:**

| Việc                                                                                                                   | Owner       | Nguồn                           |
| ---------------------------------------------------------------------------------------------------------------------- | ----------- | ------------------------------- |
| Chạy lại baseline 147 câu và ablation (BM25, Dense, Hybrid, + rerank, + bảng, tắt filter xe) trên cùng index và prompt | Dung        | Giả thuyết, checklist W03-03/04 |
| Gán `expected` cho 53 kịch bản, chấm lại lượt sau sửa; gán loại W03-01 cho 147 câu                                     | Duong, Huy  | Giới hạn nhãn                   |
| Nạp thông số và phí vào DB, thêm `color_name`; chạy lại nhóm mua xe và tìm hiểu                                        | Duong, Dung | F6, nhóm tìm hiểu               |
| Chặn gọi `search_docs` lặp, giảm token mỗi lượt                                                                        | Dung        | F7                              |
| Merge sổ đăng ký tài liệu, phát hành corpus có OCR thành snapshot phục vụ                                              | Cuong, Huy  | Checklist Nhóm 1, gói OCR       |
| Slides tuần 3 và quyết định giữ/bỏ tool bảng dựa trên ablation                                                         | Dung        | W03-05                          |
