"""Gọi tool trực tiếp để kiểm tra nghiệp vụ, không tốn lượt LLM."""

import argparse
import json
import sys
import uuid

from sqlalchemy.exc import SQLAlchemyError

from src.core.config import get_settings
from src.domain.structured import ToolDataset
from src.domain.tools import ToolContext, ToolError
from src.storage.db import make_engine, make_session_factory
from src.tools.catalog import read_catalog
from src.tools.inputs import ListVehiclesInput
from src.tools.registry import build_registry
from src.tools.runtime import ToolRuntime
from src.tools.vehicle_info import list_vehicles


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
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
    engine = None
    try:
        arguments = json.loads(args.args)
        settings = get_settings()
        if args.name == "list_vehicles" and not settings.database_url:
            catalog, catalog_hash = read_catalog(settings.data_dir / "manifest" / "vehicles.yaml")
            ctx = ToolContext(
                dataset=ToolDataset(catalog=catalog, catalog_hash=catalog_hash),
                trace_id=str(uuid.uuid4()),
                session_id="cli",
                request_id=str(uuid.uuid4()),
            )
            result = list_vehicles(ListVehiclesInput.model_validate(arguments), ctx)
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
                    "tool": args.name,
                    "result": result.model_dump(mode="json"),
                    "snapshot_id": ctx.dataset.snapshot_id,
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
