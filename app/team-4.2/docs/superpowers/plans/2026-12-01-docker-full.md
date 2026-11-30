# Docker bản đầy đủ — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Người nhận chạy toàn bộ app Team 4.2 (Contract Studio, chat luật Dense, W05 có demo, PII model, Neo4j) chỉ bằng `docker-compose.yml` + `.env` khóa API, không cần mã nguồn.

**Architecture:** Image `app` multi-stage (Node build UI → python:3.12-slim + torch CPU + model PII + dữ liệu kho luật đã chuẩn bị) chạy cạnh `neo4j:5.26.0-community`; dữ liệu trong named volume được Docker tự khởi tạo từ image; entrypoint lần đầu dựng demo W05 + đồ thị.

**Tech Stack:** Docker 29 / compose v2, python:3.12-slim, node:22-alpine, torch CPU wheel, Neo4j 5.26 community, pytest.

**Spec:** `app/team-4.2/docs/superpowers/specs/2026-12-01-docker-full-design.md`

## Global Constraints

- Không khóa API, không `.env`, không `data/team-4.2/contracts/` (có hợp đồng thật) trong image.
- Image `linux/amd64`, chạy CPU; PII `PII_DEVICE=cpu`, `PII_DTYPE=float32`.
- Model PII: `OpenMed/OpenMed-PII-Vietnamese-BigMed-Large-278M-v1` revision `f253fd932f0508be1eac3d1323e41bc3efe2ef70`.
- Neo4j: `neo4j:5.26.0-community`. Tên image app: `maitung123/team42-legal-app` (tag `2026-12-01`, `latest`).
- Đẩy lên Docker Hub chỉ sau khi người dùng xác nhận (ngoài phạm vi các task).
- Lệnh chạy từ `app/team-4.2` trừ khi ghi khác; Python `.venv/Scripts/python.exe`.
- Máy build thiếu RAM khi chạy song song: không chạy test toàn phần cùng lúc với `docker build`.

## Review Focus

1. Volume trống trên máy khác: mọi đường dẫn trong dữ liệu đóng gói phải trỏ về `/app/data/team-4.2/...`, không còn chuỗi máy người viết (`Users\Admin`, `VINAI`) — Task 2 có test và lệnh grep.
2. Người nhận thiếu khóa tùy chọn (Jina, Typesafe, OpenRouter): app vẫn chạy, tính năng đó tắt có báo — Task 3 entrypoint, kiểm ở Task 4.
3. Khởi động lại container: không dựng lại demo / đồ thị, không mất dữ liệu — Task 4 bước 6.
4. Neo4j chậm sẵn sàng hoặc lỗi: server vẫn lên — Task 3 (`depends_on: service_healthy` + lỗi graph không chặn).
5. Khóa trong image: `docker history` / grep trong image không thấy giá trị khóa của `.env` — Task 4 bước 7.

---

### Task 1: Server nhận HOST / PORT từ môi trường

**Files:** Modify `ui/server.py:1486-1489` · Test `tests/test_server_bind.py`

**Interfaces:** Produces `ui.server.bind_address(env: Mapping[str, str]) -> tuple[str, int]` (mặc định `("127.0.0.1", 8501)`).

- [ ] **Step 1: Test** — `tests/test_server_bind.py`:
  `assert bind_address({}) == ("127.0.0.1", 8501)`; `assert bind_address({"HOST": "0.0.0.0", "PORT": "9000"}) == ("0.0.0.0", 9000)`.
  Import theo cách `tests/test_server_docs.py` import `ui/server.py`.
- [ ] **Step 2:** `pytest tests/test_server_bind.py -q` → FAIL (chưa có `bind_address`).
- [ ] **Step 3:** Thêm `bind_address`; khối `__main__` dùng `host, port = bind_address(os.environ)` cho cả log và `uvicorn.run`.
- [ ] **Step 4:** chạy lại → PASS.
- [ ] **Step 5:** Commit `feat(team-4.2): server đọc HOST/PORT từ môi trường (Docker)`.

### Task 2: Script chuẩn bị dữ liệu đóng gói

**Files:** Create `scripts/docker_prepare_data.py`, `src/rag/legal/portable.py` · Test `tests/test_docker_prepare_data.py`

**Interfaces:** Produces `rag.legal.portable.prepare_legal(src: Path, out: Path, target_root: str) -> dict`
(trả `{"snapshot": id, "documents": n, "rebased": n, "missing": [..]}`), CLI
`scripts/docker_prepare_data.py --src data/team-4.2/legal --out data/docker-build/legal --target /app/data/team-4.2/legal`.

Quy tắc (spec §4.3): chép `CURRENT`, `snapshots/index.sqlite`, `snapshots/<CURRENT>/`, `raw/`, `attachments/`,
`supplements/` (đệ quy), `vector/`; không chép `catalog.sqlite` gốc, `qa_log.sqlite`, `uploads/`, snapshot khác.
Trong `index.sqlite` bản sao: snapshot không chép mà `removed_at IS NULL` → đặt `removed_at`. Đổi mọi chuỗi chứa
`data/team-4.2/legal/` (so trên `/`, chấp nhận `\`) thành `target_root + phần sau` (dạng POSIX `/`) trong:
`documents.payload` của catalog snapshot và mọi `supplements/**/*.json`. `missing` = các `raw_text_path` mà khi
thay `target_root` bằng `out` không tồn tại.

- [ ] **Step 1: Test** dựng kho giả trong `tmp_path`: 2 snapshot (1 công bố trong `CURRENT`), catalog có 2 văn bản với
  `raw_text_path` dạng `D:\VINAI\x\data\team-4.2\legal\raw\a\1.txt`, `supplements/sub/report.json` chứa đường dẫn tương tự,
  `qa_log.sqlite`, `uploads/u.txt`. Assert:
  - chỉ có thư mục snapshot đang công bố; `qa_log.sqlite`, `uploads/` không có;
  - `index.sqlite` bản sao: snapshot còn lại có `removed_at` khác NULL;
  - payload có `raw_text_path == "/app/data/team-4.2/legal/raw/a/1.txt"`; JSON lồng đã đổi;
  - không file nào trong `out` chứa `VINAI` hay `\\` trong đường dẫn đã đổi; `result["missing"] == []`;
  - chạy lần 2 (out đã tồn tại) → lỗi rõ ràng, không ghi đè.
- [ ] **Step 2:** `pytest tests/test_docker_prepare_data.py -q` → FAIL (module chưa có).
- [ ] **Step 3:** Viết `portable.py` + CLI (in JSON kết quả; exit 1 nếu `missing` không rỗng).
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** Chạy thật: CLI trên kho của máy → `missing: []`, `documents` = 128 (kiểm bằng kết quả in ra);
  `grep -rlaE "Users.{1,2}Admin|VINAI" data/docker-build/legal` → không ra file nào. Ghi kích thước (`du -sh`).
- [ ] **Step 6:** Commit `feat(team-4.2): chuẩn bị kho luật di động cho Docker`.

### Task 3: Dockerfile, entrypoint, compose, README

**Files:** Create `docker/Dockerfile`, `docker/entrypoint.sh`, `docker/docker-compose.yml` (image),
`docker/docker-compose.build.yml` (build), `docker/.env.example`, `docker/README.md`, `.dockerignore` (gốc build context
`app/team-4.2`).

Nội dung chốt:
- `Dockerfile` stage `ui`: `node:22-alpine`, `npm ci`, `npm run build` trong `contract-studio`.
- Stage `runtime`: `python:3.12-slim`; apt `tesseract-ocr tesseract-ocr-vie curl`; `pip install torch --index-url
  https://download.pytorch.org/whl/cpu`; `pip install ".[pii,graph,jev,neural]"`; layer riêng chạy
  `scripts/provision_pii_model.py <repo> --revision <sha> --out /app/models/pii-bigmed` **trước** layer chép mã; chép
  `src ui scripts pyproject.toml`, `dist` từ stage `ui`, `data/docker-build/legal` → `/app/data/team-4.2/legal`.
  `ENV DATA_DIR=data/team-4.2 HOST=0.0.0.0 PORT=8501 LEGAL_GRAPH=1 CONTRACT_GRAPH=1 PII_BACKEND=hybrid
  PII_MODEL_KIND=token-classification PII_MODEL_DIR=/app/models/pii-bigmed PII_ENTITY_POLICY=legal PII_DEVICE=cpu
  PII_DTYPE=float32 W05_ENABLED=1 W05_DIR=… W05_LEGAL_DIR=… W05_CONTRACTS_DIR=…` (thư mục `data/team-4.2/w05-demo/*`),
  `EMBED_MODEL=jina-embeddings-v5-text-small EMBED_DIM=1024 LLM_MODEL=gpt-6-luna`. `HEALTHCHECK` gọi `/api/info`.
- `entrypoint.sh` (`set -eu`): thiếu `OPENAI_API_KEY` → in cảnh báo rõ (các bước LLM sẽ báo lỗi) nhưng vẫn chạy;
  thiếu `JINA_API_KEY` → `export LEGAL_DENSE=0` + cảnh báo; thiếu `TYPESAFE_API_KEY` → `RERANK_BACKEND=none`;
  thiếu `OPENROUTER_API_KEY` → `OCR_ENGINE=tesseract`. Lần đầu (chưa có `w05-demo/`): `w05_demo_setup.py` rồi
  `python -m rag.watch detect --replay $W05_DIR/replay.json`. Lần đầu (chưa có `data/team-4.2/.graph-built`):
  `python -m rag.legal graph build` — lỗi chỉ in cảnh báo; thành công thì tạo file đánh dấu. Cuối: `exec python ui/server.py`.
- `docker-compose.yml`: service `app` (`image: maitung123/team42-legal-app:latest`, `env_file: .env` với
  `required: false`, ports `8501:8501`, volume `team42-data:/app/data/team-4.2`, `NEO4J_URI=bolt://neo4j:7687`,
  `depends_on: neo4j: condition: service_healthy`); service `neo4j` (`NEO4J_AUTH=neo4j/${NEO4J_PASSWORD:-team42-local}`,
  volume `team42-neo4j:/data`, healthcheck `cypher-shell` `RETURN 1`). `docker-compose.build.yml` = như trên + `build:`.
- `docker/README.md`: 3 bước, bảng khóa (bắt buộc / tùy chọn và tính năng mất khi thiếu), RAM ≥ 8 GB, lần đầu vài
  phút, `docker compose down -v` xóa dữ liệu, số đo từ Task 4.

- [ ] **Step 1:** Viết các file trên.
- [ ] **Step 2:** `docker compose -f docker/docker-compose.build.yml build` (chạy nền, log ra workspace) → build xong;
  `docker image ls maitung123/team42-legal-app` ghi kích thước.
- [ ] **Step 3:** `docker run --rm --entrypoint sh <image> -c "ls /app/data/team-4.2; ls /app/models/pii-bigmed; test ! -e /app/.env"` → có `legal`, có model, không `.env`.
- [ ] **Step 4:** Commit `feat(team-4.2): Docker bản đầy đủ (app + Neo4j)`.

### Task 4: Kiểm chứng trên volume trống (spec §4.7)

**Files:** Create `docker/verify_llm_steps.py` (bản trong repo của script chạy hai bước LLM đã dùng 01/12, đọc env của
container) · kết quả ghi `docker/README.md` mục "Đã kiểm chứng".

Chạy trong thư mục tạm chỉ có `docker-compose.yml` + `.env` (chép từ `.env` máy người viết, chỉ các khóa), **không**
mount mã nguồn; `docker compose down -v` trước khi bắt đầu.

- [ ] **Step 1:** `docker compose up -d` → `app` healthy; `curl localhost:8501/contract-studio/` 200.
- [ ] **Step 2:** `curl localhost:8501/api/w05/items` có `law_change-0001`;
  `docker compose exec -T app python - < docker/verify_llm_steps.py` → đề xuất gói 4/4 + ngày đúng, phụ lục `checked`.
- [ ] **Step 3:** `POST /api/chat` một câu lương tối thiểu → có trích dẫn; log không báo lỗi Dense.
- [ ] **Step 4:** Trong container gọi `rag.quality.pii.mask_text` trên câu có tên + CCCD giả → bị che bằng backend hybrid; ghi thời gian.
- [ ] **Step 5:** `docker compose exec app python -m rag.legal graph status` → đồ thị đã dựng.
- [ ] **Step 6:** `docker compose restart app` → log không chạy lại dựng demo / graph; `law_change-0001` vẫn còn.
- [ ] **Step 7:** Với từng giá trị khóa trong `.env`: `docker save <image> | grep -c <giá trị>` → 0.
- [ ] **Step 8:** Ghi số đo (kích thước, thời gian lần đầu, RAM `docker stats`) vào `docker/README.md`; commit
  `docs(team-4.2): kiểm chứng Docker trên volume trống`. Nếu máy không đủ RAM để chạy đủ bước: ghi bước nào chưa
  chạy, không ghi đạt.
