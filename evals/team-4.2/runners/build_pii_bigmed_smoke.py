"""Write 54 hand-authored synthetic label examples, not an independent benchmark."""
import argparse
import json
from pathlib import Path

from rag.quality.pii_detection import LABELS

# Gold is authored before inference, never derived from model predictions.
EXAMPLES = [
    ("ACCOUNTNAME", "Tên tài khoản của tôi là {value}.", "nguyenminhan"),
    ("AGE", "Tôi năm nay {value}.", "35 tuổi"),
    ("AMOUNT", "Số dư tài khoản của tôi là {value}.", "12.500.000"),
    ("BANKACCOUNT", "Số tài khoản ngân hàng của tôi là {value}.", "1903123456789"),
    ("BIC", "Mã BIC của ngân hàng là {value}.", "BFTVVNVX"),
    ("BITCOINADDRESS", "Địa chỉ ví Bitcoin của tôi là {value}.", "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"),
    ("BUILDINGNUMBER", "Số nhà của tôi là {value}.", "123"),
    ("CITY", "Địa chỉ: thành phố {value}.", "Hà Nội"),
    ("COUNTY", "Địa chỉ: quận {value}.", "Cầu Giấy"),
    ("CREDITCARD", "Số thẻ tín dụng dùng thử của tôi là {value}.", "4111111111111111"),
    ("CREDITCARDISSUER", "Đơn vị phát hành thẻ của tôi là {value}.", "Visa"),
    ("CURRENCY", "Tài khoản của tôi dùng đơn vị tiền {value}.", "đồng"),
    ("CURRENCYCODE", "Mã tiền tệ trong tài khoản của tôi là {value}.", "VND"),
    ("CURRENCYNAME", "Tên tiền tệ của tài khoản là {value}.", "đô la Mỹ"),
    ("CURRENCYSYMBOL", "Ký hiệu tiền tệ trên sao kê của tôi là {value}.", "$"),
    ("CVV", "Mã CVV dùng thử của thẻ là {value}.", "123"),
    ("DATE", "Ngày hẹn riêng của tôi là {value}.", "15/11/2026"),
    ("DATEOFBIRTH", "Tôi sinh ngày {value}.", "12/03/1990"),
    ("EMAIL", "Email của tôi là {value}.", "an@example.test"),
    ("ETHEREUMADDRESS", "Ví Ethereum của tôi là {value}.", "0x1234567890abcdef1234567890abcdef12345678"),
    ("EYECOLOR", "Màu mắt của tôi là {value}.", "nâu"),
    ("FIRSTNAME", "Tên gọi của tôi là {value}.", "An"),
    ("GENDER", "Giới tính tôi khai là {value}.", "nam"),
    ("GPSCOORDINATES", "Tọa độ GPS nhà tôi là {value}.", "21.0285, 105.8542"),
    ("HEIGHT", "Chiều cao của tôi là {value}.", "175 cm"),
    ("IBAN", "IBAN dùng thử của tôi là {value}.", "GB82WEST12345698765432"),
    ("IMEI", "IMEI dùng thử của điện thoại là {value}.", "490154203237518"),
    ("IPADDRESS", "Địa chỉ IP nội bộ của tôi là {value}.", "192.168.1.10"),
    ("JOBDEPARTMENT", "Phòng ban của tôi là {value}.", "Nhân sự"),
    ("JOBTITLE", "Chức danh của tôi là {value}.", "Trưởng phòng kinh doanh"),
    ("LASTNAME", "Họ của tôi là {value}.", "Nguyễn"),
    ("LITECOINADDRESS", "Địa chỉ ví Litecoin của tôi là {value}.", "LZMFJP6pCCfngDEcUhkX9vvMrFjS7MZVkX"),
    ("MACADDRESS", "Địa chỉ MAC của thiết bị là {value}.", "00:1A:2B:3C:4D:5E"),
    ("MASKEDNUMBER", "Số thẻ đã che một phần của tôi là {value}.", "**** **** **** 1234"),
    ("MIDDLENAME", "Tên đệm của tôi là {value}.", "Văn"),
    ("OCCUPATION", "Nghề nghiệp của tôi là {value}.", "kỹ sư phần mềm"),
    ("ORDINALDIRECTION", "Nhà tôi nằm ở phía {value} của khu phố.", "Đông Bắc"),
    ("ORGANIZATION", "Tôi đang làm việc tại {value}.", "Công ty Minh Họa ABC"),
    ("PASSWORD", "Mật khẩu dùng thử của tôi là {value}.", "DemoSecret_2026!"),
    ("PHONE", "Số điện thoại của tôi là {value}.", "0912345678"),
    ("PIN", "Mã PIN dùng thử của tôi là {value}.", "7391"),
    ("PREFIX", "Danh xưng trong hồ sơ của tôi là {value}.", "Ông"),
    ("SECONDARYADDRESS", "Địa chỉ bổ sung của tôi là {value}.", "căn hộ 1203, tầng 12"),
    ("SEX", "Giới tính sinh học trong hồ sơ của tôi là {value}.", "nữ"),
    ("SSN", "Số an sinh xã hội dùng thử của tôi là {value}.", "123-45-6789"),
    ("STATE", "Địa chỉ: tỉnh {value}.", "Bắc Ninh"),
    ("STREET", "Địa chỉ: đường {value}.", "Nguyễn Trãi"),
    ("TIME", "Giờ hẹn riêng của tôi là {value}.", "14:30"),
    ("URL", "Trang hồ sơ cá nhân của tôi là {value}.", "https://example.test/users/an"),
    ("USERAGENT", "User-Agent của thiết bị tôi là {value}.", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"),
    ("USERNAME", "Tên đăng nhập của tôi là {value}.", "an_demo2026"),
    ("VIN", "Số VIN dùng thử của xe tôi là {value}.", "1HGCM82633A004352"),
    ("VRM", "Biển số xe minh họa của tôi là {value}.", "30A-123.45"),
    ("ZIPCODE", "Địa chỉ: mã bưu chính {value}.", "100000"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new dataset path")
    assert len(EXAMPLES) == len({label for label, _, _ in EXAMPLES}) == 54
    rows = []
    for i, (label, template, value) in enumerate(EXAMPLES, 1):
        text = template.format(value=value)
        start = text.index(value)
        rows.append({"id": f"bigmed54-{i:02d}", "group": f"bigmed54-{i:02d}",
                     "split": "test", "domain": "synthetic_label_smoke", "reviewed": False,
                     "source_label": label, "text": text,
                     "entities": [{"start": start, "end": start+len(value), "kind": LABELS[label]}],
                     "protected": []})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in rows), encoding="utf-8")
    print(f"Wrote {len(rows)} synthetic smoke samples; not an independent holdout.")


if __name__ == "__main__":
    main()
