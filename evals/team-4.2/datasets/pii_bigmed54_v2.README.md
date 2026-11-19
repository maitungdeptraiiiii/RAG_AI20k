# PII BigMed 54-label benchmark v2

Ngày thiết kế: 16/11/2026. **Dữ liệu tổng hợp, chưa có reviewer độc lập.** Đây là ma trận kiểm thử mở rộng, không phải cam kết bao quát mọi văn bản hoặc chứng nhận an toàn production.

## Dữ liệu và phạm vi

- [Dataset JSONL](pii_bigmed54_v2.jsonl): **1,956 câu**, chia 978 dev / 978 test.
- [Manifest/ma trận phủ](pii_bigmed54_v2.manifest.json): SHA-256 dataset/generator và số gold theo từng nhãn/tình huống/split.
- Tập test: **1,194 thực thể gốc**, đủ **54 nhãn**, mỗi nhãn ít nhất **17** thực thể (tối đa 53 vì một số nhãn có thêm tình huống kết hợp).
- **120 câu âm** mỗi split: 108 câu nhắc tên trường nhưng không khai giá trị, 12 câu dẫn chiếu pháp lý/placeholder.
- 54 nhãn gốc không bị gộp khi chấm model. Ở tầng ứng dụng, gold chuẩn hóa thành 45 loại và gộp họ/tên đệm/tên hoặc các phần địa chỉ liền nhau.
- Không có câu nguyên văn/group/template-family ID trùng giữa dev/test. Pool tên gọi được tách theo split; các giá trị ít khả năng biến đổi như giới tính, tiền tệ và một số thành phần/số ngắn vẫn có thể trùng. Không coi đổi prefix/group ID là bằng chứng độc lập ngữ nghĩa.
- Hai split chia theo các biến thể văn bản do generator xác định; vẫn chia sẻ cấu trúc thể hiện như JSON/bảng và các nhãn. Đây không phải held-out corpus thực độc lập.

## Ma trận tình huống

14 tình huống sau có **54 câu mỗi split**, mỗi nhãn một câu:

| scenario | Nội dung |
|---|---|
| explicit | Trường và giá trị ghi rõ |
| narrative | Giá trị trong câu mô tả hồ sơ/tranh chấp |
| english | Câu tiếng Anh với giá trị trong hồ sơ riêng |
| no_accents | Bỏ dấu tiếng Việt ở vị trí có dấu |
| json | Giá trị nằm trong JSON được nhúng vào văn bản |
| table | Bảng Markdown hoặc dòng phân cách bằng tab |
| multiline | Xuống dòng, tab, CRLF giữa trường và giá trị |
| punctuation | Dấu ngoặc kép, dấu câu sát PII |
| repeated | Cùng giá trị lặp hai lần trong một câu |
| spaced_ocr | Giãn ký tự/khoảng trắng cơ học, mô phỏng một loại lỗi OCR |
| unicode_nfd | Unicode tổ hợp, giữ offset theo chuỗi gốc |
| long_tail | Giá trị nằm cuối văn bản dài qua nhiều token window |
| near_window_boundary | Vị trí sâu trong văn bản, stress windowing; không đảm bảo mỗi giá trị đều cắt đúng ranh giới tokenizer |
| no_field_hint | Giá trị thiếu tên trường; đánh dấu mơ hồ thay vì coi gold là chắc chắn |

Thêm 5 nhóm:

- `field_mention_negative`: 108 câu mỗi split.
- `mixed_entities`: 54 câu, hai loại trong cùng câu.
- `full_name_address`: 24 câu, đủ họ/tên đệm/tên, các phần địa chỉ, email và điện thoại.
- `public_legal_facts`: 24 câu, ngày/số tiền/mã tiền tệ minh họa là gold ở policy all nhưng phải giữ ở legal; 12 câu có thêm email riêng tư cần che.
- `lookalike_negative`: 12 câu, số Điều/khoản và placeholder đã che không phải giá trị PII gốc.

Tổng: **19 nhóm tình huống**. Biến đổi chỉ tính là đã tác động PII nếu `perturbation_applied=true`: trong test, giãn ký tự tác động 52/54 giá trị, NFD 19/54, bỏ dấu 15/54. Không giả vờ gây lỗi Unicode/giãn ký tự cho ký hiệu chỉ có một ký tự hay chuỗi không có dấu.

## Quy ước gán nhãn

Mỗi gold entity có `start`, `end` (exclusive, theo ký tự Python), `label` gốc, `kind` ứng dụng, `legal_mask` theo policy đã định trước. Gold được tạo từ các đoạn văn bản lúc ghép, không từ dự đoán model.

- Gold che đúng phần giá trị; không gồm từ dẫn, dấu ngoặc hoặc dấu chấm kết thúc câu. Dấu câu thuộc chính giá trị vẫn nằm trong span, ví dụ URL, số thẻ có khoảng trắng hoặc danh xưng `Mr.`.
- Tuổi gồm phần số; chiều cao gồm số và đơn vị. Số tiền gồm phần số, mã tiền tệ là gold riêng khi có mặt. Không gán nhãn lồng nhau.
- Tên đầy đủ có ba gold gốc LASTNAME/MIDDLENAME/FIRSTNAME; tầng ứng dụng gộp thành một `name`. Địa chỉ tương tự. Không dùng 45 loại chuẩn hóa để công bố F1 của 54 nhãn.
- `MASKEDNUMBER` là số còn phần ký tự nhận diện; token `[NAME_1]`/`[USER_EMAIL_1]` của ứng dụng là mẫu âm.
- Câu công khai về pháp luật chỉ là **giả định minh họa**, không phải nội dung pháp luật được xác minh hay tư vấn.
- ACCOUNTNAME/USERNAME, các nhãn tiền tệ, GENDER/SEX, PREFIX/ORDINALDIRECTION và mọi câu no_field_hint được đánh dấu `taxonomy_ambiguous`. **227/978 câu test** nằm trong nhóm này. Báo cáo chính vẫn gồm toàn bộ; có thêm lát cắt để người review thấy ảnh hưởng, không âm thầm loại lỗi.
- `legal_mask=false` cho 19 nhãn mô tả chung đã được chỉ định trong spec, kể cả khi xuất hiện trong câu cá nhân. Đây là chính sách hiện tại, không phải khẳng định các dữ liệu đó luôn không nhạy cảm. CITY/COUNTY/STATE/ZIPCODE trong hồ sơ riêng có gold legal cần che; nếu production chỉ che khi có từ khóa thì bỏ sót vẫn tính FN.

## Chấm điểm

- **Raw 54**: exact original label + original character span, micro/macro Precision/Recall/F1 và full coverage.
- **Ứng dụng**: chạy `mask_text` thật, exact kind/span so với gold chuẩn hóa của all hoặc legal, cùng protected-legal-span masking.
- False-positive rate theo câu âm; kết quả riêng 19 scenario, 54 nhãn, và nhóm mơ hồ/ít mơ hồ hơn.
- Decoder raw giữ nhãn gốc; nối subword chạm nhau hoặc I-tag cùng nhãn và hợp nhất dự đoán trùng/đè nhau cùng nhãn giữa các window. Không nối FIRSTNAME/LASTNAME thành nhãn gốc mới.
- Mỗi câu xuất cả input, gold, raw prediction, output masking và đếm lỗi. Model lỗi sẽ dừng phép chạy, không coi fallback im lặng là thành công.
- Số đo thời gian của runner v2 gồm **raw inference + application masking**, có văn bản dài và không warm-up riêng. Không so trực tiếp với benchmark chat ngắn P95 cũ.

## Tái lập

Từ gốc repository, dùng GPU venv đã provision:

```powershell
Set-Location F:\RAG_AI20k
$env:PYTHONPATH = 'F:/RAG_AI20k/app/team-4.2/src'
$piiPython = '.test-tmp/pii-venv/Scripts/python.exe'
& $piiPython evals/team-4.2/runners/evaluate_pii_v2.py `
  --dataset evals/team-4.2/datasets/pii_bigmed54_v2.jsonl --split test `
  --model-dir F:/RAG_AI20k/.test-tmp/pii-models/bigmed-278m `
  --backend model --entity-policy all `
  --out-dir .test-tmp/bigmed-v2-new-run
```

Đổi backend/policy thành `hybrid/all` hoặc `hybrid/legal` để đánh giá ứng dụng. Mỗi lần dùng output directory mới. Runner không sửa `.env`, index, model hoặc dataset.

Output: `report.json`, `per_label_54.csv`, `predictions.jsonl`, `review.html` (mở trực tiếp, tìm theo nhãn/scenario/error). Dataset và gold được đóng băng trước inference, threshold cố định 0.5; không sửa theo điểm test.

## Chưa được bao phủ đầy đủ

Các bối cảnh/định dạng ở trên hữu hạn, vẫn theo mẫu tổng hợp. Chưa có tài liệu người dùng thật được phép dùng và gán nhãn độc lập, lỗi OCR ngữ cảnh phức tạp, mọi định dạng/địa phương/ngôn ngữ, mọi loại lỗi đánh máy hoặc đánh giá tác động retrieval/citation. Không có chứng cứ kiểm tra checksum/hiệu lực thật của mọi giấy tờ/phương tiện; các giá trị đều minh họa. Đây là cải thiện độ phủ kiểm thử, không phải bằng chứng đạt yêu cầu production. CCCD/CMND/MST/hộ chiếu/BHXH không có nhãn riêng trong taxonomy 54; bộ regression 11 loại cũ vẫn cần giữ.
