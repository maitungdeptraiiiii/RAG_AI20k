# Fixture retrieval

Dữ liệu **giả lập** (không phải nội dung tài liệu VinFast thật), prefix `fx-`, cho unit test của tokenizer, BM25 và RRF. Schema `Chunk` theo [DATA-CONTRACT](../../../docs/DATA-CONTRACT.md); fixture dùng chung giữa các module vẫn ở [`../contract/`](../contract/README.md).

`chunks.jsonl` gồm 16 chunk, 4 tài liệu:

| `doc_id` | Loại | Trường hợp cần test |
|---|---|---|
| `fx-vf6-2025-manual-vi` | PDF, có trang | Chữ in hoa, viết tắt (TPMS, AUTO HOLD), số thập phân dấu phẩy (2,3 bar) |
| `fx-vf6-warranty-vi` | Markdown, chỉ `section_path` | Số có dấu chấm nghìn (160.000 km), câu hỏi bảo hành |
| `fx-vf6-2025-maintenance-vi` | PDF, có trang | Mốc km gần giống nhau (12.000 / 24.000) |
| `fx-vf6-2025-manual-en` | PDF, tiếng Anh | Cùng nội dung với bản tiếng Việt, khác ngôn ngữ |
