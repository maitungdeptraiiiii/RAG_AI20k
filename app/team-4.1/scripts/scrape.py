"""CLI chung: python -m scripts.scrape {locators,vinfastvn} [options]."""

import argparse

from scripts.scape import locators, vinfastvn


def main(argv: list[str] | None = None) -> int:
    scrapers = {"locators": locators.main, "vinfastvn": vinfastvn.main}
    parser = argparse.ArgumentParser(
        description="Thu thập dữ liệu theo nhóm: locators (địa điểm), vinfastvn (trang xe).",
        epilog="Xem tùy chọn từng nhóm: python -m scripts.scrape GROUP --help",
    )
    parser.add_argument("group", choices=scrapers, help="Nhóm dữ liệu cần thu thập")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="Tùy chọn của scraper tương ứng")
    args = parser.parse_args(argv)
    return scrapers[args.group](args.args)


if __name__ == "__main__":
    raise SystemExit(main())
