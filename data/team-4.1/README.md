# data — Team 4.1

[Trang team](../../teams/team-4.1/README.md) · [Quy chuẩn chung](../README.md)

Pipeline ingestion đã có trong `app/team-4.1/`; xem
[hướng dẫn chạy](../../app/team-4.1/docs/INGESTION.md).

- `manifest/sources.yaml`: nguồn thật đã xác minh, theo model `Document`; hiện chưa điền nguồn.
- `raw/<doc_id>.pdf` hoặc `.md`: tài liệu gốc/cache, không commit.
- `processed/chunks.jsonl`: chunk đúng contract, không commit.
- `processed/snapshot.json`: checksum nguồn, cấu hình và ID snapshot, không commit.

Chỉ commit manifest và dữ liệu test nhỏ không nhạy cảm. Fixture contract là dữ liệu
giả lập, không dùng làm kết quả thực nghiệm thật. Không sửa artifact của team khác
nếu chưa thống nhất; sản phẩm phát triển liên tục qua 5 tuần.
