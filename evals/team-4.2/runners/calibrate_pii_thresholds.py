"""Dev-only structured-hybrid threshold calibration; no test-label selection.

One GPU preparation per row is cached in RAM; coordinate descent uses the same
pure resolver as serving. Selection constraints are local nonregression checks,
not evidence that the separate production quality targets have been reached.
"""
from collections import Counter
from dataclasses import asdict
import argparse
import hashlib
import json
import math
from pathlib import Path
import socket
import time
import os

from pii_benchmark_v2 import canonical_gold, validate
from rag.quality.pii_detection import PIIConfig, PIIUnavailable, sha256_file
from rag.quality.pii_eval import score_sample, metrics
from rag.quality.pii_resolver import prepare_text, resolve
from rag.quality.pii_thresholds import (
    RAW_LABELS54, canonical_bytes, model_identity, parse_thresholds, load_thresholds,
)

DATASET_SHA = '1fe9cd32b319b3a1a047f3b97f755b5ced8e6ff681d3d7214845556e1328314e'
GENERATOR_SHA = '271fa2fd0d0022d333e76a62d4d2674c50a0f660aed3cae38f4adf40a2fda5f2'
GRID = (.3, .4, .5, .6, .7, .8, .9)
RECALL_GRID = (.05, .1, .15, .2, .25, .3, .4, .5, .6, .7, .8, .9)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--split', choices=['dev'], default='dev')
    parser.add_argument('--model-dir', required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--entity-policy', choices=['legal', 'all'], default='legal')
    parser.add_argument('--device', choices=['cuda', 'cpu'], default='cuda')
    parser.add_argument('--dtype', choices=['float16', 'float32'], default='float16')
    parser.add_argument('--objective', choices=['f1', 'f2'], default='f1')
    parser.add_argument('--min-precision', type=float, default=.85)
    parser.add_argument('--initial-thresholds-file', type=Path)
    return parser.parse_args(argv)


def load_dev_dataset(path):
    """Allow only the frozen, known synthetic provenance; return dev rows only."""
    try:
        path = Path(path)
        manifest = json.loads(path.with_suffix('.manifest.json').read_text(encoding='utf-8'))
        if (sha256_file(path) != DATASET_SHA or manifest['sha256'] != DATASET_SHA
                or manifest['generator_sha256'] != GENERATOR_SHA
                or sha256_file(Path(__file__).with_name('pii_benchmark_v2.py')) != GENERATOR_SHA
                or manifest['version'] != 2 or manifest['split_rows'] != {'dev': 978, 'test': 978}
                or manifest['independently_reviewed'] is not False):
            raise ValueError()
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
        validate(rows)  # integrity only; no threshold/objective ever sees test rows
        selected = [row for row in rows if row['split'] == 'dev']
        if len(selected) != 978:
            raise ValueError()
        return selected, manifest
    except Exception:
        raise ValueError('Frozen dev dataset provenance validation failed') from None


def feasible(counts, baseline, *, objective='f1', min_precision=.85):
    current, reference = metrics(counts), metrics(baseline)
    precision = current['precision'] if current['precision'] is not None else 1.
    base_precision = reference['precision'] if reference['precision'] is not None else 1.
    floor = base_precision if objective == 'f1' else min_precision
    return (precision + 1e-12 >= floor
            and (objective == 'f1' or counts.get('tp', 0) >= baseline.get('tp', 0))
            and counts.get('covered', 0) >= baseline.get('covered', 0)
            and counts.get('protected_masked', 0) <= baseline.get('protected_masked', 0))


def _row_counts(row, prepared, thresholds, entity_policy):
    gold = canonical_gold(row, entity_policy)
    protected = [(e['start'], e['end']) for e in row['entities']
                 if entity_policy == 'legal' and not e['legal_mask']]
    predicted = []
    if prepared is not None:
        result = resolve(prepared.original, prepared.candidates, entity_policy,
                         fields=prepared.fields, thresholds=thresholds)
        predicted = [(s.start, s.end, s.kind) for s in result.mask_spans]
    return Counter(score_sample(gold, predicted, protected))


def objective_score(counts, objective):
    beta_squared = 4 if objective == 'f2' else 1
    numerator = (1+beta_squared)*counts.get('tp', 0)
    denominator = numerator + beta_squared*counts.get('fn', 0) + counts.get('fp', 0)
    return numerator/denominator if denominator else 0.


def select_thresholds(rows, prepared, *, entity_policy='legal', min_support=10,
                      objective='f1', min_precision=.85, initial_thresholds=None):
    """Deterministic one-pass coordinate descent with fixed baseline constraints.

    Only rows containing the changed neural raw label need re-resolution. Rules
    and raw reference .5 stay unchanged. Low support (gold or predictions) keeps
    .5. Trials retain all counts, including blocked rows as empty predictions.
    """
    if (len(rows) != len(prepared) or not rows or min_support < 1
            or objective not in {'f1', 'f2'} or not math.isfinite(min_precision)
            or not 0 < min_precision <= 1):
        raise ValueError('Invalid calibration cohort')
    thresholds = dict(initial_thresholds) if initial_thresholds is not None else {label: .5 for label in RAW_LABELS54}
    if (set(thresholds) != set(RAW_LABELS54) or any(type(v) not in {float, int}
            or not math.isfinite(v) or not 0 < v <= 1 for v in thresholds.values())):
        raise ValueError('Invalid initial thresholds')
    initial = dict(thresholds)
    grid = RECALL_GRID if objective == 'f2' else GRID
    support = {label: {'gold': 0, 'model_candidates': 0, 'rows_affected': 0} for label in RAW_LABELS54}
    affected = {label: set() for label in RAW_LABELS54}
    for index, (row, item) in enumerate(zip(rows, prepared, strict=True)):
        for entity in row['entities']:
            support[entity['label']]['gold'] += 1
        if item is not None:
            for candidate in item.candidates:
                if candidate.source == 'model' and candidate.raw_label in support:
                    support[candidate.raw_label]['model_candidates'] += 1
                    affected[candidate.raw_label].add(index)
    scores = [_row_counts(row, item, thresholds, entity_policy) for row, item in zip(rows, prepared, strict=True)]
    baseline = sum(scores, Counter())
    current = baseline.copy()
    trials = []
    for label in RAW_LABELS54:
        info = support[label]
        indices = sorted(affected[label])
        info['rows_affected'] = len(indices)
        if info['gold'] < min_support or info['model_candidates'] < min_support:
            info['reason'] = 'insufficient_support'
            continue
        info['reason'] = 'evaluated'
        best_value, best_counts, best_updates = thresholds[label], current, None
        best_score = objective_score(current, objective)
        old_counts = sum((scores[index] for index in indices), Counter())
        for value in sorted(set(grid) | {thresholds[label]}):
            trial = {**thresholds, label: value}
            updates = {index: _row_counts(rows[index], prepared[index], trial, entity_policy) for index in indices}
            counts = current.copy()
            counts.subtract(old_counts)
            counts.update(sum(updates.values(), Counter()))
            allowed = feasible(counts, baseline, objective=objective, min_precision=min_precision)
            result = metrics(counts)
            trials.append({'raw_label': label, 'threshold': value, 'metrics': result, 'feasible': allowed})
            score = objective_score(counts, objective)
            if allowed and score > best_score + 1e-12:
                best_value, best_counts, best_updates, best_score = value, counts, updates, score
        if best_updates is not None:
            thresholds[label] = best_value
            current = best_counts
            for index, counts in best_updates.items():
                scores[index] = counts
    return thresholds, {
        'scheduled_rows': len(rows), 'safe_errors': sum(item is None for item in prepared),
        'availability': sum(item is not None for item in prepared) / len(rows),
        'baseline': metrics(baseline), 'selected': metrics(current), 'support': support,
        'grid': list(grid), 'min_support': min_support, 'trials': trials,
        'objective': objective, 'min_precision': min_precision if objective == 'f2' else None,
        'initial_thresholds': initial,
        'baseline_f2': objective_score(baseline, 'f2'), 'selected_f2': objective_score(current, 'f2'),
        'selection': 'one ordered raw-label coordinate pass; objective gain; precision constraint and coverage/protected nonregression vs initial thresholds; F2 also requires recall nonregression; ties keep current',
        'production_targets': {'precision': .98, 'recall': .995, 'f1': .985},
        'production_approved': False, 'independently_reviewed': False,
        'note': 'Synthetic dev selection only; exposed v2 test is regression, not an independent holdout.',
    }


def main(argv=None):
    args = parse_args(argv)
    if args.out_dir.exists():
        raise ValueError('Use a new output directory; never overwrite calibration evidence')
    rows, manifest = load_dev_dataset(args.dataset)
    cfg = PIIConfig(backend='hybrid', model_dir=args.model_dir, device=args.device,
                    dtype=args.dtype, entity_policy=args.entity_policy)
    identity = model_identity(args.model_dir)
    os.environ['HF_HUB_OFFLINE'] = os.environ['TRANSFORMERS_OFFLINE'] = '1'
    def no_network(*args, **kwargs):
        raise RuntimeError('Calibration attempted network access')
    socket.socket.connect = no_network
    started = time.perf_counter()
    prepared, errors = [], []
    for index, row in enumerate(rows):
        try:
            prepared.append(prepare_text(row['text'], cfg))
        except PIIUnavailable:
            prepared.append(None)
            errors.append({'id': row['id'], 'status': 'safe_error'})
        if index % 100 == 0:
            print(f'Prepared dev {index+1}/{len(rows)}', flush=True)
    print('Selecting thresholds from RAM-only prepared dev candidates', flush=True)
    initial_artifact = (load_thresholds(args.initial_thresholds_file, expected_model_identity=identity,
                                       entity_policy=args.entity_policy, dataset_sha256=manifest['sha256'])
                        if args.initial_thresholds_file else None)
    thresholds, report = select_thresholds(rows, prepared, entity_policy=args.entity_policy,
                                          objective=args.objective, min_precision=args.min_precision,
                                          initial_thresholds=initial_artifact.thresholds if initial_artifact else None)
    payload = {'schema_version': 1, 'enhancement': 'structured-v1', 'entity_policy': args.entity_policy,
               'model_identity': identity,
               'dataset': {'version': 2, 'sha256': manifest['sha256'], 'generator_sha256': manifest['generator_sha256'],
                           'split': 'dev', 'rows': len(rows), 'synthetic': True, 'independently_reviewed': False},
               'thresholds': thresholds}
    parse_thresholds(payload, expected_model_identity=identity, entity_policy=args.entity_policy)
    args.out_dir.mkdir(parents=True, exist_ok=False)
    artifact_path = args.out_dir / 'thresholds.json'
    with artifact_path.open('xb') as stream:
        stream.write(canonical_bytes(payload))
    artifact = load_thresholds(artifact_path, expected_model_identity=identity, entity_policy=args.entity_policy)
    root = Path(__file__).resolve().parents[3]
    source_paths = [Path(__file__), root/'app/team-4.2/src/rag/quality/pii_thresholds.py',
                    root/'app/team-4.2/src/rag/quality/pii_resolver.py',
                    root/'app/team-4.2/src/rag/quality/pii_recognizers.py',
                    root/'app/team-4.2/src/rag/quality/pii_candidates.py',
                    root/'app/team-4.2/src/rag/quality/pii_views.py',
                    root/'app/team-4.2/src/rag/quality/pii_detection.py']
    report.update({'split': 'dev', 'config': asdict(cfg), 'model_identity': identity,
                   'dataset_sha256': manifest['sha256'], 'thresholds_sha256': artifact.digest,
                   'elapsed_seconds': time.perf_counter()-started, 'errors': errors,
                   'code_checksums': {str(path.relative_to(root)): sha256_file(path) for path in source_paths},
                   'external_network_blocked': True, 'raw_reference_threshold': .5,
                   'model_preparation_attempts': len(rows)})
    report['initial_thresholds_sha256'] = initial_artifact.digest if initial_artifact else None
    (args.out_dir/'report.json').write_bytes(canonical_bytes(report))
    print(json.dumps({'samples': len(rows), 'safe_errors': report['safe_errors'],
                      'baseline': report['baseline'], 'selected': report['selected'],
                      'thresholds_sha256': artifact.digest}), flush=True)


if __name__ == '__main__':
    main()
