"""Bounded Unicode views and process-local, interval-bound placeholder trust.

P3 must project every detected view span before resolving it. P6 owns a single
TrustIssuer per verified state/artifact (opaque, non-PII identities) and pins the
*whole* effective policy fingerprint. Only trusted internal rendering calls issue;
never expose issue to a client or reconstruct claims from JSON attributes.

MappedView retains immutable original text in RAM, excluded from repr. A compact
selection is a caller-established single value field, never a field detector.
The caller must establish context/boundaries before compacting numeric groups.
serialize_json_strings is an explicit JSON array-of-strings/history transform;
ordinary JSON decoding carries no capability. Capabilities are process-local and
cannot survive persistence/restart without a separately verified artifact path.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import json
import secrets
import unicodedata

from rag.quality.pii_detection import PIIUnavailable

MAX_SOURCE_CHARS = 200_000
MAX_SOURCE_BYTES = 800_000
MAX_FIELD_CHARS = 1024
NORMALIZER_VERSION = 'nfc-grapheme-v1'
_NUMERIC_KINDS = frozenset({'phone', 'cccd', 'cmnd', 'mst', 'bank', 'credit_card',
                            'national_id', 'insurance', 'imei', 'pin', 'cvv'})
# Deliberately excludes tabs, dots, slashes, dashes, NBSP and field delimiters.
_SEPARATORS = frozenset(' ')


def _validate_text(text):
    try:
        if type(text) is not str or len(text) > MAX_SOURCE_CHARS:
            raise PIIUnavailable()
        if len(text.encode('utf-8', errors='strict')) > MAX_SOURCE_BYTES:
            raise PIIUnavailable()
    except (UnicodeError, TypeError):
        raise PIIUnavailable() from None


def _span(start, end, length):
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= length:
        raise PIIUnavailable()


def _intervals(intervals, length):
    if type(intervals) is not tuple:
        raise PIIUnavailable()
    previous = 0
    for interval in intervals:
        if type(interval) is not tuple or len(interval) != 2:
            raise PIIUnavailable()
        start, end = interval
        _span(start, end, length)
        if start < previous:
            raise PIIUnavailable()
        previous = end
    return intervals


@dataclass(frozen=True)
class MappedView:
    source_text: str = field(repr=False)
    text: str = field(repr=False)
    source_intervals: tuple[tuple[int, int], ...] = field(repr=False)

    def __post_init__(self):
        _validate_text(self.source_text)
        _validate_text(self.text)
        if type(self.source_intervals) is not tuple or len(self.source_intervals) != len(self.text):
            raise PIIUnavailable()
        previous = None
        group_start = 0
        for index, interval in enumerate(self.source_intervals):
            if type(interval) is not tuple or len(interval) != 2:
                raise PIIUnavailable()
            _span(*interval, len(self.source_text))
            if previous is not None and interval != previous:
                if interval[0] < previous[1]:
                    raise PIIUnavailable()
                self._validate_group(previous, group_start, index)
                group_start = index
            previous = interval
        if previous is not None:
            self._validate_group(previous, group_start, len(self.text))

    def _validate_group(self, interval, start, end):
        if unicodedata.normalize('NFC', self.source_text[interval[0]:interval[1]]) != self.text[start:end]:
            raise PIIUnavailable()

    @classmethod
    def nfc(cls, source_text):
        _validate_text(source_text)
        try:
            import regex
            parts, mapping = [], []
            for match in regex.finditer(r'\X', source_text):
                normalized = unicodedata.normalize('NFC', match.group())
                parts.append(normalized)
                mapping.extend((match.start(), match.end()) for _ in normalized)
            text = ''.join(parts)
            if text != unicodedata.normalize('NFC', source_text):
                raise PIIUnavailable()
            return cls(source_text, text, tuple(mapping))
        except Exception:
            raise PIIUnavailable() from None

    def project(self, start, end):
        """Return global original coordinates; a grapheme is never split."""
        _span(start, end, len(self.text))
        return self.source_intervals[start][0], self.source_intervals[end - 1][1]

    def subview(self, start, end):
        source_start, source_end = self.project(start, end)
        if source_end - source_start > MAX_FIELD_CHARS:
            raise PIIUnavailable()
        return MappedView(self.source_text, self.text[start:end], self.source_intervals[start:end])

    def compact(self, start, end, *, mode, field_kind):
        """Compact one independently established field, keeping global offsets.

        Ordinary spaces only; other punctuation needs a separately
        reviewed mode. No automatic password/username or whole-document mode.
        """
        if type(mode) is not str or type(field_kind) is not str:
            raise PIIUnavailable()
        selected = self.subview(start, end)
        if mode == 'numeric' and field_kind in _NUMERIC_KINDS:
            allowed = frozenset('0123456789+') | _SEPARATORS
        elif mode == 'email' and field_kind == 'email':
            allowed = frozenset('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789@._%+-') | _SEPARATORS
        else:
            raise PIIUnavailable()
        if any(char not in allowed for char in selected.text):
            raise PIIUnavailable()
        kept = [index for index, char in enumerate(selected.text) if char not in _SEPARATORS]
        text = ''.join(selected.text[index] for index in kept)
        if not text or (mode == 'numeric' and ('+' in text[1:] or not any(c.isdigit() for c in text))):
            raise PIIUnavailable()
        return MappedView(self.source_text, text, tuple(selected.source_intervals[index] for index in kept))

    def trusted_intervals(self, claim, issuer, policy_fingerprint):
        """Verify original binding, returning protected intervals in VIEW coords.

        Original intervals for candidate clipping: issuer.verify(source_text,
        claim, fingerprint). A partially protected grapheme is ambiguous: fail.
        """
        if type(issuer) is not TrustIssuer:
            raise PIIUnavailable()
        protected = issuer.verify(self.source_text, claim, policy_fingerprint)
        result, pointer = [], 0
        for index, (start, end) in enumerate(self.source_intervals):
            while pointer < len(protected) and protected[pointer][1] <= start:
                pointer += 1
            if pointer == len(protected):
                break
            lower, upper = protected[pointer]
            if end <= lower:
                continue
            if start < lower or end > upper:
                raise PIIUnavailable()
            if result and result[-1][1] == index:
                result[-1] = (result[-1][0], index + 1)
            else:
                result.append((index, index + 1))
        return tuple(result)


@dataclass(frozen=True)
class _TrustClaim:
    digest: bytes = field(repr=False)
    policy_fingerprint: str = field(repr=False)
    intervals: tuple[tuple[int, int], ...]
    state_identity: object = field(repr=False)
    artifact_identity: object = field(repr=False)
    signature: bytes = field(repr=False)


@dataclass(frozen=True, eq=False)
class TrustIssuer:
    """Internal authority owned by one state and one verified artifact identity.

    Different issuer instances cannot replay each other's capabilities, even if
    their opaque identity arguments compare equal. Keep issuer/key in RAM only.
    """
    state_identity: object = field(repr=False)
    artifact_identity: object = field(repr=False)
    _key: bytes = field(default_factory=lambda: secrets.token_bytes(32), init=False, repr=False)

    @staticmethod
    def _binding(text, intervals, policy_fingerprint):
        _validate_text(text)
        _intervals(intervals, len(text))
        if type(policy_fingerprint) is not str or not policy_fingerprint or len(policy_fingerprint) > 4096:
            raise PIIUnavailable()
        try:
            digest = hashlib.sha256(text.encode('utf-8')).digest()
            payload = json.dumps([digest.hex(), policy_fingerprint, intervals], ensure_ascii=True).encode('ascii')
            return digest, payload
        except (TypeError, UnicodeError):
            raise PIIUnavailable() from None

    def issue(self, text, intervals, policy_fingerprint):
        digest, payload = self._binding(text, intervals, policy_fingerprint)
        return _TrustClaim(digest, policy_fingerprint, intervals, self.state_identity,
                           self.artifact_identity, hmac.digest(self._key, payload, 'sha256'))

    def verify(self, text, claim, policy_fingerprint):
        _validate_text(text)
        if claim is None:
            return ()
        if (type(claim) is not _TrustClaim or type(claim.digest) is not bytes or len(claim.digest) != 32
                or type(claim.signature) is not bytes or len(claim.signature) != 32):
            raise PIIUnavailable()
        digest, payload = self._binding(text, claim.intervals, policy_fingerprint)
        if (claim.state_identity is not self.state_identity or claim.artifact_identity is not self.artifact_identity
                or claim.policy_fingerprint != policy_fingerprint or claim.digest != digest
                or not hmac.compare_digest(claim.signature, hmac.digest(self._key, payload, 'sha256'))):
            raise PIIUnavailable()
        return claim.intervals


def _transform(parts, issuer, policy_fingerprint, *, json_strings):
    """Build an explicit source-character -> output interval map per input part."""
    if type(issuer) is not TrustIssuer or type(parts) not in (list, tuple) or len(parts) > 128:
        raise PIIUnavailable()
    chunks, protected = (['['] if json_strings else []), []
    position = 1 if json_strings else 0
    for part_index, part in enumerate(parts):
        if type(part) not in (list, tuple) or len(part) != 2:
            raise PIIUnavailable()
        text, claim = part
        original_intervals = issuer.verify(text, claim, policy_fingerprint)
        if json_strings:
            if part_index:
                chunks.append(', ')
                position += 2
            chunks.append('"')
            position += 1
        mapping = []
        for char in text:
            encoded = json.dumps(char, ensure_ascii=True)[1:-1] if json_strings else char
            mapping.append((position, position + len(encoded)))
            chunks.append(encoded)
            position += len(encoded)
            if position > MAX_SOURCE_CHARS:
                raise PIIUnavailable()
        for start, end in original_intervals:
            protected.append((mapping[start][0], mapping[end - 1][1]))
        if json_strings:
            chunks.append('"')
            position += 1
    if json_strings:
        chunks.append(']')
    output = ''.join(chunks)
    return output, issuer.issue(output, tuple(protected), policy_fingerprint)


def concatenate(parts, issuer, policy_fingerprint):
    """Join explicit (text, claim-or-None) parts; bind only verified intervals."""
    return _transform(parts, issuer, policy_fingerprint, json_strings=False)


def serialize_json_strings(parts, issuer, policy_fingerprint):
    """JSON array of strings with escaped-character maps and newly bound trust."""
    return _transform(parts, issuer, policy_fingerprint, json_strings=True)
