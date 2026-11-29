# Báo cáo tuần 4 — Team 4.2

## Scope and version

- **Team:** 4.2 — mở rộng hệ thống kiểm tra hợp đồng thành rule engine đa miền, có thể giải thích kết quả và liên kết căn cứ pháp luật theo phiên bản hiệu lực.
- **Mục tiêu tuần:** xây dựng rule engine ba trị với hai cách thực thi tương đương (`Reference`, `Network`); cấu hình luật theo gói YAML; hỗ trợ hồ sơ nhiều văn bản; mở rộng các gói luật lao động, dân sự/vay/thuê, thương mại và bảo vệ người tiêu dùng; hoàn thiện luồng Studio, đánh giá và benchmark.
- **Phạm vi commit:** từ `046042d0e321fde874630c05a280ff3a633f2f43` đến `18d54de`, chỉ tổng hợp commit chức năng/tài liệu không phải merge.
- **Thành viên và đóng góp:**

| Ký hiệu | Họ tên | Đóng góp chính | Commit |
|---|---|---|---|
| A | Mai Phan Anh Tùng | Lõi rule engine ba trị, hai evaluator Reference/Network, loader YAML, sáu gói luật và dữ kiện theo gói. | `046042d` |
| B | Nguyễn Quốc Tuấn | Bản liệt kê rule có căn cứ nguyên văn, gold label và hồ sơ mẫu Rete cho sáu gói. | `50d2358` |
| C | Lương Quang Huy | Bổ sung kho luật/Legal Graph, phân loại loại hợp đồng, hồ sơ nhiều văn bản, WorkingObject, bridge theo pack và agent graph. | `ef807f8`, `39247e6`, `bfe4ac4`, `38850ac`, `3a88a60`, `d587fb6` |
| D | Nguyễn Anh Tú | Contract Dossier Studio, API/luồng chọn pack và phân tích hồ sơ, Q&A kiểm chứng evidence, dữ liệu demo và kiểm thử giao diện. | `375087a` |
| E | Nguyễn Gia Khánh | Báo cáo nạp luật, harness eval theo pack và benchmark hai trục cho rule engine. | `18d54de` |

- **Đã hoàn thành:**
  - Tách rule engine khỏi bridge cũ; dùng logic bốn trạng thái kết quả `PASS`/`FAIL`/`UNKNOWN`/`NOT_APPLICABLE`. `UNKNOWN` được giữ lại khi thiếu dữ kiện thay vì đoán kết luận pháp lý.
  - Có hai evaluator cùng ngữ nghĩa: `Reference` tính trực tiếp để làm chuẩn đối chiếu; `Network` giữ mạng phụ thuộc để cập nhật tăng dần khi facts hoặc đối tượng trong hồ sơ thay đổi.
  - Chuẩn hóa gói luật YAML: `kinds.yaml` mô tả dạng concept/slot hợp lệ; `pack.yaml` khai báo loại hợp đồng, units, user facts, derived facts và object types; `concepts.yaml` khai báo concept, rule và anchor pháp lý. Sáu pack được đánh giá gồm `labor`, `civil_general`, `civil_loan`, `civil_lease`, `commercial`, `consumer`.
  - Mở rộng từ một hợp đồng sang dossier nhiều văn bản. `WorkingObject` biểu diễn hợp đồng/phụ lục và quan hệ tham chiếu; rule xuyên văn bản có thể kiểm tra theo chủ thể, mốc thời gian và thay đổi từ phụ lục.
  - Bổ sung nhận diện loại hợp đồng, bridge nhận pack, Contract Graph/Legal Graph và kiểm tra anchor. LLM chỉ dùng ở biên trích xuất/nhận diện; quyết định rule vẫn do engine xác định theo facts đã kiểm chứng.
  - Hoàn thiện Contract Dossier Studio: tải nhiều tài liệu, nhận diện loại, cho người dùng xác nhận thông tin, trích xuất dossier facts, dựng đối tượng và chạy engine; kết quả có evidence để tiếp tục hỏi đáp/kiểm chứng.
  - Hoàn thiện K1–K3: báo cáo kho luật, eval theo gold và benchmark hai trục (số rule; số đối tượng trong dossier).
- **Chưa hoàn thành / chưa thể kết luận:**
  - Chưa có căn cứ để coi kết quả gold là tư vấn pháp lý hay độ chính xác trên hợp đồng thực tế: gold/review pháp lý vẫn cần người duyệt độc lập.
  - LLM trích xuất PDF/DOCX thật còn có thể bỏ sót hoặc chuẩn hóa sai slot; khi không chắc hệ thống chủ động trả `UNKNOWN`, nhưng vẫn cần UI chỉ rõ dữ kiện nào phải xác nhận.
  - Một số gói chưa khai báo `object_types`, nên luồng dossier nhiều văn bản chưa áp dụng đồng đều cho mọi miền; UI cũng chưa khai thác đầy đủ `shared_clauses` và `presence_only` từ backend.
  - Chuỗi sửa đổi của một số văn bản pháp luật và việc đối chiếu Legal Graph/Neo4j thật vẫn cần tiếp tục cập nhật; logic phụ lục sửa thời hạn trong demo lao động còn có ca trả `UNKNOWN`.
- **Commit/snapshot/cấu hình:** kết quả eval/benchmark dùng fixture và gold trong repository. Báo cáo kho luật K1 dùng snapshot `s20261123071410-54f166`; benchmark seed `0`, chạy một máy Windows 16 nhân. Các số thời gian vì vậy là tham khảo theo bậc độ lớn, không phải SLA production.
- **Chạy lại:**

  ```powershell
  cd app/team-4.2
  python scripts/legal_ingest_report.py
  python scripts/eval_rule_engine.py
  python scripts/bench_rule_engine.py --seed 0
  python -m pytest -q tests/test_rules_*.py tests/test_bench_*.py tests/test_contract_dossier_api.py
  ```

  Kết quả tham chiếu nằm tại [K1 legal ingest](../../../evals/team-4.2/results/w04-rule-engine/legal_ingest.md), [K2 benchmark](../../../evals/team-4.2/results/w04-rule-engine/bench/summary.md) và [K3 eval](../../../evals/team-4.2/results/w04-rule-engine/eval/summary.md). Slides: `slide.pdf`; video demo: N/A.

## Design decisions

| Bài toán | Lựa chọn | Phương án đã cân nhắc | Trade-off |
|---|---|---|---|
| Thiếu dữ kiện | Logic ba trị ở cấp điều kiện và bốn trạng thái kết quả ở cấp rule; thiếu dữ kiện trả `UNKNOWN` + câu hỏi tiếp theo | Ép thiếu dữ kiện thành pass/fail | An toàn hơn, không kết luận quá mức; đổi lại cần người dùng/LLM bổ sung facts. |
| Tối ưu rule engine | Giữ `Reference` làm chuẩn ngữ nghĩa và `Network` cho phiên cập nhật tăng dần | Chỉ dùng Network hoặc chỉ tính lại toàn bộ | Dễ kiểm chứng hai implementation cùng kết quả; Network có thêm chi phí biên dịch và trạng thái phiên. |
| Mở rộng miền luật | Khai báo pack/concept bằng YAML, có validation qua `kinds.yaml` | Viết if/else và prompt riêng cho từng miền | Thêm miền/rule chủ yếu là dữ liệu có cấu trúc; schema YAML cần được quản trị chặt. |
| Nhiều hợp đồng/phụ lục | Dossier + `WorkingObject` và rule xuyên đối tượng | Nối tất cả facts thành một hợp đồng phẳng | Giữ provenance và quan hệ sửa đổi; trích xuất/ghép phụ lục khó hơn. |
| LLM và quyết định pháp lý | LLM chỉ nhận diện loại/trích facts/slot và đưa evidence; engine quyết định rule | Để LLM suy luận trực tiếp vi phạm | Kết quả có thể tái lập và giải thích; chất lượng vẫn phụ thuộc bước trích xuất. |
| Căn cứ luật | Nối runtime từ `concept_id` sang anchor trong Legal Graph, theo ngày review | Gộp vật lý Contract Graph và Legal Graph | Giảm sao chép, giữ được version/effectivity; anchor sai hoặc thiếu sẽ làm evidence không đầy đủ. |

## Evaluation

### Độ đúng của rule engine theo gold (K3)

Harness chạy ba engine trên 166 nhãn gold thuộc năm pack đang có fixture. `Reference` và `Network` khớp **166/166 (100%)**, không có ca sai hay thiếu kết quả. Engine legacy đạt 164 kết quả đúng nhưng thiếu 18 kết quả rule xuyên đối tượng của pack `labor`, vì không nhận `WorkingObject`. Đây là bằng chứng cho việc dossier/object layer thực sự cần thiết, không chỉ là thay đổi giao diện.

| Engine | Đúng | Sai | Thiếu kết quả | Tổng nhãn | Nhận xét |
|---|---:|---:|---:|---:|---|
| Legacy bridge | 164 | 0 | 18 | 182 | Thiếu rule xuyên đối tượng lao động. |
| Reference | 166 | 0 | 0 | 166 | Chuẩn đối chiếu. |
| Network | 166 | 0 | 0 | 166 | Cùng kết quả Reference. |

Phân loại loại hợp đồng trong bảng eval không chạy nhầm pack ở các fixture labor, loan, lease, commercial và consumer. Tuy nhiên đây là tập mẫu nội bộ; chưa đủ để suy ra độ chính xác nhận diện ngoài thực tế.

### Kho luật và anchor (K1)

Báo cáo K1 xác nhận 11/11 văn bản mục tiêu có trong snapshot và ngày hiệu lực khớp với kỳ vọng. Legal Graph sau đó được dùng để giải anchor từ rule sang điều/khoản văn bản. Các quan hệ sửa đổi của Luật Thương mại 2005, Nghị định 95/2024 và Nghị định 96/2024 từng là điểm cần rà soát; không nên diễn giải bảng này như xác nhận đầy đủ toàn bộ chuỗi pháp luật.

### Benchmark Reference và Network (K2)

Benchmark chạy sáu kịch bản trên hai trục: số rule (đến 10.000) và số đối tượng trong dossier (đến 100). Toàn bộ 260 dòng của seed 0 cho kết quả Reference/Network giống nhau. Network có lợi rõ khi **giữ session rồi cập nhật**, không phải trong mọi thao tác.

| Tình huống | Kết quả quan sát |
|---|---|
| Cập nhật 1 fact, 500–2.000 rule | Network nhanh hơn khoảng 8–10 lần; ở 10.000 rule khoảng 100 lần trong số đo này. |
| `next_questions()` | Network nhanh hơn khoảng 20 lần (net/ref 0,03–0,06). |
| Đánh giá lần đầu / 100 dossier dùng chung | Hai engine gần ngang nhau (net/ref 0,86–1,13); Network không tự động nhanh hơn. |
| Thay một object, 100 object/dossier | Network khoảng 0,15–0,20 lần thời gian Reference trong các case đo. |
| Biên dịch mạng | Network tốn thêm khoảng 0,6 ms với labor và 140–160 ms với 10.000 rule; YAML loader 10.000 rule mất 17–19 giây, là chi phí khác engine. |

Số liệu chỉ là một lần chạy seed 0 trên một máy, nên dùng để so xu hướng, không dùng làm cam kết hiệu năng.

### Trích xuất/gắn concept

Luồng phân tích tách rõ hai tầng: classifier/tagger có thể gọi LLM để nhận diện loại hợp đồng, trích slot và quote; rule engine nhận facts đã chuẩn hóa để suy luận xác định. Vì vậy rule không “học” hoặc thay đổi theo câu trả lời LLM, nhưng nếu extraction thiếu/sai thì kết quả chuyển thành `UNKNOWN` hoặc cần người dùng xác nhận lại.

## Failure analysis

| Case | Kỳ vọng / thực tế | Nguyên nhân | Cách xử lý / trạng thái |
|---|---|---|---|
| Legacy với dossier lao động | 18 rule xuyên đối tượng bị `MISSING` | Engine cũ chỉ nhận facts của một hợp đồng, không nhận `WorkingObject` | Reference/Network xử lý đủ 166/166 gold; legacy chỉ giữ để đối chiếu. |
| Phụ lục sửa thời hạn | Có thể ra `UNKNOWN` thay vì phát hiện vi phạm | Trích xuất chỉ giữ giá trị sau sửa hoặc không xác định đúng điều khoản bị sửa (`modifies`) | Đã xác định hướng sửa; cần cải thiện extractor/object builder. |
| Lãi suất không có/không chuẩn hóa đơn vị | Không được báo vi phạm sai, nhưng người dùng có thể chưa nhận được câu hỏi phù hợp | Không quy đổi được `%/năm`, `%/tháng` hoặc slot chuẩn hóa thất bại | Giữ `UNKNOWN` an toàn; bổ sung cảnh báo và UX xác nhận đơn vị. |
| Gói không có `object_types` | Dossier không tạo được object cho rule xuyên văn bản | Cấu hình pack chưa đồng đều | Bổ sung schema object và fixture dossier cho các pack còn thiếu. |
| UI kết quả | Backend có dữ liệu gộp vi phạm/cờ presence nhưng UI chưa hiển thị | Studio SSE chưa dùng `shared_clauses`, `presence_only` | Hoàn thiện lớp trình bày trước khi coi UI là báo cáo pháp lý hoàn chỉnh. |

## Findings and limitations

**Kết quả được dữ liệu hỗ trợ:** Team đã chuyển rule engine từ luồng kiểm tra một hợp đồng sang nền tảng có pack YAML, facts theo pack, hồ sơ nhiều văn bản và hai evaluator có thể đối chiếu. Trên 166 gold label hiện có, Reference và Network cùng đạt 100%; Network có ưu thế rõ khi người dùng lần lượt bổ sung facts hoặc thay đổi một phần dossier. Contract Dossier Studio tạo được luồng người dùng từ upload, xác nhận, phân tích đến xem evidence và hỏi tiếp.

**Giới hạn/rủi ro:** Gold, fixture và benchmark đều là dữ liệu nội bộ; 100% ở đây chỉ là độ khớp với gold hiện có, không phải xác nhận pháp lý độc lập hoặc độ đúng trên hợp đồng thật. Benchmark chưa phải đo tải đồng thời và số liệu chỉ có một máy/seed. LLM ở bước extraction/classification có thể thiếu evidence; bộ engine an toàn bằng cách trả `UNKNOWN`, nhưng UX phải giúp người dùng hiểu và bổ sung facts. Một phần chain sửa đổi luật, dossier object types và giao diện trình bày vẫn chưa hoàn thiện.

**Hành động tiếp theo**

| Việc | Owner |
|---|---|
| Duyệt độc lập rule inventory, gold và các ca fail/unknown bằng người có chuyên môn pháp lý; bổ sung holdout đã ẩn danh | Nguyễn Quốc Tuấn + Team |
| Hoàn thiện trích xuất phụ lục (`modifies`, term, hiệu lực) và object types cho các pack | Lương Quang Huy + Mai Phan Anh Tùng |
| Hiển thị câu hỏi thiếu facts, `shared_clauses`, `presence_only` và trạng thái evidence rõ ràng trong Studio | Nguyễn Anh Tú |
| Chạy benchmark lặp nhiều seed/máy, bổ sung concurrent-load và công bố cấu hình tái lập đầy đủ | Nguyễn Gia Khánh |
| Rà soát/cập nhật chain sửa đổi văn bản và Neo4j snapshot trước mỗi đợt đánh giá mới | Lương Quang Huy + Nguyễn Gia Khánh |

