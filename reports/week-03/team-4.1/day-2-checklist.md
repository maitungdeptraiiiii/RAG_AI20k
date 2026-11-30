# Checklist ngày 2 — Nhóm 3 (Dũng)

Nguồn: [team-4.1-PLAN.md](../../../weeks/week-03/team-4.1-PLAN.md), việc ngày 2 và mốc "Hết ngày 2".

**Xong khi:**

- 40 câu thật của năm use case trả lời được trong tối đa hai lượt gọi tool, trên dữ liệu thật.
- Agent trả lời được câu giá và câu so sánh trên UI.
- MCP server liệt kê và gọi được sáu tool.

## 1. Việc tồn từ ngày 1

- [ ] Xác nhận có dòng trong bảng `traces` (một request `policy`, một request bình thường)
- [ ] Kiểm trần token trên API (`max_total_tokens: 500` tạm thời), hoặc tick kèm ghi chú "kiểm bằng unit test"
- [ ] Ghi bước `llm` vào trace khi lượt LLM bị timeout cắt
- [ ] Chạy baseline trên `03375488` + `v8`
- [ ] Gán loại W03-01 cho bộ eval (dùng `evals/team-4.1/review/label-w03-01.html`)

## 2. Chọn tool (không dùng router LLM)

> Quyết định của team: bỏ router dùng LLM. Với sáu tool, function calling của agent đủ chọn tool; router riêng tốn thêm một lượt LLM mà không đổi được gì phía sau.

- [ ] Giữ guard regex `policy()` chạy trước agent (injection, hãng xe khác, nguy hiểm rõ ràng)
- [ ] Prompt hướng dẫn chọn tool: câu số liệu, giá, so sánh dùng tool tra xe; câu thao tác, bảo hành dùng tìm tài liệu
- [ ] Mô tả từng tool nêu rõ khi nào dùng và khi nào không dùng; bật strict schema
- [ ] Ghi tool đã chọn vào trace
- [ ] Đo chọn tool: đối chiếu tool trong trace với nhãn W03-01 (ví dụ câu metadata mà gọi tìm tài liệu là chọn sai)

## 3. Sáu tool

| #   | Tool                | Ghi chú                                      | Xong |
| --- | ------------------- | -------------------------------------------- | ---- |
| 1   | Tìm tài liệu        | Giữ bản có rerank                            | [ ]  |
| 2   | Tra thông tin xe    | Nhận danh sách xe (`models: list`); thông số, giá theo mẫu xe, năm xe, phiên bản; đồng bộ thuộc tính, đơn vị, mặc định phía server; từ hai xe trở lên trả thêm chênh lệch do code tính | [ ]  |
| 3   | Lọc xe theo nhu cầu |                                              | [ ]  |
| 4   | Lăn bánh            | Nhận xe + tỉnh, tự tra giá trong code; trả bảng phí từng khoản, ghi khoản chưa có nguồn | [ ]  |
| 5   | Trả góp             | Nhận xe, tỷ lệ vay, kỳ hạn, lãi suất người dùng nhập; trả lịch trả góp | [ ]  |
| 6   | Tìm địa điểm        |                                              | [ ]  |

> Quyết định của team:
> - Bỏ tool so sánh: tool tra thông tin xe nhận danh sách xe và tính chênh lệch, nên một câu so sánh chỉ cần một lượt gọi; số liệu giữa các xe đồng bộ ở server (chống rò số liệu sang xe khác). Tránh hai tool chồng chéo khiến client MCP không biết gọi tool nào.
> - Giữ riêng lăn bánh và trả góp: định hướng MCP, mỗi tool một việc, client khác gọi độc lập được, test được bằng bộ input/output chuẩn không cần LLM. Phép tính do code làm, LLM chỉ lấy tham số và viết câu trả lời.

## 4. Quy tắc cho mọi tool

- [ ] Thiếu thông tin thì dùng mặc định và ghi rõ giả định (mọi phiên bản, giá hôm nay, đời mới nhất)
- [ ] Mọi tham số có mô tả
- [ ] Chuẩn hóa tỉnh, phiên bản, thuộc tính phía server
- [ ] Truy vấn SQL trực tiếp; không tải toàn bộ dataset, không dựng lại BM25 mỗi request

## 5. Nối vào `/agent/chat`

- [ ] Nối sáu tool vào `/agent/chat`
- [ ] Giữ guard, timeout, trần token, trace của ngày 1

## 5b. MCP server

- [x] Thêm dependency `mcp==1.12.4` (resolve cùng `requirements.txt`, giữ starlette 0.41.3)
- [ ] Hàm lõi của sáu tool dùng chung cho agent và MCP (schema Pydantic là nguồn sự thật duy nhất)
- [ ] Bọc sáu tool bằng FastMCP
- [ ] Giới hạn riêng cho MCP: chỉ tool đọc, timeout từng tool, ghi trace mỗi lần gọi
- [ ] Thử bằng MCP Inspector hoặc Claude Desktop

## 6. Phụ thuộc Nhóm 2

- [ ] Giá niêm yết và thông số có trong DB cho ít nhất 10 xe (cần cho tool tra xe, lăn bánh, trả góp)

## 7. Kiểm tra cuối ngày

- [ ] 40 câu thật của năm use case: tối đa hai lượt gọi tool
- [ ] Câu giá và câu so sánh trả lời được trên UI
- [ ] `ruff check .` và `python -m pytest tests/unit -q` pass

## Thứ tự đề xuất

1. Tool tra thông tin xe (làm bản nhận danh sách xe và tính chênh lệch ngay từ đầu, vì nó thay cho tool so sánh; phụ thuộc dữ liệu Nhóm 2, nên làm sớm để phát hiện thiếu dữ liệu)
2. Lăn bánh, trả góp
3. Tìm địa điểm, lọc xe theo nhu cầu
4. MCP server bọc sáu tool
