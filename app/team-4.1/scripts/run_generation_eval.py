"""Generate answers from saved retrieval results; resume completed questions."""

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from scripts.run_eval import read_jsonl, score_run
from src.core.config import get_settings, load_generation_config
from src.core.errors import LLMError
from src.domain.documents import RetrievedChunk
from src.domain.evaluation import EvalQuestion, RunRecord
from src.generation.answer import answer_question
from src.generation.llm.openai_compat import make_llm
from src.generation.prompts import load_prompt
from src.retrieval.runfile import load_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    settings = get_settings()
    questions = read_jsonl(args.questions, EvalQuestion)
    records = read_jsonl(args.run, RunRecord)
    score_run(questions, records)
    snapshot = load_snapshot(settings.data_dir / "processed")
    if snapshot.snapshot_id != questions[0].snapshot_id:
        raise ValueError("Snapshot mismatch")
    chunks = {c.chunk_id: c for c in snapshot.chunks}
    lookup = {r.qid: r for r in records}
    config = load_generation_config(settings.config_path)
    version, template = load_prompt(config.prompt)
    contexts = {}
    for q in questions:
        hits = sorted(lookup[q.id].hits, key=lambda h: h.rank)[:5]
        for h in hits:
            c = chunks[h.chunk_id]
            if c.doc_id != h.doc_id or c.evidence_units() != set(h.evidence_units):
                raise ValueError(f"{q.id}: run does not match snapshot")
        contexts[q.id] = [
            RetrievedChunk(
                chunk=chunks[h.chunk_id], rank=h.rank, score=h.score, method=lookup[q.id].method
            )
            for h in hits
        ]
    args.out_dir.mkdir(parents=True, exist_ok=True)
    manifest = args.out_dir / "manifest.json"
    identity = {
        "dataset_sha256": hashlib.sha256(args.questions.read_bytes()).hexdigest(),
        "run_sha256": hashlib.sha256(args.run.read_bytes()).hexdigest(),
        "snapshot_id": snapshot.snapshot_id,
        "method": records[0].method,
        "provider": settings.llm_provider,
        "requested_model": settings.llm_model,
        "prompt_version": version,
        "prompt_sha256": hashlib.sha256(template.encode()).hexdigest(),
        "max_context_chunks": config.max_context_chunks,
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "code_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [Path(__file__), *sorted(Path("src/generation").rglob("*.py"))]
        },
    }
    if manifest.exists():
        if json.loads(manifest.read_text())["identity"] != identity:
            raise ValueError("Output identity changed; choose a new out-dir")
    else:
        manifest.write_text(
            json.dumps(
                {
                    "identity": identity,
                    "created_at": datetime.now(UTC).isoformat(),
                    "temperature": 0.0,
                    "max_tokens": 1024,
                    "cost_usd": None,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
    llm = make_llm(settings)
    for q in questions:
        target = args.out_dir / f"{q.id}.json"
        if target.exists():
            saved = json.loads(target.read_text())
            if saved["qid"] != q.id or saved["answer"]["question"] != q.question:
                raise ValueError("Invalid cached answer")
            print(f"{q.id}: cached", flush=True)
            continue
        try:
            answer = answer_question(
                q.question,
                contexts[q.id],
                llm=llm,
                template=template,
                prompt_version=version,
                documents=snapshot.documents,
                max_context_chunks=config.max_context_chunks,
            )
        except LLMError:
            print(f"{q.id}: LLM request failed; rerun to resume", flush=True)
            return 1
        payload = {
            "qid": q.id,
            "generated_at": datetime.now(UTC).isoformat(),
            "answer": answer.model_dump(mode="json"),
        }
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        temp.replace(target)
        print(f"{q.id}: {answer.behavior}", flush=True)
    print(f"Complete: {len(questions)} answers in {args.out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
