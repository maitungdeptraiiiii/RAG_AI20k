# BigMed 54-label synthetic smoke

`pii_bigmed54_smoke_v1.jsonl` có 54 câu minh họa, mỗi câu có một gold entity được viết trước khi chạy model. `source_label` là một trong 54 nhãn gốc; `kind` là loại chuẩn hóa trong ứng dụng (ví dụ FIRSTNAME/LASTNAME/MIDDLENAME cùng `name`).

- Toàn bộ mẫu tổng hợp, `reviewed=false`, mỗi nhóm chỉ một câu, split `test` để runner có thể chấm. Tên split không làm bộ này trở thành holdout độc lập.
- Các số thẻ, tài khoản, giấy tờ, mật khẩu và ví chỉ là dữ liệu minh họa, không dùng để truy cập tài khoản hay giao dịch.
- Bộ này kiểm tra sơ bộ phạm vi 54 nhãn; một mẫu mỗi loại không đủ kết luận chất lượng. Gold có thể cần reviewer phân biệt các nhãn gần nhau như CURRENCY/CURRENCYNAME, GENDER/SEX hoặc ACCOUNTNAME/USERNAME.
- Dùng **`--entity-policy all`** khi chấm gold của bộ này. Chính sách `legal` chủ động giữ 19 nhãn mô tả chung nên không được so trực tiếp với gold all rồi gọi đó là model bỏ sót.
- Kiểm thử ánh xạ đủ 54 nhãn trong `test_pii_bigmed.py` dùng dự đoán giả lập. Điểm model thật nằm trong JSON benchmark riêng; hai loại bằng chứng này không tương đương.

Từ gốc repository, với GPU venv đã provision:

```powershell
$env:PYTHONPATH = 'F:/RAG_AI20k/app/team-4.2/src'
& .test-tmp/pii-venv/Scripts/python.exe evals/team-4.2/runners/evaluate_pii.py `
  --dataset evals/team-4.2/datasets/pii_bigmed54_smoke_v1.jsonl --split test `
  --backend model --model-dir .test-tmp/pii-models/bigmed-278m `
  --device cuda --dtype float16 --entity-policy all `
  --out .test-tmp/bigmed54-new-report.json
```

Đối chiếu chất lượng trong hệ thống bằng bộ `pii_synthetic_v1.jsonl` và `pii_challenge_v1.jsonl` với `--entity-policy legal`, chạy cả `--backend model` và `--backend hybrid`. Không thay gold hay threshold theo kết quả test để tăng điểm.
