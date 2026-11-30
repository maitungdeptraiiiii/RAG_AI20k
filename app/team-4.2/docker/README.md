# Team 4.2 chạy bằng Docker (không cần mã nguồn)

Một lệnh bật đủ app: **Contract Studio** (soát hợp đồng, hồ sơ nhiều văn bản), **chat hỏi đáp luật** (kho 128 văn
bản, có chỉ mục Dense dựng sẵn), trang **W05** luật đổi → hợp đồng bị ảnh hưởng → phụ lục (có dữ liệu demo), **che PII
bằng model** (BigMed-278M, chạy CPU), **đồ thị luật / hợp đồng** trong Neo4j.

## Chạy

Cần [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows / macOS) hoặc Docker Engine + compose v2.

1. Tạo một thư mục, chép vào đó **2 file**: [`docker-compose.yml`](docker-compose.yml) và [`.env.example`](.env.example)
   đổi tên thành `.env`.
2. Mở `.env`, điền `OPENAI_API_KEY` (bắt buộc) và các khóa tùy chọn.
3. Trong thư mục đó:

   ```bash
   docker compose up -d
   ```

   Mở <http://localhost:8501/contract-studio/> — trang W05: <http://localhost:8501/contract-studio/#w05>.

Lần đầu Docker tải image (~xem mục "Đã kiểm chứng") và app tự dựng dữ liệu demo W05 + nạp đồ thị luật (vài phút).
Theo dõi: `docker compose logs -f app` (xong khi thấy `Uvicorn running on http://0.0.0.0:8501`).

| Lệnh | Việc |
|---|---|
| `docker compose stop` / `start` | Tạm dừng / chạy lại (dữ liệu giữ nguyên) |
| `docker compose down` | Gỡ container, **giữ** dữ liệu |
| `docker compose down -v` | Gỡ cả dữ liệu (lần chạy sau dựng lại từ đầu) |
| `docker compose pull` | Lấy image mới |

## Khóa API

| Biến | Bắt buộc | Thiếu thì |
|---|---|---|
| `OPENAI_API_KEY` | Có | Chat, đề xuất sửa gói luật, soạn phụ lục, trích dữ kiện hợp đồng báo lỗi |
| `JINA_API_KEY` | Không | Chat luật chỉ dùng BM25 (tắt Dense) |
| `TYPESAFE_API_KEY` | Không | Không rerank |
| `OPENROUTER_API_KEY` | Không | Tắt OCR ảnh / PDF scan (PDF có lớp chữ vẫn đọc được); tesseract trong image chỉ dùng chấm độ tin cậy OCR |
| `NEO4J_PASSWORD` | Không | Dùng `team42-local` |
| `APP_PORT` | Không | Cổng 8501 |

Khóa chỉ nằm trong `.env` của bạn; image không chứa khóa nào. Mọi lời gọi LLM / embed / OCR đi tới nhà cung cấp tương
ứng bằng khóa của bạn.

## Máy cần

- Docker cấp cho máy ảo ít nhất **8 GB RAM** (Docker Desktop → Settings → Resources). App (model PII + chỉ mục Dense) và
  Neo4j chạy cùng lúc.
- Ổ đĩa trống ~10 GB (image + dữ liệu demo + Neo4j).
- Image dựng cho `linux/amd64`. Máy Mac chip M chạy qua giả lập: được nhưng chậm.

## Dùng thử W05

Trang `#w05` → tab hàng chờ có mục **NĐ 293/2025** (phát lại văn bản thật). Duyệt → hệ thống tính hợp đồng bị ảnh
hưởng, AI đề xuất mức lương vùng mới kèm câu trích → duyệt gói → 3 hợp đồng demo cần sửa → soạn phụ lục → kiểm tra →
duyệt → tải về. Chi tiết: [W05_VAN_HANH.md](../docs/W05_VAN_HANH.md).

## Tự build (người có mã nguồn)

```powershell
cd app/team-4.2
.venv/Scripts/python.exe scripts/docker_prepare_data.py    # tạo data/docker-build/legal (kho di động, ~0,7 GB)
docker compose -f docker/docker-compose.build.yml up -d --build
```

`docker_prepare_data.py` chỉ lấy snapshot đang công bố, đổi đường dẫn tuyệt đối của máy bạn thành đường dẫn trong
container và kiểm đủ file gốc (exit 1 nếu thiếu). Hợp đồng đã upload, `.env`, cache không vào image (`.dockerignore`).

## Đã kiểm chứng

(điền sau khi chạy kiểm chứng trên volume trống)
