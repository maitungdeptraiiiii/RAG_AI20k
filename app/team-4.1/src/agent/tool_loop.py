"""Một đường chat: tool-calling → chạy tool → bằng chứng → final, có budget và trace."""

from __future__ import annotations

import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from src.agent.evidence import EvidenceLedger
from src.agent.policy import policy
from src.core.errors import LLMError
from src.core.privacy import mask_payload, mask_text
from src.domain.agent import AgentAnswer
from src.domain.citations import Usage
from src.domain.tools import ToolError, ToolFailure, ToolResult


class Agent:
    def __init__(self, llm, registry, config, prompt, recorder, prompt_version="tool_agent.v1"):
        self.llm = llm
        self.registry = registry
        self.config = config
        self.prompt = prompt
        self.recorder = recorder
        self.prompt_version = prompt_version

    def run(self, question, ctx, history=()):
        started = time.monotonic()
        config = self.config
        ledger = EvidenceLedger()
        steps, warnings, seen = [], [], Counter()
        input_tokens = output_tokens = calls = 0
        stop, final, error = "max_steps", "ABSTAIN: Chưa đủ thông tin trong giới hạn xử lý.", None
        branch, policy_message = policy(question)
        steps.append({"type": "policy", "branch": branch})
        messages = [
            {
                "role": "system",
                "content": self.prompt
                + (
                    f"\nNgày truy vấn: {ctx.as_of.isoformat()}. "
                    f"Snapshot: {ctx.dataset.snapshot_id}."
                ),
            }
        ]
        messages.extend(
            {"role": item.role, "content": mask_text(item.content)} for item in history[-6:]
        )
        messages.append({"role": "user", "content": mask_text(question)})
        if branch == "outside":
            stop, final = "policy", "ABSTAIN: " + policy_message
        else:
            if policy_message:
                messages[0]["content"] += "\n" + policy_message
                warnings.append(policy_message)
            schemas = self.registry.schemas(allow_write=ctx.write_allowed and branch != "safety")
            if branch == "safety":
                schemas = [
                    s for s in schemas if s["function"]["name"] in ("search_docs", "find_location")
                ]
            allowed = {s["function"]["name"] for s in schemas}
            for turn_index in range(config.max_steps):
                try:
                    remaining = ctx.remaining()
                    force_final = (
                        turn_index == config.max_steps - 1 or calls >= config.max_tool_calls
                    )
                    cost = self._cost(input_tokens, output_tokens)
                    if config.max_cost_usd is not None and cost >= config.max_cost_usd:
                        stop = "budget"
                        break
                    chosen_schemas = [] if force_final else schemas
                    # UTF-8 bytes là upper bound thận trọng cho payload text; giữ lượt final nhỏ.
                    reserve = len(
                        json.dumps([messages, chosen_schemas], ensure_ascii=False).encode()
                    )
                    available = config.max_total_tokens - input_tokens - output_tokens - reserve
                    if available < 100 and not force_final:
                        force_final, chosen_schemas = True, []
                        reserve = len(json.dumps(messages, ensure_ascii=False).encode())
                        available = config.max_total_tokens - input_tokens - output_tokens - reserve
                    if available < 100:
                        stop = "budget"
                        break
                    max_output = min(config.max_output_tokens, available)
                    if config.max_cost_usd is not None:
                        left = config.max_cost_usd - cost - self._cost(reserve, 0)
                        if left <= 0:
                            stop = "budget"
                            break
                        if config.output_usd_per_million:
                            max_output = min(
                                max_output, int(left * 1_000_000 / config.output_usd_per_million)
                            )
                        if max_output < 100:
                            stop = "budget"
                            break
                    response = self.llm.complete_with_tools(
                        messages,
                        chosen_schemas,
                        timeout=remaining,
                        max_tokens=max_output,
                        tool_choice="none" if force_final else "auto",
                    )
                    input_tokens += response.input_tokens
                    output_tokens += response.output_tokens
                    steps.append(
                        {
                            "type": "llm",
                            "input_tokens": response.input_tokens,
                            "output_tokens": response.output_tokens,
                            "tool_calls": [c.model_dump() for c in response.tool_calls],
                        }
                    )
                    ctx.remaining()
                    if not response.tool_calls:
                        final = response.text or final
                        stop = (
                            "max_steps"
                            if force_final and calls >= config.max_tool_calls
                            else "final"
                        )
                        break
                    if force_final:
                        stop = "max_steps"
                        break
                    messages.append(
                        {
                            "role": "assistant",
                            "content": response.text,
                            "tool_calls": [
                                {
                                    "id": c.id,
                                    "type": "function",
                                    "function": {
                                        "name": c.name,
                                        "arguments": c.arguments,
                                    },
                                }
                                for c in response.tool_calls
                            ],
                        }
                    )
                    prepared = []
                    ids = set()
                    for call in response.tool_calls:
                        if call.id in ids:
                            raise LLMError("Provider trả tool call ID trùng trong một lượt")
                        ids.add(call.id)
                        try:
                            args = mask_payload(json.loads(call.arguments))
                        except (ValueError, TypeError):
                            args = call.arguments
                        if branch == "safety" and isinstance(args, dict):
                            args = dict(args)
                            if call.name == "search_docs":
                                args["doc_types"] = ["manual"]
                            elif call.name == "find_location":
                                args["kind"] = "workshop"
                        key = (call.name, json.dumps(args, sort_keys=True, ensure_ascii=False))
                        seen[key] += 1
                        calls += 1
                        failure = None
                        if call.name not in allowed:
                            failure = ToolError(
                                code="not_permitted", message="Tool ngoài phạm vi lượt này"
                            )
                        elif calls > config.max_tool_calls:
                            failure = ToolError(
                                code="not_permitted", message="Đã đạt giới hạn số tool call"
                            )
                        elif seen[key] > config.max_same_call:
                            failure = ToolError(code="not_permitted", message="Dừng tool call lặp")
                            stop = "loop"
                        prepared.append((call, args, failure))
                    results = self._execute(prepared, ctx, branch)
                    for (call, args, _), result in zip(prepared, results, strict=True):
                        markers = ledger.add(result) if isinstance(result, ToolResult) else {}
                        body = result.model_dump(mode="json") | {"source_markers": markers}
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": call.id,
                                "content": json.dumps(body, ensure_ascii=False),
                            }
                        )
                        summary = body.copy()
                        if "hits" in summary.get("result", {}):
                            summary["result"] = {
                                "refs": [h["ref"] for h in summary["result"]["hits"]]
                            }
                        steps.append(
                            {
                                "type": "tool",
                                "call_id": call.id,
                                "name": call.name,
                                "args": args,
                                "result": summary,
                            }
                        )
                    if stop == "loop":
                        # Dừng thật, không để LLM dùng thêm lượt để lặp tool.
                        final = "ABSTAIN: Tool gọi lặp; chưa đủ bằng chứng để hoàn thành."
                        break
                except ToolFailure:
                    stop, final = "timeout", "ABSTAIN: Đã hết thời gian xử lý câu hỏi."
                    break
                except LLMError as exc:
                    stop, error = "error", exc
                    break
        behavior, text, citations, post_warnings = ledger.finalize(final)
        warnings.extend(ledger.warnings + post_warnings)
        if stop != "final":
            warnings.append("Lượt xử lý dừng: " + stop)
        cost = self._cost(input_tokens, output_tokens)
        answer = AgentAnswer(
            question=mask_text(question),
            answer=text,
            behavior=behavior,
            citations=citations,
            context=list(ctx.chunks.values()),
            llm_model=self.llm.model,
            prompt_version=self.prompt_version,
            usage=Usage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost if config.input_usd_per_million is not None else None,
            ),
            latency_ms=int((time.monotonic() - started) * 1000),
            trace_id=ctx.trace_id,
            snapshot_id=ctx.dataset.snapshot_id,
            stop_reason=stop,
            steps=mask_payload(steps),
            warnings=sorted(set(warnings)),
            actions=ctx.actions,
        )
        payload = answer.model_dump(mode="json", exclude={"actions", "context"})
        payload["catalog_hash"] = ctx.dataset.catalog_hash
        self.recorder(ctx.trace_id, payload)
        if error:
            raise error
        return answer

    def _cost(self, input_tokens, output_tokens):
        cfg = self.config
        return (
            input_tokens * (cfg.input_usd_per_million or 0)
            + output_tokens * (cfg.output_usd_per_million or 0)
        ) / 1_000_000

    def _execute(self, prepared, ctx, branch):
        def run(item):
            call, args, failure = item
            if failure:
                return failure
            bounded = replace(
                ctx,
                deadline=min(
                    ctx.deadline,
                    time.monotonic() + self.config.tool_timeout_s,
                ),
                write_allowed=ctx.write_allowed and branch != "safety",
            )
            result = self.registry.call(call.name, args, bounded, call_id=call.id)
            if bounded.draft_id:
                ctx.draft_id = bounded.draft_id
            return result

        if len(prepared) > 1 and all(item[0].name == "get_vehicle_info" for item in prepared):
            with ThreadPoolExecutor(max_workers=min(4, len(prepared))) as executor:
                return list(executor.map(run, prepared))
        return [run(item) for item in prepared]
