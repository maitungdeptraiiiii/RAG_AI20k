"""MCP server (stdio) expose các tool đọc của registry; dùng chung hàm lõi với /agent/chat.

Chạy từ app/team-4.1: `python -m src.mcp_server`. Chỉ tool trong `READ_TOOLS` (không có tool ghi).
JSON schema của mỗi tool lấy thẳng từ input model (nguồn schema duy nhất, như khi đưa cho LLM).
Mỗi lần gọi: context snapshot active, timeout `tools.tool_timeout_s`, trace `endpoint: "mcp"`.
Không in ra stdout: stdout là kênh giao thức MCP.
"""

from __future__ import annotations

import json
import logging
import time

import anyio
import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from src.tools.registry import READ_TOOLS

logger = logging.getLogger(__name__)


def run_tool(runtime, name: str, arguments: dict) -> dict:
    started = time.perf_counter()
    ctx = runtime.context(timeout_s=runtime.config.tool_timeout_s)
    result = runtime.registry.call(name, arguments, ctx)
    payload = {
        "tool": name,
        "snapshot_id": ctx.snapshot_id,
        "result": result.model_dump(mode="json"),
    }
    try:
        runtime.store.record_trace(
            ctx.trace_id,
            payload
            | {
                "endpoint": "mcp",
                "args": arguments,
                "latency_ms": int((time.perf_counter() - started) * 1000),
            },
        )
    except Exception:
        logger.exception("không ghi được trace MCP %s", name)
    return payload | {"trace_id": ctx.trace_id}


def create_server(runtime) -> Server:
    server = Server("vinfast-tools")
    definitions = [runtime.registry.tools[name] for name in READ_TOOLS]

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return [
            types.Tool(
                name=d.name,
                description=d.description,
                inputSchema=d.input_model.model_json_schema(),
            )
            for d in definitions
        ]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
        if name not in READ_TOOLS:
            raise ValueError(f"Tool không có trên MCP: {name}")
        payload = await anyio.to_thread.run_sync(run_tool, runtime, name, arguments or {})
        text = json.dumps(payload, ensure_ascii=False, default=str)
        return [types.TextContent(type="text", text=text)]

    return server


async def main() -> None:
    from src.api.real import build_real
    from src.core.config import get_settings

    runtime = build_real(get_settings())[5]
    server = create_server(runtime)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    anyio.run(main)
