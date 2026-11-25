# Kiểm tra dataset PII — 16/11/2026

**Kết luận:** cả ba file hợp lệ về cấu trúc nhưng chưa đủ làm benchmark độc lập để lựa chọn/fine-tune model hoặc chứng nhận chất lượng production. Không tìm thấy bằng chứng cần sửa vị trí ký tự; vấn đề chính là độ đa dạng, tính độc lập và quy ước gán nhãn.

Evidence tự động: [dataset-audit-20261116.json](dataset-audit-20261116.json). Kiểm tra chỉ đọc, không chạy lại model và không thay gold để khớp dự đoán.

## 1. Cấu trúc và tính toàn vẹn

| Dataset | Số câu | PII gold | Có PII / không PII | Reviewer độc lập |
|---|---:|---:|---:|---:|
| pii_synthetic_v1 | 1,000 | 8,800 | 800 / 200 | 0 |
| pii_challenge_v1 | 28 | 20 | 20 / 8 | 0 |
| pii_bigmed54_smoke_v1 | 54 | 54 | 54 / 0 | 0 |

- Đọc JSONL/UTF-8 thành công; ID, group/split, loại nhãn và giới hạn start/end hợp lệ theo loader.
- Không có gold span chồng lấn, khoảng trắng thừa ở hai đầu entity, ký tự replacement U+FFFD hoặc chuỗi không NFC trong các file đã kiểm tra.
- Không có câu trùng nguyên văn trong từng file hoặc giữa dev/test của synthetic.
- Synthetic và challenge khớp dữ liệu do generator tương ứng tạo lại. SHA-256 cả ba dataset không đổi sau kiểm tra.
- Kiểm tra trên không chứng minh nhãn đúng về ngữ nghĩa hoặc đã gán hết mọi PII trong văn bản. Không gọi đây là expert review.

## 2. Phát hiện về bộ 1,000 câu

### Mức cao — mẫu câu dev/test quá gần nhau

Sau khi thay gold PII bằng loại nhãn, chuẩn hóa khoảng trắng và thay các chữ số còn lại bằng `#`, mỗi split chỉ có **5 khuôn câu**: 4 khuôn dương và 1 khuôn âm. Các khuôn test có độ giống ký tự với khuôn dev gần nhất khoảng **86.3–95.8%** theo SequenceMatcher; đây là phép so văn bản, không phải độ giống ngữ nghĩa đo bằng embedding.

Thêm tiền tố `Yêu cầu hỗ trợ:` hoặc đổi `Tôi là` thành `Tôi tên` tạo câu khác nguyên văn nhưng không làm tình huống kiểm thử độc lập. `group` chứa tên split nên loader chỉ kiểm tra được group ID, không phát hiện cùng nguồn mẫu câu.

### Mức cao — ít biến thể dữ liệu và mật độ PII thiếu đa dạng

- Toàn bộ 800 câu dương chỉ sử dụng **4 họ tên**, 2 tên dev và 2 tên test.
- Ngày sinh chỉ có **1 giá trị** `12/03/1990`, xuất hiện ở cả dev và test.
- Mỗi loại số/liên hệ/địa chỉ có 200 giá trị; cùng bộ giá trị được dùng lại qua 4 câu mở đầu.
- Mỗi câu dương đều có đủ **11 thực thể, mỗi loại một thực thể**, nhiều trường có từ dẫn rõ. Thiếu tình huống một vài trường riêng lẻ, lặp giá trị, nhiều người, lỗi OCR và văn bản dài không theo form.
- Các câu âm cùng một khuôn, thay số Điều; chưa tạo được phổ tình huống gần giống PII đủ đa dạng.

Hệ quả: bộ này thuận lợi cho luật theo từ khóa và dễ tạo điểm cao cho regex/hybrid. Đây là fixture hồi quy có ích, nhưng 1,000 dòng không đồng nghĩa 1,000 tình huống độc lập. Giá trị DOB lặp không tự động chứng minh model đã học thuộc; nó cho thấy phạm vi dữ liệu đánh giá hẹp.

## 3. Phát hiện về challenge và 54-label smoke

### Challenge 28 câu

- Có nhiều tình huống hơn bộ chính nhưng quá nhỏ: chỉ 20 thực thể PII thuộc 11 loại.
- Đã dùng tìm và sửa lỗi policy v3, nên là development regression, không còn holdout độc lập.
- Có giá trị PII dùng chung với synthetic. Không có câu nguyên văn trùng synthetic, nhưng không nên coi ba tập hoàn toàn độc lập.

### 54-label smoke

- Chỉ **một ví dụ cho mỗi nhãn gốc**, không có câu âm. Một ca đúng/sai có thể làm recall nhãn đó thành 100%/0%; không đại diện chất lượng thực tế.
- 54 nhãn gốc được chuẩn hóa thành **45 loại ứng dụng**. FIRSTNAME/LASTNAME/MIDDLENAME thành `name`; các thành phần địa chỉ thành `address`; IBAN/BANKACCOUNT thành `bank`. Runner chấm loại chuẩn hóa, không xác nhận độ chính xác riêng từng nhãn gốc trong 54 nhãn.
- Các cặp ACCOUNTNAME/USERNAME, CURRENCY/CURRENCYNAME/CURRENCYCODE và GENDER/SEX cần hướng dẫn gán nhãn độc lập. Không có đủ căn cứ tự sửa gold của chúng chỉ vì model dự đoán khác.
- Có **1 câu trùng nguyên văn với challenge**: `Tôi sinh ngày 12/03/1990.`
- Chỉ chấm gold all với `PII_ENTITY_POLICY=all`. Chạy legal sẽ chủ động giữ một số nhãn nên không thể gọi toàn bộ chúng là model bỏ sót.

Điểm che trọn 24/54 vẫn cho thấy các ví dụ đã thử còn bị bỏ sót, nhưng không thể suy rộng thành model chỉ hỗ trợ 24 loại trong mọi ngữ cảnh. Tương tự, F1 thấp không đủ căn cứ kết luận tất cả lỗi do dataset.

## 4. Cách sử dụng và cải thiện đề xuất

1. Giữ ba file hiện tại để regression/smoke; giữ nguyên gold và báo cáo cũ. Không chọn threshold/model bằng tập test đã xem.
2. Tạo bộ đánh giá mới có quy ước rõ về thông tin cá nhân/công khai, ranh giới span và ánh xạ giấy tờ Việt Nam ↔ taxonomy model. Báo cáo riêng sai loại, sai ranh giới và PII còn sót.
3. Chia train/dev/test theo tài liệu gốc và nguồn mẫu câu trước khi tạo các biến thể; biến thể của cùng tài liệu/khuôn không đi qua các split. Kiểm soát danh tính lặp; không dùng một ngày sinh cho toàn tập.
4. Bổ sung câu tự nhiên, hợp đồng/đơn được phép sử dụng, OCR, nhiều cá nhân, dữ kiện luật cần giữ và mẫu gần giống PII. Cân bằng việc có/không có từ dẫn, số lượng PII và các định dạng.
5. Mỗi nhóm quan trọng cần nhiều ví dụ đa dạng, reviewer kiểm nhãn và tập test mới được đóng băng. Đo trên cùng policy cho regex, ELECTRA hybrid, BigMed model và BigMed hybrid; không cam kết trước điểm sẽ tăng.

## 5. Chạy lại audit

Tại gốc repo:

```powershell
$env:PYTHONPATH = 'F:/RAG_AI20k/app/team-4.2/src'
& .test-tmp/pii-venv/Scripts/python.exe evals/team-4.2/runners/audit_pii_datasets.py `
  --out .test-tmp/pii-dataset-audit-new.json
```

Chỉ sửa hai comment mô tả quá mức trong generator synthetic để phản ánh đúng dữ liệu; không đổi nội dung generator, dataset, model, threshold hoặc cấu hình ứng dụng.
