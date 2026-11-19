"""Local PII accuracy/latency benchmark; does not contact a RAG API."""
from __future__ import annotations
import argparse
from dataclasses import asdict
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from rag.quality.pii import MaskState, mask_text
from rag.quality.pii_detection import PIIConfig, fingerprint
from rag.quality.pii_eval import aggregate, load_dataset


def percentile(values, p):
    ordered = sorted(values)
    return ordered[min(len(ordered)-1, max(0, __import__('math').ceil(len(ordered)*p)-1))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--backend", choices=["regex", "model", "hybrid"], default="regex")
    parser.add_argument("--model-kind", choices=["token-classification", "gliner2"], default="token-classification")
    parser.add_argument("--model-dir", default="")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--dtype", choices=["float32", "float16"], default="float32")
    parser.add_argument("--threshold", type=float, default=.5)
    parser.add_argument("--entity-policy", choices=["legal", "all"], default="legal")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--repeat", type=int, default=200)
    parser.add_argument("--disable-neural", action="store_true", help="Evaluation ablation only; never a runtime fallback")
    parser.add_argument("--extended", action="store_true", help="Also measure history, 10k tokens and concurrent load")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new report path; never overwrite benchmark evidence")
    if args.repeat < 1 or args.warmup < 0 or (args.limit is not None and args.limit < 1):
        parser.error("Invalid benchmark counts")
    cfg = PIIConfig(backend=args.backend, model_kind=args.model_kind, model_dir=args.model_dir,
                    device=args.device, dtype=args.dtype, threshold=args.threshold,
                    entity_policy=args.entity_policy)
    from rag.quality.pii_detection import POLICY_VERSION, sha256_file
    source_dir = Path(__file__).resolve().parents[3] / 'app/team-4.2/src/rag/quality'
    code_checksums = {name: sha256_file(source_dir / name) for name in ['pii.py', 'pii_detection.py', 'pii_eval.py']}
    for key, value in asdict(cfg).items():
        os.environ['PII_'+key.upper()] = str(value)
    if args.disable_neural:
        if args.backend != 'hybrid':
            parser.error("--disable-neural requires --backend hybrid")
        import rag.quality.pii as pii_module
        pii_module.model_spans = lambda text, config: []
    rows = [r for r in load_dataset(args.dataset) if r['split'] == args.split]
    if args.limit:
        # Spread limited smoke samples across the corpus, including negatives.
        rows = rows[::max(1, len(rows)//args.limit)][:args.limit]
    if not rows:
        parser.error("No samples for this split")
    start = time.perf_counter()
    pii_id = fingerprint(cfg)
    cold = mask_text(rows[0]['text'])
    cold_s = time.perf_counter()-start
    samples = [(rows[0], cold.spans)]
    for i, row in enumerate(rows[1:], 1):
        samples.append((row, mask_text(row['text']).spans))
        if i % 100 == 0:
            print(f"Evaluated {i+1}/{len(rows)}", flush=True)
    # Fixed short synthetic request; end-to-end PII input + output scan, no network.
    input_text = "Tôi là Nguyễn Minh An, gọi 0912345678 hoặc gửi an@example.test."
    output_text = "Tôi sẽ giải thích Điều 3 cho [USER_NAME_1]."
    elapsed = []
    for i in range(args.warmup + args.repeat):
        state = MaskState(prefix='USER_')
        t = time.perf_counter()
        mask_text(input_text, state=state)
        mask_text(output_text, state=state)
        if args.device == 'cuda' and args.backend != 'regex':
            import torch
            torch.cuda.synchronize()
        if i >= args.warmup:
            elapsed.append((time.perf_counter()-t)*1000)
    report = {"config": asdict(cfg), "fingerprint": pii_id, "split": args.split,
              "policy_version": POLICY_VERSION, "ablation_disable_neural": args.disable_neural,
              "code_checksums": code_checksums,
              "dataset_sha256": __import__('hashlib').sha256(args.dataset.read_bytes()).hexdigest(),
              "samples": len(rows), "independent_review": all(r.get('reviewed') is True for r in rows),
              "development_regression": args.dataset.name == 'pii_challenge_v1.jsonl',
              "hardware": {"platform": platform.platform(), "cpu": platform.processor()},
              "accuracy": aggregate(samples), "cold_load_and_first_mask_s": cold_s,
              "latency_ms": {"kind": "short input + output PII", "warmup": args.warmup, "n": args.repeat,
                             "p50": statistics.median(elapsed), "p95": percentile(elapsed, .95), "max": max(elapsed)},
              "production_approved": False,
              "release_note": "Only benchmark evidence; independent labels and ALL PRD gates are required."}
    if args.backend != 'regex':
        import torch
        report['runtime'] = {name: importlib.metadata.version(name) for name in ['torch', 'transformers', 'tokenizers']}
        if args.device == 'cuda':
            report['hardware'].update(gpu=torch.cuda.get_device_name(),
                                       peak_allocated_mib=torch.cuda.max_memory_allocated()/2**20,
                                       peak_reserved_mib=torch.cuda.max_memory_reserved()/2**20)
    if args.extended and args.backend != 'regex':
        from rag.quality.pii_detection import get_model_detector
        tokenizer = get_model_detector(cfg)._tokenizer
        if tokenizer is None:
            parser.error("Extended benchmark requires actual neural inference")
        unit = "Người lao động có quyền được trả lương đầy đủ theo hợp đồng. "
        tokens = tokenizer.encode(unit * 1500, add_special_tokens=False)
        texts = {"history_1024": tokenizer.decode(tokens[:1024]), "ingest_10000": tokenizer.decode(tokens[:10000])}
        report['extended'] = {}
        for name, value in texts.items():
            values = []
            for i in range(args.warmup + args.repeat):
                t = time.perf_counter()
                mask_text(value)
                if args.device == 'cuda':
                    torch.cuda.synchronize()
                if i >= args.warmup:
                    values.append((time.perf_counter()-t)*1000)
            report['extended'][name] = {"input_tokens": len(tokenizer.encode(value, add_special_tokens=False)),
                                       "n": len(values), "p50_ms": statistics.median(values),
                                       "p95_ms": percentile(values, .95), "max_ms": max(values)}
        def request(value):
            t = time.perf_counter()
            try:
                mask_text(value)
                return {"ms": (time.perf_counter()-t)*1000, "ok": True}
            except Exception as exc:
                return {"ms": (time.perf_counter()-t)*1000, "ok": False, "code": type(exc).__name__}
        with ThreadPoolExecutor(max_workers=3) as pool:
            runs = list(pool.map(request, [input_text, input_text, texts['ingest_10000']] * 20))
        report['extended']['concurrent_2chat_ingest'] = {"requests": len(runs),
            "failures": sum(not x['ok'] for x in runs), "p95_ms_including_wait": percentile([x['ms'] for x in runs], .95)}
        if args.device == 'cuda':
            report['hardware'].update(peak_allocated_mib=torch.cuda.max_memory_allocated()/2**20,
                                       peak_reserved_mib=torch.cuda.max_memory_reserved()/2**20,
                                       total_vram_mib=torch.cuda.get_device_properties(0).total_memory/2**20)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({"samples": len(rows), "micro": report['accuracy']['micro'],
                      "latency_ms": report['latency_ms'], "report": str(args.out)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
