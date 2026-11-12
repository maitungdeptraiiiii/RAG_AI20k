"""Tạo 15 bộ tài liệu cài lỗi từ dữ liệu thật trên máy (data/team-4.1), ghi vào fixtures/.

Không gọi mạng, không ghi DB. fixtures/ không commit: chứa trích đoạn tài liệu VinFast.
Mỗi bộ là một thư mục giả lập layout data/team-4.1 (raw/, processed/) và một hay nhiều
manifest chạy tuần tự (manifest-1.yaml, manifest-2.yaml…). Nhãn lỗi nằm ở labels.jsonl.

Chạy từ app/team-4.1:
    python ../../evals/team-4.1/w02-quality/build_fixtures.py
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sys
from pathlib import Path

import pymupdf
import yaml

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "data" / "team-4.1"
OUT = HERE / "fixtures"
PRESIDENT = DATA / "raw/manuals/pdf/president-2020-f51c35b5.pdf"
HTML_DIR = DATA / "processed/manuals/html"
POLICY_MD = DATA / "raw/vinfast-warranty-policy-vi.md"
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
RETRIEVED = "2026-11-12T00:00:00+07:00"
URI = "https://vinfastauto.com/vn_vi/fixture"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pdf_pages(target: Path, pages: list[int]) -> Path:
    """Cắt các trang (đánh số từ 1) của HDSD President thành một PDF mới."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(PRESIDENT) as src, pymupdf.open() as out:
        for page in pages:
            out.insert_pdf(src, from_page=page - 1, to_page=page - 1)
        out.save(target, garbage=3, deflate=True)
    return target


def entry(doc_id: str, fmt: str, doc_type: str, checksum: str | None, **extra) -> dict:
    return {
        "doc_id": doc_id,
        "title": doc_id,
        "source_uri": URI,
        "format": fmt,
        "doc_type": doc_type,
        "language": "vi",
        "checksum_sha256": checksum,
        "retrieved_at": RETRIEVED,
        **extra,
    }


def write(fid: str, *manifests: list[dict]) -> None:
    for i, sources in enumerate(manifests, start=1):
        path = OUT / fid / f"manifest-{i}.yaml"
        path.write_text(yaml.safe_dump({"sources": sources}, allow_unicode=True), encoding="utf-8")


def raw(fid: str) -> Path:
    return OUT / fid / "raw"


def manual_pdf(fid: str, doc_id: str) -> Path:
    return raw(fid) / "manuals/pdf" / f"{doc_id}.pdf"


def manual_html(fid: str, doc_id: str) -> Path:
    return OUT / fid / "processed/manuals/html" / f"{doc_id}.html"


def link_images(fid: str, source_id: str, doc_id: str) -> None:
    """Ảnh hình HTML nằm ở <doc_id>/images cạnh file HTML; dùng symlink, không copy."""
    target = OUT / fid / "processed/manuals/html" / doc_id / "images"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.symlink_to(HTML_DIR / source_id / "images")


PRES = {"model": "President", "model_year": 2020}


def q01() -> None:  # Sửa file sau khi tải: thêm byte vào cuối
    path = pdf_pages(manual_pdf("q01", "fx-q01"), [137, 138, 139])
    checksum = sha(path)
    path.write_bytes(path.read_bytes() + b"\n%tampered\n")
    write("q01", [entry("fx-q01", "pdf", "manual", checksum, **PRES)])


def q02() -> None:  # Manifest trỏ tới file không có
    (raw("q02")).mkdir(parents=True, exist_ok=True)
    write("q02", [entry("fx-q02", "pdf", "manual", "0" * 64, **PRES)])


def q03() -> None:  # Cùng file khai hai lần trong một manifest
    a = pdf_pages(manual_pdf("q03", "fx-q03-a"), [137, 138])
    shutil.copy(a, manual_pdf("q03", "fx-q03-b"))
    write(
        "q03",
        [
            entry("fx-q03-a", "pdf", "manual", sha(a), **PRES),
            entry("fx-q03-b", "pdf", "manual", sha(a), **PRES),
        ],
    )


def q04() -> None:  # Cùng file, nạp lại dưới doc_id khác (hai lần chạy)
    a = pdf_pages(manual_pdf("q04", "fx-q04-a"), [140, 141])
    shutil.copy(a, manual_pdf("q04", "fx-q04-b"))
    write(
        "q04",
        [entry("fx-q04-a", "pdf", "manual", sha(a), **PRES)],
        [entry("fx-q04-b", "pdf", "manual", sha(a), **PRES)],
    )


def q05() -> None:  # Cùng file, lần sau khai sai model
    a = pdf_pages(manual_pdf("q05", "fx-q05"), [142, 143])
    write(
        "q05",
        [entry("fx-q05", "pdf", "manual", sha(a), **PRES)],
        [entry("fx-q05", "pdf", "manual", sha(a), model="VF 7", model_year=2020)],
    )


def q06() -> None:  # PDF scan: trang chỉ còn ảnh, không có lớp chữ
    target = manual_pdf("q06", "fx-q06")
    target.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(PRESIDENT) as src, pymupdf.open() as out:
        for number in (137, 138, 139):
            page = src[number - 1]
            pix = page.get_pixmap(dpi=110)
            new = out.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, pixmap=pix)
        out.save(target, garbage=3, deflate=True)
    write("q06", [entry("fx-q06", "pdf", "manual", sha(target), **PRES)])


def q07() -> None:  # Không có lỗi: bìa, lời nói đầu, mục lục (ít chữ nhưng hợp lệ)
    a = pdf_pages(manual_pdf("q07", "fx-q07"), [1, 2, 3])
    write("q07", [entry("fx-q07", "pdf", "manual", sha(a), **PRES)])


def q08() -> None:  # Markdown lẫn ký tự NUL
    text = POLICY_MD.read_text(encoding="utf-8")[:4000]
    text = text.replace("bảo hành", "bảo\x00 hành", 3)
    path = raw("q08") / "fx-q08.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    write("q08", [entry("fx-q08", "markdown", "warranty_policy", sha(path))])


def q09() -> None:  # Markdown chỉ còn khoảng trắng
    path = raw("q09") / "fx-q09.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("   \n\n\t\n", encoding="utf-8")
    write("q09", [entry("fx-q09", "markdown", "warranty_policy", sha(path))])


def _swap_first_legend_rows(html: str) -> tuple[str, str]:
    """Đổi chỗ hai dòng đầu của bảng chú giải đứng sau hình đầu tiên có chú giải ≥2 dòng."""
    for match in re.finditer(r'<p class="Image">', html):
        table = html.find("<table", match.end())
        next_image = html.find('<p class="Image">', match.end())
        if table < 0 or (0 <= next_image < table):
            continue
        end = html.find("</table>", table)
        rows = [m.span() for m in re.finditer(r"<tr\b.*?</tr>", html[table:end], re.S)]
        if len(rows) < 2 or "<img" not in html[table + rows[0][0] : table + rows[0][1]]:
            continue
        (a0, a1), (b0, b1) = rows[0], rows[1]
        first, second = html[table + a0 : table + a1], html[table + b0 : table + b1]
        body = html[table:end]
        swapped = body[:a0] + second + body[a1:b0] + first + body[b1:]
        article = html.rfind("<article", 0, match.start())
        section = re.search(r'data-id="(\d+)"', html[article : article + 200])[1]
        return html[:table] + swapped + html[end:], f"om-{section}"
    raise SystemExit("Không tìm thấy hình có bảng chú giải ≥2 dòng")


def q10() -> None:  # Bảng chú giải hình HTML bị đảo dòng
    source_id = "vinfast-vf6-2026-manual-vi"
    html, section = _swap_first_legend_rows((HTML_DIR / f"{source_id}.html").read_text("utf-8"))
    path = manual_html("q10", "fx-q10")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    link_images("q10", source_id, "fx-q10")
    (OUT / "q10" / "swapped_section.txt").write_text(section)
    write("q10", [entry("fx-q10", "html", "manual", sha(path), model="VF 6", model_year=2026)])


def q11() -> None:  # HDSD EB 10: hình trang 38 có nhãn 1–8, chú giải ở trang 39 bị xóa
    target = raw("q11") / "manuals/pdf/fx-q11.pdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(DATA / "raw/manuals/pdf/eb-10-2021-423fe099.pdf") as src, pymupdf.open() as pdf:
        pdf.insert_pdf(src, from_page=37, to_page=38)
        page = pdf[1]
        hits = 0
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                text = "".join(span["text"] for span in line["spans"]).strip()
                if re.match(r"^\d{1,2}\.\s+\S", text):  # Dòng chú giải "N. nội dung"
                    page.add_redact_annot(pymupdf.Rect(line["bbox"]))
                    hits += 1
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
        pdf.save(target, garbage=3, deflate=True)
    if hits < 5:
        raise SystemExit(f"q11: chỉ tìm thấy {hits} dòng chú giải")
    write("q11", [entry("fx-q11", "pdf", "manual", sha(target), model="EB 10", model_year=2021)])


Q12_LINE = "Lực siết đai ốc bánh xe: 140 N.m"


def q12() -> None:  # Số liệu thật in sát mép dưới, lặp trên 3 trang
    target = pdf_pages(manual_pdf("q12", "fx-q12"), [150, 151, 152, 153])
    with pymupdf.open(target) as pdf:
        for page in list(pdf)[:3]:
            page.insert_text(
                (60, page.rect.height - 14), Q12_LINE, fontsize=8, fontfile=str(FONT), fontname="dv"
            )
        data = pdf.tobytes(garbage=3, deflate=True)
    target.write_bytes(data)
    write("q12", [entry("fx-q12", "pdf", "manual", sha(target), **PRES)])


def q13() -> None:  # HDSD VF 3 khai nhầm là VF 5
    source_id = "vinfast-vf3-2026-manual-vi"
    path = manual_html("q13", "fx-q13")
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(HTML_DIR / f"{source_id}.html", path)
    link_images("q13", source_id, "fx-q13")
    write("q13", [entry("fx-q13", "html", "manual", sha(path), model="VF 5", model_year=2026)])


def q14() -> None:  # Hai file gần trùng: cùng nội dung, lưu lại nên khác byte
    a = pdf_pages(manual_pdf("q14", "fx-q14-a"), [144, 145])
    b = manual_pdf("q14", "fx-q14-b")
    with pymupdf.open(a) as pdf:
        pdf.set_metadata({**pdf.metadata, "producer": "re-saved copy"})
        pdf.save(b, garbage=4, deflate=True, clean=True)
    write(
        "q14",
        [
            entry("fx-q14-a", "pdf", "manual", sha(a), **PRES),
            entry("fx-q14-b", "pdf", "manual", sha(b), **PRES),
        ],
    )


def q15() -> None:  # Hai nguồn cùng xe ghi số liệu khác nhau
    root = raw("q15")
    root.mkdir(parents=True, exist_ok=True)
    body = "# Bảo hành pin VF 6\n\nPin cao áp của VF 6 được bảo hành {} năm hoặc 200.000 km.\n"
    (root / "fx-q15-a.md").write_text(body.format(10), encoding="utf-8")
    (root / "fx-q15-b.md").write_text(body.format(8), encoding="utf-8")
    vf6 = {"model": "VF 6", "model_year": 2026}
    write(
        "q15",
        [
            entry("fx-q15-a", "markdown", "warranty_policy", sha(root / "fx-q15-a.md"), **vf6),
            entry("fx-q15-b", "markdown", "warranty_policy", sha(root / "fx-q15-b.md"), **vf6),
        ],
    )


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    builders = [q01, q02, q03, q04, q05, q06, q07, q08, q09, q10, q11, q12, q13, q14, q15]
    for build in builders:
        (OUT / build.__name__).mkdir(parents=True, exist_ok=True)
        build()
        print("built", build.__name__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
