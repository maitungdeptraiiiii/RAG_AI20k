"""Reproduce the P0 audit without publishing input values or environment contents.

Writes only hashes, allowlisted PII configuration, counts, package versions and
sanitized pytest summary. The source snapshot is local to .test-tmp.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
SNAPSHOT = ROOT / '.test-tmp/pii-a-baseline'
PIN = 'f253fd932f0508be1eac3d1323e41bc3efe2ef70'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inventory(paths, opaque=False):
    result = {}
    for path in sorted(set(paths)):
        name = path.relative_to(ROOT).as_posix()
        if opaque:
            name = hashlib.sha256(name.encode()).hexdigest()
        result[name] = {'sha256': digest(path), 'bytes': path.stat().st_size}
    return result


def main():
    sys.path[:0] = [str(ROOT / 'app/team-4.2/src'), str(ROOT / 'evals/team-4.2/runners')]
    from pii_benchmark_v2 import canonical_gold, validate
    from rag.quality.pii_detection import PIIConfig, verify_manifest, fingerprint

    if SNAPSHOT.exists() or (OUT / 'p0-baseline.json').exists():
        raise SystemExit('P0 outputs already exist; preserve frozen evidence')
    source_dirs = ['app/team-4.2/src', 'app/team-4.2/tests', 'evals/team-4.2/runners']
    source_paths = [p for folder in source_dirs for p in (ROOT / folder).rglob('*.py')
                    if '__pycache__' not in p.parts]
    source_paths += [ROOT / 'app/team-4.2/pyproject.toml',
                     ROOT / 'app/team-4.2/scripts/provision_pii_model.py']
    source_before = inventory(source_paths)
    SNAPSHOT.mkdir(parents=True)
    for path in source_paths:
        target = SNAPSHOT / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        target.chmod(stat.S_IREAD)
    snapshot_hashes = {p: digest(SNAPSHOT / p) for p in source_before}
    assert snapshot_hashes == {p: v['sha256'] for p, v in source_before.items()}

    datasets = list((ROOT / 'evals/team-4.2/datasets').glob('pii*'))
    datasets = [p for p in datasets if p.is_file()]
    dataset_before = inventory(datasets)
    # Hash live corpus/index/cache bytes without copying or exposing file names.
    live_dirs = ['app/team-4.2/data', 'data/team-4.2']
    live_paths = [p for folder in live_dirs for p in (ROOT / folder).rglob('*') if p.is_file()]
    live_before = inventory(live_paths, opaque=True)
    env_paths = [ROOT / name for name in ['.env', 'app/team-4.2/.env'] if (ROOT / name).is_file()]
    env_before = inventory(env_paths)

    dataset = ROOT / 'evals/team-4.2/datasets/pii_bigmed54_v2.jsonl'
    manifest_path = dataset.with_suffix('.manifest.json')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    generator = ROOT / 'evals/team-4.2/runners/pii_benchmark_v2.py'
    assert digest(dataset) == manifest['sha256']
    assert digest(generator) == manifest['generator_sha256']
    rows = [json.loads(line) for line in dataset.read_text(encoding='utf-8').splitlines() if line.strip()]
    validate(rows)
    test = [r for r in rows if r['split'] == 'test']
    counts = {'total_rows': len(rows), 'test_rows': len(test),
              'dev_rows': sum(r['split'] == 'dev' for r in rows),
              'raw54_gold': sum(len(r['entities']) for r in test),
              'legal_application_gold': sum(len(canonical_gold(r, 'legal')) for r in test),
              'legal_preserved_spans': sum(not e['legal_mask'] for r in test for e in r['entities']),
              'raw_labels': len(manifest['labels'])}
    assert counts == {'total_rows': 1956, 'test_rows': 978, 'dev_rows': 978,
                      'raw54_gold': 1194, 'legal_application_gold': 703,
                      'legal_preserved_spans': 395, 'raw_labels': 54}
    model_dir = ROOT / '.test-tmp/pii-models/bigmed-278m'
    model = verify_manifest(model_dir)
    assert model['revision'] == PIN
    model_files = inventory([model_dir / name for name in model['files']] + [model_dir / 'pii-manifest.json'])

    # Extract only dataclass-defined PII settings; never serialize .env or secrets.
    safe_settings = {}
    allowed = {'PII_' + key.upper() for key in PIIConfig.__dataclass_fields__}
    for env_path in env_paths:
        for line in env_path.read_text(encoding='utf-8-sig').splitlines():
            key, sep, value = line.partition('=')
            key = key.strip()
            if sep and key in allowed:
                safe_settings[key] = value.strip().strip('"\'')
    safe_settings.update({k: v for k, v in os.environ.items() if k in allowed})
    serving_cfg = PIIConfig.from_env(safe_settings)
    benchmark_cfg = PIIConfig(backend='hybrid', model_dir=str(model_dir), device='cuda',
                              dtype='float16', entity_policy='legal')
    packages = {d.metadata['Name']: d.version for d in importlib.metadata.distributions() if d.metadata['Name']}
    child_env = os.environ.copy()
    child_env.update(PYTHONPATH=str(ROOT / 'app/team-4.2/src'), PII_BACKEND='regex',
                     HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1')
    args = [sys.executable, '-m', 'pytest', 'app/team-4.2/tests/test_pii_model.py',
            'app/team-4.2/tests/test_pii_eval.py', 'app/team-4.2/tests/test_pii_benchmark_v2.py',
            '--import-mode=importlib', '--basetemp=.test-tmp/pii-a-p0',
            '-o', 'cache_dir=.test-tmp/pii-a-cache', '-q']
    run = subprocess.run(args, cwd=ROOT, env=child_env, capture_output=True, text=True, encoding='utf-8', errors='replace')
    # Test failures may echo fixture/input values: retain only safe result counts.
    summaries = re.findall(r'\b\d+ (?:passed|failed|skipped|error|errors|deselected|warnings?)\b', run.stdout + run.stderr)
    source_after = inventory(source_paths)
    dataset_after = inventory(datasets)
    live_after = inventory([p for folder in live_dirs for p in (ROOT / folder).rglob('*') if p.is_file()], opaque=True)
    env_after = inventory(env_paths)
    unchanged = {'source': source_before == source_after, 'datasets': dataset_before == dataset_after,
                 'live_corpus_index_cache': live_before == live_after, 'env': env_before == env_after,
                 'snapshot_matches_source': snapshot_hashes == {p: v['sha256'] for p, v in source_after.items()}}
    record = {'task': 'P0', 'timestamp_utc': datetime.now(timezone.utc).isoformat(),
              'status': 'pass' if run.returncode == 0 and all(unchanged.values()) else 'baseline_issue',
              'python': sys.version, 'python_executable': sys.executable,
              'snapshot': str(SNAPSHOT.relative_to(ROOT)), 'snapshot_scope': source_dirs,
              'snapshot_mode': 'read-only files; current working baseline including untracked files',
              'source_hashes': source_before, 'dataset_hashes': dataset_before,
              'dataset_manifest_sha256': digest(manifest_path), 'dataset_sha256': digest(dataset),
              'generator_sha256': digest(generator), 'distribution': counts,
              'model_revision': model['revision'], 'model_files': model_files,
              'model_manifest_verified': True, 'packages': dict(sorted(packages.items())),
              'serving_config_allowlisted': asdict(serving_cfg),
              'benchmark_config': asdict(benchmark_cfg), 'benchmark_fingerprint': fingerprint(benchmark_cfg),
              'live_scope': live_dirs, 'live_file_hashes_opaque_names': live_before,
              'env_hashes_only': env_before, 'unchanged_after_tests': unchanged,
              'pytest': {'command': args, 'environment_overrides': {k: child_env[k] for k in ['PYTHONPATH', 'PII_BACKEND', 'HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE', 'PYTHONDONTWRITEBYTECODE']},
                         'returncode': run.returncode, 'summary': summaries,
                         'output_sha256': hashlib.sha256((run.stdout + run.stderr).encode()).hexdigest(),
                         'raw_output_persisted': False},
              'limitations': ['P0 runs regex/unit regression only; no new real checkpoint benchmark or SLO claim.',
                              'V2 is exposed synthetic regression, not independent acceptance evidence.',
                              'Live files are compared only over this P0 audit interval; opaque path hashes avoid source names.',
                              'Read-only source snapshot excludes corpus, .env, model files, venv and non-Python fixtures.']}
    (OUT / 'p0-baseline.json').write_text(json.dumps(record, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'status': record['status'], 'distribution': counts, 'pytest': summaries,
                      'returncode': run.returncode, 'unchanged': unchanged,
                      'source_files': len(source_paths), 'live_files': len(live_paths)}))
    if record['status'] != 'pass':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
