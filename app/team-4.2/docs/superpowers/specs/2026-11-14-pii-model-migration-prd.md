# PRD — Context-aware PII masking cho RAG luật Việt Nam

Ngày: 14/11/2026 (Asia/Saigon). Status: **Implemented for staging; production gates open**. Đây là PRD baseline của Phase 2, giữ các target trước triển khai để đối chiếu nghiệm thu.

Cập nhật sau yêu cầu triển khai: đã có implementation staging và [task tracker](../../plans/2026-11-14-pii-model-implementation.md), [runbook](../../PII_MODEL_RUNBOOK.md), [evaluation report](../../../../../evals/team-4.2/results/pii-migration/REPORT.md). Các ngưỡng bên dưới được giữ nguyên; chưa đóng release gate hay phê duyệt production.

Căn cứ: [Context review / Phase 1](../../plans/2026-11-14-pii-migration-context.md), [PII hiện tại](../../plans/week-02/W02-02f-pii.md), [workflow tuần 3](../../WORKFLOW_WEEK_3.md), [evaluation policy](../../../../../docs/EVALUATION.md).

## 1. Problem Statement

PII hiện được nhận diện bằng regex, từ khóa và header bảng. Cách này giữ tốt định dạng số quen thuộc nhưng có thể bỏ sót tên không có nhãn, địa chỉ, cách viết không chuẩn, nội dung Việt–Anh và lỗi OCR. Mở rộng từng mẫu khó kiểm soát regression. Các luồng dùng detector khác nhau hoặc gọi trực tiếp agent có nguy cơ bỏ qua lớp bảo vệ.

Model có thể cải thiện nhận diện ngữ cảnh nhưng vẫn có FN/FP, sai ranh giới và giới hạn độ dài. Che nhầm ngày hiệu lực, địa bàn áp dụng, mức tiền hoặc tên luật có thể làm giảm chất lượng RAG. Chưa có bằng chứng ứng viên nào tối ưu trên dữ liệu dự án/RTX 3050 4 GB.

Mục tiêu sản phẩm là **phủ toàn bộ các loại PII trong policy và không để PII thuộc policy đi tới các bề mặt bị cấm**. “100%” chỉ nghiệm thu được trên bộ kiểm thử hữu hạn đã chốt; không cam kết không bao giờ bỏ sót trên mọi dữ liệu thực tế.

## 2. Người dùng, phạm vi và giả định

- Người dùng chat luật, người tải hợp đồng riêng, người vận hành kho luật và reviewer chất lượng.
- Đã chốt: nhận diện PII chạy nội bộ; GPU RTX 3050 4 GB. Các API RAG khác chỉ nhận nội dung đã qua policy.
- Giả định đề xuất: một model worker trong một tiến trình, tối đa 2 chat đồng thời và 1 ingest job có queue giới hạn; ưu tiên chat. Chưa có SLO đa máy hoặc yêu cầu HA 24/7.
- Owner triển khai/vận hành: integration owner Team 4.2; reviewer khác author. Tên người và lịch bảo trì cần gán ở Phase 3.
- Phạm vi: text từ ingest, câu hỏi/history, temporal, agent, payload hợp đồng, graph/index/context dẫn xuất, log/cache/error/evaluation runner và metadata tự do có thể chứa PII.
- Không gồm ở bản đầu: training model từ đầu; microservice phân tán; che pixel/chữ ký/khuôn mặt trong ảnh; tự xóa dữ liệu cũ; chứng nhận tuân thủ pháp lý. Ảnh riêng tư phải dùng OCR local hoặc bị từ chối trước upload ra dịch vụ ngoài.

## 3. Proposed Solution và lựa chọn kiến trúc

**Khuyến nghị: Transformer PII/NER chạy local + regex bổ trợ cho trường có cấu trúc + policy theo luồng, dùng chung lớp placeholder hiện tại.** Model phát hiện span; code thực hiện che/mở che. Không để model sinh lại cả văn bản vì có thể sửa mất nội dung pháp luật.

| Phương án | Trade-off và quyết định đề xuất |
|---|---|
| Hybrid Transformer + rules | Phù hợp nhận diện tên/địa chỉ tự do, tận dụng quy tắc số VN và `MaskState`; thêm chi phí inference và hợp nhất span. Ưu tiên đánh giá. |
| Chỉ Transformer | Ít quy tắc thủ công hơn nhưng có thể mất các ca số đã nhận diện tốt, tăng FN do ngưỡng/ranh giới. Chạy ablation, chưa chọn làm mặc định. |
| Presidio + model/rules | Có abstraction recognizer/policy, không tự mang lại model tiếng Việt tốt. Cân nhắc khi cần nhiều recognizer; hiện thêm adapter trực tiếp giúp giảm thay đổi trong codebase thuần Python. |

### Model selection gate

Đánh giá cùng dataset/policy: regex hiện tại; từng model đơn; từng model + rules. Shortlist đầu tiên:

| Ứng viên | Căn cứ và điều cần kiểm tra |
|---|---|
| `AITeamUIT/gliner2-pii500k-final-model` | Model card công bố tiếng Việt và khoảng 0.3B tham số; thiếu điểm tiếng Việt riêng trong card đã xem. Cần xác minh API/offset, label mapping, runtime và mức VRAM. [Nguồn](https://huggingface.co/AITeamUIT/gliner2-pii500k-final-model). |
| `OpenMed/OpenMed-PII-Vietnamese-SuperClinical-Base-184M-v1` | Token classification tiếng Việt; card công bố micro F1 0.7343, precision 0.7198, recall 0.7494 trên AI4Privacy + synthetic. Điểm tự báo cáo này không phải chất lượng pháp luật; cần kiểm tra config/nhãn và domain shift. [Nguồn](https://huggingface.co/OpenMed/OpenMed-PII-Vietnamese-SuperClinical-Base-184M-v1). |

Không chọn theo nhãn “production-ready” hoặc bảng xếp hạng khác test set. Pin revision/checksum, license, tokenizer, dependency và kiểm tra tải local trước benchmark. Nếu cả hai không đạt, tiếp tục khảo sát hoặc fine-tune bằng dữ liệu được phép; không hạ ngưỡng nghiệm thu sau khi xem holdout.

[Presidio Analyzer](https://data-privacy-stack.github.io/presidio/analyzer/) hỗ trợ kết hợp NER, regex và custom recognizer; đó là framework điều phối, không thay thế việc đánh giá tiếng Việt.

## 4. Policy PII đề xuất

| Nhóm | Cách xử lý |
|---|---|
| email, phone, CCCD/CMND, bank, MST | Giữ khả năng hiện tại; thêm model và ngữ cảnh. MST doanh nghiệp vẫn che mặc định để tương thích; ngoại lệ công khai phải là policy có version, được review. |
| person name, private address | Bổ sung tên tự do và địa chỉ nơi ở/liên hệ của cá nhân. Giữ thông tin địa bàn pháp lý cần cho tra cứu dưới dạng trường cấu trúc tối thiểu; không gửi lại địa chỉ đầy đủ. |
| birth date, passport, insurance ID | Bổ sung vào taxonomy bắt buộc và benchmark; nhãn tổng quát NATIONAL_ID không tự suy thành CCCD nếu thiếu căn cứ. |
| Ngày ký/hiệu lực, số hiệu, Điều/khoản, mức phạt, tên cơ quan/luật | Giữ khi đúng vai trò dữ kiện pháp lý; không mask đồng loạt DATE/MONEY/LOCATION/ORGANIZATION. Dữ liệu tài chính riêng gắn cá nhân ngoài policy ban đầu cần ghi rõ là hạn chế, không tự nhận đã bảo vệ. |

Phân biệt `private_query`, `private_contract`, `public_legal` bằng metadata tin cậy của hệ thống, không bằng lời tự khai trong prompt. Không có ngoại lệ công khai rộng chỉ vì nguồn được upload vào kho luật. Tên công khai trong văn bản chính thức chỉ được giữ theo policy đã review; không chỉ dựa trên model score.

## 5. Architecture Flow và yêu cầu chức năng

```mermaid
flowchart TD
    A[Text / query / history / table / metadata] --> B[Local PII boundary và policy theo luồng]
    B --> C[Chia cửa sổ token có overlap và ánh xạ offset]
    C --> D[Transformer local]
    C --> E[Regex / context / table header]
    D --> F[Hợp nhất span và áp policy]
    E --> F
    F --> G[MaskState và placeholder]
    G --> H[Safe text + findings không chứa PII gốc]
    H --> I[Condense / retrieval / embedding / LLM / cache / index / graph]
    I --> J[Kiểm tra đầu ra, chỉ mở che tại response của đúng phiên]
```

1. **FR-01 — API chung:** giữ `mask_text`, `mask_cells`, kết quả/finding và prefix hiện tại; bổ sung detector span có offset ký tự `[start,end)`, loại, score/source, model/policy version. Raw span/text chỉ ở RAM của bước xử lý. Chuyển private `_spans` consumer sang API công khai qua adapter tương thích; không ngầm tải model khi import.
2. **FR-02 — Văn bản dài:** cửa sổ theo tokenizer thật, overlap và ánh xạ về text nguồn; không truncate âm thầm. Kiểm tra Unicode NFC/NFD và offset, gộp thực thể cắt ngang cửa sổ. Khi normalize text phải có offset map hoặc làm trên bản đầu vào cố định. Giới hạn phụ thuộc tokenizer/checkpoint, không dùng một con số cho mọi model.
3. **FR-03 — Hợp nhất:** model và rules cùng nhận text gốc. Khử trùng span trước cấp placeholder; giữ toàn vùng nhạy cảm khi overlap, xử lý loại mâu thuẫn theo priority có version. Không để model điểm thấp phủ quyết rule đáng tin; confidence phải tune theo loại trên dev. Bảng được cung cấp header/context, không suy luận trên từng ô rời khi mất ngữ cảnh.
4. **FR-04 — State:** cùng giá trị/loại trong cùng scope giữ token nhất quán; tái che placeholder không tạo token mới. Mapping tách giữa phiên/hợp đồng/tài liệu; có đồng bộ cho request cùng phiên. Không suy luận hai người cùng tên là cùng thực thể; không serialize/log mapping. Giữ hành vi mở che chấp nhận hoa/thường/khoảng trắng hiện có và kiểm tra chống mở che token do người dùng tự chèn không có provenance hợp lệ.
5. **FR-05 — Boundary đầy đủ:** inject cùng backend/policy vào ingest, baseline, temporal, store/contract agent, JSON payload, graph và runners/CLI. Kiểm tra cả helper/direct entrypoint. Câu hỏi/history được che trước cả condense/router/cache, không chỉ trước final LLM. Xử lý các trường JSON có thể chứa text riêng, kể cả key tự do; ID/key cố định dùng schema allowlist.
6. **FR-06 — Kho luật:** giữ raw nguồn/cấu trúc pháp lý để đối chiếu; tạo bản an toàn cho index, enrichment, graph và model context. Giữ mapping provenance giữa bản an toàn và nguồn, không làm hỏng ID/dẫn chiếu/checksum pháp lý. Kiểm tra luồng UploadService/snapshot riêng, không chỉ `RAGPipeline.prepare()`.
7. **FR-07 — Output:** kiểm tra text model sinh trước ghi cache/log; không coi LLM luôn giữ nguyên token. Nếu phát sinh PII ngoài policy đầu ra hoặc token không hợp lệ thì che/chặn theo policy, không hiển thị như đã an toàn. Chỉ mở che nội dung được phép ở response đúng phiên sau kiểm tra/caching; giữ streaming buffer và quét mọi trường/event hiển thị. Thêm logic mới phải giữ citation/quote verifier hoạt động trên đúng representation.
8. **FR-08 — Lỗi:** model thiếu/hỏng, offset lỗi, OOM hoặc hết ngân sách không được âm thầm coi regex-only là mức bảo vệ tương đương. Thử batch nhỏ hơn hoặc cùng model trên CPU nếu đáp ứng ngân sách; không được thì dừng egress/index của request và trả lỗi an toàn, không kèm raw SDK exception. Văn bản không nhận diện ra PII không đồng nghĩa model lỗi; health/readiness phải phân biệt.

## 6. Privacy, performance và vận hành

- **Không egress PII gốc qua detector:** artifact được chuẩn bị trước, pin revision; runtime dùng file local, không tự download/gọi inference API/telemetry. Không bật remote custom code trừ khi được review riêng. Test inference khi network bị chặn.
- **Ảnh riêng tư:** chặn cloud OCR trước request đầu tiên; OCR local là dependency cần triển khai/xác minh, nếu chưa có thì từ chối file scan riêng tư. Text masking sau cloud OCR không đáp ứng yêu cầu này.
- **Lưu trữ:** raw source/draft/hợp đồng persist là vùng dữ liệu riêng có quyền truy cập/retention rõ; không cam kết xóa toàn bộ PII khỏi đĩa. Mapping không ghi đĩa. Log, evidence, tên file/metadata xuất ra dịch vụ, cache và artifact dẫn xuất không chứa PII thuộc policy. Session-only tiếp tục không persist.
- **RTX 3050 4 GB:** khởi điểm thử FP16, `eval`/inference mode, batch 1 và token window nhỏ; kiểm tra chất lượng FP16 so FP32. Chỉ tăng batch khi đã đo. Một worker nạp model một lần, queue giới hạn và timeout rõ; tránh nhiều web worker nhân bản model. Không mặc định GPU còn trống cho embedding/rerank.
- **Hiệu năng:** đo tokenizer + windowing + detector + rules + render, gồm truyền CPU/GPU và đồng bộ GPU. Báo riêng queue, model load/cold start và toàn request. Không gọi thời gian kernel là latency sản phẩm.
- **Bảo trì:** pin model/policy/runtime trong manifest và fingerprint; health/readiness, số lỗi/OOM/timeout, latency và số phát hiện theo loại; không ghi raw input hoặc mapping để debug. Không dùng score như xác suất đã được hiệu chuẩn.

## 7. Success Metrics — mục tiêu đề xuất, chưa đo

Chốt trước tuning. Các ngưỡng dưới là release gate đề xuất; nếu chưa đạt thì model vẫn Proposed và phân tích lỗi, không đổi ngưỡng để hợp thức hóa kết quả.

| Metric / điều kiện | Target |
|---|---|
| Exact entity micro Precision / Recall / F1 trên holdout | ≥98.0% / ≥99.5% / ≥98.5%; đúng cả type và ranh giới, không dùng token accuracy thay thế. |
| Recall từng loại bắt buộc | ≥97%; báo macro F1, số mẫu và khoảng tin cậy, không để email phổ biến che lấp địa chỉ/tên bị sót. |
| Full-entity masking coverage | ≥99.5% trên holdout; chỉ đạt nếu toàn bộ ký tự nhạy cảm của gold được che, che một phần là miss. Chấm riêng với exact span metrics. |
| Critical regression + leakage suite | 100% ca bắt buộc qua; 0 giá trị canary PII nguyên gốc/biến thể đã định nghĩa xuất hiện ở bề mặt bị cấm. Bao gồm đối chứng cố ý bỏ mask để chắc test bắt được leak. |
| Protected legal facts | 0 thay đổi trên tập regression bắt buộc; tỷ lệ span pháp lý bị che nhầm ≤0.5% trên holdout âm. |
| Cải thiện so regex | Giảm ít nhất 50% FN ở nhóm tên/địa chỉ ngữ cảnh trên cùng holdout; không tăng FN trên từng nhóm trường số regression. Báo cả chênh lệch FP. |
| RAG regression | Recall@5/MRR@5 không giảm quá 1 điểm phần trăm tuyệt đối trên gold cố định; 0 lỗi mới citation/hiệu lực trong regression bắt buộc. |
| Chat GPU warm, ≤256 token đầu vào | P95 ≤250 ms cho toàn bước PII, gồm output scan trên response fixture ≤256 token; không tính network RAG. Báo riêng input/output. |
| History, ≤1,024 token đầu vào | P95 ≤1,000 ms cho bước PII input; output đo riêng. Queue tối đa 1 giây trước từ chối/quay lại sau, không chờ vô hạn. |
| CPU fallback, ≤256 token | P95 ≤1,000 ms cho input mask trên CPU được ghi cấu hình; chỉ bật fallback nếu đo đạt. |
| Ingest text GPU | P95 ≤30 giây cho 10,000 token, không gồm OCR/embedding/LLM; không giới hạn theo “trang” vì mật độ chữ khác nhau. |
| VRAM và ổn định | Peak tổng GPU memory của PII worker ≤3 GiB trên RTX 3050 4 GB và không OOM trong bài tải đã chốt; đo thêm memory toàn GPU. Nếu dịch vụ khác cùng chạy phải thỏa tổng ngân sách. |

Benchmark latency: ≥20 warm-up, ≥200 lần đo mỗi bucket, báo P50/P95/max, token count, batch, dtype, OS, CPU/RAM, GPU/driver/CUDA và revision. Đo concurrency 1 và giả định 2 chat + ingest; báo queue riêng, kiểm tra không starvation. Cold load/readiness và timeout được đo riêng, chưa cam kết SLO trước khi biết ổ đĩa/CPU.

## 8. Dataset và Evaluation

- Đề xuất ≥1,000 đoạn có nhãn: ≥700 dev và ≥300 holdout; ≥100 entity mỗi loại bắt buộc trên holdout, bổ sung dữ liệu nếu chưa đủ; ≥200 đoạn âm pháp lý. Tách theo tài liệu/template/nhóm người giả lập, không chia các cửa sổ cùng tài liệu sang hai split.
- Span gắn text nguồn ổn định, có type, policy decision và protected legal spans. Reviewer kiểm nhãn độc lập, giải quyết bất đồng trước đóng băng test; không tuning threshold trên test.
- Bao phủ chat không dấu/chữ thường/Việt–Anh, tên không có nhãn, địa chỉ, trường số, DOB so với ngày hiệu lực, OCR thiếu dấu/xuống dòng, bảng, metadata, cửa sổ biên, placeholder giả/lặp, nhiều phiên và SSE. Dữ liệu chỉ công khai phù hợp hoặc giả lập; không commit PII thật.
- So regex / model-only / hybrid cùng snapshot, CPU/GPU và policy. Báo TP/FP/FN theo type/domain, full coverage và tỷ lệ tài liệu còn sót ít nhất một PII; không so trực tiếp điểm tự báo cáo giữa các model.
- Integration canaries ở embedding, rerank, contextual/condense/final LLM, cache SQLite, BM25/chunks/Qdrant, graph, temporal log, exception, API/SSE và runner artifact. Loại trừ rõ raw private source và response đã mở che hợp lệ; quét thêm chuẩn hóa Unicode/format đã định nghĩa.
- Real-model tests/benchmark bắt buộc trước phát hành; fake detector chỉ kiểm chứng wiring. Test model unavailable/OOM/network disabled, queue overload và reload/migration state. Model không phải ground truth để tự chấm output của chính nó.

## 9. Migration, rollback và acceptance

1. Phase 3 viết plan chi tiết theo task: mô tả code, automated self-test, evaluation criteria, DoD, owner/reviewer và dependency. Hiện chưa đánh dấu task implementation nào Done.
2. Dựng baseline/dataset, benchmark shortlist rồi chốt checkpoint theo quality gate trước latency. Nếu không model nào đạt thì ghi fail và chọn hướng fine-tune/khảo sát tiếp.
3. Tích hợp API tương thích, triển khai trên dữ liệu giả lập/staging; shadow chạy local không cấp phép gửi raw data ra ngoài.
4. Masking fingerprint gồm checkpoint/tokenizer revision, labels, thresholds, rules, windowing, policy và precision. Đổi fingerprint tạo artifact/index generation mới; reprocess từ nguồn, không chỉ scan lại placeholder cũ; invalidate cache liên quan, không mở che bằng mapping của policy khác.
5. Chuyển snapshot an toàn sau khi checks đạt; giữ nguồn và snapshot cũ để đối chiếu. Snapshot chưa được chứng minh đáp ứng policy mới không được phục vụ dữ liệu riêng tư khi rollback. Không tự xóa raw/source/cache sản xuất trong migration.
6. Nghiệm thu khi cả quality, privacy boundary, latency/memory và regression gate đạt; có báo cáo tái lập, failure cases, README/config, người vận hành/reviewer và hướng dẫn rollback. Nếu thiếu bất kỳ gate nào, không gọi production-ready.

## 10. Decision Log và câu hỏi mở

| ID | Trạng thái | Quyết định / lý do |
|---|---|---|
| D1 | Accepted — người dùng | Inference PII local; RTX 3050 4 GB. Không cần dịch vụ PII bên ngoài. |
| D2 | Proposed | Hybrid Transformer + rules thay vì xóa toàn bộ regex; giữ các ca số ổn định và bổ sung ngữ cảnh. |
| D3 | Proposed | Giữ placeholder/mapping hiện tại qua adapter; không dùng generative rewrite vì cần bảo toàn nguyên văn. |
| D4 | Proposed | Chọn model bằng benchmark in-domain; chưa xác định “tối ưu nhất”. |
| D5 | Proposed | Fail closed ở boundary nếu detector không sẵn sàng; regex bổ trợ không phải fallback bảo vệ tương đương. |
| D6 | Proposed | 100% là gate của suite hữu hạn và phạm vi policy; đo FN/FP thực tế, không hứa bảo đảm tuyệt đối. |

Chưa xác nhận: CPU/RAM và VRAM còn trống; tải/concurrency và kích thước tài liệu thực; policy chi tiết với PII công khai/tài chính riêng; retention raw source; owner/reviewer cụ thể. Những điểm này dùng giả định đã ghi để hoàn thành PRD, cần chốt trước implementation. Việc viết PRD không tự phê duyệt model, policy hay production rollout.
