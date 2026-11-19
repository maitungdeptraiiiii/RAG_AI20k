"""Bounded structured rules; scores rank rules and are not probabilities.

Handoff: recognize accepts an NFC MappedView. Candidates and PrivateField.start/
end use ORIGINAL coordinates; view_start/view_end are local NFC coordinates.
Fields establish value boundaries, not policy or trust. P4 owns policy, overlap
resolution and uncertain-field fallback. No value is retained in result objects.

Bare formats: ASCII email, Vietnamese phone/CCCD, Luhn PAN, ISO IBAN,
IP v4/v6, colon MAC, HTTP(S) URL and Ethereum hex. IBAN supports the explicit
country/length table below, not every national extension. Context formats cover
CMND/MST/bank, VN passport/BHXH, BIC, IMEI, VIN, VN registration and Base58
Bitcoin/Litecoin. Other labels require an explicitly bounded contextual value;
this is deliberately not universal lexical recognition of the model ontology.
JSON quoted scalars support escapes; candidates cover original encoded content.
Compaction removes ordinary spaces in independently bounded fields only.
"""
from dataclasses import dataclass
from bisect import bisect_left
import datetime
import hashlib
import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit
import regex

from rag.quality.pii_candidates import Candidate, RAW_KINDS
from rag.quality.pii_detection import PIIUnavailable
from rag.quality.pii_views import MappedView, MAX_FIELD_CHARS


MAX_FIELDS = 128
MAX_COMPACT_VIEWS = 4


@dataclass(frozen=True)
class PrivateField:
    start: int
    end: int
    view_start: int
    view_end: int
    raw_label: str
    kind: str
    boundary_evidence: str
    trustworthy_boundary: bool = True


@dataclass(frozen=True)
class RecognitionResult:
    candidates: tuple[Candidate, ...]
    fields: tuple[PrivateField, ...]
    compact_views_used: int


def _fold(value):
    return ''.join(c for c in unicodedata.normalize('NFD', value.casefold())
                   if not unicodedata.combining(c)).replace('đ', 'd').replace('_', ' ')


_ALIASES = {_fold(label): label for label in RAW_KINDS}
_ALIASES.update({_fold(alias): label for label, aliases in {
    'PERSON': ('họ và tên', 'họ tên', 'ho ten', 'full name', 'name'),
    'PHONE': ('điện thoại', 'số điện thoại', 'sđt', 'telephone', 'mobile'),
    'EMAIL': ('email address', 'thư điện tử'),
    'CCCD': ('căn cước', 'căn cước công dân'),
    'CMND': ('cmtnd', 'chứng minh nhân dân', 'chứng minh thư'),
    'MST': ('mã số thuế', 'tax id'),
    'PASSPORT': ('hộ chiếu', 'số hộ chiếu', 'hộ chiếu số', 'passport number'),
    'INSURANCE_ID': ('mã bhxh', 'số bhxh', 'bhxh', 'số bảo hiểm xã hội'),
    'ADDRESS': ('địa chỉ', 'address'), 'BIRTHDATE': ('ngày sinh', 'sinh ngày', 'date of birth', 'dob'),
    'PASSWORD': ('mật khẩu',), 'USERNAME': ('tên đăng nhập', 'user name'),
    'IPADDRESS': ('ip', 'ip address'), 'MACADDRESS': ('mac', 'mac address'),
    'VRM': ('biển số', 'license plate'),
    'ACCOUNTNAME': ('tên tài khoản', 'account name'),
    'BANKACCOUNT': ('stk', 'số tài khoản', 'tài khoản ngân hàng', 'số tài khoản ngân hàng', 'bank', 'bank account'),
    'FIRSTNAME': ('tên gọi', 'given name', 'first name'),
    'MIDDLENAME': ('tên đệm', 'middle name'), 'LASTNAME': ('họ', 'last name', 'surname'),
    'BUILDINGNUMBER': ('số nhà', 'building number'),
    'CITY': ('thành phố cư trú', 'city of residence'),
    'COUNTY': ('quận cư trú', 'district of residence'),
    'STATE': ('tỉnh cư trú', 'province of residence'),
    'STREET': ('đường cư trú', 'street name'),
    'SECONDARYADDRESS': ('căn hộ', 'apartment'), 'ZIPCODE': ('mã bưu chính', 'postal code'),
    'BIC': ('mã bic', 'swift code'), 'CREDITCARD': ('credit card', 'card number', 'số thẻ', 'số thẻ tín dụng'),
    'BITCOINADDRESS': ('ví bitcoin', 'bitcoin address'),
    'LITECOINADDRESS': ('ví litecoin', 'litecoin address'),
    'ETHEREUMADDRESS': ('ví ethereum', 'ethereum address'),
    'GPSCOORDINATES': ('tọa độ nhà', 'gps coordinates'),
    'MASKEDNUMBER': ('số đã che một phần', 'masked number'),
    'DATE': ('ngày hẹn', 'appointment date'),
    'URL': ('url hồ sơ', 'website'),
    'CVV': ('mã cvv',), 'PIN': ('mã pin',),
}.items() for alias in aliases})
_CUE = re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(a).replace(r'\ ', r'[ _]+')
                    for a in sorted(_ALIASES, key=len, reverse=True)) + r')(?!\w)', re.I)
# Fold once per character and retain offsets, including casefold expansions.

_EMAIL = re.compile(r'(?<![\w.@+%-])[A-Za-z0-9_%+-][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\.[A-Za-z]{2,24}(?![\w@+-]|\.\w)')
_PHONE_BODY = r'(?:0[35789][0-9]{8}|0[35789][0-9]{2}[ .-][0-9]{3}[ .-][0-9]{3}|0[35789][0-9][ .-][0-9]{3}[ .-][0-9]{4}|0[35789][0-9]{2}[ .-][0-9]{6}|(?:\+84|84)[35789][0-9]{8}|\+84[ -]?[35789][0-9]{1,2}[ -][0-9]{3}[ -][0-9]{3,4}|02[0-9]{9}|02[0-9][ .-][0-9]{4}[ .-][0-9]{4})'
_PHONE = re.compile(r'(?<![\w./,+-])' + _PHONE_BODY + r'(?!\w|[./,-][0-9])')
_CCCD_BODY = r'0(?:0[1-9]|[1-8][0-9]|9[0-6])[0-9]{9}'
_TOKEN_FORMATS = {
    'PHONE': _PHONE_BODY, 'CCCD': r'[0-9]{12}', 'CMND': r'(?:[0-9]{9}|[0-9]{12})',
    'MST': r'[0-9]{10}(?:-?[0-9]{3})?', 'TIN': r'[0-9]{10}(?:-?[0-9]{3})?',
    'BANKACCOUNT': r'[0-9]{6,19}', 'BANK_ACCOUNT': r'[0-9]{6,19}',
    'NATIONAL_ID': r'[A-Za-z0-9][A-Za-z0-9 -]{3,31}', 'SSN': r'[0-9]{3}-[0-9]{2}-[0-9]{4}',
    'PASSPORT': r'[A-Z][0-9]{7,8}', 'INSURANCE_ID': r'(?:[A-Z]{2}[0-9]{13}|[0-9]{10})',
    'CREDITCARD': r'[0-9]{13,19}', 'IBAN': r'[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}',
    'BIC': r'[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?', 'IMEI': r'[0-9]{15}',
    'PIN': r'[0-9]{4,8}', 'CVV': r'[0-9]{3,4}',
    'VIN': r'[A-HJ-NPR-Z0-9]{17}', 'VRM': r'[0-9]{2}[A-Z][A-Z0-9]?-?[0-9]{3}\.?[0-9]{2}',
    'BITCOINADDRESS': r'[13][a-km-zA-HJ-NP-Z1-9]{25,34}',
    'LITECOINADDRESS': r'[LM3][a-km-zA-HJ-NP-Z1-9]{25,34}',
    'ETHEREUMADDRESS': r'0x[0-9a-fA-F]{40}',
    'MACADDRESS': r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}',
    'URL': r'https?://[^\s<>"\x27«»“”]+',
    'BIRTHDATE': r'(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{4})',
    'DATEOFBIRTH': r'(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{4})',
}
_NUMERIC = {'phone', 'cccd', 'cmnd', 'mst', 'bank', 'credit_card', 'national_id', 'insurance', 'imei', 'pin', 'cvv'}
_IBAN_LENGTHS = {'GB': 22, 'DE': 22, 'FR': 27, 'NL': 18, 'ES': 24, 'IT': 27,
                 'BE': 16, 'CH': 21, 'AT': 20, 'IE': 22, 'PL': 28, 'PT': 25,
                 'DK': 18, 'FI': 18, 'NO': 15, 'SE': 24, 'LU': 20, 'CZ': 24,
                 'GR': 27, 'RO': 24, 'HU': 28, 'AE': 23, 'SA': 24, 'TR': 26}
_FIELD_SEPARATOR = re.compile(
    r' *(?:(?::|：|=|\t)|(?:(?:của|cua) (?:tôi|toi|mình|minh) (?:là|la)|'
    r'(?:như|nhu) sau:|is|was|'
    r'(?:mà|ma) (?:tôi|toi) (?:\w+ +){0,10}?(?:là|la)|'
    r'(?:ghi|nằm|nam) (?:ở|o|trên|tren) (?:dòng|dong) (?:dưới|duoi|kế tiếp|ke tiep):) *)?'
    r' *(?:\r?\n[ \t]*)?', re.I)
_VALUE_DELIMITER = re.compile(r'[\t\r\n;|,\"\x27{}]')
_COMMA_VALUE_DELIMITER = re.compile(r'[\t\r\n;|\"\x27{}]')


def _possible_oversized_format(label, fragment):
    """A bounded prefix can require fail-closed handling, never truncation.

    Partial matching distinguishes a potentially spaced private value from a
    long nonvalue cue/prose run without scanning its remainder for every cue.
    """
    if RAW_KINDS[label] in _NUMERIC | {'email'}:
        fragment = fragment.replace(' ', '')
    pattern = _TOKEN_FORMATS.get(label)
    if label == 'EMAIL':
        pattern = _EMAIL.pattern
    elif label == 'PERSON':
        pattern = r'\p{Lu}\p{L}*(?: +\p{Lu}\p{L}*){1,5}'
    elif label == 'IPADDRESS':
        pattern = r'[A-Fa-f0-9:.]{1,45}'
    return bool(pattern and regex.fullmatch(pattern, fragment, partial=True))


def _format(label, value):
    if label == 'ADDRESS':
        # Explicitly bounded address fields may contain commas. Every component
        # must resemble an address; lower-case trailing prose is not a value.
        parts = value.split(',')
        if not 1 <= len(parts) <= 8 or len(value) > 256:
            return False
        return all(regex.fullmatch(
            r'(?:(?:số|so|phường|phuong|quận|quan|huyện|huyen|xã|xa|tỉnh|tinh|thành phố|thanh pho) +)?'
            r'(?:[0-9]{1,5}[A-Za-z]?(?:/[0-9]{1,5}[A-Za-z]?)? *)?'
            r'(?:\p{Lu}\p{L}*(?: +\p{Lu}\p{L}*){0,7}|[0-9]{1,5})',
            part.strip()) for part in parts)
    if label == 'SECONDARYADDRESS':
        return bool(re.fullmatch(r'(?:can ho|phong|apartment|room|suite) +[A-Za-z0-9/-]{1,12}'
                                 r'(?:, *(?:tang|floor) +[0-9]{1,3})?', _fold(value)))
    if label == 'MASKEDNUMBER':
        return bool(re.fullmatch(r'[*xX•]{2,}(?: +[*xX•]+)* +[0-9]{2,6}', value))
    if label in {'FIRSTNAME', 'MIDDLENAME', 'LASTNAME', 'CITY', 'COUNTY', 'STATE', 'STREET'}:
        return bool(regex.fullmatch(r'\p{Lu}\p{L}*(?: +\p{Lu}\p{L}*){0,7}', value))
    if label in {'ACCOUNTNAME', 'USERNAME'}:
        return bool(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.@-]{2,63}', value))
    if label == 'PASSWORD':
        # Unquoted prose is not a verified secret boundary. Quoted values are
        # already bounded independently and need no lexical restriction.
        return (8 <= len(value) <= 128 and not any(c.isspace() for c in value)
                and any(c.isalpha() for c in value)
                and any(c.isdigit() or not c.isalnum() for c in value))
    if label == 'BUILDINGNUMBER':
        return bool(re.fullmatch(r'[0-9]{1,5}[A-Za-z]?(?:/[0-9]{1,5}[A-Za-z]?)?', value))
    if label == 'ZIPCODE':
        return bool(re.fullmatch(r'[0-9]{5,6}', value))
    if label == 'GPSCOORDINATES':
        match = re.fullmatch(r'(-?[0-9]{1,2}(?:\.[0-9]+)?), *(-?[0-9]{1,3}(?:\.[0-9]+)?)', value)
        return bool(match and abs(float(match[1])) <= 90 and abs(float(match[2])) <= 180)
    if label == 'PHONE':
        if not re.fullmatch(_PHONE_BODY, value):
            return False
        digits = re.sub(r'[^0-9]', '', value)
        # Group punctuation must not relax the 9-digit national mobile length.
        return not digits.startswith('84') or len(digits) == 11
    if label == 'URL':
        try:
            if not re.fullmatch(_TOKEN_FORMATS['URL'], value):
                return False
            parsed = urlsplit(value)
            host = parsed.hostname
            if parsed.scheme not in {'http', 'https'} or not host:
                return False
            try:
                ipaddress.ip_address(host)
                return True
            except ValueError:
                return all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', part)
                           for part in host.split('.'))
        except ValueError:
            return False
    if label == 'PERSON':
        words = value.split(' ')
        return (2 <= len(words) <= 6 and all(word and word[0].isupper()
                and word.isalpha() for word in words))
    if label == 'EMAIL':
        return bool(_EMAIL.fullmatch(value) and '..' not in value and '.@' not in value)
    if label == 'IPADDRESS':
        try:
            ipaddress.ip_address(value)
            return True
        except ValueError:
            return False
    if label == 'IBAN':
        return bool(re.fullmatch(_TOKEN_FORMATS[label], value)
                    and len(value) == _IBAN_LENGTHS.get(value[:2]))
    return bool(label in _TOKEN_FORMATS and re.fullmatch(_TOKEN_FORMATS[label], value))


def _luhn(value):
    digits = [int(c) for c in value]
    return sum((d * 2 - 9 if d * 2 > 9 else d * 2) if i % 2 else d
               for i, d in enumerate(reversed(digits))) % 10 == 0


def _checksum(label, value):
    if label in {'CREDITCARD', 'IMEI'} and value.isascii() and value.isdigit():
        return _luhn(value)
    if label == 'IBAN' and _format(label, value):
        rearranged = value[4:] + value[:4]
        expanded = ''.join(str(ord(c) - 55) if c.isalpha() else c for c in rearranged)
        return int(expanded) % 97 == 1
    if label in {'BITCOINADDRESS', 'LITECOINADDRESS'} and _format(label, value):
        alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
        number = 0
        for char in value:
            number = number * 58 + alphabet.index(char)
        decoded = b'\0' * (len(value) - len(value.lstrip('1'))) + number.to_bytes((number.bit_length() + 7) // 8, 'big')
        return len(decoded) == 25 and hashlib.sha256(hashlib.sha256(decoded[:-4]).digest()).digest()[:4] == decoded[-4:]
    return False


def _fold_map(text):
    parts, positions = [], []
    for i, char in enumerate(text):
        folded = _fold(char)
        parts.append(folded)
        positions.extend([i] * len(folded))
    return ''.join(parts), positions


def _model_supported_field(label, value, start, end, model_candidates):
    """Complete lower-case names/addresses only inside an independently bounded scalar."""
    kind = RAW_KINDS[label]
    if kind not in {'name', 'address'} or not _format(label, value.title()):
        return False
    return any(c.source == 'model' and c.kind == kind and c.score >= .85
               and start <= c.start < c.end <= end and c.end-c.start >= 2
               for c in model_candidates)


def find_fields(view, *, model_candidates=()):
    """Find private value windows. Lexical cues alone never grant boundaries."""
    if type(view) is not MappedView:
        raise PIIUnavailable()
    text = view.text
    found = {}

    def add(start, end, label, boundary):
        if boundary != 'quoted_scalar':
            while start < end and text[start] == ' ':
                start += 1
            while start < end and text[end - 1] == ' ':
                end -= 1
        if start == end:
            return
        original = view.project(start, end)
        if original[1] - original[0] > MAX_FIELD_CHARS:
            raise PIIUnavailable()
        found[start, end, label] = PrivateField(*original, start, end, label, RAW_KINDS[label], boundary)
        if len(found) > MAX_FIELDS:
            raise PIIUnavailable()

    folded, offsets = _fold_map(text)
    delimiters = [match.start() for match in _VALUE_DELIMITER.finditer(text)]
    comma_delimiters = [match.start() for match in _COMMA_VALUE_DELIMITER.finditer(text)]
    for cue in _CUE.finditer(folded):
        label = _ALIASES.get(re.sub(r' +', ' ', _fold(cue.group())))
        if not label:
            continue
        start = offsets[cue.end() - 1] + 1
        # Closing quote on a JSON key, followed by an explicit colon.
        if start < len(text) and text[start] == '"':
            start += 1
        sep = _FIELD_SEPARATOR.match(text, start)
        start = sep.end()
        if start >= len(text):
            continue
        if text[start] in {'"', "'", '“', '«'}:
            quote, value_start, pos = {'“': '”', '«': '»'}.get(text[start], text[start]), start + 1, start + 1
            while pos < len(text):
                if pos - value_start > MAX_FIELD_CHARS:
                    raise PIIUnavailable()
                if text[pos] == '\\' and quote == '"':
                    pos += 2
                    continue
                if text[pos] == quote:
                    add(value_start, pos, label, 'quoted_scalar')
                    break
                if text[pos] in '\r\n':
                    break
                pos += 1
            continue
        boundaries = comma_delimiters if label in {'ADDRESS', 'SECONDARYADDRESS', 'GPSCOORDINATES'} else delimiters
        boundary_index = bisect_left(boundaries, start)
        end = boundaries[boundary_index] if boundary_index < len(boundaries) else len(text)
        if end - start > MAX_FIELD_CHARS:
            fragment = text[start:start + MAX_FIELD_CHARS]
            if _possible_oversized_format(label, fragment):
                raise PIIUnavailable()
            continue
        if label in {'FIRSTNAME', 'MIDDLENAME', 'LASTNAME', 'CITY', 'COUNTY', 'STATE', 'STREET',
                     'ACCOUNTNAME', 'USERNAME', 'PASSWORD', 'BUILDINGNUMBER', 'ZIPCODE',
                     'ADDRESS', 'SECONDARYADDRESS', 'MASKEDNUMBER'} and not sep.group().strip():
            continue
        # Try the whole scalar BEFORE sentence splits. A spaced email contains
        # '. ' internally and must not be truncated at its first dot.
        endings = [end] + [start+m.start() for m in re.finditer(r'\. +(?=\S)', text[start:end])]
        for candidate_end in endings:
            while candidate_end > start and text[candidate_end-1] == ' ':
                candidate_end -= 1
            value = text[start:candidate_end]
            if value.endswith('.') and (_format(label, value[:-1]) or
                    (RAW_KINDS[label] in _NUMERIC | {'email'} and _format(label, value[:-1].replace(' ', '')))):
                candidate_end -= 1
                value = text[start:candidate_end]
            compact = value.replace(' ', '') if RAW_KINDS[label] in _NUMERIC | {'email'} else value
            if (_format(label, value) or _format(label, compact)
                    or _model_supported_field(label, value, start, candidate_end, model_candidates)):
                add(start, candidate_end, label, 'whole_value_format')
                break

    # TSV/pipe header cells describe independently bounded cells in later rows.
    lines = re.finditer(r'(?m)^[^\r\n]*', text)
    headers = None
    delimiter = None
    for line in lines:
        current_delimiter = '\t' if '\t' in line.group() else '|' if '|' in line.group() else None
        if current_delimiter is None:
            headers = None
            continue
        # split with stable offsets, including empty cells.
        chunks, cursor = [], line.start()
        for chunk in line.group().split(current_delimiter):
            chunks.append((cursor, cursor + len(chunk), chunk))
            cursor += len(chunk) + 1
        content = [chunk.strip() for _, _, chunk in chunks if chunk.strip()]
        if (current_delimiter == '|' and content
                and all(re.fullmatch(r':?-{3,}:?', chunk) for chunk in content)):
            continue
        labels = [_ALIASES.get(_fold(c[2].strip())) for c in chunks]
        if headers and delimiter == current_delimiter and len(headers) == len(chunks):
            for label, (start, end, _) in zip(headers, chunks):
                if label:
                    add(start, end, label, 'table_cell')
        else:
            nonempty = [(label, chunk) for label, chunk in zip(labels, chunks) if chunk[2].strip()]
            if len(nonempty) == 2 and nonempty[0][0] and not nonempty[1][0]:
                # Two-column key/value form, not a header followed by data.
                label, (_, end, _) = nonempty[0]
                value_start, value_end, _ = nonempty[1][1]
                add(value_start, value_end, label, 'table_cell')
                headers, delimiter = None, None
            else:
                headers, delimiter = (labels, current_delimiter) if any(labels) else (None, None)
    return tuple(sorted(found.values(), key=lambda f: (f.start, f.end, f.raw_label)))


def explicit_field_cues(view):
    """Return safe cue/value-start coordinates for unresolved-boundary checks.

    Only explicit colon/equal field syntax qualifies here. Labels share the
    recognizer alias vocabulary; this does not establish a value boundary.
    Offsets are NFC view coordinates, with no retained matched values.
    """
    if type(view) is not MappedView:
        raise PIIUnavailable()
    folded, offsets = _fold_map(view.text)
    result = []
    for cue in _CUE.finditer(folded):
        label = _ALIASES.get(re.sub(r' +', ' ', _fold(cue.group())))
        end = offsets[cue.end() - 1] + 1
        separator = re.match(r'[\"\']? *(?::|：|=) *(?:\r?\n[ \t]*)?', view.text[end:])
        if label and separator:
            result.append((offsets[cue.start()], end + separator.end(), label))
            if len(result) > MAX_FIELDS:
                raise PIIUnavailable()
    return tuple(result)


def valid_format(label, value):
    """Whole-format predicate for a caller-established bounded value."""
    return _format(label, value)


def valid_checksum(label, value):
    """Checksum evidence only; a false result never implies public data."""
    return _checksum(label, value)


def recognize(view, *, model_candidates=()):
    """Detect without applying legal/all policy; fail closed on field budgets."""
    if type(view) is not MappedView:
        raise PIIUnavailable()
    fields, candidates, used = find_fields(view, model_candidates=model_candidates), {}, 0

    def emit(start, end, label, evidence, score=.9):
        lower, upper = view.project(start, end)
        key = lower, upper, label
        candidate = Candidate(lower, upper, label, RAW_KINDS[label], 'rules', score,
                              tuple(sorted(set(evidence))), ('context_rule' if 'context' in evidence else 'structured_rule',))
        prev = candidates.get(key)
        if prev:
            candidate = Candidate(lower, upper, label, RAW_KINDS[label], 'rules', max(prev.score, score),
                                  tuple(sorted(set(prev.evidence + candidate.evidence))),
                                  tuple(sorted(set(prev.reason_codes + candidate.reason_codes))))
        candidates[key] = candidate

    bare_patterns = [('EMAIL', _EMAIL), ('PHONE', _PHONE),
                     ('CCCD', re.compile(r'(?<![\w./,+-])' + _CCCD_BODY + r'(?!\w|[./,-][0-9])')),
                     ('IPADDRESS', re.compile(r'(?<![\w.])[0-9]{1,3}(?:\.[0-9]{1,3}){3}(?![\w.]|\.[0-9])')),
                     ('IPADDRESS', re.compile(r'(?<![\w:])[A-Fa-f0-9:]{2,45}:[A-Fa-f0-9:]{1,45}(?![\w:])')),
                     ('CREDITCARD', re.compile(r'(?<![\w.,/-])[0-9]{13,19}(?![\w.,/-])')),
                     ('IBAN', re.compile(r'(?<!\w)[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}(?!\w)'))]
    for label in ('MACADDRESS', 'URL', 'ETHEREUMADDRESS'):
        bare_patterns.append((label, re.compile(r'(?<!\w)' + _TOKEN_FORMATS[label] + r'(?!\w)')))
    for label, pattern in bare_patterns:
        for match in pattern.finditer(view.text):
            value = match.group()
            if label == 'URL':
                value = value.rstrip('.,;:!?)')
                if len(value) > MAX_FIELD_CHARS:
                    raise PIIUnavailable()
            if not _format(label, value) and label != 'CCCD':
                continue
            if label in {'CREDITCARD', 'IBAN'} and not _checksum(label, value):
                continue
            evidence = ['structured', 'format']
            if _checksum(label, value):
                evidence.append('checksum')
            emit(match.start(), match.start() + len(value), label, evidence)

    # A personal self-introduction supplies context even without a form key.
    # Names stop at punctuation/lower-case prose and contain at least two words.
    for match in regex.finditer(r'(?i:\b(?:tôi là|toi la|tên tôi là|ten toi la|my name is)) +'
                               r'(\p{Lu}\p{L}*(?: +\p{Lu}\p{L}*){1,5})(?!\p{L})', view.text):
        emit(match.start(1), match.end(1), 'PERSON', ['context', 'format'], .85)

    # Underscores in unknown placeholder-shaped text are not trust boundaries.
    for match in re.finditer(r'\[[A-Za-z_]{1,80}_([+0-9][0-9]{8,18})\]', view.text):
        value = match.group(1)
        for label in ('PHONE', 'CCCD', 'CREDITCARD'):
            if _format(label, value) and (label != 'CREDITCARD' or _checksum(label, value)):
                emit(match.start(1), match.end(1), label, ['structured', 'format'])

    for private in fields:
        start, end, label = private.view_start, private.view_end, private.raw_label
        value = view.text[start:end]
        evidence = ['context', 'bounded_value']
        if value.strip() and ' ' in value and private.kind in _NUMERIC | {'email'}:
            allowed = r'[A-Za-z0-9@._%+ -]+' if private.kind == 'email' else r'[+0-9 ]+'
            if re.fullmatch(allowed, value):
                used += 1
                if used > MAX_COMPACT_VIEWS:
                    raise PIIUnavailable()
                compact = view.compact(start, end, mode='email' if private.kind == 'email' else 'numeric', field_kind=private.kind)
                value = compact.text
        if _format(label, value):
            evidence.append('format')
        elif label in _TOKEN_FORMATS or label in {'EMAIL', 'IPADDRESS'}:
            evidence.append('format_invalid')
        if _checksum(label, value):
            evidence.append('checksum')
        elif label in {'CREDITCARD', 'IBAN', 'IMEI', 'BITCOINADDRESS', 'LITECOINADDRESS'} and _format(label, value):
            evidence.append('checksum_invalid')
        if label in {'DATE', 'BIRTHDATE', 'DATEOFBIRTH'}:
            for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d.%m.%Y', '%d-%m-%Y'):
                try:
                    datetime.datetime.strptime(value, fmt)
                    evidence.append('calendar_valid')
                    break
                except ValueError:
                    pass
            else:
                evidence.append('calendar_invalid')
        emit(start, end, label, evidence, .85 if 'format' in evidence else .65)
    return RecognitionResult(tuple(sorted(candidates.values(), key=lambda c: (c.start, c.end, c.raw_label))), fields, used)
