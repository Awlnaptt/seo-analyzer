"""Jalankan audit SEO dari terminal (tanpa dashboard).

Contoh:
    python cli.py https://contoh.com --max-pages 30 --keywords "kopi arabika, kopi gayo" --out hasil
"""

import argparse
import sys

from seoaudit.analysis import run_audit
from seoaudit.crawler import CrawlConfig
from seoaudit.keywords import parse_targets
from seoaudit.report import save_all


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Audit SEO sebuah website")
    ap.add_argument("url")
    ap.add_argument("--max-pages", type=int, default=50)
    ap.add_argument("--max-depth", type=int, default=3)
    ap.add_argument("--delay", type=float, default=0.2)
    ap.add_argument("--keywords", default="", help="target keyword, pisahkan dengan koma")
    ap.add_argument("--no-external", action="store_true", help="jangan cek tautan eksternal")
    ap.add_argument("--ignore-robots", action="store_true")
    ap.add_argument("--out", default="hasil_audit")
    args = ap.parse_args(argv)

    cfg = CrawlConfig(start_url=args.url, max_pages=args.max_pages, max_depth=args.max_depth,
                      delay=args.delay, respect_robots=not args.ignore_robots)

    def progress(stage, frac, note):
        print(f"\r[{stage:<12}] {frac * 100:5.1f}% {note[:60]:<60}", end="", file=sys.stderr)

    result = run_audit(cfg, parse_targets(args.keywords), check_external=not args.no_external, progress=progress)
    print(file=sys.stderr)
    s = result.summary
    print(f"Skor SEO: {s['skor_situs']} ({s['grade']}) | halaman: {s['halaman_dicrawl']} | "
          f"isu: {s['jumlah_isu']} (error {s['error']}, warning {s['warning']}, notice {s['notice']}) | "
          f"tautan rusak: {s['tautan_rusak']}")
    for path in save_all(result, args.out):
        print("ditulis:", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
