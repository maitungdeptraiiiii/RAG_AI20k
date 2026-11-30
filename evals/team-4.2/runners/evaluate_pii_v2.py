"""Offline real-model evaluation: original 54 labels and actual application policy."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import csv
import hashlib
import html
import importlib.metadata
import json
import os
from pathlib import Path
import socket
import statistics
import time

from pii_benchmark_v2 import LABELS54, canonical_gold, validate
from rag.quality.pii import mask_text
from rag.quality.pii_detection import PIIConfig, PIIUnavailable, fingerprint, get_model_detector, sha256_file
from rag.quality.pii_eval import metrics, score_sample


def decode_raw(text, offsets, ids, scores, id2label):
    out, current = [], None
    for (a, b), index, score in zip(offsets, ids, scores, strict=True):
        tag = id2label[int(index)]
        prefix, _, label = tag.partition('-')
        if b <= a or tag == 'O':
            if current: out.append(current)
            current = None
            continue
        if label not in LABELS54: raise ValueError('Unexpected model label')
        if current and current['label'] == label and (
                (prefix == 'I' and a >= current['start'] and not text[current['end']:a].strip())
                or a <= current['end']):
            current['end'] = max(current['end'], b)
            current['score'] = min(current['score'], float(score))
        else:
            if current: out.append(current)
            current = {'start': a, 'end': b, 'label': label, 'score': float(score)}
    if current: out.append(current)
    return out


def raw_inference(detector, text):
    cfg, torch, tokenizer, model = detector.config, detector._torch, detector._tokenizer, detector._model
    encoded = tokenizer(text, return_offsets_mapping=True, return_overflowing_tokens=True,
                        max_length=cfg.max_tokens, stride=cfg.overlap, truncation=True, padding=False)
    spans = []
    with torch.inference_mode():
        for i, offsets in enumerate(encoded['offset_mapping']):
            inputs = {k: torch.tensor([v[i]], device=cfg.device) for k, v in encoded.items()
                      if k in tokenizer.model_input_names}
            probabilities = model(**inputs).logits[0].float().softmax(-1)
            confidence, ids = probabilities.max(-1)
            spans.extend(s for s in decode_raw(text, offsets, ids.tolist(), confidence.tolist(), model.config.id2label)
                         if s['score'] >= cfg.threshold)
    # Deduplicate overlapping windows; union only overlapping spans of SAME original label.
    by_span = {}
    for s in spans:
        key = (s['start'], s['end'], s['label'])
        if key not in by_span or s['score'] > by_span[key]['score']: by_span[key] = s
    merged = []
    for label in LABELS54:
        group = sorted((s for s in by_span.values() if s['label'] == label), key=lambda s: (s['start'], s['end']))
        for s in group:
            if merged and merged[-1]['label'] == label and s['start'] < merged[-1]['end']:
                merged[-1]['end'] = max(merged[-1]['end'], s['end'])
                merged[-1]['score'] = min(merged[-1]['score'], s['score'])
            else:
                merged.append(dict(s))
    return sorted(merged, key=lambda s: (s['start'], s['end'], s['label'])), len(encoded['input_ids'])


def report_counts(samples, label_key):
    total, types = Counter(), defaultdict(Counter)
    for gold, pred, protected in samples:
        total.update(score_sample(gold, pred, protected))
        for kind in {s[2] for s in gold+pred}:
            types[kind].update(score_sample([s for s in gold if s[2] == kind], [s for s in pred if s[2] == kind]))
    result = {label_key: metrics(total), 'per_type': {k: metrics(v) for k, v in sorted(types.items())}}
    defined = [v['f1'] for v in result['per_type'].values() if v.get('gold') and v['f1'] is not None]
    result['macro_f1'] = statistics.mean(defined) if defined else None
    return result


def mask_for_evaluation(text, config):
    """Blocked enhanced requests remain in the cohort, with empty predictions.

    Legacy evaluation still aborts on failures; only the explicit opt-in profile
    reports safe errors as availability failures rather than dropping samples.
    """
    try:
        return mask_text(text), 'ok'
    except PIIUnavailable:
        if config.enhancement == 'none':
            raise
        return None, 'safe_error'


def export_review(path, rows):
    cards = []
    for r in rows:
        labels = ', '.join(sorted({e['label'] for e in r['gold_entities']})) or 'negative'
        status = 'error' if r['application_counts']['fp'] or r['application_counts']['fn'] else 'pass'
        fields = [('Câu gốc', r['input_text']), ('Sau masking trong ứng dụng', r['masked_text']),
                  ('Gold 54 nhãn', json.dumps(r['gold_entities'], ensure_ascii=False)),
                  ('Model dự đoán 54 nhãn', json.dumps(r['model_entities'], ensure_ascii=False)),
                  ('Điểm ứng dụng', json.dumps(r['application_counts'], ensure_ascii=False))]
        content = ''.join('<h4>'+html.escape(k)+'</h4><pre>'+html.escape(v)+'</pre>' for k, v in fields)
        cards.append('<details data-search="'+html.escape((r['id']+' '+labels+' '+r['scenario']+' '+status).lower(), quote=True)+'"><summary>'+html.escape(r['id']+' | '+r['scenario']+' | '+labels+' | '+status)+'</summary>'+content+'</details>')
    page = '''<!doctype html><meta charset="utf-8"><title>PII benchmark v2 — từng câu</title>
<style>body{font:16px system-ui;max-width:1200px;margin:30px auto;padding:12px;background:#f6f7f8;color:#18232c}input{width:95%;padding:12px;margin:15px 0}details{background:white;border:1px solid #ccd3d9;border-radius:8px;margin:9px 0;padding:12px}summary{cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px monospace;background:#f3f5f7;padding:12px}h4{margin-bottom:4px}</style>
<h1>Đối chiếu PII từng câu</h1><p>Dữ liệu tổng hợp chưa được reviewer độc lập kiểm nhãn. Pass/error trong tiêu đề là điểm ứng dụng; dự đoán gốc 54 nhãn có thể khác. Không sửa gold dựa vào kết quả model.</p>
<input id="filter" placeholder="Lọc: PASSWORD, long_tail, negative, error hoặc ID"><div id="cards">'''+''.join(cards)+'''</div>
<script>document.getElementById('filter').addEventListener('input',e=>{let q=e.target.value.toLowerCase().trim();document.querySelectorAll('details').forEach(d=>d.hidden=!d.dataset.search.includes(q))})</script>'''
    path.write_text(page, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--split', choices=['dev', 'test'], default='test')
    parser.add_argument('--model-dir', required=True)
    parser.add_argument('--backend', choices=['model', 'hybrid', 'regex'], default='model')
    parser.add_argument('--entity-policy', choices=['all', 'legal'], default='all')
    parser.add_argument('--device', choices=['cuda', 'cpu'], default='cuda')
    parser.add_argument('--dtype', choices=['float16', 'float32'], default='float16')
    parser.add_argument('--enhancement', choices=['none', 'structured-v1'], default='none')
    parser.add_argument('--thresholds-file', default='')
    parser.add_argument('--thresholds-sha256', default='')
    parser.add_argument('--out-dir', type=Path, required=True)
    args = parser.parse_args()
    if args.out_dir.exists(): parser.error('Use a new output directory; do not overwrite evidence')
    rows_all = [json.loads(s) for s in args.dataset.read_text(encoding='utf-8').splitlines() if s.strip()]
    validate(rows_all)
    manifest = json.loads(args.dataset.with_suffix('.manifest.json').read_text(encoding='utf-8'))
    assert sha256_file(args.dataset) == manifest['sha256'], 'Frozen dataset checksum mismatch'
    rows = [r for r in rows_all if r['split'] == args.split]
    cfg = PIIConfig(backend=args.backend, model_dir=args.model_dir, device=args.device,
                    dtype=args.dtype, entity_policy=args.entity_policy, enhancement=args.enhancement,
                    thresholds_file=args.thresholds_file, thresholds_sha256=args.thresholds_sha256)
    for k, v in asdict(cfg).items(): os.environ['PII_'+k.upper()] = str(v)
    os.environ['HF_HUB_OFFLINE'] = os.environ['TRANSFORMERS_OFFLINE'] = '1'
    def no_network(*args, **kwargs): raise RuntimeError('Benchmark attempted network access')
    socket.socket.connect = no_network
    start = time.perf_counter()
    pii_id = fingerprint(cfg)
    detector = None
    if args.backend != 'regex':
        detector = get_model_detector(cfg)
        detector._load()
        actual_labels = {s[2:] for s in detector._model.config.id2label.values() if s != 'O'}
        assert actual_labels == set(LABELS54), 'Checkpoint does not contain exactly the specified 54 labels'
    load_seconds = time.perf_counter()-start
    args.out_dir.mkdir(parents=True)
    raw_samples, app_samples, details, elapsed = [], [], [], []
    slices_raw, slices_app = defaultdict(list), defaultdict(list)
    confusion = Counter()
    for i, row in enumerate(rows):
        t = time.perf_counter()
        raw, windows = raw_inference(detector, row['text']) if detector else ([], 0)
        masked, status = mask_for_evaluation(row['text'], cfg)
        masked_spans = list(masked.spans) if masked is not None else []
        if detector and cfg.device == 'cuda': detector._torch.cuda.synchronize()
        elapsed.append((time.perf_counter()-t)*1000)
        raw_gold = [(e['start'], e['end'], e['label']) for e in row['entities']]
        raw_pred = [(e['start'], e['end'], e['label']) for e in raw]
        app_gold = canonical_gold(row, cfg.entity_policy)
        protected = [(e['start'], e['end']) for e in row['entities'] if cfg.entity_policy == 'legal' and not e['legal_mask']]
        app_sample, raw_sample = (app_gold, masked_spans, protected), (raw_gold, raw_pred, [])
        if detector: raw_samples.append(raw_sample)
        app_samples.append(app_sample)
        for key in [row['scenario'], 'ambiguous' if row['taxonomy_ambiguous'] else 'less_ambiguous']:
            slices_app[key].append(app_sample)
            if detector: slices_raw[key].append(raw_sample)
        for a, b, label in raw_gold:
            candidates = [(min(b, y)-max(a, x), predicted) for x, y, predicted in raw_pred if a < y and b > x]
            guessed = max(candidates)[1] if candidates else 'MISSED'
            confusion[(label, guessed)] += 1
        detail = {'id': row['id'], 'scenario': row['scenario'], 'input_text': row['text'],
                  'masked_text': masked.masked_text if masked is not None else '[BLOCKED: PIIUnavailable]',
                  'status': status, 'gold_entities': row['entities'], 'model_entities': raw,
                  'application_predictions': masked_spans, 'windows': windows,
                  'raw_counts': score_sample(raw_gold, raw_pred),
                  'application_counts': score_sample(*app_sample), 'elapsed_ms_raw_plus_app': elapsed[-1]}
        details.append(detail)
        if i % 100 == 0: print(f'Evaluated {i+1}/{len(rows)}', flush=True)
    root = Path(__file__).resolve().parents[3]
    paths = [Path(__file__), Path(__file__).with_name('pii_benchmark_v2.py'),
             root/'app/team-4.2/src/rag/quality/pii.py', root/'app/team-4.2/src/rag/quality/pii_detection.py']
    if cfg.enhancement != 'none':
        paths.extend(root/'app/team-4.2/src/rag/quality'/name for name in
                     ('pii_runtime.py', 'pii_candidates.py', 'pii_resolver.py', 'pii_recognizers.py',
                      'pii_views.py', 'pii_thresholds.py'))
    report = {'dataset': str(args.dataset), 'dataset_sha256': manifest['sha256'], 'samples': len(rows),
              'split': args.split, 'config': asdict(cfg), 'fingerprint': pii_id,
              'independently_reviewed': False, 'production_approved': False,
              'synthetic_only': True, 'external_network_blocked': True,
              'code_checksums': {str(p.relative_to(root)): sha256_file(p) for p in paths},
              'raw_54': report_counts(raw_samples, 'micro') if detector else None,
              'application': report_counts(app_samples, 'micro'),
              'availability': sum(d['status'] == 'ok' for d in details)/len(details),
              'safe_errors': sum(d['status'] == 'safe_error' for d in details),
              'scenario_raw_54': {k: report_counts(v, 'micro') for k, v in slices_raw.items()},
              'scenario_application': {k: report_counts(v, 'micro') for k, v in slices_app.items()},
              'confusion_overlap': [{'gold': a, 'predicted': b, 'count': count} for (a, b), count in sorted(confusion.items())],
              'negative_rows': sum(not r['entities'] for r in rows),
              'negative_rows_with_any_raw_prediction': sum(not row['entities'] and bool(d['model_entities']) for row, d in zip(rows, details)),
              'negative_rows_with_any_app_prediction': sum(not row['entities'] and bool(d['application_predictions']) for row, d in zip(rows, details)),
              'policy_negative_rows': sum(not canonical_gold(row, cfg.entity_policy) for row in rows),
              'policy_negative_rows_with_any_app_prediction': sum(not canonical_gold(row, cfg.entity_policy) and bool(d['application_predictions']) for row, d in zip(rows, details)),
              'cold_load_seconds': load_seconds,
              'latency_ms': {'description': 'raw54 inference + actual application masking per case; includes long cases, no warmup',
                             'median': statistics.median(elapsed), 'p95': sorted(elapsed)[int(.95*(len(elapsed)-1))]},
              'notes': ['Gold frozen before inference; threshold fixed at 0.5.',
                        'Raw BIO joins touching subword pieces and overlapping same-label windows, not different original labels.',
                        'No guarantee of exhaustive coverage or independent expert semantic annotation.',
                        'Enhanced safe errors stay in the cohort as empty app predictions and availability failures; other errors abort.']}
    if detector:
        report['runtime'] = {p: importlib.metadata.version(p) for p in ['torch', 'transformers', 'tokenizers']}
        if cfg.device == 'cuda':
            report['gpu'] = {'name': detector._torch.cuda.get_device_name(),
                             'peak_tensor_allocated_mib': detector._torch.cuda.max_memory_allocated()/2**20,
                             'peak_tensor_reserved_mib': detector._torch.cuda.max_memory_reserved()/2**20}
    (args.out_dir/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (args.out_dir/'predictions.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in details), encoding='utf-8')
    export_review(args.out_dir/'review.html', details)
    if detector:
        with (args.out_dir/'per_label_54.csv').open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=['label', 'tp', 'fp', 'fn', 'gold', 'precision', 'recall', 'f1', 'coverage'])
            writer.writeheader()
            for label in LABELS54:
                m = report['raw_54']['per_type'].get(label, {})
                writer.writerow({'label': label, **{k: m.get(k) for k in writer.fieldnames if k != 'label'}})
    print(json.dumps({'out_dir': str(args.out_dir), 'samples': len(rows),
                      'raw_54': report['raw_54']['micro'] if detector else None,
                      'application': report['application']['micro']}, ensure_ascii=True))


if __name__ == '__main__':
    main()
