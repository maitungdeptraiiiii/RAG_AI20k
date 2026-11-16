"""Gọi tool trực tiếp để kiểm tra nghiệp vụ, không tốn lượt LLM.

python -m scripts.run_tool --list
python -m scripts.run_tool get_vehicle_info --args '{"vehicles": [{"model": "VF 5"}]}'
`search_docs` dựng retriever đang phục vụ như API (cần cấu hình embedding/rerank đầy đủ).
"""

import argparse
import json
import sys

from sqlalchemy.exc import SQLAlchemyError

from src.core.config import get_settings
from src.domain.tools import ToolError
from src.storage.db import make_engine, make_session_factory
from src.tools.registry import build_registry
from src.tools.runtime import ToolRuntime


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", nargs="?")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--args", default="{}", help="JSON object theo input schema của tool")
    parser.add_argument("--question", default="")
    parser.add_argument("--session-id", default=None)
    parser.add_argument("--request-id", default=None)
    parser.add_argument("--method", choices=["bm25", "dense", "hybrid_rrf"], default="hybrid_rrf")
    args = parser.parse_args(argv)
    if args.list:
        print(
            json.dumps(
                build_registry(None, None, None).schemas(allow_write=True),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if not args.name:
        parser.error("Cần tên tool hoặc --list")
    settings = get_settings()
    if not settings.database_url:
        parser.error("Cần DATABASE_URL")
    engine = None
    try:
        arguments = json.loads(args.args)
        if args.name == "search_docs":
            from src.api.real import build_real

            runtime = build_real(settings)[5]
        else:
            engine = make_engine(settings.database_url)
            runtime = ToolRuntime(settings, make_session_factory(engine))
        ctx = runtime.context(
            question=args.question,
            session_id=args.session_id,
            request_id=args.request_id,
            method=args.method,
        )
        result = runtime.registry.call(args.name, arguments, ctx, call_id="cli-call")
        runtime.store.record_trace(
            ctx.trace_id,
            {
                "endpoint": "cli",
                "tool": args.name,
                "result": result.model_dump(mode="json"),
                "snapshot_id": ctx.snapshot_id,
            },
        )
        print(
            json.dumps(
                {
                    "trace_id": ctx.trace_id,
                    "result": result.model_dump(mode="json"),
                    "actions": ctx.actions,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1 if isinstance(result, ToolError) else 0
    except SQLAlchemyError:
        print("Tool DB lỗi; kiểm tra kết nối và migration", file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"Tool: {exc}", file=sys.stderr)
        return 1
    finally:
        if engine:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
