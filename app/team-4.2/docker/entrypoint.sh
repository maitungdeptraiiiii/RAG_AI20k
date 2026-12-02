#!/bin/sh
# Khởi động app Team 4.2 trong Docker: tắt tính năng thiếu khóa (có cảnh báo), lần đầu dựng demo W05 + đồ thị luật.
set -eu
cd /app
DATA=/app/data/team-4.2

say() { echo "[team42] $*"; }
warn() { echo "[team42] CẢNH BÁO: $*" >&2; }

[ -n "${OPENAI_API_KEY:-}" ] || warn "thiếu OPENAI_API_KEY — chat, đề xuất sửa gói, soạn phụ lục sẽ báo lỗi."
if [ -z "${ADMIN_USERNAME:-}" ] || [ -z "${ADMIN_PASSWORD:-}" ]; then
    warn "thiếu ADMIN_USERNAME hoặc ADMIN_PASSWORD — không ai đăng nhập được (chưa có tài khoản Admin) cho tới khi đặt trong .env (xem mục Tài khoản trong README.md cạnh docker-compose.yml)."
fi
if [ -z "${JINA_API_KEY:-}" ]; then
    warn "thiếu JINA_API_KEY — không có chế độ BM25: chat luật chỉ chạy nếu legal/vector-v2 đã điền sẵn (migrate) và mọi thay đổi luật bị giữ (index_not_ready, Admin không vượt được) vì không embed được."
fi
if [ -z "${TYPESAFE_API_KEY:-}" ]; then
    export RERANK_BACKEND=none
    warn "thiếu TYPESAFE_API_KEY — tắt rerank Jev."
fi
if [ -z "${OPENROUTER_API_KEY:-}" ]; then
    export OCR_ENGINE=none
    warn "thiếu OPENROUTER_API_KEY — tắt OCR ảnh / PDF scan (PDF có chữ vẫn đọc được)."
fi

if [ -d "$DATA/w05-present/before" ]; then
    # Chế độ trình diễn: dữ liệu (trước / sau cập nhật luật / sau rollback) đã nằm sẵn trong image; mỗi lần khởi động
    # bắt đầu từ bản "trước". Nút "Cập nhật luật" và "Rollback" trên /admin chuyển giữa các bản chạy sẵn.
    export W05_PRESENT_DIR="$DATA/w05-present"
    say "chế độ trình diễn W05 (dữ liệu có sẵn trong image)"
elif [ ! -f "$DATA/.w05-demo-ready" ]; then
    say "lần đầu: dựng dữ liệu demo W05 (vài phút)..."
    rm -rf "$DATA/w05-demo"
    python scripts/w05_demo_setup.py --legal-dir "$DATA/legal" --out "$DATA/w05-demo"
    python -m rag.watch detect --replay "$W05_DIR/replay.json"
    touch "$DATA/.w05-demo-ready"
fi

if [ ! -f "$DATA/.graph-built" ]; then
    say "lần đầu: nạp đồ thị luật vào Neo4j..."
    tries=${GRAPH_WAIT_TRIES:-12}             # Neo4j có thể chưa sẵn sàng: thử tối đa tries lần, cách 10 giây
    while [ "$tries" -gt 0 ]; do
        if python -m rag.legal graph build; then
            touch "$DATA/.graph-built"
            break
        fi
        tries=$((tries - 1))
        [ "$tries" -gt 0 ] && sleep 10
    done
    [ -f "$DATA/.graph-built" ] || warn "chưa nạp được đồ thị luật (Neo4j?) — app vẫn chạy; lần khởi động sau sẽ thử lại."
fi

say "mở http://localhost:${APP_PORT:-$PORT}/login"
exec python ui/server.py
