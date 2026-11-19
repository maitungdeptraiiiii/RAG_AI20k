"""Varied, synthetic challenge cases; labels still require independent review."""
import argparse
import json
from pathlib import Path

from build_pii_benchmark import annotated

CASES = [
    "Tôi tên {name|Nguyễn Văn An} và cần tư vấn về nghỉ việc.",
    "{name|Trần Thị Bình} vừa chấm dứt hợp đồng lao động.",
    "Tôi là {name|nguyễn văn an}, đang làm việc ở công ty.",
    "ten toi la {name|nguyen van an}, toi muon hoi ve thu viec.",
    "Employee {name|John Smith} needs help with a contract.",
    "Người lao động\n{name|Lê Hoàng Nam}\nđề nghị thanh toán tiền lương.",
    "Tôi đang sống tại {address|25 Nguyễn Trãi, phường Thanh Xuân}.",
    "Địa chỉ thường trú: {address|12 đường Hoa Giả Lập, thành phố Hà Nội}.",
    "Liên hệ qua email {email|an.nguyen@example.test}.",
    "Số của tôi là {phone|0912 345 678}.",
    "Gọi {phone|+84 912 345 678} để trao đổi.",
    "CCCD số {cccd|001 190 000 001} cấp năm 2020.",
    "CCCD: {cccd|001190000001}.",
    "CMND: {cmnd|123456789}.",
    "Tài khoản ngân hàng: {bank|1903 1234 5678}.",
    "Mã số thuế {mst|0101234567-001}.",
    "Tôi sinh ngày {dob|12/03/1990}.",
    "Ngày sinh: {dob|1990-03-12}.",
    "Hộ chiếu số {passport|B0123456}.",
    "Số bảo hiểm xã hội {insurance|7900000001}.",
    "Điều 123 khoản 2 điểm a của Luật 45/2019/QH14.",
    "Luật này có hiệu lực từ ngày 01/07/2026.",
    "Mức phạt từ 5.000.000 đến 10.000.000 đồng.",
    "Ủy ban nhân dân thành phố Hà Nội tổ chức thi hành.",
    "Người lao động ở Hà Nội hưởng mức lương tối thiểu vùng nào?",
    "Hợp đồng ký ngày 01/01/2023, hết hạn ngày 31/12/2025.",
    "Quyết định 0912/QĐ-UBND quy định thủ tục hành chính.",
    "Quyền của người lao động được quy định tại Điều 5.",
]


def build():
    rows = []
    for i, case in enumerate(CASES):
        text, entities = annotated(case)
        rows.append({"id": f"challenge-{i+1:02d}", "group": f"challenge-{i+1:02d}",
                     "split": "test", "domain": "private_query" if entities else "public_legal",
                     "reviewed": False, "text": text, "entities": entities,
                     "protected": [] if entities else [[0, len(text)]]})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in build()), encoding="utf-8")
    print(f"Wrote {len(CASES)} UTF-8 challenge samples")
