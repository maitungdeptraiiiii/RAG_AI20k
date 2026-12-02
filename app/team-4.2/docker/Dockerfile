# syntax=docker/dockerfile:1.7
# Team 4.2 — app đầy đủ (Contract Studio, chat luật, W05, PII model). Build context: app/team-4.2
#   .venv/Scripts/python.exe scripts/docker_prepare_data.py --present data/team-4.2/w05-present   # tạo data/docker-build/ trước
#   docker compose -f docker/docker-compose.build.yml build
# Không chứa khóa API: mọi khóa truyền lúc chạy (docker/.env.example).

# ---- giao diện Contract Studio ---------------------------------------------------------------------------
FROM node:22-alpine AS ui
WORKDIR /ui
COPY contract-studio/package.json contract-studio/package-lock.json ./
RUN npm ci
COPY contract-studio/index.html contract-studio/thay-doi-luat.html contract-studio/tsconfig.json contract-studio/vite.config.ts ./
COPY contract-studio/src ./src
RUN npm run build

# ---- Python + thư viện (torch bản CPU) --------------------------------------------------------------------
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-vie curl \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.10,<3"
COPY pyproject.toml /tmp/pyproject.toml
RUN python - <<'EOF'
import tomllib
project = tomllib.load(open("/tmp/pyproject.toml", "rb"))["project"]
deps = list(project["dependencies"])
for extra in ("pii", "graph", "jev", "neural"):
    deps += project["optional-dependencies"][extra]
open("/tmp/requirements.txt", "w").write("\n".join(deps) + "\n")
EOF
RUN pip install -r /tmp/requirements.txt huggingface_hub

# ---- model che PII (tải một lần, có manifest SHA-256; runtime không gọi Hugging Face) ----------------------
FROM base AS model
WORKDIR /build
COPY src/rag/__init__.py src/rag/__init__.py
COPY src/rag/quality/__init__.py src/rag/quality/pii_detection.py src/rag/quality/
COPY scripts/provision_pii_model.py scripts/
RUN PYTHONPATH=src python scripts/provision_pii_model.py OpenMed/OpenMed-PII-Vietnamese-BigMed-Large-278M-v1 \
        --revision f253fd932f0508be1eac3d1323e41bc3efe2ef70 --out /models/pii-bigmed

# ---- image chạy -------------------------------------------------------------------------------------------
FROM base AS runtime
WORKDIR /app
COPY --from=model /models/pii-bigmed /app/models/pii-bigmed
COPY data/docker-build/legal /app/data/team-4.2/legal
# Bộ trình diễn W05 (before / after / rolledback, snapshot dùng chung là hard link trong tar): giải nén thẳng từ context,
# không giữ bản sao tar trong image. Không có present.tar (build gọn) thì entrypoint tự dựng demo như trước.
RUN --mount=type=bind,source=data/docker-build,target=/ctx \
    if [ -f /ctx/present.tar ]; then tar -xf /ctx/present.tar -C /app/data/team-4.2; fi
COPY data/docker-build/seeds.yaml /app/config/seeds.yaml
COPY src ./src
COPY ui ./ui
COPY scripts ./scripts
COPY tests/fixtures/rete ./tests/fixtures/rete
COPY tests/fixtures/w05 ./tests/fixtures/w05
COPY --from=ui /ui/dist ./contract-studio/dist
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN sed -i 's/\r$//' /usr/local/bin/entrypoint.sh && chmod +x /usr/local/bin/entrypoint.sh

ENV PYTHONPATH=/app/src LEGAL_SEEDS=/app/config/seeds.yaml \
    HOST=0.0.0.0 PORT=8501 \
    DATA_DIR=data/team-4.2 \
    EMBED_MODEL=jina-embeddings-v5-text-small EMBED_DIM=1024 \
    LLM_MODEL=gpt-6-luna LLM_TEMPERATURE=none \
    MAX_SYLLABLES=300 ARM_K=20 RRF_K=60 TOP_K=5 \
    ADVANCED=hyde RERANK_BACKEND=jev RERANK_N=20 \
    CONTEXT_MIN_P=0.5 CONTEXT_MAX_BLOCKS=8 CONTEXT_MAX_WORDS=2400 \
    OCR_ENGINE=gemini TESSERACT_CMD=/usr/bin/tesseract AGENT_IMPL=tools \
    CONTRACT_GRAPH=1 LEGAL_GRAPH=1 \
    NEO4J_URI=bolt://neo4j:7687 NEO4J_USER=neo4j NEO4J_DATABASE=neo4j \
    PII_BACKEND=hybrid PII_MODEL_KIND=token-classification PII_MODEL_DIR=/app/models/pii-bigmed \
    PII_ENTITY_POLICY=legal PII_DEVICE=cpu PII_DTYPE=float32 \
    W05_ENABLED=1 \
    W05_DIR=/app/data/team-4.2/w05-demo/w05 \
    W05_LEGAL_DIR=/app/data/team-4.2/w05-demo/legal \
    W05_CONTRACTS_DIR=/app/data/team-4.2/w05-demo/contracts

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=10s --start-period=900s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8501/api/health >/dev/null || exit 1
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
