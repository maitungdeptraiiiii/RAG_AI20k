"""Immutable local raw-label thresholds, bound to model/tokenizer and dev provenance.

This module performs no loading at import time and accepts no request-supplied
configuration. A deployment loads one artifact, pins its exact byte digest into
the effective policy, and starts new sessions when that policy changes.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
from types import MappingProxyType

from rag.quality.pii_detection import PIIUnavailable, verify_manifest

SCHEMA_VERSION = 1
ENHANCEMENT = 'structured-v1'
RAW_LABELS54 = tuple('ACCOUNTNAME AGE AMOUNT BANKACCOUNT BIC BITCOINADDRESS BUILDINGNUMBER CITY COUNTY CREDITCARD CREDITCARDISSUER CURRENCY CURRENCYCODE CURRENCYNAME CURRENCYSYMBOL CVV DATE DATEOFBIRTH EMAIL ETHEREUMADDRESS EYECOLOR FIRSTNAME GENDER GPSCOORDINATES HEIGHT IBAN IMEI IPADDRESS JOBDEPARTMENT JOBTITLE LASTNAME LITECOINADDRESS MACADDRESS MASKEDNUMBER MIDDLENAME OCCUPATION ORDINALDIRECTION ORGANIZATION PASSWORD PHONE PIN PREFIX SECONDARYADDRESS SEX SSN STATE STREET TIME URL USERAGENT USERNAME VIN VRM ZIPCODE'.split())
_IDENTITY_FILES = frozenset({'config.json', 'model.safetensors', 'tokenizer.json', 'tokenizer_config.json'})
_MAX_BYTES = 65_536


def canonical_bytes(payload):
    return (json.dumps(payload, sort_keys=True, ensure_ascii=True, allow_nan=False, indent=2) + '\n').encode('utf-8')


def model_identity(model_dir):
    """Verified artifact identity excludes its deployment directory."""
    manifest = verify_manifest(Path(model_dir))
    try:
        return _identity({'repo': manifest['repo'], 'revision': manifest['revision'],
                          'files': {key: manifest['files'][key] for key in _IDENTITY_FILES}})
    except Exception:
        raise PIIUnavailable() from None


def _digest(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value) is not None


def _identity(value):
    if (not isinstance(value, Mapping) or set(value) != {'repo', 'revision', 'files'}
            or not isinstance(value['repo'], str) or not 0 < len(value['repo']) <= 256
            or not isinstance(value['revision'], str) or not re.fullmatch('[a-f0-9]{40}', value['revision'])
            or not isinstance(value['files'], Mapping) or set(value['files']) != _IDENTITY_FILES
            or not all(_digest(x) for x in value['files'].values())):
        raise PIIUnavailable()
    return {'repo': value['repo'], 'revision': value['revision'], 'files': dict(value['files'])}


@dataclass(frozen=True)
class ThresholdArtifact:
    thresholds: Mapping[str, float]
    digest: str
    entity_policy: str
    model_identity_digest: str
    dataset_sha256: str
    schema_version: int = SCHEMA_VERSION
    enhancement: str = ENHANCEMENT


def parse_thresholds(payload, *, expected_model_identity, entity_policy=None,
                     dataset_sha256=None, byte_digest=None):
    """Validate a complete schema; returned mappings copy and freeze the input."""
    try:
        if (type(payload) is not dict or set(payload) != {'schema_version', 'enhancement', 'entity_policy',
                                                       'model_identity', 'dataset', 'thresholds'}
                or type(payload['schema_version']) is not int or payload['schema_version'] != SCHEMA_VERSION
                or payload['enhancement'] != ENHANCEMENT
                or payload['entity_policy'] not in {'legal', 'all'}
                or (entity_policy is not None and payload['entity_policy'] != entity_policy)):
            raise PIIUnavailable()
        identity = _identity(payload['model_identity'])
        if identity != _identity(expected_model_identity):
            raise PIIUnavailable()
        dataset = payload['dataset']
        if (type(dataset) is not dict or set(dataset) != {'version', 'sha256', 'generator_sha256', 'split',
                                                       'rows', 'synthetic', 'independently_reviewed'}
                or type(dataset['version']) is not int or dataset['version'] != 2
                or not _digest(dataset['sha256']) or not _digest(dataset['generator_sha256'])
                or dataset['split'] != 'dev' or type(dataset['rows']) is not int or dataset['rows'] < 1
                or type(dataset['synthetic']) is not bool or type(dataset['independently_reviewed']) is not bool
                or dataset['synthetic'] is not True or dataset['independently_reviewed'] is not False
                or (dataset_sha256 is not None and dataset['sha256'] != dataset_sha256)):
            raise PIIUnavailable()
        values = payload['thresholds']
        if type(values) is not dict or set(values) != set(RAW_LABELS54):
            raise PIIUnavailable()
        if any(type(value) not in {float, int} or not math.isfinite(value) or not 0 < value <= 1
               for value in values.values()):
            raise PIIUnavailable()
        digest = byte_digest or hashlib.sha256(canonical_bytes(payload)).hexdigest()
        if not _digest(digest):
            raise PIIUnavailable()
        return ThresholdArtifact(MappingProxyType({key: float(values[key]) for key in RAW_LABELS54}), digest,
                                 payload['entity_policy'], hashlib.sha256(canonical_bytes(identity)).hexdigest(),
                                 dataset['sha256'])
    except Exception:
        raise PIIUnavailable() from None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PIIUnavailable()
        result[key] = value
    return result


def load_thresholds(path, model_dir=None, *, expected_model_identity=None,
                    expected_sha256=None, entity_policy=None, dataset_sha256=None):
    """Load operator configuration; pin ``digest`` for the session/policy lifetime.

    Runtime callers supply model_dir; explicit identity supports offline audit
    and tests. Neither path nor identity should come from client requests.
    """
    try:
        with Path(path).open('rb') as stream:
            raw = stream.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise PIIUnavailable()
        digest = hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None and (not _digest(expected_sha256) or digest != expected_sha256):
            raise PIIUnavailable()
        identity = model_identity(model_dir) if model_dir is not None else expected_model_identity
        if identity is None:
            raise PIIUnavailable()
        payload = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object)
        return parse_thresholds(payload, expected_model_identity=identity, entity_policy=entity_policy,
                                dataset_sha256=dataset_sha256, byte_digest=digest)
    except Exception:
        raise PIIUnavailable() from None
