# Chạy W05 (trang `/thay-doi-luat`) trên máy khác — hướng dẫn và cách sửa lỗi đã biết

Tuần 4 nhóm gặp cảnh "chạy trên máy người viết, máy người khác không chạy". File này ghi **đúng các bước đã thử
trên một kho sạch** (giải nén bundle đã commit vào thư mục trống, không dùng dữ liệu có sẵn của máy người viết), các
chỗ hỏng đã gặp và cách sửa. Vận hành chi tiết (trạng thái, lệnh CLI, rollback): [W05_VAN_HANH.md](W05_VAN_HANH.md).

Đã kiểm chứng ngày 01/12/2026, commit `a958b55`, Windows 11, Python 3.12 (uv), Node 24.15:
giải nén bundle → sửa đường dẫn (116 chỗ, 0 văn bản thiếu file) → `w05_demo_setup.py` chạy xong (exit 0, 6 hợp đồng,
bản phát hành `r-0001`) → `rag.watch detect --replay` tạo mục `law_change-0001` → duyệt văn bản luật (cổng truy xuất
đạt, `r-0002`, ~3 phút) → **LLM đề xuất gói đúng 4/4 mức lương vùng + ngày 2026-01-01**, có câu trích → duyệt gói
(`r-0003`) → soát lại: 3 hợp đồng cần sửa, 1 để biết, 1 thiếu dữ kiện (giống lần diễn tập trên kho 128 văn bản) →
**LLM soạn dàn ý + nháp phụ lục `demo-low`**, kiểm tra đạt (0 vi phạm mới, đủ trích dẫn) → duyệt → xuất bản.
Cả đoạn từ duyệt văn bản luật: 227 giây, 21 lời gọi LLM, 0 lỗi.

## 1. Cần có

| Thứ | Ghi chú |
|---|---|
| Python 3.12 + [uv](https://docs.astral.sh/uv/) | `requires-python >= 3.12` |
| Node ≥ 20 (đã thử 24.15) | chỉ cho Contract Studio |
| `app/team-4.2/.env` | chép từ `.env.example`, điền khóa LLM (`OPENAI_API_KEY` hoặc khóa của model trong `LLM_MODEL`). Khóa embed (`JINA_API_KEY`) **bắt buộc** (không còn chế độ BM25): thiếu khóa thì chat luật chưa dùng được và mọi thay đổi luật bị giữ `index_not_ready` |
| ~2 GB RAM trống cho server | chỉ mục dense luôn được nạp (không còn `LEGAL_DENSE=0`) |

## 2. Cài môi trường

```powershell
cd app/team-4.2
uv sync                       # thêm --extra pii nếu cần bộ che PII bằng model (nặng: torch, transformers)
cd contract-studio; npm ci; cd ..
```

> **Bẫy đã gặp:** `uv add <gói>` đồng bộ lại môi trường và **gỡ các extra** (lần trước gỡ mất torch/transformers →
> 37 test PII lỗi). Sau khi `uv add`, chạy lại `uv sync --inexact --extra pii` nếu máy bạn có dùng extra `pii`.

## 3. Kho luật: giải nén bundle và SỬA ĐƯỜNG DẪN (lỗi đã biết)

```powershell
# từ thư mục gốc repo
python scripts/team-4.2/legal_corpus.py unpack          # -> app/team-4.2/data/team-4.2/legal/
```

**Lỗi:** bundle (`data/team-4.2/legal/corpus-bundle.tar.gz`, snapshot `s20261117024643-c06f0c`, 114 văn bản) lưu
**đường dẫn tuyệt đối của máy đóng gói** (`D:\VINAI\RAG_AI20k\app\team-4.2\data\team-4.2\legal\raw\...`) ở hai chỗ:

- cột `payload` → khóa `raw_text_path` của bảng `documents` trong `snapshots/<id>/catalog.sqlite` (114 dòng);
- `supplements/documents.json` và `supplements/attachments.json`.

`unpack` không sửa các đường dẫn này, nên mọi bước đọc văn bản gốc báo
`FileNotFoundError: ... D:\VINAI\...\raw\bo-luat_15_1999_QH10\....txt` (gặp ngay ở `w05_demo_setup.py`).

**Sửa tạm** (chạy được nhiều lần, chỉ đổi phần trước `data/team-4.2/legal/` thành thư mục kho trên máy bạn): lưu đoạn
dưới thành `rebase_legal_paths.py` ở ngoài repo rồi chạy
`app/team-4.2/.venv/Scripts/python.exe rebase_legal_paths.py app/team-4.2/data/team-4.2/legal`.
Kết quả đúng: `văn bản thiếu file gốc: 0`.

```python
"""Đổi đường dẫn tuyệt đối của máy đóng gói về thư mục kho luật trên máy này. Chạy lại nhiều lần không sao."""
import json
import sqlite3
import sys
from pathlib import Path

legal = Path(sys.argv[1]).resolve()
MARK = "data/team-4.2/legal/"   # mọi đường dẫn cũ đều chứa đoạn này; phần sau là đường dẫn tương đối trong kho


def fix(value: str) -> str:
    v = value.replace("\\", "/")
    i = v.find(MARK)
    return str(legal.joinpath(*v[i + len(MARK):].split("/"))) if i >= 0 else value


def walk(obj):
    if isinstance(obj, dict):
        return {k: walk(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [walk(v) for v in obj]
    return fix(obj) if isinstance(obj, str) else obj


changed = 0
for cat in legal.glob("snapshots/*/catalog.sqlite"):
    con = sqlite3.connect(cat)
    for key, payload in con.execute("select document_key, payload from documents").fetchall():
        new = json.dumps(walk(json.loads(payload)), ensure_ascii=False)
        if new != payload:
            con.execute("update documents set payload = ? where document_key = ?", (new, key))
            changed += 1
    con.commit()
    con.close()
for f in legal.glob("supplements/*.json"):
    data = json.loads(f.read_text(encoding="utf-8"))
    if walk(data) != data:
        f.write_text(json.dumps(walk(data), ensure_ascii=False, indent=2), encoding="utf-8")
        changed += 1

missing = [p for cat in legal.glob("snapshots/*/catalog.sqlite")
           for (payload,) in sqlite3.connect(cat).execute("select payload from documents")
           if (p := json.loads(payload).get("raw_text_path")) and not Path(p).exists()]
print(f"đã sửa {changed} bản ghi / file; văn bản thiếu file gốc: {len(missing)}")
for p in missing[:5]:
    print("  thiếu:", p)
```

Bundle **không** có `vector-v2/` (chỉ mục dense). Không còn chế độ BM25: phải chạy `python -m rag.index.vector_v2 migrate`
(cần khóa embed) hoặc chép `legal/vector-v2` sang TRƯỚC khi dùng; thiếu thì chat luật báo chưa sẵn sàng và mọi thay đổi
luật bị giữ `index_not_ready` (Admin không vượt được).

## 4. Dữ liệu demo W05

```powershell
cd app/team-4.2
.venv/Scripts/python.exe scripts/w05_demo_setup.py --legal-dir data/team-4.2/legal --out data/team-4.2/w05-demo
```

Script không đụng kho luật thật: chép sang `--out`, gỡ NĐ 293/2025, gỡ kỳ lương vùng 2026-01-01 khỏi gói `labor`, tạo
6 hợp đồng mẫu và **in ra đúng lệnh đặt biến môi trường** cho máy bạn (đường dẫn tuyệt đối của máy bạn — đừng chép lệnh
của người khác).

## 5. Bật server và giao diện

PowerShell (dùng các đường dẫn script vừa in):

```powershell
# W05_ENABLED=1 chỉ cần nếu muốn bật lịch quét tự động; cần legal/vector-v2 đã điền (migrate) + khóa embed
$env:W05_DIR='<out>\w05'; $env:W05_LEGAL_DIR='<out>\legal'; $env:W05_CONTRACTS_DIR='<out>\contracts'
.venv/Scripts/python.exe ui/server.py                    # http://127.0.0.1:8501
```

Giao diện — chọn một:

- **Sửa UI (khuyên dùng):** `cd contract-studio; npm run dev` → mở `http://127.0.0.1:5173/contract-studio/thay-doi-luat.html`. Vite tự
  chuyển `/api` sang server 8501, sửa file `.tsx` là thấy ngay.
- **Như bản chạy thật:** `npm run build` (thư mục `dist/` không commit) → mở `http://127.0.0.1:8501/thay-doi-luat`.

Tạo mục trong hàng chờ (cùng cửa sổ đã đặt biến môi trường):

```powershell
.venv/Scripts/python.exe -m rag.watch detect --replay $env:W05_DIR\replay.json   # -> law_change-0001
```

(hoặc đặt thêm `$env:W05_REPLAY='1'` trước khi bật server để luồng nền tự phát lại.)

## 6. Bước nào gọi LLM

| Bước | LLM | Ghi chú |
|---|---|---|
| Phát hiện, duyệt văn bản luật, cổng truy xuất, tính ảnh hưởng, soát lại, cổng rule, rollback | Không | Chạy được không cần khóa |
| Đề xuất sửa gói (sau khi duyệt văn bản luật) | Có | Thiếu khóa → mục vẫn tạo, báo "AI không đề xuất được", nhập tay |
| Phụ lục: dàn ý, nháp | Có | Thiếu khóa → báo lỗi ở bước đó |

Số liệu trong báo cáo tuần 5 đo trên kho 128 văn bản của máy người viết, không phải bundle 114 văn bản; chạy trên
bundle thì số câu truy xuất của cổng có thể khác nhưng luồng giống nhau.

## 7. Kiểm nhanh sau khi cài

```powershell
cd app/team-4.2
.venv/Scripts/python.exe -m pytest -q tests/test_watch_store.py tests/test_watch_gates.py tests/test_packs_root.py
cd contract-studio; npm test; npm run check
```

Không chạy cả bộ test một lần trên máy ít RAM (máy người viết bị hệ thống dừng tiến trình): chia theo nhóm file.

## 8. Các bẫy "máy tôi chạy, máy bạn không"

| Triệu chứng | Nguyên nhân | Cách xử lý |
|---|---|---|
| `FileNotFoundError: D:\VINAI\...` | Đường dẫn tuyệt đối trong bundle | Mục 3 |
| Trang trống, không có mục | Chưa chạy `detect --replay`, hoặc chạy ở cửa sổ khác biến `W05_DIR` | Mục 5 |
| `/contract-studio/` hoặc `/thay-doi-luat` 503 | Chưa `npm run build` | Dùng `npm run dev` hoặc build |
| 37 test PII lỗi "bộ che chưa sẵn sàng" | `uv add` gỡ extra `pii` | `uv sync --inexact --extra pii` |
| Server / test bị dừng giữa chừng | Hết RAM (Dense + model PII) | chạy test theo nhóm (không còn `LEGAL_DENSE=0`) |
| Log đầy `Couldn't connect to localhost:7687` khi duyệt | Không chạy Neo4j | Không chặn: bản phát hành vẫn tạo, ghi "đồ thị chưa cập nhật"; bật Neo4j rồi `python -m rag.legal graph build` nếu cần đồ thị |
| Lệnh `export X=...` không chạy | PowerShell | `$env:X='...'` |

## 9. Hướng sửa tận gốc (chưa làm)

1. `scripts/team-4.2/legal_corpus.py`: `pack` ghi `raw_text_path` dạng **tương đối với thư mục kho** (hoặc `unpack`
   tự đổi như đoạn ở mục 3), để bundle không mang máy của người đóng gói.
2. `rag.legal` (`service.py`, `chunks.py`, `library.py`, `snapshots.py`, `graph/build.py` đều đọc thẳng
   `Path(doc.raw_text_path)`): gom về một hàm đọc văn bản gốc, nhận đường dẫn tương đối theo thư mục kho.
3. Thêm test: giải nén bundle vào thư mục tạm → mọi `raw_text_path` tồn tại → `w05_demo_setup` chạy xong. Test này
   chạy trên máy nào cũng bắt được lỗi kiểu này trước khi push.
4. Đóng gói lại bundle từ kho hiện tại (128 văn bản) sau khi sửa (1), để người khác có cùng dữ liệu với báo cáo.
