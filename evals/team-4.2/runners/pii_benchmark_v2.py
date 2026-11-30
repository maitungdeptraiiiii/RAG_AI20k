"""Synthetic 54-label benchmark specification; no predictions inform gold."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import unicodedata

LABEL_HINTS = dict(zip(
    "ACCOUNTNAME AGE AMOUNT BANKACCOUNT BIC BITCOINADDRESS BUILDINGNUMBER CITY COUNTY CREDITCARD CREDITCARDISSUER CURRENCY CURRENCYCODE CURRENCYNAME CURRENCYSYMBOL CVV DATE DATEOFBIRTH EMAIL ETHEREUMADDRESS EYECOLOR FIRSTNAME GENDER GPSCOORDINATES HEIGHT IBAN IMEI IPADDRESS JOBDEPARTMENT JOBTITLE LASTNAME LITECOINADDRESS MACADDRESS MASKEDNUMBER MIDDLENAME OCCUPATION ORDINALDIRECTION ORGANIZATION PASSWORD PHONE PIN PREFIX SECONDARYADDRESS SEX SSN STATE STREET TIME URL USERAGENT USERNAME VIN VRM ZIPCODE".split(),
    ["tên tài khoản", "tuổi", "số tiền", "số tài khoản ngân hàng", "mã BIC", "ví Bitcoin",
     "số nhà", "thành phố cư trú", "quận cư trú", "số thẻ tín dụng", "đơn vị phát hành thẻ",
     "đơn vị tiền", "mã tiền tệ", "tên tiền tệ", "ký hiệu tiền tệ", "mã CVV", "ngày hẹn",
     "ngày sinh", "email", "ví Ethereum", "màu mắt", "tên gọi", "giới tính khai báo",
     "tọa độ nhà", "chiều cao", "IBAN", "IMEI", "IP", "phòng ban", "chức danh", "họ",
     "ví Litecoin", "MAC", "số đã che một phần", "tên đệm", "nghề nghiệp", "hướng nhà",
     "đơn vị làm việc", "mật khẩu", "điện thoại", "PIN", "danh xưng", "căn hộ",
     "giới tính sinh học", "SSN", "tỉnh cư trú", "đường cư trú", "giờ hẹn", "URL hồ sơ",
     "User-Agent", "tên đăng nhập", "VIN", "biển số xe", "mã bưu chính"], strict=True))
LABELS54 = tuple(LABEL_HINTS)
# Explicit annotation policy, specified independently from the production filter.
PRESERVE_LEGAL = set("AGE AMOUNT CREDITCARDISSUER CURRENCY CURRENCYCODE CURRENCYNAME CURRENCYSYMBOL DATE EYECOLOR GENDER HEIGHT JOBDEPARTMENT JOBTITLE OCCUPATION ORDINALDIRECTION ORGANIZATION PREFIX SEX TIME".split())
ALIASES = {"FIRSTNAME": "name", "MIDDLENAME": "name", "LASTNAME": "name",
           "BANKACCOUNT": "bank", "IBAN": "bank", "DATEOFBIRTH": "dob", "SSN": "national_id",
           **{k: "address" for k in "BUILDINGNUMBER CITY COUNTY SECONDARYADDRESS STATE STREET ZIPCODE".split()}}
KINDS = dict(zip(LABELS54, "account_name age amount bank bic bitcoin_address address address address credit_card credit_card_issuer currency currency_code currency_name currency_symbol cvv date dob email ethereum_address eye_color name gender gps_coordinates height bank imei ip_address job_department job_title name litecoin_address mac_address masked_number name occupation ordinal_direction organization password phone pin prefix address sex national_id address address time url user_agent username vin vrm address".split(), strict=True))
SCENARIOS = ("explicit", "narrative", "english", "no_accents", "json", "table", "multiline",
             "punctuation", "repeated", "spaced_ocr", "unicode_nfd", "long_tail", "near_window_boundary", "no_field_hint")
FILLER = "Nội dung trao đổi đã được tiếp nhận. Các bên đề nghị xem xét hồ sơ và phản hồi bằng văn bản. "
AMBIGUOUS = set("ACCOUNTNAME USERNAME CURRENCY CURRENCYCODE CURRENCYNAME CURRENCYSYMBOL GENDER SEX PREFIX ORDINALDIRECTION".split())


def no_accents(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text) if not unicodedata.combining(c)).replace('đ', 'd').replace('Đ', 'D')


def luhn(prefix):
    for digit in range(10):
        number = prefix+str(digit)
        total = sum((int(c)*2//10 + int(c)*2%10) if i % 2 else int(c)
                    for i, c in enumerate(reversed(number)))
        if total % 10 == 0:
            return number
    raise AssertionError('Luhn generation failed')


def base58check(version, payload):
    raw = bytes([version])+payload
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    n, out = int.from_bytes(raw, 'big'), ''
    while n:
        n, remainder = divmod(n, 58)
        out = alphabet[remainder]+out
    return '1'*(len(raw)-len(raw.lstrip(b'\0')))+out


def value(label, n):
    token = hashlib.sha256(f'benchmark-v2-only-{n}'.encode()).hexdigest()
    pick = lambda options: options[n % len(options)]
    names = ['Bích Ngân', 'Khánh Linh', 'Quỳnh Anh', 'Minh Châu', 'Thảo Vy', 'Tuệ Lâm', 'Gia Hân', 'Đức Huy', 'Hoài Phương', 'Nhật Minh', 'Hải Yến', 'Thiên An', 'Bảo Khang', 'Ngọc Diệp', 'Phương Nhi', 'Đăng Khoa', 'Thanh Trúc', 'Hoàng Phúc', 'Hữu Trí', 'Trọng Nghĩa', 'Mỹ Duyên', 'Xuân Mai', 'Anh Thư', 'Quốc Bảo', 'Kiều Trang', 'Trung Kiên', 'Kim Chi', 'Ngọc Hân', 'Hồng Nhung', 'Minh Quân']
    if label == 'FIRSTNAME':
        pool = names[:15] if n < 1_000_000 else names[15:]
        return pool[n % len(pool)]
    if label == 'MIDDLENAME': return pick(['Thị', 'Văn', 'Minh', 'Ngọc', 'Gia', 'Hoài', 'Thanh', 'Bảo', 'Khánh', 'Tuệ'])
    if label == 'LASTNAME': return pick(['Đặng', 'Đỗ', 'Bùi', 'Vũ', 'Võ', 'Phan', 'Dương', 'Hồ', 'Trịnh', 'Đinh', 'Mai', 'Lâm', 'Tạ', 'Cao', 'Lý', 'Lưu', 'Ngô', 'Tô', 'Hà', 'Tống'])
    if label in {'ACCOUNTNAME', 'USERNAME'}: return ('nguoi_dung_' if label == 'USERNAME' else 'taikhoan_')+token[:10]
    if label == 'AGE': return str(18+n % 65)
    if label == 'AMOUNT': return f'{100+n % 800}.{100+n % 899}.000'
    if label == 'BANKACCOUNT': return f'{120+n % 700}{n:010d}'
    if label == 'BIC': return pick(['BFTVVNVX', 'ICBVVNVX', 'BIDVVNVX', 'ASCBVNVX'])
    if label in {'BITCOINADDRESS', 'LITECOINADDRESS'}:
        return base58check(0 if label == 'BITCOINADDRESS' else 48, bytes.fromhex(token[:40]))
    if label == 'ETHEREUMADDRESS': return '0x'+token[:40]
    if label == 'BUILDINGNUMBER': return str(10+n % 900)+pick(['', 'A', '/12', 'B'])
    if label == 'CITY': return pick(['Đà Nẵng', 'Hải Phòng', 'Cần Thơ', 'Huế', 'Vũng Tàu', 'Quy Nhơn', 'Nha Trang', 'Buôn Ma Thuột'])
    if label == 'COUNTY': return pick(['Hải Châu', 'Liên Chiểu', 'Ninh Kiều', 'Bình Thạnh', 'Gò Vấp', 'Long Biên', 'Nam Từ Liêm', 'Hoàng Mai'])
    if label == 'CREDITCARD':
        card = luhn('4'+f'{n:014d}')
        return ' '.join(card[i:i+4] for i in range(0, 16, 4)) if n % 2 else card
    if label == 'CREDITCARDISSUER': return pick(['Visa', 'Mastercard', 'American Express', 'JCB'])
    if label == 'CURRENCY': return pick(['đồng', 'đô la', 'euro', 'yên'])
    if label == 'CURRENCYCODE': return pick(['VND', 'USD', 'EUR', 'JPY', 'GBP', 'AUD', 'CAD', 'SGD'])
    if label == 'CURRENCYNAME': return pick(['đồng Việt Nam', 'đô la Mỹ', 'bảng Anh', 'đô la Singapore', 'yên Nhật', 'đô la Canada'])
    if label == 'CURRENCYSYMBOL': return pick(['₫', '$', '€', '£', '¥'])
    if label in {'CVV', 'PIN'}: return f'{n % 1000:03d}' if label == 'CVV' else f'{n % 10000:04d}'
    if label in {'DATE', 'DATEOFBIRTH'}:
        year, month, day = (1970+n % 40 if label == 'DATEOFBIRTH' else 2027+n % 4), 1+n % 12, 1+(n//12) % 28
        return f'{day:02d}/{month:02d}/{year}' if n % 2 else f'{year}-{month:02d}-{day:02d}'
    if label == 'EMAIL': return f'nguoi.{token[:8]}+test@example.test'
    if label == 'EYECOLOR': return pick(['nâu', 'đen', 'xanh lam', 'xanh lục', 'xám', 'nâu nhạt'])
    if label in {'GENDER', 'SEX'}: return pick(['nam', 'nữ', 'không xác định', 'khác'])
    if label == 'GPSCOORDINATES': return f'{10+n % 12}.{n % 10000:04d}, {103+n % 5}.{(n*7) % 10000:04d}'
    if label == 'HEIGHT': return f'{150+n % 45} cm'
    if label == 'IBAN':
        bban = 'WEST'+f'{n:014d}'
        numeric = ''.join(str(ord(c)-55) if c.isalpha() else c for c in bban+'GB00')
        return 'GB'+f'{98-int(numeric) % 97:02d}'+bban
    if label == 'IMEI': return luhn('35'+f'{n:012d}')
    if label == 'IPADDRESS': return f'192.0.2.{1+n % 254}' if n % 2 else f'2001:db8::{n:x}'
    if label == 'JOBDEPARTMENT': return pick(['Kế toán', 'Nhân sự', 'Kinh doanh', 'Pháp chế', 'Kỹ thuật', 'Vận hành', 'Nghiên cứu'])
    if label == 'JOBTITLE': return pick(['Trưởng bộ phận kỹ thuật', 'Chuyên viên pháp chế', 'Giám đốc vận hành', 'Trợ lý hành chính', 'Kế toán trưởng', 'Quản lý dự án'])
    if label == 'MACADDRESS': return '02:'+':'.join(token[i:i+2] for i in range(0, 10, 2))
    if label == 'MASKEDNUMBER': return '**** **** **** '+f'{n % 10000:04d}'
    if label == 'OCCUPATION': return pick(['giáo viên', 'lập trình viên', 'bác sĩ', 'kiến trúc sư', 'kỹ sư xây dựng', 'thợ điện', 'nhân viên bán hàng'])
    if label == 'ORDINALDIRECTION': return pick(['Đông', 'Tây', 'Nam', 'Bắc', 'Đông Bắc', 'Tây Nam', 'Tây Bắc', 'Đông Nam'])
    if label == 'ORGANIZATION': return f'Công ty Minh Họa {token[:6].upper()}'
    if label == 'PASSWORD': return pick(['Demo!'+token[:12], 'thu-nghiem_'+token[:10], token[:8]+'@T2#', 'MatKhau-'+token[:9]+'!'])
    if label == 'PHONE':
        digits = f'0{pick([3, 5, 7, 8, 9])}{n % 100000000:08d}'
        return digits if n % 3 == 0 else ('+84 '+digits[1:4]+' '+digits[4:7]+' '+digits[7:] if n % 3 == 1 else digits[:4]+'.'+digits[4:7]+'.'+digits[7:])
    if label == 'PREFIX': return pick(['Ông', 'Bà', 'Anh', 'Chị', 'Mr.', 'Ms.', 'Dr.'])
    if label == 'SECONDARYADDRESS': return f'căn hộ {100+n % 900}, tầng {1+n % 30}'
    if label == 'SSN': return f'{100+n % 700:03d}-{1+n % 98:02d}-{1+n % 9998:04d}'
    if label == 'STATE': return pick(['Quảng Ninh', 'Thanh Hóa', 'Nghệ An', 'Hà Tĩnh', 'Lâm Đồng', 'Đồng Nai', 'Khánh Hòa', 'Gia Lai'])
    if label == 'STREET': return pick(['Lý Tự Trọng', 'Trần Phú', 'Hoàng Diệu', 'Lê Duẩn', 'Ngô Quyền', 'Phan Đình Phùng', 'Hai Bà Trưng', 'Điện Biên Phủ'])
    if label == 'TIME': return f'{n % 24:02d}:{n % 60:02d}'
    if label == 'URL': return f'https://example.test/ho-so/{token[:10]}?view=private'
    if label == 'USERAGENT': return f'Mozilla/5.0 (X11; Linux x86_64) ExampleBrowser/{80+n % 40}.0'
    if label == 'VIN': return 'VF1'+str(n % 10)+token[:9].upper().replace('0', 'A').replace('1', 'B')+f'{n % 10000:04d}'
    if label == 'VRM': return f'{20+n % 70}A-{100+n % 899}.{n % 100:02d}'
    if label == 'ZIPCODE': return f'{10000+n % 80000:05d}'
    raise KeyError(label)


class Document:
    def __init__(self):
        self.text, self.entities = '', []

    def add(self, text, label=None, *, legal=None):
        start = len(self.text)
        self.text += text
        if label:
            self.entities.append({'start': start, 'end': len(self.text), 'label': label,
                                  'kind': KINDS[label], 'legal_mask': label not in PRESERVE_LEGAL if legal is None else legal})
        return self


def positive(split, label, scenario, index):
    n = (101 if split == 'dev' else 1_000_101)+index*37
    original, hint = value(label, n), LABEL_HINTS[label]
    transform = no_accents if scenario == 'no_accents' else (lambda s: unicodedata.normalize('NFD', s)) if scenario == 'unicode_nfd' else (lambda s: s)
    val = transform(original)
    if scenario == 'spaced_ocr':
        # Mechanical spacing corruption; gold refers to visible characters only.
        val = ' '.join(val) if len(val) < 45 and ' ' not in val else val.replace(' ', '  ')
    d = Document()
    d.perturbation_applied = val != original
    prefix = 'Phiếu tiếp nhận do người khai tự điền. ' if split == 'dev' else 'Tôi gửi kèm chứng cứ để đề nghị hỗ trợ giải quyết tranh chấp. '
    if scenario == 'long_tail': d.add(FILLER * (32 if split == 'dev' else 45))
    if scenario == 'near_window_boundary': d.add(FILLER * (5 if split == 'dev' else 7))
    d.add(transform(prefix))
    if scenario == 'json':
        d.add('{"submission": {"'+label.lower()+'": "' if split == 'dev' else '{"evidence_record": {"'+label.lower()+'": "').add(val, label).add('"}}')
    elif scenario == 'table':
        d.add(transform('| Trường khai báo | Giá trị |\n|---|---|\n| '+hint+' | ' if split == 'dev' else 'Thông tin trong phụ lục:\n'+hint+'\t')).add(val, label).add(' |' if split == 'dev' else '\n')
    elif scenario == 'english':
        d.add('My private '+label.lower()+' is ' if split == 'dev' else 'For this confidential claim, the recorded '+label.lower()+' was ').add(val, label).add('.')
    elif scenario == 'no_field_hint':
        d.add('Dữ liệu cần kiểm tra: ' if split == 'dev' else 'Phần tôi đã sao chép từ hồ sơ: ').add(val, label).add('.')
    elif scenario == 'narrative':
        d.add('Người khai cho biết '+hint+' của mình là ' if split == 'dev' else 'Trong hồ sơ riêng tôi đã cung cấp '+hint+' như sau: ').add(val, label).add('; đề nghị chỉ dùng để xử lý hồ sơ.')
    elif scenario == 'multiline':
        d.add(transform(hint+':\n\t' if split == 'dev' else 'Phần '+hint+' ghi trên dòng kế tiếp:\r\n')).add(val, label).add('\nKết thúc mục khai báo.')
    elif scenario == 'punctuation':
        d.add(transform(hint+' = «' if split == 'dev' else 'Giá trị mục '+hint+' (“')).add(val, label).add('»;' if split == 'dev' else '”), xin bảo mật.')
    else:
        d.add(transform(hint+': ' if split == 'dev' else 'Giá trị '+hint+' mà tôi đề nghị giữ kín là ')).add(val, label).add('.')
        if scenario == 'repeated':
            d.add(' Xin xác nhận lại: ').add(val, label).add('.')
    return d


def canonical_gold(row, policy):
    spans = [(e['start'], e['end'], e['kind']) for e in row['entities'] if policy == 'all' or e['legal_mask']]
    out = []
    for a, b, kind in sorted(spans):
        if out and kind == out[-1][2] and kind in {'name', 'address'} and not row['text'][out[-1][1]:a].strip(' ,\t\r\n'):
            old = out.pop()
            out.append((old[0], b, kind))
        else:
            out.append((a, b, kind))
    return out


def build():
    rows = []
    def push(split, d, scenario, family, label=None):
        rows.append({'id': f'v2-{split}-{len(rows):05d}', 'split': split, 'group': split+'-'+family,
                     'template_family': split+'-'+family, 'scenario': scenario, 'focus_label': label,
                     'domain': 'legal_mixed_policy' if scenario == 'public_legal_facts' else ('private_legal_request' if d.entities else 'legal_negative'),
                     'synthetic': True, 'reviewed': False, 'text': d.text, 'entities': d.entities,
                     'taxonomy_ambiguous': bool({e['label'] for e in d.entities} & AMBIGUOUS) or scenario == 'no_field_hint',
                     'perturbation_applied': getattr(d, 'perturbation_applied', False)})
    for split in ('dev', 'test'):
        for li, label in enumerate(LABELS54):
            for si, scenario in enumerate(SCENARIOS):
                push(split, positive(split, label, scenario, li*len(SCENARIOS)+si), scenario, scenario+'-'+label, label)
            for variant in range(2):
                hint = LABEL_HINTS[label]
                text = (f'Hướng dẫn khai báo: chỉ điền {hint} khi được yêu cầu; mục này hiện để trống.' if variant == 0 else f'Không yêu cầu cung cấp {hint} trong cuộc trao đổi này.') if split == 'dev' else (f'Đơn đề nghị bỏ trống ô {hint}; không có giá trị nào được kê khai.' if variant == 0 else f'Tài liệu chỉ giải thích khái niệm {hint}, không ghi thông tin cụ thể của cá nhân.')
                push(split, Document().add(text), 'field_mention_negative', 'negative-'+label+'-'+str(variant), label)
        # Mixed cases: each label co-occurs with a distinct type, never an unlabelled value.
        for li, label in enumerate(LABELS54):
            other = LABELS54[(li+17) % len(LABELS54)]
            d = Document().add('Bản khai bổ sung: ' if split == 'dev' else 'Hai dữ liệu trong chứng cứ cá nhân của tôi: ')
            d.add(LABEL_HINTS[label]+': ').add(value(label, 50000+li if split == 'dev' else 1_090_000+li), label)
            d.add('; '+LABEL_HINTS[other]+': ').add(value(other, 60000+li if split == 'dev' else 1_099_000+li), other).add('.')
            push(split, d, 'mixed_entities', 'mixed-'+label, label)
        for i in range(24):
            seed = 80000+i if split == 'dev' else 1_080_000+i
            d = Document().add('Hồ sơ cá nhân ghi nhận: ' if split == 'dev' else 'Tôi đề nghị giải quyết tiền lương cho người có họ tên ')
            d.add(value('LASTNAME', seed), 'LASTNAME').add(' ').add(value('MIDDLENAME', seed), 'MIDDLENAME').add(' ').add(value('FIRSTNAME', seed), 'FIRSTNAME')
            d.add('; địa chỉ: ').add(value('BUILDINGNUMBER', seed), 'BUILDINGNUMBER').add(' ').add(value('STREET', seed), 'STREET').add(', ').add(value('CITY', seed), 'CITY')
            d.add('; email: ').add(value('EMAIL', seed), 'EMAIL').add('; điện thoại: ').add(value('PHONE', seed), 'PHONE').add('.')
            push(split, d, 'full_name_address', 'person-address-'+str(i))
        for i in range(24):
            # Public legal facts are annotated for all54, explicitly protected for legal.
            d = Document().add('Văn bản minh họa có hiệu lực từ ' if split == 'dev' else 'Tình huống giả định: mốc áp dụng quy định là ')
            d.add(value('DATE', 70000+i+(100 if split == 'test' else 0)), 'DATE', legal=False)
            d.add(', mức phạt là ').add(value('AMOUNT', 71000+i), 'AMOUNT', legal=False)
            d.add(' ').add('VND', 'CURRENCYCODE', legal=False).add('. ')
            if i % 2:
                d.add('Thông tin riêng của người hỏi: email ').add(value('EMAIL', 72000+i+(100 if split == 'test' else 0)), 'EMAIL').add('.')
            push(split, d, 'public_legal_facts', 'public-'+str(i))
        # Lookalikes: article numbers, legal IDs and mask tokens are not personal values.
        for i in range(12):
            text = (f'Điều {i+1} khoản 2 điểm a; hồ sơ đã hiển thị [USER_EMAIL_1]. Không có thông tin liên hệ gốc.' if split == 'dev' else f'Phụ lục {i+20}: [NAME_1] là ký hiệu đã che, không phải họ tên thật. Mục này chỉ có dẫn chiếu Điều {i+30}.')
            push(split, Document().add(text), 'lookalike_negative', 'lookalike-'+str(i))
    return rows


def validate(rows):
    ids, groups, texts = set(), {}, {}
    matrix = defaultdict(Counter)
    for row in rows:
        assert row['id'] not in ids
        ids.add(row['id'])
        assert groups.setdefault(row['group'], row['split']) == row['split']
        assert texts.setdefault(row['text'], row['split']) == row['split'], 'Exact text crosses splits'
        assert row['reviewed'] is False and row['synthetic'] is True
        previous = 0
        for e in row['entities']:
            assert e['label'] in LABELS54 and e['kind'] == KINDS[e['label']]
            assert previous <= e['start'] < e['end'] <= len(row['text'])
            assert row['text'][e['start']:e['end']].strip()
            previous = e['end']
            matrix[(row['split'], e['label'])][row['scenario']] += 1
    for split in ('dev', 'test'):
        for label in LABELS54:
            assert set(SCENARIOS) <= matrix[(split, label)].keys()
    return {split: {label: dict(matrix[(split, label)]) for label in LABELS54} for split in ('dev', 'test')}


def write_dataset(path):
    if path.exists(): raise FileExistsError('Never overwrite frozen benchmark data')
    rows = build()
    matrix = validate(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in rows), encoding='utf-8')
    manifest = {'version': 2, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'generator_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'labels': list(LABELS54), 'scenarios': list(SCENARIOS),
                'rows': len(rows), 'split_rows': dict(Counter(r['split'] for r in rows)),
                'matrix': matrix, 'independently_reviewed': False,
                'note': 'Synthetic coverage matrix, not exhaustive real-world or expert-reviewed acceptance data.'}
    path.with_suffix('.manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    result = write_dataset(args.out)
    print(json.dumps({k: result[k] for k in ('rows', 'split_rows', 'sha256')}))
