# run7 — bench agent test 50 trên nhánh W05 (K5, 01/12/2026)

Commit `bae7c70` (nhánh `feat/team-4.2/w05-change-impact`). Cùng cấu hình run6: `--agent-impl tools`, split `test`
(50 câu, dataset sha256 `d8ae02…0261`), `gpt-6-luna`, 4 luồng, `AGENT_MAX_OUTPUT_TOKENS=8000`,
`AGENT_MAX_MODEL_BYTES=1500000`, `AGENT_DEADLINE_S=420`. Baseline và phần chấm baseline chép từ run6 (không đổi).

```bash
AGENT_MAX_OUTPUT_TOKENS=8000 AGENT_MAX_MODEL_BYTES=1500000 AGENT_DEADLINE_S=420 \
  app/team-4.2/.venv/Scripts/python.exe evals/team-4.2/runners/run_agent_vs_baseline.py \
  --system agent --agent-impl tools --split test --workers 4 --out <run7>
app/team-4.2/.venv/Scripts/python.exe evals/team-4.2/runners/judge_agent_vs_baseline.py --run <run7>
```

**Kết quả:** task success agent **84%** = run6 → tụt **0 câu** (ngưỡng `agent_max_drop: 2`) → **đạt**.

**Cách đọc:** cả 50/50 câu được trả từ cache LLM (`llm_requests = 0`, độ trễ < 1 s) và câu trả lời trùng từng ký tự với
run6. Cache khóa theo toàn bộ prompt nên điều này chứng minh mọi đầu vào của từng lời gọi LLM (truy xuất, công cụ,
prompt) giống hệt run6: W05 không làm đổi đường đi của agent. Lần chạy này **không** đo độ dao động của LLM khi gọi lại
(model suy luận, không tất định); độ trễ / token trong REPORT là của lần chạy cache, không dùng làm số chi phí.
