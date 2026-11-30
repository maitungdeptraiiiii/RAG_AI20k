# Đóng gói Team 4.2 thành Docker (bản đầy đủ) — thiết kế

Ngày 01/12/2026. Trạng thái: chờ duyệt.

## 1. Mục đích

Người khác (không có mã nguồn, không cài Python / Node) chạy được toàn bộ app bằng **một file `docker-compose.yml`**
cộng các khóa API của họ, giống cách Law-RAG (`C:\Users\Admin\Desktop\Law-RAG\docker`) làm: image dựng sẵn, đẩy lên
Docker Hub, compose kéo image về. Lý do: tuần 4 code chạy trên máy người viết nhưng không chạy trên máy người khác;
01/12 phép thử máy sạch còn tìm ra bundle kho luật mang đường dẫn tuyệt đối của máy đóng gói.

## 2. Mục tiêu / không làm / thất bại nếu

- **Mục tiêu:** bật lên là dùng được đủ: Contract Studio (soát hợp đồng, hồ sơ nhiều văn bản), chat hỏi đáp luật có
  Dense, trang `#w05` có sẵn dữ liệu demo và một mục chờ duyệt, che PII bằng model (hybrid), đồ thị luật + hợp đồng
  trong Neo4j.
- **Không làm:** GPU (chạy CPU để máy nào cũng chạy); image cho ARM (chỉ `linux/amd64`, Mac M-series chạy qua giả
  lập, chậm); các script đánh giá / bench; Streamlit cũ.
- **Thất bại nếu:** image chứa khóa API hoặc hợp đồng thật của người dùng; chạy được trên máy người viết nhưng hỏng
  trên volume trống; người nhận phải sửa file hay chạy lệnh ngoài `docker compose up`.

## 3. Lựa chọn đã chốt (người dùng)

- Phương án **C — đầy đủ nhất** (so với A: chỉ W05 + soát hợp đồng ~1,5 GB; B: thêm chat nhưng dựng Dense lần đầu).
- Dữ liệu **Cách 1**: đóng kho luật 128 văn bản của máy người viết kèm chỉ mục Dense đã dựng (so với Cách 2: bundle 114
  văn bản, dựng Dense lần đầu bằng khóa Jina của người nhận). Lý do: chạy ngay, số liệu trùng báo cáo.

## 4. Thiết kế

### 4.1 Thành phần

| Service | Image | Vai trò |
|---|---|---|
| `app` | `maitung123/team42-legal-app:<tag>` (tự dựng) | `ui/server.py` phục vụ API + Contract Studio đã build ở cổng 8501 |
| `neo4j` | `neo4j:5.26.0-community` (chính thức, đã dùng trong `docker/neo4j-compose.yml`) | Đồ thị luật / hợp đồng |

Dữ liệu sống trong **named volume** `team42-data` gắn vào `/app/data/team-4.2`; Neo4j trong volume `team42-neo4j`.
Volume trống lần đầu được Docker tự chép nội dung có sẵn trong image ở đường dẫn đó → không cần bước chép tay.

### 4.2 Image `app` (multi-stage)

1. **Stage `ui`** (`node:22-alpine`): `npm ci && npm run build` trong `contract-studio/` → `dist/`.
2. **Stage `runtime`** (`python:3.12-slim`):
   - apt: `tesseract-ocr tesseract-ocr-vie` (OCR cục bộ), `curl` (healthcheck).
   - torch **bản CPU** cài trước từ `https://download.pytorch.org/whl/cpu` (tránh kéo bản CUDA vài GB), rồi cài app với
     extra `pii`, `graph`, `jev`, `neural`.
   - Model PII `OpenMed/OpenMed-PII-Vietnamese-BigMed-Large-278M-v1` revision `f253fd93…` tải lúc build bằng
     `scripts/provision_pii_model.py` (có manifest SHA-256, runtime không gọi Hub) → `/app/models/pii-bigmed`.
   - Chép mã (`src/` — gồm gói luật `src/rag/rules/packs/` và `src/rag/watch/config/` —, `ui/`, `scripts/` cần dùng) và `dist/` từ stage `ui`.
   - Chép **dữ liệu đã chuẩn bị** (4.3) vào `/app/data/team-4.2`.
   - Không chép `.env`, `data/` thô, `contracts/` thật, cache (`.dockerignore`).

Ước tính image ~3,5–4,5 GB.

### 4.3 Chuẩn bị dữ liệu trước khi build (trên máy người viết)

Script mới `scripts/docker_prepare_data.py --out build/docker-data`:

- Kho luật: `CURRENT`, `snapshots/index.sqlite` + **chỉ snapshot đang công bố**, `raw/`, `attachments/`,
  `supplements/`, `vector/` (~0,7 GB). Bỏ `qa_log.sqlite`, `uploads/`, snapshot cũ, `legal.bak-*`.
- Sửa đường dẫn tuyệt đối thành `/app/data/team-4.2/legal/...` (cùng cách đoạn sửa tạm trong `W05_CHAY_MAY_KHAC.md`)
  và **kiểm mọi `raw_text_path` tồn tại** trong bản chuẩn bị (trỏ ngược về thư mục chuẩn bị khi kiểm).
- Không chép `contracts/` (có hợp đồng thật); hợp đồng demo do bước khởi động tạo.

### 4.4 Khởi động (`docker/entrypoint.sh`)

1. Chờ Neo4j sẵn sàng (compose `depends_on: condition: service_healthy`).
2. Lần đầu (chưa có `w05-demo/`): `scripts/w05_demo_setup.py --legal-dir data/team-4.2/legal --out data/team-4.2/w05-demo`
   rồi `python -m rag.watch detect --replay …/replay.json` để hàng chờ có mục `law_change-0001`.
3. Lần đầu (đánh dấu bằng file trong volume): `python -m rag.legal graph build`.
4. `exec python ui/server.py` với `HOST=0.0.0.0`.

Bước 2–3 ghi log rõ "lần đầu, mất vài phút"; lỗi bước 3 (Neo4j) không chặn server (giống hành vi hiện tại).

### 4.5 Thay đổi mã nguồn

- `ui/server.py`: host / port đọc từ `HOST` / `PORT` (mặc định giữ `127.0.0.1:8501`). Test: đặt biến → uvicorn nhận đúng.
- Không đổi logic khác.

### 4.6 File giao cho người nhận

- `docker/docker-compose.yml` dùng `image:` (không `build:`), mọi biến có mặc định; khóa lấy từ `.env` cạnh file:
  `OPENAI_API_KEY` (LLM, bắt buộc), `JINA_API_KEY` (truy vấn Dense), `TYPESAFE_API_KEY` (rerank jev),
  `OPENROUTER_API_KEY` (OCR gemini), `NEO4J_PASSWORD` (có mặc định cho máy cá nhân).
- `docker/README.md`: 3 bước (tạo `.env`, `docker compose up -d`, mở `http://localhost:8501/contract-studio/`), RAM
  khuyến nghị ≥ 8 GB, lần đầu mất vài phút, xóa dữ liệu `docker compose down -v`.
- `docker/docker-compose.build.yml` cho người có mã nguồn tự build.

### 4.7 Kiểm chứng (trước khi báo xong)

Trên máy người viết, **volume trống**, chỉ dùng image + compose dành cho người nhận (không mount mã nguồn):

1. `docker compose up` → healthcheck đạt; trang `/contract-studio/` mở được.
2. `#w05` có `law_change-0001`; chạy hai bước LLM trong container (đề xuất gói 4/4, phụ lục kiểm tra đạt).
3. Chat hỏi một câu luật → có trích dẫn (Dense dùng chỉ mục đóng sẵn).
4. PII hybrid: che một đoạn có tên + CCCD giả bằng model trên CPU.
5. `python -m rag.legal graph status` trong container: đồ thị đã dựng.
6. `docker compose down && up` lần hai: không dựng lại demo / đồ thị, dữ liệu còn.
7. Không có khóa: `docker image inspect` + `grep` trong image không thấy chuỗi khóa của `.env` máy người viết.

## 5. Rủi ro

| Rủi ro | Xử lý |
|---|---|
| Image lớn (~4 GB), build lâu, tải model PII từ Hugging Face | Cache layer; model ở layer riêng trước mã nguồn |
| PII model trên CPU chậm hoặc tốn RAM | Đo ở bước kiểm 4; ghi số vào README; người nhận có thể đặt `PII_BACKEND=regex` |
| Máy người viết thiếu RAM khi build / chạy kiểm (đã nhiều lần bị dừng tiến trình) | Build không chạy song song test; nếu không đủ RAM để chạy đủ 7 bước thì báo lại, không ghi là đạt |
| Đẩy lên Docker Hub là công khai | Chỉ đẩy khi người dùng xác nhận tài khoản / tên image / chế độ public-private |

## 6. Để lại cho người làm

Tên tag (`2026-12-01` + `latest`), giới hạn bộ nhớ trong compose, cách gọi healthcheck (dùng `GET /api/info` có sẵn).
