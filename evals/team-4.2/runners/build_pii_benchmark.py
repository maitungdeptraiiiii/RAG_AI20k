"""Build synthetic challenge data, NOT an expert-reviewed production holdout."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re

MARKER = re.compile(r"\{([a-z_]+)\|([^{}]+)\}")


def annotated(template):
    text, entities, cursor = "", [], 0
    for m in MARKER.finditer(template):
        text += template[cursor:m.start()]
        start = len(text)
        text += m[2]
        entities.append({"start": start, "end": len(text), "kind": m[1]})
        cursor = m.end()
    return text+template[cursor:], entities


def build():
    rows = []
    for split, count, names in [("dev", 140, ("Nguyễn Minh An", "Trần Thị Bình")),
                                 ("test", 60, ("Lê Hoàng Nam", "Phạm Ngọc Lan"))]:
        # Names/number seeds differ by split, but sentence patterns are closely
        # related. This fixture is NOT an independent template-disjoint holdout.
        for i in range(count):
            name = names[i % 2]
            seed = i + (500 if split == "test" else 0)
            variants = [
                f"Họ và tên: {{name|{name}}}. CCCD: {{cccd|001190{seed:06d}}}; CMND: {{cmnd|123{seed:06d}}}. ",
                f"Tôi là {{name|{name}}}, căn cước số {{cccd|001190{seed:06d}}}, CMND {{cmnd|123{seed:06d}}}. ",
                f"Người hỏi {{name|{name}}} cung cấp CCCD {{cccd|001190{seed:06d}}} và CMND {{cmnd|123{seed:06d}}}. ",
                f"Bên A là {{name|{name}}}; CCCD: {{cccd|001190{seed:06d}}}; CMND số {{cmnd|123{seed:06d}}}. ",
            ]
            contact = (f"SĐT {{phone|09{seed:08d}}}; email {{email|person{seed}@example.test}}; "
                       f"MST {{mst|010{seed:07d}}}; STK {{bank|1903{seed:09d}}}. ")
            location = (f"Địa chỉ: {{address|{seed+1} đường Hoa Giả Lập}}. "
                        f"Ngày sinh: {{dob|12/03/1990}}; hộ chiếu {{passport|B{seed:07d}}}; "
                        f"mã BHXH {{insurance|79{seed:08d}}}. ")
            # Four intro variants share the same contact/address/date pattern.
            for variant, intro in enumerate(variants):
                if split == "test":
                    intro = "Yêu cầu hỗ trợ: " + intro.replace("Tôi là", "Tôi tên").replace("Bên A là", "Bên B có tên")
                template = intro + contact + location
                text, entities = annotated(template)
                rows.append({"id": f"pii-{split}-{i:03d}-{variant}", "split": split,
                             "group": f"synthetic-{split}-{variant}", "domain": "private_contract" if variant == 3 else "private_query",
                             "reviewed": False, "text": text, "entities": entities, "protected": []})
        for i in range(count):
            text = (f"Điều {i+1} khoản 2 điểm a của Luật số 45/2019/QH14. "
                    "Có hiệu lực từ ngày 01/07/2026; mức phạt 84.000.000 đồng. "
                    "Ủy ban nhân dân thành phố Hà Nội thực hiện quy định.")
            if split == "test":
                text = text.replace("Có hiệu lực từ ngày", "Thời điểm áp dụng là").replace("thực hiện quy định", "tổ chức thi hành")
            rows.append({"id": f"negative-{split}-{i:03d}", "split": split,
                         "group": f"negative-{split}", "domain": "public_legal", "reviewed": False,
                         "text": text, "entities": [], "protected": [[0, len(text)]]})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    rows = build()
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in rows), encoding="utf-8")
    print(f"Wrote {len(rows)} synthetic, unreviewed samples")


if __name__ == "__main__":
    main()
