"""Content analysis: panjang konten, struktur heading, gambar, dan alt text."""

from __future__ import annotations

import re

import pandas as pd

from .crawler import PageData
from .utils import is_internal

VOWEL_GROUP_RE = re.compile(r"[aiueo]+", re.IGNORECASE)


def readability_score(text: str) -> float:
    """Skor 0-100 (makin tinggi makin mudah dibaca), rumus ala Flesch yang disesuaikan untuk Bahasa Indonesia.
    shortcut: suku kata dihitung dari gugus vokal, bukan kamus resmi; kalibrasi dengan teks nyata sebelum dijadikan keputusan."""
    sentences = [s for s in re.split(r"[.!?]+", text or "") if s.strip()]
    words = re.findall(r"[^\W\d_]+", text or "")
    if not sentences or not words:
        return 0.0
    syllables = sum(max(1, len(VOWEL_GROUP_RE.findall(w))) for w in words)
    score = 206.835 - 1.015 * (len(words) / len(sentences)) - 84.6 * (syllables / len(words))
    return round(max(0.0, min(100.0, score)), 1)


def heading_skips(levels: list[int]) -> int:
    """Jumlah lompatan level heading, mis. H1 langsung ke H3."""
    skips = 0
    prev = None
    for lvl in levels:
        if prev is not None and lvl > prev + 1:
            skips += 1
        prev = lvl
    return skips


def content_metrics(page: PageData, start_url: str) -> dict:
    images = page.images
    missing_alt = sum(1 for img in images if not img.get("alt"))
    internal = sum(1 for l in page.links if is_internal(l["url"], start_url))
    text_ratio = (len(page.text.encode("utf-8")) / page.size_bytes * 100) if page.size_bytes else 0.0
    row = {
        "url": page.final_url,
        "jumlah_kata": page.word_count,
        "paragraf": page.paragraphs,
        "rasio_teks_html_persen": round(text_ratio, 1),
        "gambar": len(images),
        "gambar_tanpa_alt": missing_alt,
        "cakupan_alt_persen": round((len(images) - missing_alt) / len(images) * 100, 1) if images else 100.0,
        "link_internal": internal,
        "link_eksternal": len(page.links) - internal,
        "lompatan_heading": heading_skips(page.heading_levels),
        "skor_keterbacaan": readability_score(page.text),
    }
    for i in range(1, 7):
        row[f"h{i}"] = len(page.headings.get(f"h{i}", []))
    return row


def content_table(pages: list[PageData], start_url: str) -> pd.DataFrame:
    rows = [content_metrics(p, start_url) for p in pages if p.auditable]
    cols = ["url", "jumlah_kata", "paragraf", "rasio_teks_html_persen", "gambar", "gambar_tanpa_alt",
            "cakupan_alt_persen", "link_internal", "link_eksternal", "lompatan_heading", "skor_keterbacaan",
            "h1", "h2", "h3", "h4", "h5", "h6"]
    return pd.DataFrame(rows, columns=cols)


def missing_alt_images(pages: list[PageData]) -> pd.DataFrame:
    rows = [
        {"url_halaman": p.final_url, "src_gambar": img.get("src", "")}
        for p in pages if p.auditable for img in p.images if not img.get("alt")
    ]
    return pd.DataFrame(rows, columns=["url_halaman", "src_gambar"])
