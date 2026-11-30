# Cải thiện Recall — 17/11/2026

Theo yêu cầu, triển khai ba hướng: tối ưu ngưỡng từng nhãn theo Recall, nhận diện giá trị trong câu tự nhiên và sửa các trường hợp bị chặn vì parser không xác định được biên. Không đổi weights, dataset, gold hoặc tiêu chí chấm.

## Ngưỡng ưu tiên Recall

`calibrate_pii_thresholds.py` hỗ trợ `--objective f2`, `--min-precision 0.85`, `--initial-thresholds-file`. F2 = 5TP/(5TP + 4FN + FP), ưu tiên Recall hơn F1. Dùng cùng resolver với serving, một lượt model cho mỗi câu dev rồi thử ngưỡng trên các candidates trong RAM.

- Bắt đầu từ artifact đang dùng của improved-v1, không reset tất cả về .5.
- Mở rộng grid xuống .05/.10/.15/.20/.25; nhãn thiếu support giữ nguyên giá trị ban đầu.
- Chỉ chấp nhận tăng F2 khi Precision trên dev ít nhất 85%, Recall và coverage không giảm so với baseline có cùng code mới/ngưỡng ban đầu, và không tăng số vùng cần giữ bị che. Ngưỡng 85% là ràng buộc lựa chọn trên dev, không phải bảo đảm cho mọi dữ liệu thực.
- Default `--objective f1` vẫn giữ ràng buộc Precision không giảm như trước. Hai policy dùng artifact riêng.
- Legal có bốn nhãn hạ ngưỡng: COUNTY .5→.05, IMEI .5→.25, MIDDLENAME .5→.05, PASSWORD .6→.3. PHONE tăng .8→.9 để giảm phát hiện sai/fragment. Đây là chọn theo từng nhãn, không hạ ngưỡng đồng loạt.

## Nhận diện ngữ cảnh và sửa lỗi bị chặn

- Đọc giá trị sau các cấu trúc giới thiệu như “của tôi là”, “mà tôi … là”, “như sau”, “ghi trên dòng dưới”; hỗ trợ một số biến thể không dấu.
- Nhận diện tên từ lời tự giới thiệu “tôi là”/“my name is”, giới hạn số từ và ranh giới.
- Địa chỉ, căn hộ và tọa độ được phép chứa dấu phẩy trong một vùng giá trị, không cắt trước thành phố/kinh độ.
- Bổ sung định dạng số đã che một phần vẫn còn phần nhận diện.
- Thử toàn bộ scalar trước khi tách câu; dấu chấm kèm khoảng trắng bên trong email OCR không còn bị hiểu thành hết câu.
- Không bỏ kiểm tra biên hoặc xử lý lỗi bằng cách trả văn bản chưa che. Giá trị không rõ biên, quote chưa đóng, giới hạn kích thước và các lỗi model vẫn bị chặn. Không tự xóa khoảng trắng của password/username.

## Phép đo và sử dụng

[Bảng trước/sau và artifacts](../../../evals/team-4.2/results/pii-recall-v2/SUMMARY.md). Cả hai policy chọn trên 978 dev, đóng băng ngưỡng rồi chạy 978 test bằng checkpoint thật, offline CUDA float16. Các câu bị chặn vẫn nằm trong mẫu/FN; không loại chúng để tăng điểm. Raw 54 giữ nguyên.

`.env` ứng dụng đã được cập nhật sang artifact recall-v2 của policy legal, có checksum. Cần khởi động lại tiến trình để dùng policy mới; fingerprint thay đổi và state/index/cache phải tương thích với cấu hình mới.

Lệnh chọn ngưỡng (từ gốc repository, dùng output mới):

```powershell
$env:PYTHONPATH = 'F:/RAG_AI20k/app/team-4.2/src'
& .test-tmp/pii-venv/Scripts/python.exe evals/team-4.2/runners/calibrate_pii_thresholds.py `
  --dataset evals/team-4.2/datasets/pii_bigmed54_v2.jsonl `
  --model-dir F:/RAG_AI20k/.test-tmp/pii-models/bigmed-278m `
  --entity-policy legal --objective f2 --min-precision 0.85 `
  --initial-thresholds-file evals/team-4.2/results/pii-improved-v1/calibration-legal-dev/thresholds.json `
  --out-dir .test-tmp/pii-recall-new-calibration
```

Đánh giá bằng `evaluate_pii_v2.py --enhancement structured-v1`, truyền đường dẫn và SHA256 artifact mới; xem các tham số còn lại trong [hướng dẫn v1](PII_IMPROVEMENT_V1.md). Muốn chạy all phải đổi cả policy và artifact tương ứng.

Dataset v2 là dữ liệu tổng hợp đã lộ kết quả từ các lượt trước. Đây là regression trên bộ hiện có, cần tập thực có reviewer độc lập để xác nhận khả năng khái quát.
