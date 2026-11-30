"""Opt-in structured resolver; original coordinates, no values in diagnostics.

prepare_text is the shared inference/recognizer composition for runtime and dev
calibration. It has no gold input and never thresholds neural candidates. P6 owns
activation, worker readiness/lifecycle and whole-payload transaction boundaries.
"""
from collections.abc import Mapping
from bisect import bisect_left
from dataclasses import dataclass, field, replace
from itertools import islice
import math
import re
import time
import unicodedata

from rag.quality.pii_candidates import Candidate, RAW_KINDS, validate_candidates
from rag.quality.pii_detection import (
    LEGAL_PRESERVED_LABELS, PIIConfig, PIISpan, PIIUnavailable, get_model_detector,
)
from rag.quality.pii_recognizers import (
    PrivateField, recognize, valid_format, valid_checksum, explicit_field_cues,
)
from rag.quality.pii_views import MappedView, TrustIssuer, MAX_FIELD_CHARS, _validate_text

RESOLVER_VERSION = 'structured-resolver-v1'
MAX_CANDIDATES = 20_000
MAX_FIELDS = 128
MAX_COMPACT_VIEWS = 4
MAX_REPEAT_WORK = 20_000_000


def can_repeat(kind, value):
    """Only exact, distinctive values may propagate; no PIN/CVV/age/date seeds."""
    if not 6 <= len(value) <= MAX_FIELD_CHARS or any(c in value for c in '\r\n\t'):
        return False
    if kind == 'email':
        return valid_format('EMAIL', value)
    if kind == 'bank':
        return ((len(value) >= 8 and value.isascii() and value.isdigit())
                or (valid_format('IBAN', value) and valid_checksum('IBAN', value)))
    if kind in {'username', 'account_name'}:
        return (len(value) >= 8 and valid_format('USERNAME', value)
                and any(c.isdigit() or c in '_@.-' for c in value))
    if kind == 'phone':
        return valid_format('PHONE', value)
    if kind == 'credit_card':
        return valid_format('CREDITCARD', value.replace(' ', '')) and valid_checksum('CREDITCARD', value.replace(' ', ''))
    if kind == 'url':
        return valid_format('URL', value)
    if kind in {'cccd', 'cmnd', 'national_id', 'insurance', 'mst', 'imei'}:
        return len(value) >= 9 and value.isascii() and value.isdigit()
    if kind == 'name':
        return len(value) >= 10 and valid_format('PERSON', value)
    if kind == 'address':
        return len(value) >= 12 and value[0].isdigit() and valid_format('ADDRESS', value)
    if kind == 'password':
        return len(value) >= 8 and valid_format('PASSWORD', value)
    return False


def exact_occurrences(original, value, kind, *, fields=(), protected=(), occupied=()):
    """Case/space exact identities; never substrings of identifiers or typed conflicts."""
    if not can_repeat(kind, value):
        return
    blocked = []
    for a, b in sorted([*protected, *occupied]):
        if blocked and a <= blocked[-1][1]:
            blocked[-1] = (blocked[-1][0], max(b, blocked[-1][1]))
        else:
            blocked.append((a, b))
    starts, ends = [a for a, b in blocked], [b for a, b in blocked]
    boundary = r'[\w@.%+\-]' if kind == 'email' else r'\w'
    for match in re.finditer(r'(?<!'+boundary+')'+re.escape(value)+r'(?!'+boundary+')', original):
        start, end = match.span()
        index = bisect_left(starts, end)-1
        if index >= 0 and ends[index] > start:
            continue
        if any(start < f.end and end > f.start and f.kind != kind for f in fields):
            continue
        yield start, end


@dataclass(frozen=True)
class Decision:
    start: int
    end: int
    raw_label: str
    kind: str
    reason: str


@dataclass(frozen=True)
class Resolution:
    mask_spans: tuple[PIISpan, ...]
    diagnostics: tuple[Decision, ...] = ()


@dataclass(frozen=True)
class PreparedText:
    original: str = field(repr=False)
    candidates: tuple[Candidate, ...]
    fields: tuple[PrivateField, ...]
    trusted_intervals: tuple[tuple[int, int], ...] = ()


def _bounded(values, maximum):
    result = tuple(islice(iter(values), maximum + 1))
    if len(result) > maximum:
        raise PIIUnavailable()
    return result


def _thresholds(values):
    if values is None:
        return {}
    if not isinstance(values, Mapping) or len(values) > len(RAW_KINDS):
        raise PIIUnavailable()
    result = dict(values)
    for label, score in result.items():
        if (label not in RAW_KINDS or isinstance(score, bool)
                or not isinstance(score, (float, int)) or not math.isfinite(score) or not 0 < score <= 1):
            raise PIIUnavailable()
    return result


def _fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.casefold())
                   if not unicodedata.combining(c)).replace('đ', 'd')


def _local_cue(original, start):
    # Only the prefix of this field: a neighbouring value/cue cannot endorse it.
    prefix = original[max(0, start - MAX_FIELD_CHARS):start]
    prefix = re.split(r'[;\n\r\t|{},]', prefix)[-1]
    prefix = _fold(prefix).strip(' \"\'')
    prefix = re.sub(r'[\"\' :=]+$', '', prefix)
    if re.search(r'\b(?:ngay sinh|sinh ngay|date of birth|dob|birthdate|dateofbirth)$', prefix):
        return 'dob'
    if re.search(r'\b(?:ngay hieu luc|hieu luc tu|ngay ban hanh|ban hanh|effective date|issue date|date|ngay)$', prefix):
        return 'date'
    if re.search(r'\b(?:amount|so tien|tong tien|price|total)$', prefix):
        return 'amount'
    if re.search(r'\b(?:creditcard|credit card|card number|so the)$', prefix):
        return 'credit_card'
    return None


def _fields(original, fields):
    result = _bounded(fields, MAX_FIELDS)
    for item in result:
        if (type(item) is not PrivateField or type(item.start) is not int or type(item.end) is not int
                or not 0 <= item.start < item.end <= len(original)
                or item.end - item.start > MAX_FIELD_CHARS
                or type(item.view_start) is not int or type(item.view_end) is not int
                or not 0 <= item.view_start < item.view_end <= len(original)
                or RAW_KINDS.get(item.raw_label) != item.kind
                or item.boundary_evidence not in {'quoted_scalar', 'table_cell', 'whole_value_format',
                                                 'parser_scalar', 'source_span', 'prose'}
                or type(item.trustworthy_boundary) is not bool):
            raise PIIUnavailable()
    return result


def _containing_date_cue(original, candidate):
    # Anchor fragments to one complete lexical date, never to another field.
    lower = max(0, candidate.start - 10)
    upper = min(len(original), candidate.end + 10)
    for match in re.finditer(r'(?<![\w/.-])(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|'
                             r'[0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{4})(?![\w/.-])',
                             original[lower:upper]):
        start, end = lower + match.start(), lower + match.end()
        if start <= candidate.start and candidate.end <= end:
            return _local_cue(original, start)
    return None


def _private_address_context(original, start):
    prefix = original[max(0, start - 160):start].rstrip(' \"\'')
    prefix = re.split(r'[;\n\r\t|{}\"\']', prefix)[-1]
    return bool(re.search(r'\b(?:dia chi|cu tru|thuong tru|tam tru|song tai|nha o|address|reside)\b',
                          _fold(prefix)))


def _priority(candidate):
    evidence = set(candidate.evidence)
    return (3 if {'context', 'bounded_value'} <= evidence else
            2 if {'structured', 'format'} <= evidence else 1,
            candidate.end - candidate.start, candidate.score, candidate.raw_label)


def _canonical_gap(original, start, end, typed, candidate, fields):
    if candidate.kind != typed.kind or typed.kind not in {'name', 'address'}:
        return False
    gap = original[end:candidate.start]
    if len(gap) > 40 or any(c in gap for c in '\n\r\t;|{}\"\''):
        return False
    if not gap or gap.isspace():
        return True
    if typed.kind != 'address':
        return False
    prefix = _fold(re.split(r'[;\n\r\t|{},]', original[max(0, start - 80):start])[-1])
    contextual = re.search(r'(?:dia chi|address)\s*[:=]?\s*$', prefix)
    bounded = any(f.kind == 'address' and f.start <= start and candidate.end <= f.end for f in fields)
    return bool((contextual or bounded) and
                re.fullmatch(r'[ ,]*(?:(?:phuong|quan|xa|huyen|tinh|thanh pho|tp\.?) +)?', _fold(gap)))


def resolve(original, candidates, entity_policy='legal', *, fields=(), thresholds=None,
            default_threshold=.5, trusted_intervals=()):
    """Pure decisions, threshold each model raw label before grouping/union.

    PrivateField is an internal boundary contract, never client-supplied trust.
    Accepted intervals are unioned in full; the strongest typed evidence selects
    the rendered kind, independently of the removal interval's extent.
    """
    try:
        _validate_text(original)
        if entity_policy not in {'legal', 'all'}:
            raise PIIUnavailable()
        threshold_map = _thresholds(thresholds)
        _thresholds({'PERSON': default_threshold})
        items = validate_candidates(original, _bounded(candidates, MAX_CANDIDATES))
        bounded_fields = _fields(original, fields)
        trusted = _bounded(trusted_intervals, MAX_CANDIDATES)
        if any(type(a) is not int or type(b) is not int or not 0 <= a < b <= len(original) for a, b in trusted):
            raise PIIUnavailable()
        accepted, diagnostics = [], []

        def record(c, reason):
            diagnostics.append(Decision(c.start, c.end, c.raw_label, c.kind, reason))

        for private in bounded_fields:
            if entity_policy == 'legal' and private.raw_label in LEGAL_PRESERVED_LABELS:
                continue
            if not private.trustworthy_boundary:
                raise PIIUnavailable()
            c = Candidate(private.start, private.end, private.raw_label, private.kind, 'rules',
                          1., ('context', 'bounded_value'))
            accepted.append(c)
            record(c, 'bounded_private_value')

        for c in items:
            if c.source == 'model' and c.score < threshold_map.get(c.raw_label, default_threshold):
                record(c, 'below_raw_label_threshold')
                continue
            if entity_policy == 'legal' and c.raw_label in LEGAL_PRESERVED_LABELS:
                record(c, 'legal_preserved_label')
                continue
            # A verified scalar owns its whole value and type. Neural overlap
            # cannot expand it into prose or bridge neighboring typed fields.
            anchors = [f for f in bounded_fields if c.start < f.end and c.end > f.start
                       and not (entity_policy == 'legal' and f.raw_label in LEGAL_PRESERVED_LABELS)]
            if anchors:
                record(c, 'bounded_field_repair')
                continue
            own_fields = [f for f in bounded_fields if f.start <= c.start and c.end <= f.end]
            private_card = any(f.kind == 'credit_card' for f in own_fields)
            private_dob = any(f.kind == 'dob' for f in own_fields)
            cue = _local_cue(original, c.start)
            if (entity_policy == 'legal' and c.raw_label in {'CITY', 'COUNTY', 'STATE', 'ZIPCODE', 'LOCATION'}
                    and not any(f.kind == 'address' for f in own_fields)
                    and not _private_address_context(original, c.start)):
                record(c, 'coarse_location_without_private_address')
                continue
            public_date = any(f.kind == 'date' and f.trustworthy_boundary for f in own_fields)
            if c.kind == 'dob' and not public_date:
                public_date = _containing_date_cue(original, c) == 'date'
            if c.kind == 'dob' and not private_dob and (cue == 'date' or public_date):
                record(c, 'ordinary_date_evidence')
                continue
            if c.kind == 'credit_card' and not private_card:
                value = original[c.start:c.end]
                compact = value.replace(' ', '')
                complete_pan = (valid_format('CREDITCARD', compact)
                                and valid_checksum('CREDITCARD', compact))
                if (not complete_pan and (cue in {'amount', 'date'}
                        or any(f.kind in {'amount', 'date'} for f in own_fields))):
                    record(c, 'wrong_card_context')
                    continue
                if not valid_format('CREDITCARD', compact):
                    record(c, 'incomplete_card_fragment')
                    continue
            accepted.append(c)
            record(c, 'accepted_private_candidate')

        groups = []
        for c in sorted(accepted, key=lambda x: (x.start, x.end)):
            if groups and (c.start < groups[-1][1] or
                           _canonical_gap(original, *groups[-1], c, bounded_fields)):
                start, end, typed = groups.pop()
                groups.append((start, max(end, c.end), max((typed, c), key=_priority)))
            else:
                groups.append((c.start, c.end, c))
        seeds, conflicts = {}, set()
        for start, end, typed in groups:
            value = original[start:end]
            evidence = set(typed.evidence)
            strong = ({'context', 'bounded_value'} <= evidence or {'structured', 'format'} <= evidence
                      or (typed.source == 'model' and typed.score >= .9))
            if strong and can_repeat(typed.kind, value):
                previous = seeds.get(value)
                if previous is None or _priority(typed)[0] > _priority(previous)[0]:
                    seeds[value] = typed
                    conflicts.discard(value)
                elif _priority(typed)[0] == _priority(previous)[0] and typed.kind != previous.kind:
                    # A value with equally strong incompatible identities must
                    # not acquire a global type from iteration order.
                    conflicts.add(value)
        if len(original)*len(seeds) > MAX_REPEAT_WORK:
            raise PIIUnavailable()
        working, starts = list(groups), [a for a, b, typed in groups]
        for value, typed in seeds.items():
            if value in conflicts:
                continue
            kind = typed.kind
            for start, end in exact_occurrences(original, value, kind, fields=bounded_fields,
                                                protected=trusted):
                lower = bisect_left(starts, start)
                if lower and working[lower-1][1] > start:
                    lower -= 1
                upper = bisect_left(starts, end)
                touched = working[lower:upper]
                if any(a == start and b == end and c.kind == kind for a, b, c in touched):
                    continue
                if touched and not all(c.source == 'model' and start <= a and b <= end for a, b, c in touched):
                    continue
                repaired = replace(typed, start=start, end=end, source='rules')
                working[lower:upper] = [(start, end, repaired)]
                starts[lower:upper] = [start]
                record(repaired, 'exact_value_repair' if touched else 'exact_value_repeat')
                if len(working) > MAX_CANDIDATES:
                    raise PIIUnavailable()
        return Resolution(tuple(PIISpan(start, end, typed.kind, typed.score, typed.source)
                                for start, end, typed in working), tuple(diagnostics))
    except Exception:
        raise PIIUnavailable() from None


def _deadline(deadline):
    if not isinstance(deadline, (float, int)) or not math.isfinite(deadline) or time.monotonic() >= deadline:
        raise PIIUnavailable()


def _clip(candidates, intervals):
    result = []
    for c in candidates:
        pieces = [(c.start, c.end)]
        for lower, upper in intervals:
            pieces = [(a, b) for start, end in pieces
                      for a, b in ((start, min(end, lower)), (max(start, upper), end)) if a < b]
        result.extend(replace(c, start=start, end=end) for start, end in pieces)
        if len(result) > MAX_CANDIDATES:
            raise PIIUnavailable()
    return result


def _validate_explicit_boundaries(view, fields, entity_policy):
    for cue_start, value_start, label in explicit_field_cues(view):
        if entity_policy == 'legal' and label in LEGAL_PRESERVED_LABELS:
            continue
        # Alias-looking content inside a parsed value is data, not another key.
        if any(f.view_start <= cue_start < f.view_end for f in fields):
            continue
        if any(f.raw_label == label and value_start <= f.view_start <= value_start + 1 for f in fields):
            continue
        if view.text[value_start:].strip(' \t\r\n\"\''):
            raise PIIUnavailable()


def _clip_fields(fields, intervals, view):
    result = []
    for private in fields:
        proxy = Candidate(private.start, private.end, private.raw_label, private.kind, 'rules')
        for piece in _clip([proxy], intervals):
            indices = [i for i in range(private.view_start, private.view_end)
                       if piece.start <= view.source_intervals[i][0]
                       and view.source_intervals[i][1] <= piece.end]
            if not indices:
                raise PIIUnavailable()
            result.append(replace(private, start=piece.start, end=piece.end,
                                  view_start=indices[0], view_end=indices[-1] + 1))
    return _bounded(result, MAX_FIELDS)


def prepare_text(original, config, *, candidate_provider=None, trust_issuer=None,
                 trust_claim=None, policy_fingerprint=None, deadline=None):
    """One raw model pass plus bounded rules, reusable across threshold trials.

    Provider receives the single NFC string and returns raw Candidates in that
    string's coordinates. Default uses the existing model worker's raw API.
    Only verified capabilities blank inference input; input/source maps remain
    unchanged. Caller owns caching lifetime and must keep PreparedText in RAM.
    """
    try:
        _validate_text(original)
        if type(config) is not PIIConfig or len(original) > config.max_chars:
            raise PIIUnavailable()
        deadline = time.monotonic() + min(30., config.inference_timeout) if deadline is None else deadline
        _deadline(deadline)
        view = MappedView.nfc(original)
        intervals = ()
        if trust_claim is not None or trust_issuer is not None:
            if type(trust_issuer) is not TrustIssuer:
                raise PIIUnavailable()
            intervals = trust_issuer.verify(original, trust_claim, policy_fingerprint)
            view_intervals = view.trusted_intervals(trust_claim, trust_issuer, policy_fingerprint)
        else:
            view_intervals = ()
        text = view.text
        for start, end in reversed(view_intervals):
            text = text[:start] + ' ' * (end - start) + text[end:]
        _deadline(deadline)
        provider = candidate_provider or get_model_detector(config).detect_entities
        raw = validate_candidates(text, _bounded(provider(text), MAX_CANDIDATES))
        if any(c.source != 'model' for c in raw):
            raise PIIUnavailable()
        projected = [replace(c, start=view.project(c.start, c.end)[0],
                             end=view.project(c.start, c.end)[1]) for c in raw]
        _deadline(deadline)
        # Recognition sees blanked verified intervals too, with an independent
        # valid view whose outside intervals retain the exact original offsets.
        rule_source = original
        for start, end in reversed(intervals):
            rule_source = rule_source[:start] + ' ' * (end - start) + rule_source[end:]
        rule_view = MappedView.nfc(rule_source) if intervals else view
        # Model candidates are in the NFC coordinate space of rule_view. Values
        # intersecting verified intervals have already been blanked for inference.
        found = recognize(rule_view, model_candidates=raw if not intervals else ())
        fields = found.fields
        _validate_explicit_boundaries(rule_view, fields, config.entity_policy)
        if found.compact_views_used > MAX_COMPACT_VIEWS:
            raise PIIUnavailable()
        rules = list(found.candidates)
        # Native grouped PAN reconstruction requires the whole lexical region,
        # exactly four four-digit groups and a valid checksum. No greedy prefix
        # of a longer space-separated number sequence is accepted.
        for match in re.finditer(r'(?<![\w.,/+-])(?:[0-9]{4} ){3}[0-9]{4}(?![\w.,/+-])', rule_view.text):
            before, after = rule_view.text[:match.start()], rule_view.text[match.end():]
            if re.search(r'[0-9] +$', before) or re.match(r' +[0-9]', after):
                continue
            value = match.group().replace(' ', '')
            if valid_checksum('CREDITCARD', value):
                start, end = rule_view.project(match.start(), match.end())
                rules.append(Candidate(start, end, 'CREDITCARD', 'credit_card', 'rules', .9,
                                       ('structured', 'format', 'checksum')))
        combined = _clip(_bounded([*projected, *rules], MAX_CANDIDATES), intervals)
        _deadline(deadline)
        return PreparedText(original, tuple(combined), _fields(original, _clip_fields(fields, intervals, rule_view)), intervals)
    except PIIUnavailable:
        raise
    except Exception:
        raise PIIUnavailable() from None


def resolve_text(original, config, thresholds=None, candidate_provider=None, **kwargs):
    """Additive shared driver; no activation or change to baseline detect()."""
    if 'deadline' not in kwargs:
        if type(config) is not PIIConfig:
            raise PIIUnavailable()
        kwargs['deadline'] = time.monotonic() + min(30., config.inference_timeout)
    prepared = prepare_text(original, config, candidate_provider=candidate_provider, **kwargs)
    result = resolve(prepared.original, prepared.candidates, config.entity_policy,
                     fields=prepared.fields, thresholds=thresholds, default_threshold=config.threshold,
                     trusted_intervals=prepared.trusted_intervals)
    if kwargs.get('deadline') is not None:
        _deadline(kwargs['deadline'])
    return result
