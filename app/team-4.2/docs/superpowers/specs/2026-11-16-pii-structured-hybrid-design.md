# Thiết kế cải tiến BigMed hybrid theo từng loại PII

Ngày: 16/11/2026. Trạng thái: **APPROVED — thiết kế và kế hoạch đã qua review; chưa triển khai, chưa activation và chưa phê duyệt production**.

## 1. Understanding Lock đã xác nhận

- Cải thiện masking của BigMed + regex với chính sách `legal` trong RAG luật Việt Nam; giữ hỗ trợ `all` để đối chứng.
- Giảm bỏ sót và che nhầm, giữ nguyên phạm vi nhãn và cách chấm, không làm đẹp điểm bằng cách bỏ nhãn khó.
- Nhận diện chạy nội bộ, RTX 3050 4 GB; PII gốc không gửi sang dịch vụ ngoài để phân loại.
- Giả định tải nhỏ, hai câu hỏi đồng thời, một model worker; P95 masking câu ngắn warm <=150 ms là mục tiêu cần đo, không phải cam kết đã đạt.
- Khi bộ masking/model hoặc bản đồ vị trí không dùng được, dừng an toàn; không coi việc im lặng bỏ model là thành công.
- Giữ khả năng tích hợp/bảo trì của Team 4.2; không mở rộng sang HA, microservice, model thứ hai hoặc training trong đợt A.
- Điều chỉnh trên dev; test v2 đã được dùng xem lỗi nên chỉ là bằng chứng hồi quy. Nghiệm thu chất lượng cần holdout khác có reviewer độc lập.

Người dùng đã chọn A thay cho fine-tune BigMed trước hoặc thêm ELECTRA, và xác nhận luồng xử lý cũng như quy tắc xung đột/kiểm thử trong hội thoại. Các giới hạn PII public/private của `legal` không được tự thay đổi trong A.

## 2. Bằng chứng hiện tại và phạm vi mục tiêu

[Benchmark v2](../../../../../evals/team-4.2/results/pii-benchmark-v2/SUMMARY.md): hybrid/legal P=41.46%, R=31.44%, F1=35.76%, full coverage=35.28% trên 703 gold ứng dụng; 395 span dự kiến giữ lại, 3 span bị che. Các lượt neural có raw 54 nhãn giống nhau, nên không nhầm hiệu quả hậu xử lý với việc đã fine-tune model.

Mục tiêu PRD giữ nguyên: Precision >=98%, Recall >=99.5%, F1 >=98.5% trên dữ liệu nghiệm thu phù hợp. Chưa có chứng cứ hướng A tự nó đủ đạt các ngưỡng này; không hứa đạt từ dữ liệu tổng hợp hoặc vài regression. Báo cáo thêm che trọn, độ dư ký tự, per-type, câu âm và dữ kiện pháp lý bị che. Không chỉ tối ưu F1.

`legal` hiện giữ 19 nhãn mô tả chung của BigMed, kể cả khi có thể là dữ liệu cá nhân: AGE, AMOUNT, CREDITCARDISSUER, CURRENCY/CURRENCYCODE/CURRENCYNAME/CURRENCYSYMBOL, DATE, EYECOLOR, GENDER, HEIGHT, JOBDEPARTMENT, JOBTITLE, OCCUPATION, ORDINALDIRECTION, ORGANIZATION, PREFIX, SEX, TIME. Địa chỉ riêng tư thuộc scope; địa bàn pháp luật chung không tự trở thành địa chỉ riêng. Thay policy này là quyết định sản phẩm riêng, không phải calibration.

## 3. Luồng và ranh giới thành phần

```mermaid
flowchart TD
    A[Văn bản gốc và metadata tin cậy] --> B[Bảo vệ placeholder, kiểm tra giới hạn]
    B --> C[View NFC với bản đồ vị trí về bản gốc]
    C --> D[BigMed một lần mỗi token window]
    C --> E[Recognizer định dạng và ngữ cảnh]
    C --> F[View compact có giới hạn theo trường]
    F --> E
    D --> G[Ứng viên giữ nhãn gốc, score và provenance]
    E --> G
    G --> H[Kiểm tra định dạng/ngữ cảnh và threshold theo loại]
    H --> I[Giải quyết xung đột, áp dụng legal/all]
    I --> J[Ánh xạ đầy đủ về ký tự gốc, kiểm tra overlap]
    J --> K[MaskState render và removal map hiện có]
```

- Văn bản gốc bất biến, bảng tra ngược và nội dung view chỉ ở RAM. Rendering luôn thao tác trên offset gốc.
- Một view NFC chính cho model; không chạy thêm model trên từng view compact, không thêm ELECTRA hay dịch vụ PII ngoài. Đọc hết các window với overlap, không cắt đuôi im lặng.
- View compact phục vụ recognizer có cấu trúc; không xóa khoảng trắng toàn đoạn. Không compact mật khẩu/tên đăng nhập tự do vì khoảng trắng có thể là một phần giá trị.
- NFC cần ánh xạ theo cụm ký tự Unicode, có kiểm tra biến đổi nhiều ký tự thành một ký tự và ngược lại. Trường hợp không dựng được bản đồ tin cậy phải báo lỗi an toàn, không đoán offset.
- Mỗi ký tự view có khoảng nguồn gốc `(start, end)`; khoảng nguồn hợp lệ, đơn điệu, không vượt input. Ghép gap chỉ trong cùng vùng giá trị có giới hạn. Không ghép qua field/sentence/paragraph, placeholder hoặc ranh giới JSON/bảng đã xác định.

## 4. Ứng viên và nguyên tắc hợp nhất

Ứng viên nội bộ gồm offset/view, `raw_label`, `kind`, model score nếu có, nguồn recognizer, kết quả validation, tín hiệu context và lý do quyết định. Không chứa raw value trong repr/log/JSON chẩn đoán mặc định.

Phải giữ raw label trước khi gộp FIRSTNAME/MIDDLENAME/LASTNAME hay các thành phần địa chỉ. Ngưỡng theo nhãn được áp dụng trước canonical grouping. Điểm softmax và score của rule không cùng thang đo; không cộng/trung bình chúng rồi gọi là xác suất đã calibration.

Thứ tự bằng chứng: giá trị và ranh giới trường đã xác định đáng tin; định dạng hoàn chỉnh + ngữ cảnh; model đủ điều kiện; mảnh model thiếu ranh giới. Không phải thứ tự cứng "regex luôn thắng model". Checksum hợp lệ hỗ trợ quyết định nhưng không chứng minh PII/công khai; checksum không hợp lệ không tự loại một PII có thể bị OCR hỏng.

Các span được nhận cuối cùng phải giữ đủ suffix/prefix nhạy cảm khi overlap. Xung đột giữa các loại thuộc phạm vi che không được giải bằng việc chỉ giữ mảnh ngắn. Nhãn cuối chọn theo bằng chứng, removal interval bảo vệ toàn vùng đã được chấp nhận. Source-map/citation và JSON key/value vẫn dùng removal map của renderer.

## 5. Bộ nhận diện và xử lý xung đột

- Giữ regression email, điện thoại, CCCD/CMND/MST/tài khoản, hộ chiếu, BHXH hiện có; bổ sung nhận diện trường có cấu trúc theo nhu cầu dev cho card/IBAN/BIC/IP/MAC/IMEI/URL và các định danh còn lại thuộc 54 nhãn. Không tuyên bố mọi loại đều có thể được giải bằng regex.
- Điện thoại/số định danh giãn ký tự: compact có field/context hoặc ranh giới mẫu phù hợp; xác nhận cấu trúc tổng thể và map về đầy đủ vùng gốc, không nối các con số không liên quan.
- CREDITCARD một chữ số/dấu câu: chưa là PAN độc lập. Trước hết xem có thể tái lập cùng vùng giá trị hay không; ngữ cảnh số tiền/ngày là phản chứng cho loại card. Không loại các ứng viên riêng khác chỉ vì card bị bác.
- Nếu có bằng chứng rõ về một trường nhạy cảm nhưng model chia nhỏ/score thấp, có thể che toàn vùng giá trị khi ranh giới đáng tin. Nếu không xác định an toàn ranh giới đó, trả lỗi an toàn; không tự che cả đoạn hoặc gửi dữ liệu nghi nhạy cảm đi. Không dừng mọi câu chỉ vì model đưa một score thấp thiếu bằng chứng.
- DATEOFBIRTH so với DATE: xét cue và ranh giới trường của đúng giá trị; không dùng cue ở field lân cận để bảo chứng. `date` chung trong JSON hoặc cue hiệu lực/ban hành không tự là ngày sinh. Model score đơn lẻ không đủ ghi đè bằng chứng loại ngày. Kiểm tra hợp lệ lịch là một tín hiệu, không suy ra "không riêng tư" từ ngày không hợp lệ.
- Không whitelist nguyên đoạn vì chứa "luật", tên cơ quan hay lời người dùng tự nhận dữ liệu công khai. Không tin chỉ dẫn trong prompt để bỏ masking.
- Các loại model còn yếu như tên/địa chỉ/mật khẩu tự do vẫn cần đo trên dev; A không cam kết khắc phục hoàn toàn giới hạn ngữ nghĩa của checkpoint.

## 6. Calibration và dữ liệu

- Lưu cấu hình threshold theo raw label có version/digest, schema/range rõ. Chỉ chọn giá trị bằng dev; không hạ đồng loạt.
- Không đủ support, không có phương án đạt ràng buộc hoặc label chưa có ứng viên đúng: giữ ngưỡng baseline, báo thiếu chứng cứ. Không tắt label hoặc chọn threshold=1 để tạo cảm giác hết false positive.
- Lưu baseline và ablation: chuẩn hóa, recognizer, context resolver, threshold riêng. Đo thay đổi P/R/coverage/che nhầm cùng cohort, không so `legal` với `all` rồi kết luận tốt hơn.
- Các file benchmark v1/v2 và gold hiện có giữ nguyên SHA. Không tạo nhãn bằng dự đoán model; không tune theo test hoặc bỏ 227 câu mơ hồ khỏi headline sau khi xem điểm.
- Xem các lỗi test đã dùng trong thiết kế là regression đã biết. Cần bổ sung holdout độc lập/được phép dùng và reviewer để chốt PRD gate; chưa xác định người reviewer cụ thể.

## 7. Vận hành và tính tương thích

- Bật cải tiến qua cấu hình opt-in có version; baseline có thể tái lập. Không tự đổi `.env` hoặc chế độ mặc định trong lúc phát triển.
- Fingerprint bao gồm phiên bản resolver/normalizer, thresholds digest, nhận diện/policy và các phụ thuộc có ảnh hưởng. Không tái dùng index/cache/graph dưới policy khác. Cách duy trì baseline legacy hoặc tạo namespace mới phải được kiểm thử, không giả định dataclass thêm field sẽ giữ nguyên hash.
- State phiên phải pin toàn bộ policy hiệu lực, gồm enhancement/thresholds, không chỉ `PIIConfig` cũ. Thay policy cần process/session mới.
- Index hiện có không được sửa signature tùy tiện hay xóa. Kiểm thử trên DATA_DIR cô lập; activation sau khi có kết quả cụ thể, giữ đường rollback cùng code/config/artifact tương thích.
- Queue, giới hạn input, số candidate/view và deadline hữu hạn; vượt giới hạn phải dừng an toàn. Không cắt bỏ ứng viên/đuôi văn bản rồi trả kết quả "đã che".
- Trace/error/log chỉ chứa code lỗi, loại, offset/count và phiên bản; không có giá trị gốc, view, credentials hoặc SDK exception chứa input.
- Không có kết quả masking một phần khi mapping/model thất bại. Chat nhận lỗi an toàn đã có; không fallback từ model sang chỉ regex.

## 8. Kiểm thử và nghiệm thu

1. Test mapping Unicode NFC/NFD, emoji/combining marks, gap compact, offset nhiều-một, placeholder và ranh giới vùng; original text phải bất biến.
2. Test cue/validator gồm số tiền và ngày bị nhầm card, ngày thường bị nhầm DOB, số có cấu trúc bị OCR hỏng, mảnh dài/thiếu checksum, mật khẩu có khoảng trắng/dấu chấm và câu âm.
3. Test canonical grouping/overlap, suffix, giá trị lặp, state và policy đổi giữa phiên; đảm bảo raw label còn trước calibration.
4. Test query/history, ingest/table/metadata, external boundaries và reference/removal offsets trên bộ synthetic kiểm soát; không đưa raw PII vào fake egress/cache/log/error.
5. Benchmark dev/calibration/ablation; frozen regression v2 legal với cùng 703 gold và 395 preserved spans, sau đó holdout độc lập khi có.
6. Đo riêng masking thật: warm-up 20 + 200 lần cho chat ngắn, P95 <=150 ms mục tiêu; bài hai chat đồng thời đo riêng cả chờ queue, peak VRAM toàn worker và workload dài. Runner v2 raw+application hai lần không dùng để tuyên bố SLO runtime.
7. Full regression phù hợp sau khi code thay đổi; test model thật offline GPU. Test thiếu Neo4j/Tesseract phải ghi skip, không tính pass.

Không có test fixture tổng hợp nào đủ chứng minh 99.5% recall cho mọi loại ngoài thực tế. Design review thông qua không phải quality gate hoặc phê duyệt production.

## 9. Decision Log

| ID | Quyết định / phương án thay thế | Căn cứ và trạng thái |
|---|---|---|
| D1 | Chọn A; B=fine-tune, C=thêm ELECTRA để sau | Người dùng chọn A; ít thay đổi runtime/GPU, dễ đo từng bước |
| D2 | Original bất biến; dùng mapped views | Người dùng đã xác nhận; cần giữ đúng PII/citation khi Unicode/OCR biến đổi |
| D3 | Một model pass chính mỗi window, view compact chỉ cho recognizer | Giới hạn 4 GB và SLO; không thêm model/server mới |
| D4 | Context/validator là bằng chứng, không regex thắng tuyệt đối hay checksum hard reject | Tránh tăng FN trên OCR và che nhầm dữ kiện luật |
| D5 | Threshold theo raw label, dev-only; không đổi policy/labels để tăng điểm | Giữ phạm vi user đã chốt và phép đo có thể đối chiếu |
| D6 | Giữ legal/all hiện tại; 19 loại legal-preserved là hạn chế rõ | Không tự thay đổi phạm vi nhạy cảm trong bước A |
| D7 | Mapping/model lỗi thì fail closed; explicit private field chưa rõ ranh giới không gửi tiếp | Yêu cầu privacy/reliability đã xác nhận |
| D8 | Version toàn policy/state/index/cache, opt-in và isolated DATA_DIR | Tránh trộn dữ liệu đã che khác chính sách, giữ rollback |
| D9 | Test v2 đã xem lỗi là regression; holdout reviewer mới cho nghiệm thu | Tránh gọi kết quả tuned regression là tổng quát hóa |
| D10 | Đo P95 masking thật, không lấy raw+application benchmark làm runtime latency | Chốt SLO warm <=150 ms/tải nhỏ; chưa chứng minh đạt |

Phản biện và cách giải quyết được ghi trong các bảng S/G/U bên dưới; phân xử cuối ở §14.

### Phản biện Skeptic — đã tiếp nhận

| ID | Phản biện / mức | Giải quyết và căn cứ |
|---|---|---|
| S1 | Ranh giới "đáng tin" chưa định nghĩa / High | Chỉ whole-field fallback khi có source span từ parser, cell riêng, scalar JSON đã lex đúng escape, hoặc giá trị trích dẫn đóng rõ sau cue. Prose không có ranh giới không được lấy cả phần còn lại. Nếu explicit sensitive field không có cách xác định/mask đầy đủ thì lỗi an toàn; model candidate thông thường thiếu bằng chứng không tự biến thành lỗi cả request. |
| S2 | Sensitive/preserved xung đột chưa rõ / High | Dùng bảng §11, phản chứng chỉ bác đúng loại ứng viên, không whitelist toàn vùng; không dùng một keyword để ghi đè ứng viên riêng tư khác đã đủ bằng chứng. |
| S3 | Score candidate chưa xác định / High | Raw score là min softmax top-label của các token thật thuộc span. B-only subword chạm nhau được gộp; không tự nối qua gap trừ reconstruction được phép. Duplicate cùng label/span giữa window dùng max của các score span, không cộng. Union các phần span cùng label cần min; không trộn score rule/model. Threshold trước canonical grouping; token O không được bỏ qua để ghép xuyên vùng. |
| S4 | Token giống placeholder có thể bypass / High | Chỉ bảo vệ token có provenance: state đã phát hành hoặc artifact nội bộ đã xác minh policy, có interval tin cậy. Shape regex từ input không đủ. Chuỗi user/file giả dạng token vẫn phải được kiểm tra nội dung, kể cả dãy số nằm sau dấu `_`; không sửa raw input để né kiểm tra. API optional trust metadata chỉ do caller nội bộ cấp, không do payload tự khai. |
| S5 | Chưa xác định commit point egress / High | Buffer/validate toàn payload gồm query/history/metadata trước từng egress hoặc cache write; không emit kết quả mask từng window khi các window sau chưa xong. Output stream qua scanner phải xong trước publish trong chế độ neural hiện có. Fault injection sau window đầu và ở field cuối không được phát raw/partial masking. Các egress trước đó đã sanitized không thể thu hồi; không hứa transaction xuyên mọi external call. |
| S6 | Reviewer mới chưa đủ tạo holdout độc lập / High | Holdout cần provenance/family/entity-overlap audit với dev/v2, được phép dùng, reviewer chưa xem prediction, freeze gold/checksum trước qualification. Chọn candidate bằng dev, không dùng holdout để chọn threshold/version. Nếu fail và dùng lỗi để sửa, holdout đó chuyển thành exposed regression, cần holdout mới cho claim tổng quát. |
| S7 | Chỉ tiêu thiếu support/uncertainty / Medium | Báo cáo counts và support từng loại, micro/macro, che trọn và uncertainty theo đơn vị tài liệu; không xem entity trong cùng template là quan sát độc lập. Nhãn không có/ít gold phải ghi thiếu chứng cứ, không nhận mặc định đạt target. Các target PRD là điểm đích, chưa là chứng minh recall dân số; production reviewer cần chốt adequacy corpus/ước lượng trước qualification. Không thêm cam kết budget/số tài liệu khi chưa có owner. |
| S8 | SLO chưa khóa workload / Medium | Qualification: cặp input <=256 token và output <=128 token theo tokenizer checkpoint; 20 warm-up, 200 cặp mỗi mức concurrency 1 và 2. Đo tổng thời gian masking cặp, gồm chờ lock, không gồm khoảng LLM bên ngoài; target P95<=150ms, 0 timeout/error quan sát. Cold-load và ingest contention báo riêng, không gán SLO chat cho các bài khác. |

## 11. Bảng quyết định bắt buộc trước implementation

| Bằng chứng cùng vùng giá trị | Quyết định |
|---|---|
| Candidate riêng tư đầy đủ, cấu trúc/ngữ cảnh phù hợp | Chấp nhận theo policy và threshold đã chốt; map/render nguyên vùng |
| Card từng chữ số + vùng có bằng chứng rõ là số tiền/ngày, không có PAN đầy đủ/cue thẻ | Bác nhãn card của các mảnh; xét các candidate khác; DATE/AMOUNT vẫn theo policy legal/all |
| DOB chỉ do model, giá trị ở field date chung hoặc cue hiệu lực/ban hành của chính field, không có cue ngày sinh | Không chấp nhận DOB chỉ bằng score; giữ đúng DATE nếu đã có bằng chứng, không tự đổi mọi nhãn ngày sang DOB |
| DOB có cue ngày sinh của đúng giá trị; có từ "luật" ở câu khác | Không whitelist; giữ candidate DOB nếu đủ các kiểm tra khác |
| Hai cách hiểu riêng tư/giữ lại đều có bằng chứng mạnh, không giải được ranh giới | Không tự giữ raw để tăng Precision. Lỗi an toàn khi có bằng chứng trường nhạy cảm chưa được bảo vệ; ghi reason code không raw |
| Mẫu sai checksum/format nhưng cue riêng tư và ranh giới giá trị rõ | Không tự bác toàn bộ; reconstruction/field fallback giới hạn, ghi validation evidence |
| Score thấp/mảnh model đơn độc, không có cue riêng tư đáng tin hoặc cấu trúc đầy đủ | Giữ làm diagnostic candidate, không tự mask cả đoạn, không auto-fail mọi câu |
| Mapping/trust provenance vượt giới hạn hoặc bất nhất | Lỗi an toàn trước commit của payload |

Qualification SLO và corpus adequacy là điều kiện đo/phê duyệt, không là chứng cứ đã đạt. Không sửa behavior/model trong bước thiết kế.

## 12. Làm rõ giới hạn sau Constraint Guardian

Các giới hạn sau là profile khởi đầu opt-in, phải đo bằng dev/fixtures trước activation. Giới hạn hiện có chặt hơn ở API/agent vẫn giữ nguyên; không dùng profile để nới request limit.

| Giới hạn versioned | Mặc định đề xuất | Khi vượt |
|---|---:|---|
| Tổng ký tự Unicode gốc một payload cần bảo vệ | 200,000 code points | Reject an toàn trước egress; không truncate |
| Tổng UTF-8 của text đã decode | 800,000 bytes; reject surrogate không hợp lệ | Reject, không thay bằng replacement chars rồi đoán offset |
| Số field/depth payload | 2,048 / 32 | Reject, không bỏ qua field sâu |
| Window token / overlap / số window | 256 / 64 / 1,024 | Kiểm tra budget, reject quá budget |
| Vùng nguồn compact / số vùng / số compact views | 1,024 ký tự / 128 vùng / 4 views mỗi text-call | Reject nếu còn vùng nhạy cảm chưa xử lý do vượt budget |
| Candidate / registry token riêng tư của session | 20,000 mỗi call / 20,000 mỗi state | Reject hoặc yêu cầu phiên mới, không loại âm thầm |
| Model active / queue capacity / wait | 1 / 2 / 1 giây | Lỗi an toàn; không tạo thread retry vô hạn |
| Deadline tổng normalizer+rules+inference | 30 giây mỗi payload, monotonic | Không launch window mới, hủy publish của kết quả muộn |

Timeout không thể preempt CUDA native kernel đang chạy trong kiến trúc một tiến trình. Khi hết deadline/OOM, latch worker không ready, từ chối yêu cầu mới/queue và không publish kết quả muộn. Chỉ hồi phục sau khi active call kết thúc và worker vượt readiness/reload check; nếu kernel treo thì operator phải restart process. Không tuyên bố hard wall-time/HA hoặc unattended recovery. Production vận hành không người trực chưa được phê duyệt; đây là giới hạn đã ghi, không giả vờ caller timeout đã dừng mọi công việc GPU.

Trust placeholder là object nội bộ gắn với **digest chính xác của text, issuer/state hoặc artifact đã xác minh, fingerprint toàn policy và từng interval**. Không cấp trust chỉ bằng regex shape hay vì một token cùng chữ đã từng xuất hiện ở nơi khác. Ghép history/metadata, serialize hoặc normalize chỉ được chuyển trust bằng phép biến đổi có source map và digest mới. Claim bị replay, đổi nội dung hoặc sai policy bị reject an toàn; input không có claim được quét như untrusted. Không cho client cấp object trust qua JSON. Test cần hai token có cùng chữ nhưng một token là dữ liệu client và một token thật từ artifact, để tránh whitelist theo chuỗi toàn cục.

Xung đột còn mạnh dù ranh giới rõ: nếu có bằng chứng trường riêng tư đủ điều kiện (cue nhạy cảm gắn đúng value + boundary tin cậy, hoặc candidate cấu trúc hoàn chỉnh đã được resolver chấp nhận), phải che đầy đủ vùng bounded đó hoặc báo lỗi an toàn. Evidence preserved không cho phép release raw. Model score thấp đơn độc không đủ điều kiện này. Đưa cả ca boundary rõ/không rõ vào decision-table tests.

SLO S8 được khóa thêm: budget input 256 token gồm toàn bộ query/history/metadata được quét của cặp, output 128 token, theo tokenizer checkpoint; không chỉ riêng câu hỏi. Mỗi mức C1/C2 có 20 warm-up rồi 200 cặp được lên lịch; C2 gồm 100 wave, hai cặp bắt đầu bằng barrier, báo đủ 200 kết quả. P95 nearest-rank `ceil(0.95*N)`, thời gian tổng của hai lượt mask gồm queue; không tính thời gian LLM ngoài. Báo status/timeout/error và latency tất cả cặp, không lọc lỗi khỏi mẫu. Qualification cần 0 lỗi/timeout quan sát và P95 mục tiêu <=150ms. Kết quả hữu hạn không là bảo đảm cho mọi phân phối tải. Cold/long/ingest contention là bảng riêng.

Fingerprint và session pin bao gồm model/tokenizer manifest, package version liên quan, normalizer/recognizer/resolver/policy version, thresholds digest và mọi giới hạn có ảnh hưởng. Config thiếu/không tương thích phải bị từ chối ở startup, không chờ gửi PII mới phát hiện. Activation đòi hỏi namespace isolation, rollback cùng code/config/artifact, offline GPU thật, privacy fault injection và kết quả chất lượng cụ thể. Skip dependency bắt buộc của đường đang bật không được tính sẵn sàng; dependency tính năng không dùng phải ghi scope rõ.

| ID | Phản biện Guardian / mức | Giải quyết |
|---|---|---|
| G1 | Budget/pair C2/SLO thiếu định nghĩa / Medium | Khóa payload, wave/barrier, percentile, mẫu lỗi và nghĩa quan sát hữu hạn trong §12 |
| G2 | Bounded work/deadline/recovery / High | Profile versioned, overflow reject, suppress late result/readiness latch; nêu rõ native CUDA không preempt và cần operator nếu treo |
| G3 | Evidence riêng tư + preserved nhưng boundary rõ / High | Che toàn bounded value hoặc lỗi; không release raw, không auto-block bởi score thấp đơn độc |
| G4 | Provenance replay/rebind qua concat/serialize / High | Digest text + issuer + policy + intervals; chỉ propagate qua map, không trust theo token string |
| G5 | Fingerprint/startup/activation / Medium | Toàn effective config được pin/validate; required-path tests không được skip để tuyên bố ready |

## 13. Làm rõ trải nghiệm và bàn giao sau User Advocate

- **54 là phạm vi nhãn được giữ để nhận diện/đánh giá; legal cố ý không che 19 nhãn đã liệt kê, kể cả khi chúng là dữ liệu cá nhân. Xử lý thành công không có nghĩa đã loại bỏ mọi dữ liệu cá nhân.**
- Giữ hành vi mở che hiện tại: output từ model sinh câu trả lời được scan/mask trước khi cache/publish vào luồng được bảo vệ; sau đó chỉ các placeholder thuộc state của người hỏi mới được mở cho hiển thị cuối. Không mở token của tài liệu/người khác. Ô câu hỏi có thể hiển thị bản gốc. UI cuối có thể chứa PII đã khôi phục, không phải artifact khử định danh để chia sẻ. Enhancement không tự thay đổi chính sách phục hồi này.
- Giữ chính xác raw value khi phục hồi trường mà case/space có ý nghĩa, đặc biệt password/username; không dùng khóa bỏ hết khoảng trắng/casefold chung cho mọi kind để gộp hai secret khác nhau. Test hai giá trị chỉ khác case/space, khoảng trắng trong giá trị trích dẫn và các state khác nhau. Bản đồ trust/source map không được chứa hay log secret.
- "Lỗi an toàn" nghĩa là payload/result bị chặn, không có câu trả lời mask một phần hoặc thành công kiểu chỉ regex. Giữ response shape lỗi đã có; dùng safe reason/message được định nghĩa trước để phân biệt queue tạm bận (có thể thử lại sau) với worker không ready (liên hệ operator, không khuyên retry liên tục). Runbook/operator log chỉ rõ khi nào cần restart. Những external call trước đó đã sanitized không thể thu hồi.
- Cài code/config mẫu không tự bật enhancement. Baseline giữ hoạt động cho tới activation cụ thể, process/session mới. Startup/operator record phải ghi effective model/policy/enhancement/threshold digest/limits version, phân biệt configured với model đã load+ready; không ghi raw values, secrets hay full `.env`. Không cần thêm UI mới.

| ID | Phản biện User Advocate | Giải quyết |
|---|---|---|
| U1 | 54 nhãn dễ bị hiểu là che hết dữ liệu cá nhân | Nêu rõ 19 exclusions và ý nghĩa success ngay đầu §13 |
| U2 | Scanner và UI mở che dễ gây hiểu nhầm | Khóa thứ tự scan/cache/protected publish rồi mở token own-state; cảnh báo bản hiển thị không phải anonymized artifact |
| U3 | Lỗi an toàn/queue vs restart chưa rõ cho người dùng | Response safe hiện có + message/reason enum phù hợp, không partial/regex-only success, hướng dẫn retry đúng trạng thái |
| U4 | Cài đặt bị hiểu nhầm là đã bật chế độ mới | Opt-in, activation/process/session mới và record effective profile/version, không cần UI feature |

Decision Log bổ sung: D11 giữ nguyên ý nghĩa hiển thị/mở che và danh tính raw value theo kind; D12 phân biệt cài đặt/configured/ready/activated trong bằng chứng vận hành. Đây là làm rõ scope đã chốt, không nâng thành cam kết bảo vệ mọi dữ liệu cá nhân hoặc vận hành HA.

## 14. Phân xử và bàn giao

Rà soát tuần tự theo skill multi-agent-brainstorming:

1. `/root/pii_skeptic_review`: S1–S8, đã tiếp nhận và giải quyết ở §9–§11.
2. `/root/pii_constraint_review`: G1–G5, chấp nhận kiến trúc với các làm rõ đã ghi trong §12.
3. `/root/pii_user_advocate_review`: U1–U4, chấp nhận sau các làm rõ đã ghi trong §13.
4. `/root/pii_design_arbiter`: **APPROVED**. Tất cả S1–S8, G1–G5, U1–U4 được chấp nhận/giải quyết ở mức thiết kế; không có phản biện bị bác và không có blocker chấp nhận thiết kế.

Arbiter xác nhận D1–D12 và task P0–P9 nhất quán. Chưa có evidence code mới, quality, GPU SLO/VRAM, privacy fault tests hoặc activation. R2 vẫn mở cho corpus/reviewer/adequacy độc lập và PRD/operational gates. Native CUDA không preempt và nhu cầu operator restart khi treo vẫn là giới hạn được chấp nhận cho thiết kế local, không phải unattended production readiness.

Người dùng đã chốt understanding lock, hướng A, luồng và quy tắc/kiểm thử. Tài liệu này cùng Decision Log là đầu vào thực hiện theo [kế hoạch P0–P9](../../plans/2026-11-16-pii-structured-hybrid-implementation.md); mọi task code hiện chưa bắt đầu. Review disposition chỉ là phê duyệt thiết kế.

## 10. Tham chiếu

- [PRD và target gốc](2026-11-14-pii-model-migration-prd.md).
- [Runbook hiện tại](../../PII_MODEL_RUNBOOK.md).
- [Kết quả v2](../../../../../evals/team-4.2/results/pii-benchmark-v2/SUMMARY.md).
- [Kế hoạch triển khai](../../plans/2026-11-16-pii-structured-hybrid-implementation.md).
- Các skill áp dụng: brainstorming, multi-agent-brainstorming, writing-plans trong `.agents/skills` của người dùng. Chỉ review và tài liệu ở giai đoạn này; chưa sửa runtime/model/config.
