"""Raw-label PII candidates in the exact coordinate space of the supplied text.

No policy, thresholds, canonical grouping, or raw values belong in this layer.
"""
from collections import defaultdict
from dataclasses import dataclass, replace
import math

from rag.quality.pii_detection import LABELS, PIIUnavailable


RAW_KINDS = {**LABELS, 'CCCD': 'cccd', 'CMND': 'cmnd', 'MST': 'mst'}
EVIDENCE_CODES = frozenset({'model_softmax', 'structured', 'context', 'checksum', 'format',
                            'format_invalid', 'checksum_invalid', 'calendar_valid', 'calendar_invalid',
                            'bounded_value'})
REASON_CODES = frozenset({'raw_model', 'structured_rule', 'context_rule'})


@dataclass(frozen=True)
class Candidate:
    start: int
    end: int
    raw_label: str
    kind: str
    source: str
    score: float = 1.0
    evidence: tuple[str, ...] = ()
    reason_codes: tuple[str, ...] = ()

    def __post_init__(self):
        try:
            valid = (type(self.start) is int and type(self.end) is int
                     and 0 <= self.start < self.end
                     and RAW_KINDS.get(self.raw_label) == self.kind
                     and self.source in {'model', 'rules'}
                     and not isinstance(self.score, bool) and math.isfinite(self.score)
                     and 0 <= self.score <= 1
                     and type(self.evidence) is tuple and set(self.evidence) <= EVIDENCE_CODES
                     and type(self.reason_codes) is tuple and set(self.reason_codes) <= REASON_CODES)
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise PIIUnavailable()


def validate_candidates(text, candidates):
    out = list(candidates)
    for candidate in out:
        if not isinstance(candidate, Candidate) or candidate.end > len(text):
            raise PIIUnavailable()
        candidate.__post_init__()
    return out


def merge_candidates(text, candidates):
    """Max confidence for duplicate windows, min confidence for overlapping unions."""
    unique = {}
    for c in validate_candidates(text, candidates):
        key = c.start, c.end, c.raw_label, c.source
        if key not in unique:
            unique[key] = c
        else:
            prev = unique[key]
            unique[key] = replace(prev, score=max(prev.score, c.score),
                                  evidence=tuple(sorted(set(prev.evidence + c.evidence))),
                                  reason_codes=tuple(sorted(set(prev.reason_codes + c.reason_codes))))
    groups = defaultdict(list)
    for c in unique.values():
        groups[c.raw_label, c.source].append(c)
    out = []
    for group in groups.values():
        merged = []
        for c in sorted(group, key=lambda c: (c.start, c.end)):
            if merged and c.start < merged[-1].end:
                prev = merged.pop()
                merged.append(replace(prev, end=max(prev.end, c.end), score=min(prev.score, c.score),
                                      evidence=tuple(sorted(set(prev.evidence + c.evidence))),
                                      reason_codes=tuple(sorted(set(prev.reason_codes + c.reason_codes)))))
            else:
                merged.append(c)
        out.extend(merged)
    return sorted(out, key=lambda c: (c.start, c.end, c.raw_label, c.source))


def decode_entities(text, offsets, label_ids, scores, id2label):
    """Decode raw components, joining touching B-only pieces and same-label I tokens."""
    out, current = [], None
    try:
        for (start, end), label_id, score in zip(offsets, label_ids, scores, strict=True):
            if (type(start) is not int or type(end) is not int
                    or not 0 <= start <= end <= len(text)
                    or type(label_id) is not int or isinstance(score, bool)
                    or not math.isfinite(score) or not 0 <= score <= 1):
                raise PIIUnavailable()
            tag = id2label[label_id]
            prefix, _, label = tag.partition('-')
            if tag != 'O' and (prefix not in {'B', 'I'} or label not in LABELS):
                raise PIIUnavailable()
            if start == end or tag == 'O':
                if current:
                    out.append(current)
                current = None
                continue
            part = Candidate(start, end, label, LABELS[label], 'model', float(score),
                             ('model_softmax',), ('raw_model',))
            if (current and label == current.raw_label and start >= current.start
                    and (start <= current.end or (prefix == 'I'
                         and not text[current.end:start].strip()))):
                current = replace(current, end=max(current.end, end), score=min(current.score, part.score))
            else:
                if current:
                    out.append(current)
                current = part
        if current:
            out.append(current)
        return validate_candidates(text, out)
    except Exception:
        raise PIIUnavailable() from None
