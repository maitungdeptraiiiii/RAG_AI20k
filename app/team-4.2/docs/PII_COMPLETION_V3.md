# Hoàn thiện vùng che và giá trị lặp — v3

Triển khai hai hướng người dùng yêu cầu: sửa vùng/loại PII theo trường/ngữ cảnh và tìm giá trị lặp giống hệt. Giữ nguyên ngưỡng recall-v2 của cả all/legal, không sửa model, dataset/gold hoặc tiêu chí strict.

## 1. Hoàn thiện vùng che và loại

- Trường đã có ranh giới được xác minh quyết định toàn bộ vùng và kind. Candidate model chồng lên trường này không được kéo rộng sang văn xuôi hoặc nối hai trường khác loại.
- Tên/địa chỉ viết thường được hoàn thiện trong một scalar có tên trường khi có candidate model cùng kind, score ít nhất .85, nằm trọn trong scalar; kiểm tra hình dạng toàn giá trị và giới hạn chiều dài. Không mở rộng qua dấu ngăn trường.
- Đọc thêm bảng hai cột tên trường–giá trị (Markdown/TSV), vẫn ưu tiên header/cột khi đã có schema. Không dùng nội dung ô dữ liệu làm header thay thế.
- URL phải khớp toàn giá trị, không chứa khoảng trắng/dấu ngoặc kép Unicode; không nuốt câu văn sau hoặc dấu ngoặc đóng.

## 2. Giá trị lặp

- Resolver, calibrator, renderer và bước mask_known của ingest dùng cùng tiêu chí exact-value. Có thể hoàn thiện một lần lặp mà model chỉ bắt được fragment hoặc gán nhãn sai khi đã có một nguồn xác nhận mạnh cho toàn bộ giá trị.
- Chỉ dùng seed có bằng chứng trường có biên/định dạng mạnh hoặc model confidence cao, và phải đủ đặc trưng theo loại. Ví dụ bank phải có ít nhất 8 chữ số hoặc IBAN hợp lệ; account/username ít nhất 8 ký tự và có ký tự phân biệt.
- Khớp đúng case/khoảng trắng; không khớp substring bên trong identifier dài hơn. Email dùng biên riêng để tránh khớp local-part bên trong email khác.
- Không lan truyền PIN/CVV, tuổi/ngày hoặc tên quá ngắn. Không ghi đè trường có loại riêng, placeholder đã có trust, hay vùng che mạnh khác. Seed có nhiều loại mâu thuẫn cùng mức bằng chứng không được lan truyền.
- Danh sách loại được lan truyền hiện có giới hạn, không bao gồm mọi nhãn của model. Một số định danh dài như BIC, ví, tọa độ, VIN/biển số cũng chưa được lan truyền trong phiên bản này. Vì vậy có thể mất match ở vài ca lặp mà bước thay thế tổng quát cũ từng che; gain/loss được ghi rõ trong báo cáo.
- Chỉ sửa fragment bên trong toàn giá trị lặp; không kéo candidate vượt ra ngoài giá trị đó. Không suy diễn loại cho một giá trị chưa có seed.
- Bước mask_known không chạy model lần hai, giữ capability/trust khi thay thế. Giới hạn công việc tìm lặp là 20 triệu (số ký tự × số seed); vượt giới hạn bị chặn thay vì xử lý không giới hạn.

## Kiểm chứng và sử dụng

[Báo cáo trước/sau](../../../evals/team-4.2/results/pii-completion-v3-final/SUMMARY.md). Phân tích lỗi trên dev trước khi chạy test. Chạy BigMed thật offline CUDA, cùng 978 câu test, giữ cả câu bị chặn trong mẫu/FN. Có cải thiện tổng thể nhưng một số gold có thể mất match; comparison.json ghi riêng gain/loss và coverage. Thư mục pii-completion-v3 là các lượt trung gian; kết quả cuối nằm ở pii-completion-v3-final.

`.env` hiện tại đã dùng legal/structured-v1 với artifact recall-v2 và vẫn phù hợp. Không cần đổi file ngưỡng; khởi động lại ứng dụng để nạp code và fingerprint mới. Không mở index/cache/state thuộc fingerprint cũ như cùng policy mới.

Chạy lại từ gốc repo, chọn output chưa tồn tại:

```powershell
$env:PYTHONPATH = 'F:/RAG_AI20k/app/team-4.2/src'
$piiArtifact = 'evals/team-4.2/results/pii-recall-v2/calibration-legal-dev/thresholds.json'
$piiDigest = (Get-FileHash -LiteralPath $piiArtifact -Algorithm SHA256).Hash.ToLowerInvariant()
& .test-tmp/pii-venv/Scripts/python.exe evals/team-4.2/runners/evaluate_pii_v2.py `
  --dataset evals/team-4.2/datasets/pii_bigmed54_v2.jsonl --split test `
  --model-dir F:/RAG_AI20k/.test-tmp/pii-models/bigmed-278m `
  --backend hybrid --entity-policy legal --enhancement structured-v1 `
  --thresholds-file $piiArtifact --thresholds-sha256 $piiDigest `
  --out-dir .test-tmp/pii-completion-new-test
```

Để đo all, đổi cả policy và artifact sang all. Dataset v2 là tổng hợp đã lộ kết quả, cần holdout thực có reviewer độc lập để xác nhận khả năng khái quát.
