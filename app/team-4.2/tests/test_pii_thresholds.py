"""Threshold identity and dev selection tests; no model/GPU required."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pytest

from rag.quality.pii_detection import PIIUnavailable
from rag.quality.pii_thresholds import RAW_LABELS54, parse_thresholds, load_thresholds

RUNNERS = Path(__file__).resolve().parents[3] / 'evals/team-4.2/runners'
sys.path.insert(0, str(RUNNERS))
import calibrate_pii_thresholds as calibration


IDENTITY = {'repo': 'example/model', 'revision': 'a' * 40,
            'files': {name: 'b' * 64 for name in
                      ('config.json', 'model.safetensors', 'tokenizer.json', 'tokenizer_config.json')}}


def payload():
    return {'schema_version': 1, 'enhancement': 'structured-v1', 'entity_policy': 'legal',
            'model_identity': deepcopy(IDENTITY),
            'dataset': {'version': 2, 'sha256': 'c' * 64, 'generator_sha256': 'd' * 64,
                        'split': 'dev', 'rows': 978, 'synthetic': True,
                        'independently_reviewed': False},
            'thresholds': {key: .5 for key in RAW_LABELS54}}


def test_artifact_is_immutable_and_identity_pinned():
    source = payload()
    artifact = parse_thresholds(source, expected_model_identity=IDENTITY)
    assert len(artifact.thresholds) == 54
    source['thresholds']['PHONE'] = .9
    assert artifact.thresholds['PHONE'] == .5
    with pytest.raises(TypeError):
        artifact.thresholds['PHONE'] = .8
    with pytest.raises(Exception):
        artifact.digest = 'changed'
    assert len(artifact.digest) == 64


@pytest.mark.parametrize('mutate', [
    lambda p: p.update(schema_version=2),
    lambda p: p.update(enhancement='unknown'),
    lambda p: p.update(entity_policy='unknown'),
    lambda p: p['thresholds'].update(PHONE=float('nan')),
    lambda p: p['thresholds'].update(PHONE=float('inf')),
    lambda p: p['thresholds'].update(PHONE=0),
    lambda p: p['thresholds'].update(PHONE=1.1),
    lambda p: p['thresholds'].update(PHONE=True),
    lambda p: p['thresholds'].update(UNKNOWN=.5),
    lambda p: p['thresholds'].pop('PHONE'),
    lambda p: p['dataset'].update(split='test'),
    lambda p: p['dataset'].update(sha256='invalid'),
    lambda p: p['model_identity'].update(revision='e' * 40),
    lambda p: p['model_identity']['files'].update({'tokenizer.json': 'e' * 64}),
    lambda p: p['model_identity']['files'].pop('config.json'),
    lambda p: p['dataset'].update(rows=0),
    lambda p: p['model_identity'].update(revision='e' * 40),
    lambda p: p['model_identity']['files'].update(**{'tokenizer.json': 'e' * 64}),
    lambda p: p.update(raw_text='must not be included'),
])
def test_bad_artifacts_fail_with_safe_error(mutate):
    source = payload()
    mutate(source)
    with pytest.raises(PIIUnavailable) as error:
        parse_thresholds(source, expected_model_identity=IDENTITY)
    assert 'must not be included' not in str(error.value)


def test_loader_binds_exact_bytes_and_rejects_duplicate_keys(tmp_path):
    path = tmp_path / 'thresholds.json'
    path.write_text(json.dumps(payload()), encoding='utf-8')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    loaded = load_thresholds(path, expected_model_identity=IDENTITY, expected_sha256=digest)
    assert loaded.digest == digest
    path.write_text(path.read_text(encoding='utf-8') + '\n', encoding='utf-8')
    with pytest.raises(PIIUnavailable):
        load_thresholds(path, expected_model_identity=IDENTITY, expected_sha256=digest)
    path.write_text('{"schema_version":1,"schema_version":1}', encoding='utf-8')
    with pytest.raises(PIIUnavailable):
        load_thresholds(path, expected_model_identity=IDENTITY)
    with pytest.raises(PIIUnavailable):
        load_thresholds(tmp_path / 'missing', expected_model_identity=IDENTITY)


def test_loader_wrong_scope_and_dataset_identity_rejected(tmp_path):
    path = tmp_path / 'thresholds.json'
    path.write_text(json.dumps(payload()), encoding='utf-8')
    with pytest.raises(PIIUnavailable):
        load_thresholds(path, expected_model_identity=IDENTITY, entity_policy='all')
    with pytest.raises(PIIUnavailable):
        load_thresholds(path, expected_model_identity=IDENTITY, dataset_sha256='f' * 64)


def test_dev_only_cli_and_frozen_provenance(tmp_path):
    with pytest.raises(SystemExit):
        calibration.parse_args(['--dataset', 'x', '--split', 'test', '--model-dir', 'x', '--out-dir', str(tmp_path/'new')])
    with pytest.raises(ValueError):
        calibration.load_dev_dataset(tmp_path/'missing')


def test_actual_frozen_dev_provenance_and_tampered_manifest(tmp_path):
    source = RUNNERS.parent / 'datasets/pii_bigmed54_v2.jsonl'
    rows, manifest = calibration.load_dev_dataset(source)
    assert len(rows) == 978 and {row['split'] for row in rows} == {'dev'}
    destination = tmp_path / source.name
    destination.write_bytes(source.read_bytes())
    manifest['generator_sha256'] = 'f' * 64
    destination.with_suffix('.manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    with pytest.raises(ValueError, match='provenance'):
        calibration.load_dev_dataset(destination)


def test_selection_requires_precision_coverage_and_protected_nonregression():
    base = {'tp': 2, 'fp': 0, 'fn': 4, 'gold': 6, 'covered': 2, 'protected_masked': 0}
    # Better F1/recall alone is insufficient when precision regresses.
    more_recall = {**base, 'tp': 4, 'fp': 2, 'fn': 2, 'covered': 4}
    assert not calibration.feasible(more_recall, base)
    assert not calibration.feasible({**base, 'protected_masked': 1}, base)
    assert not calibration.feasible({**base, 'covered': 1}, base)
    assert calibration.feasible({**base, 'tp': 3, 'fn': 3, 'covered': 3}, base)


def test_selection_support_and_cached_provider_no_gpu_replay():
    from rag.quality.pii_candidates import Candidate
    from rag.quality.pii_resolver import PreparedText
    rows = [{'id': str(i), 'text': 'An', 'entities': [{'start': 0, 'end': 2, 'label': 'FIRSTNAME', 'kind': 'name', 'legal_mask': True}]} for i in range(3)]
    prepared = [PreparedText('An', (Candidate(0, 2, 'FIRSTNAME', 'name', 'model', .4),), ()) for _ in rows]
    selected, report = calibration.select_thresholds(rows, prepared, entity_policy='legal', min_support=2)
    assert selected['FIRSTNAME'] == .3
    assert selected['PHONE'] == .5
    assert report['selected']['tp'] == 3
    assert report['support']['FIRSTNAME']['gold'] == 3
    assert report['support']['PHONE']['reason'] == 'insufficient_support'
    assert report['scheduled_rows'] == 3


def test_safe_failed_rows_stay_in_denominator():
    rows = [{'id': 'failed', 'text': 'An', 'entities': [{'start': 0, 'end': 2, 'label': 'FIRSTNAME', 'kind': 'name', 'legal_mask': True}]}]
    selected, report = calibration.select_thresholds(rows, [None], entity_policy='legal', min_support=1)
    assert report['scheduled_rows'] == 1 and report['safe_errors'] == 1
    assert report['selected']['fn'] == 1 and report['selected']['gold'] == 1
    assert all(value == .5 for value in selected.values())


def test_actual_selection_rejects_recall_gain_with_precision_loss():
    from rag.quality.pii_candidates import Candidate
    from rag.quality.pii_resolver import PreparedText
    positive = {'text': 'An', 'entities': [{'start': 0, 'end': 2, 'label': 'FIRSTNAME', 'kind': 'name', 'legal_mask': True}]}
    negative = {'text': 'An', 'entities': []}
    rows = [deepcopy(positive) for _ in range(6)] + [negative]
    scores = [.8] * 2 + [.4] * 5
    prepared = [PreparedText('An', (Candidate(0, 2, 'FIRSTNAME', 'name', 'model', score),), ()) for score in scores]
    selected, report = calibration.select_thresholds(rows, prepared, min_support=2)
    assert selected['FIRSTNAME'] == .5
    trial = next(value for value in report['trials'] if value['raw_label'] == 'FIRSTNAME' and value['threshold'] == .3)
    assert trial['metrics']['recall'] > report['baseline']['recall']
    assert trial['metrics']['f1'] > report['baseline']['f1']
    assert trial['metrics']['precision'] < report['baseline']['precision']
    assert trial['feasible'] is False
