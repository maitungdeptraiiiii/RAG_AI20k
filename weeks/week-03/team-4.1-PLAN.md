# Kế hoạch tuần 3 — Team 4.1: phân chia công việc theo nhóm

[Yêu cầu tuần 3](README.md) · [Tracker](team-4.1-TRACKER.md) · [Bài nộp](../../reports/week-03/team-4.1/README.md) · [Evaluation](../../docs/EVALUATION.md) · [Rubric](../../docs/ASSESSMENT.md)

Soạn ngày 2026-11-12 từ kết quả rà soát code và dữ liệu trên nhánh `docs/team-4.1/eval`. Trạng thái: bản nháp chờ chủ dự án duyệt.

## 1. Mục tiêu tuần

Một đường chat duy nhất (`POST /agent/chat`) trả lời năm use case (hỏi đáp, so sánh, tư vấn chọn xe, giá lăn bánh, trả góp) trên dữ liệu đọc từ database; mọi tài liệu kể cả ba cuốn scan và các hình không có chú giải đều tìm được; mọi request có trace và guard; luồng cập nhật có người duyệt chạy được một vòng; một lệnh eval in bảng theo tầng.

Phương pháp chuyên sâu nộp cho tuần 3: **bảng dữ kiện có cấu trúc + agent tự chọn tool theo loại câu hỏi** (function calling; không dùng LLM phân loại riêng). Chọn từ lỗi tuần 2: `compare` strict@5 0,38, `multi_hop` 0,00, giá lấy từ trang đại lý, câu tiền đề sai về giá đúng 1/3 lượt.

**Giả thuyết (chốt trước khi code, sáng ngày 1):** với câu thông số, giá, so sánh và tính toán, đọc bảng dữ kiện cho đúng giá trị và đúng đơn vị cao hơn Hybrid + rerank, rò số liệu sang xe khác bằng 0, latency p50 không quá 1,5 lần baseline; với câu thao tác và bảo hành, agent vẫn chọn tool tìm tài liệu (RAG) nên không tụt so với baseline.

## 2. Hiện trạng làm căn cứ

Từ rà soát ngày 2026-11-12 (chi tiết trong biên bản họp, không lặp lại ở đây):

- Hai đường agent song song; chỉ `/agent/chat` được đo. Guard, timeout, trace nằm ở đường kia.
- Index đang phục vụ (`03375488`, đã mask PII) khác index đã đo (`2b6fa32c`); prompt đang chạy `v8`, eval chạy `v7`.
- Không có sổ đăng ký tài liệu: 30 file YAML, 121 `doc_id`, trùng lặp chéo, 121/121 thiếu `effective_date`. Catalog xe đọc từ `vehicles.yaml` ở ba chỗ lúc chạy.
- Bảng dữ kiện gần như rỗng: chỉ có giá từ trang đại lý vinfastvn; không có extractor thông số, bảo hành, phí.
- 2.915 hình, 374 có chunk chú thích (12,8%). Ba cuốn HDSD 2019 chờ OCR, chưa có thư viện OCR.
- Bộ 147 câu chưa ai review; prompt đã chỉnh trên chính bộ này.

## 3. Phân nhóm

| Nhóm | Thành viên | Lớp phụ trách | Deliverable tuần 3 |
|---|---|---|---|
| 1 | Minh, Cường | Tài liệu, snapshot, giám sát, vận hành | Config tái lập (W03-04), README chạy lại (W03-05) |
| 2 | Dương, Huy | Nội dung: từ tài liệu thành dữ liệu; OCR; hình; bộ câu hỏi | Bộ ≥ 40 câu có nhãn và reviewer (W03-03), bảng độ phủ dữ liệu |
| 3 | Dũng | Agent, tool, MCP server, guard, eval, UI chat | Bảng loại câu hỏi → phương pháp (W03-01), phương pháp end-to-end (W03-02), ablation và failure case (W03-04), báo cáo và slides (W03-05) |

Reviewer chéo: Nhóm 1 review Nhóm 2 (schema dữ kiện khớp cột đăng ký), Nhóm 2 review Nhóm 3 (tool trả đúng dòng nguồn), Nhóm 3 review Nhóm 1 (migration và API không phá đường agent).

## 4. Nhóm 1 — Minh, Cường

### Phạm vi

Sổ đăng ký tài liệu trong DB, catalog xe trong DB, đời xe, luồng cập nhật có giám sát, vận hành.

### Việc theo ngày

| Ngày | Việc | Xong khi |
|---|---|---|
| 1 | Migration: bảng `vehicles` nạp một lần từ `vehicles.yaml`; `documents` thêm `source_tier`, `doc_family`, `model_year_from`, `model_year_to`, `status` (downloaded, needs_ocr, parsed, chunked, embedded, published, superseded, retired), `supersedes`. Bỏ ba chỗ đọc `vehicles.yaml` lúc chạy (`agent_service.py`, `tools/runtime.py`, `api/fakes.py`). Bỏ `export_snapshot` trong `LiveRetrievers.reload()`. Chốt schema với Nhóm 2 trước trưa. | Không còn `yaml.safe_load` trên đường request; khởi động API không ghi file vào `data/processed/`. |
| 2 | Lệnh nạp một chiều từ manifest vào sổ đăng ký, loại trùng (`manual_survey`, `shared-policies`, 20 mục PDF đã thay bằng HTML, President ingest hai lần). Gỡ 3 sổ pin xe máy điện và 14 trang vinfastvn khỏi tập phát hành (đổi `status`, không xóa dòng). Thêm route `GET /catalog/vehicles` mà frontend đang gọi. BM25 dựng từ DB thay vì `chunks.jsonl`. | `GET /documents` liệt kê đúng 51 tài liệu phát hành với trạng thái; trang danh mục trên UI chạy với backend thật. |
| 3 | API thêm, gỡ, thay phiên bản, ingest lại tài liệu; tài liệu `superseded` không còn được tìm mặc định. Ingest đời thứ hai cho VF 8 và VF 9 (nếu trang VinFast có). Luồng giám sát bước 1: kiểm tra checksum nguồn đổi → tạo candidate → diff dòng dữ kiện với bản đang kích hoạt. | Thay một sổ bảo hành bằng bản mới: bản cũ `superseded`, agent chỉ trích bản mới. Diff hiển thị được dòng giá thay đổi. |
| 4 | Màn hình duyệt: hàng chờ, diff, approve/reject có lý do, kích hoạt snapshot, rollback (trên `ReviewService` và `audit_log` đã có). Vận hành: xác thực và giới hạn tần suất cho `/ingest`, `/agent/chat`, `/tools/*`; `/health` kiểm tra DB và snapshot; cấu hình logging; handler lỗi ghi stack trace; Dockerfile; CI chạy `ruff` và unit test. | Diễn tập một vòng: nguồn đổi → đề xuất → duyệt → kích hoạt → rollback; mỗi bước có dòng audit. `docker compose up` dựng được API, DB, UI. |
| 5 | README vận hành, video demo dự phòng. Tập Q&A. | |

### Phụ thuộc

- Nhóm 2 cần schema cột `source_tier`, `doc_family`, đời xe trước trưa ngày 1.
- Nhóm 3 cần route catalog và API tài liệu trước ngày 3.

## 5. Nhóm 2 — Dương, Huy

### Phạm vi

Giá niêm yết và khuyến mãi đang hiệu lực, thông số, quy tắc bảo hành, phí; OCR; hình; bộ câu hỏi mới và review nhãn.

### Quyết định đã chốt với chủ dự án

- **Không nạp 30 văn bản khuyến mãi và 264 khoảng hiệu lực.** 30 văn bản này là chương trình khuyến mãi, không phải bảng giá. Chỉ nạp các chương trình đang hiệu lực tại hôm nay (thường 3–5 văn bản), và xây cơ chế quản lý hiệu lực cho chúng.
- **Giá niêm yết lấy từ vinfastvn.vn bằng quy trình thu thập dữ liệu tự động; không lưu tay giá từ trình duyệt.** Lưu URL, thời điểm thu thập và dòng nguồn cùng mỗi giá để truy xuất và kiểm tra.
- **Thông số phải phân biệt theo phiên bản và năm xe.** Dương đối chiếu hai nguồn hiện có: chương "Thông số kỹ thuật" trong HDSD và dữ liệu xe/phiên bản trên vinfastvn.vn. Ghi rõ mẫu xe, năm xe, phiên bản, giá trị, đơn vị, nguồn và vị trí trích dẫn; khi hai nguồn không đủ xác định năm/phiên bản hoặc mâu thuẫn thì đánh dấu chưa xác minh, không gộp thành một thông số chung. Không dùng brochure.
- Bỏ tool `document_versions`.

### Việc theo ngày

| Ngày | Dương | Huy |
|---|---|---|
| 1 | Thu thập tự động trang giá từng mẫu trên vinfastvn.vn; lưu snapshot/tài liệu `price_list` có URL và thời điểm thu thập. Bóc bảng phiên bản → giá niêm yết, VAT vào `prices` (ghi rõ thời điểm hiệu lực theo nguồn, kèm dòng nguồn). Không nhập hoặc lưu tay giá. Bắt đầu lập ma trận độ phủ thông số theo mẫu/năm/phiên bản từ HDSD và vinfastvn.vn. | OCR ba cuốn 2019 (Fadil, LUX A2.0, LUX SA 2.0) bằng OCR truyền thống, không dùng VLM; kiểm tra tay toàn bộ trang bảng thông số; ingest như PDF có chữ với `status: parsed` và ghi chú OCR. |
| 2 | Bảng `promotions`: `doc_id`, loại (thúc đẩy bán hàng, VinClub, sạc pin, chuyển đổi), `valid_from`, `valid_to`, `date_basis`, `models`, `condition`, `benefit`, `status` (upcoming, current, expired), `superseded_by`; mỗi dòng kèm trang và câu nguồn. Nạp 3–5 chương trình đang hiệu lực, khoảng hiệu lực lấy từ `sales_policy_validity_review.yaml` cho đúng các văn bản đó. Job hằng ngày: đánh dấu hết hạn; tạo review item khi chương trình tháng mới chưa được nạp hoặc không còn chương trình nào `current`. | **Spike hình, Huy là người tìm giải pháp, Dũng review.** Không chạy VLM hàng loạt. Đo trên HDSD VF 8 (299 ảnh): 114 ảnh đứng ngay sau tiêu đề mục con, 85 sau một câu hướng dẫn, 62 nối tiếp ảnh trước trong cùng chuỗi, 44 có bảng chú giải (phần đã xử lý). Cách làm: (1) sinh chú thích từ cấu trúc: tiêu đề mục + câu đứng trước ảnh, ảnh trong chuỗi mang cùng chú thích kèm thứ tự; (2) gộp ảnh trùng byte giữa các cuốn (2.903 → 2.351); (3) mỗi hình gắn `section_id` để khi trả lời trích mục nào thì hiện ảnh của mục đó; (4) chỉ phần còn lại không có tiêu đề hay câu đi kèm mới xét VLM, ước vài trăm ảnh, và chỉ sau khi có câu eval chứng minh cần. Sáng ngày 2 Huy kiểm tra cách (1) trên 100 ảnh mẫu, chiều chốt và viết code. |
| 3 | **Dương:** trích xuất và đối chiếu thông số kỹ thuật theo mẫu xe + năm xe + phiên bản từ HDSD và vinfastvn.vn vào `specs`, giữ đơn vị, chu trình đo nếu có, nguồn và vị trí trích dẫn; lập báo cáo độ phủ/mâu thuẫn, không tự suy ra khác biệt giữa các năm. Tiếp tục quy tắc bảo hành (thời hạn, km, loại trừ) từ 23 sổ vào `warranty_rules` và năm nhóm phí lăn bánh từ văn bản `.gov.vn`; thiếu nhóm nào thì ghi rõ, không điền số không nguồn. | Ingest corpus sau OCR với chunk config mới (bắt buộc vì đổi cấu hình hình). Đo lại 147 câu retrieval để chắc không tụt so với số tuần 2. Thay chuỗi `[biểu tượng]` trong parser HTML bằng tên icon từ từ điển icon đã có. |
| 4 | Cả hai: viết 60 câu mới cho giá, khuyến mãi đang hiệu lực, so sánh, lăn bánh, trả góp, tư vấn chọn xe, đời xe, hình, ba cuốn scan; chốt split, giữ một nửa làm tập mù không dùng để chỉnh prompt. Review chéo 147 câu cũ, ưu tiên nhóm nhỏ (`compare`, `multi_hop`, `false_premise`); phần chưa review ghi rõ. Tập kết quả chuẩn cho từng tool (không cần LLM). Báo cáo độ phủ dữ liệu theo xe. Phát hành snapshot tool. | |
| 5 | Phần dataset, nhãn và độ phủ trong báo cáo. Tập Q&A. | |

### Phụ thuộc

- Schema từ Nhóm 1 trước trưa ngày 1; cần biểu diễn mẫu xe, năm xe và phiên bản trên `specs` cùng provenance theo từng nguồn.
- Huy phải xong ingest lại corpus trước cuối ngày 3 để Nhóm 3 chạy ablation ngày 4 trên corpus mới.
- Kết quả spike hình (ngày 2) chỉ đánh giá chú thích ảnh dựa trên cấu trúc tài liệu; không dùng VLM. OCR ba cuốn scan là luồng riêng và cũng không dùng VLM.

## 6. Nhóm 3 — Dũng

### Phạm vi

Đường `/agent/chat`: tool, MCP server, guard, trace, eval, ablation, failure case; UI chat; báo cáo và slides.

### Việc theo ngày

| Ngày | Việc | Xong khi |
|---|---|---|
| 1 | Chốt một index và một prompt, chạy lại baseline trên đúng cái đang phục vụ. Thêm vào `/agent/chat`: guard phạm vi (viết lại `policy()`: không chặn "bình chữa cháy", "cầu chì bị cháy", "trả góp"), timeout tổng, trần token, lưu trace mọi request. Viết bảng W03-01: sáu loại câu hỏi (trực tiếp, metadata, tính toán, thời điểm, nhiều bước, không đủ dữ liệu) → phương pháp (RAG, bảng, nhiều tool, hỏi lại) → bằng chứng; gán loại cho 147 câu cũ. Viết giả thuyết vào báo cáo. | Baseline có số trên index đang chạy; mọi request có trace trong DB; W03-01 và giả thuyết có trong `report.md`. |
| 2 | Viết lại lớp tool thành 6 tool (định hướng MCP: mỗi tool một việc, không chồng chéo): tìm tài liệu (giữ bản có rerank), tra thông tin xe (nhận danh sách xe; đồng bộ thuộc tính, đơn vị, năm xe, phiên bản phía server; từ hai xe trở lên thì trả thêm chênh lệch do code tính, thay cho tool so sánh), lọc xe theo nhu cầu, lăn bánh, trả góp, tìm địa điểm. Phép tính lăn bánh và trả góp do code làm, LLM chỉ lấy tham số và viết câu trả lời. Quy tắc: thiếu thông tin thì dùng mặc định và ghi rõ giả định (mọi phiên bản, giá hôm nay, đời mới nhất); mọi tham số có mô tả; chuẩn hóa tỉnh, phiên bản, thuộc tính phía server; truy vấn SQL trực tiếp, không tải toàn bộ dataset và không dựng lại BM25 mỗi request. Không dùng router LLM: guard regex `policy()` chạy trước, agent tự chọn tool bằng function calling; ghi tool đã chọn vào trace để đối chiếu với nhãn W03-01. Nối vào `/agent/chat`. Expose sáu tool qua MCP server (FastMCP, `mcp==1.12.4`): hàm lõi dùng chung cho agent và MCP; MCP chỉ có tool đọc, có timeout và trace riêng. | 40 câu thật của năm use case trả lời được trong tối đa hai lượt gọi tool trên dữ liệu thật; MCP server liệt kê và gọi được sáu tool. |
| 3 | Tool lọc xe theo nhu cầu, trả góp (lãi suất người dùng nhập), lăn bánh (liệt kê khoản chưa có nguồn). Kiểm tra con số trong câu trả lời có nguồn, chỉ gắn cảnh báo và yêu cầu LLM sửa, không xóa cả câu như `evidence.py` hiện nay. Lệnh eval một dòng in bảng bốn tầng: dữ liệu, retrieval, tool, agent, có ngưỡng chặn. UI chat: streaming, bảng so sánh, bảng phí từng khoản, lịch trả góp, bước xác nhận trước khi tạo yêu cầu lái thử, nút phản hồi gắn trace. | Năm use case dùng được trên giao diện; lệnh eval chạy từ đầu tới cuối. |
| 4 | Chạy đủ cấu hình trên corpus mới: BM25, Dense, Hybrid RRF, Hybrid + rerank, Hybrid + rerank + bảng (agent đủ sáu tool). Ablation thay từng yếu tố: filter xe, rerank, bảng (tắt tool dữ kiện, chỉ còn tìm tài liệu), đời xe. Ghi config, commit, model, thời điểm, latency và chi phí theo nhóm câu. Ít nhất 5 failure case theo mẫu tám bước của EVALUATION.md. Sửa lỗi ưu tiên cao. | Bảng kết quả và failure case trong `report.md`. |
| 5 | Báo cáo theo template, 5–10 slide, demo trực tiếp, kết luận giữ hay bỏ tool dữ kiện dựa trên số. Cả team tập Q&A. | |

### Phụ thuộc

- Dữ liệu `prices`, `specs` từ Nhóm 2 từ ngày 2; `promotions`, `warranty_rules`, `fee_rules` từ ngày 3.
- Corpus mới từ Huy trước ngày 4.
- Nếu ngày 3 trượt, chuyển phần UI chat sang Nhóm 1 ngày 4.

## 7. Mốc đồng bộ chung

| Mốc | Nội dung |
|---|---|
| Trưa ngày 1 | Schema sổ đăng ký và bảng dữ kiện chốt giữa Nhóm 1 và 2. Giả thuyết và bảng W03-01 chốt. |
| Hết ngày 1 | Baseline đã chạy trên đúng index đang phục vụ. |
| Hết ngày 2 | Giá niêm yết và thông số có trong DB cho ít nhất 10 xe; agent trả lời được câu giá và so sánh trên UI. |
| Hết ngày 3 | Corpus mới (có OCR, có hình) ingest xong, retrieval không tụt; đủ 6 tool; không còn đọc YAML lúc chạy. |
| Hết ngày 4 | Bảng kết quả đủ cấu hình, failure case, độ phủ dữ liệu; luồng duyệt chạy được một vòng. |
| Ngày 5 | Nộp bài theo [mẫu báo cáo](../../templates/WEEKLY-REPORT.md); commit trước demo. |

## 8. Rủi ro

| Rủi ro | Xử lý |
|---|---|
| Ingest lại toàn corpus ngày 3 chậm | Chú thích từ cấu trúc không gọi API nên nhanh; nếu vẫn chậm, phát hành corpus mới cho HDSD trước, sổ bảo hành giữ hash cũ. |
| Chú thích từ cấu trúc sai với ảnh không liên quan tới tiêu đề | Huy đo trên 100 ảnh mẫu trước khi viết code; ngưỡng chấp nhận chốt trước khi đo; câu eval về hình (ngày 4) là bằng chứng cuối. |
| OCR sai số liệu mà câu vẫn trôi chảy | Kiểm tra tay toàn bộ trang bảng thông số; sai thì ghi failure case loại "dữ liệu". |
| Không tìm đủ văn bản phí nhà nước | Tool lăn bánh trả kết quả một phần, liệt kê khoản thiếu; báo cáo ghi rõ. |
| Chỉ hai người review nhãn trong một ngày | Ưu tiên 60 câu mới và các nhóm nhỏ; phần còn lại ghi "chưa review". |
| Nhóm 3 một người, tải nặng nhất | Chuyển UI chat sang Nhóm 1 ngày 4 nếu cần. |
| Q&A cá nhân 20% điểm | Mỗi người giải thích được toàn pipeline, không chỉ phần mình; ablation ngày 4 phải trả lời được "reranker có tìm được tài liệu ngoài candidate không", "khi nào metadata hơn semantic", "chất lượng tăng nhưng latency gấp ba thì sao" bằng số của chính mình. |

## 9. Để lại sau tuần này

- Lịch sử giá và khuyến mãi quá khứ (ngoài các chương trình đang hiệu lực).
- Tư vấn vay theo chính sách tài chính chính thức (tuần này trả góp chỉ tính theo lãi suất người dùng nhập).
- Quy tắc mask PII cho số công khai: chờ chủ dự án chốt; trong lúc chờ, index phục vụ và index đo phải là một.

## 10. Chờ chủ dự án xác nhận

1. ~~Nguồn giá niêm yết~~ — đã chốt: thu thập dữ liệu từ vinfastvn.vn, không lưu tay giá.
2. Chỉ ô tô: bỏ chương trình cho xe máy điện và phần mềm VF eStore khỏi tập khuyến mãi.
3. Khi văn bản khuyến mãi không ghi tính theo ngày cọc hay ngày hóa đơn: dùng ngày hôm nay, chỉ hỏi lại khi hai cách cho kết quả khác nhau.
4. ~~Quyền lưu tay giá/chạy VLM~~ — không áp dụng: giá lấy từ vinfastvn.vn; OCR ba cuốn scan không dùng VLM.
