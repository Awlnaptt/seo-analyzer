"""Technical SEO audit + SEO score berbasis aturan berbobot.

Setiap aturan punya kategori, tingkat (error/warning/notice) dan bobot.
Skor halaman = bobot aturan yang LULUS / bobot aturan yang BERLAKU x 100.
Ambang batas (mis. panjang title 30-60 karakter) adalah pedoman umum praktisi SEO,
bukan aturan resmi Google, dan bisa diubah di daftar RULES di bawah.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlparse

import pandas as pd

from .content import heading_skips
from .crawler import CrawlResult, PageData
from .keywords import focus_keyword
from .links import LinkCheck
from .utils import is_internal

# Ambang batas yang dipakai aturan
TITLE_MIN, TITLE_MAX = 30, 60
META_MIN, META_MAX = 70, 160
THIN_CONTENT_WORDS = 300
SLOW_RESPONSE_MS = 1500
LARGE_PAGE_BYTES = 1_000_000
URL_MAX_LEN = 115
LOW_TEXT_RATIO = 10.0
KW_STUFFING_DENSITY = 3.0


@dataclass(frozen=True)
class Rule:
    code: str
    category: str      # Teknis / Konten / Tautan / Keyword
    severity: str      # error / warning / notice
    weight: int
    title: str


RULE_LIST = [
    # Teknis
    Rule("HTTP_ERROR", "Teknis", "error", 10, "Halaman mengembalikan status error (4xx/5xx) atau gagal diakses"),
    Rule("REDIRECT", "Teknis", "notice", 2, "URL dialihkan (redirect) sebelum sampai ke halaman"),
    Rule("NOT_HTTPS", "Teknis", "warning", 4, "Halaman tidak memakai HTTPS"),
    Rule("TITLE_MISSING", "Teknis", "error", 8, "Tag <title> tidak ada atau kosong"),
    Rule("TITLE_LENGTH", "Teknis", "warning", 3, f"Panjang title di luar {TITLE_MIN}-{TITLE_MAX} karakter"),
    Rule("TITLE_DUPLICATE", "Teknis", "warning", 3, "Title sama dengan halaman lain"),
    Rule("META_DESC_MISSING", "Teknis", "warning", 5, "Meta description tidak ada atau kosong"),
    Rule("META_DESC_LENGTH", "Teknis", "notice", 2, f"Panjang meta description di luar {META_MIN}-{META_MAX} karakter"),
    Rule("META_DESC_DUPLICATE", "Teknis", "notice", 2, "Meta description sama dengan halaman lain"),
    Rule("H1_MISSING", "Teknis", "error", 6, "Halaman tidak punya H1"),
    Rule("H1_MULTIPLE", "Teknis", "warning", 2, "Halaman punya lebih dari satu H1"),
    Rule("CANONICAL_MISSING", "Teknis", "notice", 2, "Tag canonical tidak ada"),
    Rule("CANONICAL_OTHER", "Teknis", "notice", 1, "Canonical menunjuk ke URL lain"),
    Rule("NOINDEX", "Teknis", "warning", 3, "Meta robots berisi noindex (halaman tidak akan diindeks)"),
    Rule("LANG_MISSING", "Teknis", "notice", 1, "Atribut lang pada <html> tidak ada"),
    Rule("VIEWPORT_MISSING", "Teknis", "warning", 3, "Meta viewport tidak ada (tidak mobile-friendly)"),
    Rule("SLOW_RESPONSE", "Teknis", "warning", 3, f"Waktu respons server > {SLOW_RESPONSE_MS} ms"),
    Rule("LARGE_PAGE", "Teknis", "notice", 1, "Ukuran HTML > 1 MB"),
    Rule("URL_FORMAT", "Teknis", "notice", 1, f"URL terlalu panjang (> {URL_MAX_LEN}), berhuruf besar, atau memakai underscore"),
    Rule("OG_MISSING", "Teknis", "notice", 1, "Tag Open Graph (og:title/og:description) tidak lengkap"),
    Rule("STRUCTURED_DATA_MISSING", "Teknis", "notice", 1, "Tidak ada structured data (JSON-LD/microdata)"),
    # Konten
    Rule("THIN_CONTENT", "Konten", "warning", 5, f"Konten tipis (< {THIN_CONTENT_WORDS} kata)"),
    Rule("IMG_ALT_MISSING", "Konten", "warning", 4, "Ada gambar tanpa alt text"),
    Rule("HEADING_SKIP", "Konten", "notice", 1, "Struktur heading melompat (mis. H1 langsung ke H3)"),
    Rule("LOW_TEXT_RATIO", "Konten", "notice", 1, f"Rasio teks terhadap HTML < {LOW_TEXT_RATIO:.0f}%"),
    # Tautan
    Rule("BROKEN_LINKS", "Tautan", "error", 6, "Halaman memuat tautan rusak (4xx/5xx/gagal)"),
    Rule("NO_INTERNAL_LINKS", "Tautan", "notice", 1, "Halaman tidak punya tautan internal keluar"),
    # Keyword (hanya berlaku jika target keyword diisi dan muncul di halaman)
    Rule("KW_NOT_IN_TITLE", "Keyword", "warning", 3, "Focus keyword tidak ada di title"),
    Rule("KW_NOT_IN_H1", "Keyword", "notice", 2, "Focus keyword tidak ada di H1"),
    Rule("KW_NOT_IN_META", "Keyword", "notice", 2, "Focus keyword tidak ada di meta description"),
    Rule("KW_NOT_IN_INTRO", "Keyword", "notice", 1, "Focus keyword tidak ada di 100 kata pertama"),
    Rule("KW_STUFFING", "Keyword", "warning", 3, f"Density focus keyword > {KW_STUFFING_DENSITY:.0f}% (keyword stuffing)"),
]
RULES = {r.code: r for r in RULE_LIST}

SEVERITY_ORDER = {"error": 0, "warning": 1, "notice": 2}


@dataclass
class Issue:
    url: str
    code: str
    detail: str = ""

    @property
    def rule(self) -> Rule:
        return RULES[self.code]


@dataclass
class PageAudit:
    page: PageData
    applicable: set[str]
    issues: list[Issue]

    @property
    def failed(self) -> set[str]:
        return {i.code for i in self.issues}

    @property
    def score(self) -> float:
        total = sum(RULES[c].weight for c in self.applicable)
        if total == 0:
            return 100.0
        passed = sum(RULES[c].weight for c in self.applicable - self.failed)
        return round(passed / total * 100, 1)


def grade(score: float) -> str:
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 50:
        return "D"
    return "E"


def _norm_text(s: str | None) -> str:
    return " ".join((s or "").lower().split())


def audit_page(
    page: PageData,
    start_url: str,
    *,
    duplicate_titles: set[str],
    duplicate_metas: set[str],
    broken_by_source: dict[str, list[LinkCheck]],
    targets: list[str],
) -> PageAudit:
    url = page.final_url
    issues: list[Issue] = []

    def fail(code: str, detail: str = "") -> None:
        issues.append(Issue(url=url, code=code, detail=detail))

    # Halaman gagal / error / non-HTML: hanya aturan status yang bisa dinilai.
    if not page.ok:
        detail = page.error or f"HTTP {page.status}"
        return PageAudit(page, {"HTTP_ERROR"}, [Issue(page.url, "HTTP_ERROR", detail)])
    applicable = {"REDIRECT"}
    if page.redirect_chain:
        issues.append(Issue(page.url, "REDIRECT", f"{page.url} -> {page.final_url} ({len(page.redirect_chain)} langkah)"))
    if not page.is_html or page.duplicate_of:
        return PageAudit(page, applicable | {"HTTP_ERROR"}, issues)

    applicable |= {c for c, r in RULES.items() if r.category != "Keyword"}

    if urlparse(url).scheme != "https":
        fail("NOT_HTTPS")

    title = (page.title or "").strip()
    if not title:
        fail("TITLE_MISSING")
    else:
        if not (TITLE_MIN <= len(title) <= TITLE_MAX):
            fail("TITLE_LENGTH", f"{len(title)} karakter")
        if _norm_text(title) in duplicate_titles:
            fail("TITLE_DUPLICATE", title)

    meta = (page.meta_description or "").strip()
    if not meta:
        fail("META_DESC_MISSING")
    else:
        if not (META_MIN <= len(meta) <= META_MAX):
            fail("META_DESC_LENGTH", f"{len(meta)} karakter")
        if _norm_text(meta) in duplicate_metas:
            fail("META_DESC_DUPLICATE")

    h1s = [h for h in page.headings.get("h1", []) if h.strip()]
    if not h1s:
        fail("H1_MISSING")
    elif len(h1s) > 1:
        fail("H1_MULTIPLE", f"{len(h1s)} H1")

    if not page.canonical:
        fail("CANONICAL_MISSING")
    elif page.canonical.rstrip("/") != url.rstrip("/"):
        fail("CANONICAL_OTHER", page.canonical)

    if page.meta_robots and "noindex" in page.meta_robots.lower():
        fail("NOINDEX", page.meta_robots)
    if not page.lang:
        fail("LANG_MISSING")
    if not page.viewport:
        fail("VIEWPORT_MISSING")
    if page.response_time_ms > SLOW_RESPONSE_MS:
        fail("SLOW_RESPONSE", f"{page.response_time_ms:.0f} ms")
    if page.size_bytes > LARGE_PAGE_BYTES:
        fail("LARGE_PAGE", f"{page.size_bytes / 1_000_000:.1f} MB")

    path = urlparse(url).path
    if len(url) > URL_MAX_LEN or path != path.lower() or "_" in path:
        fail("URL_FORMAT", url)
    if not (page.og_title and page.og_description):
        fail("OG_MISSING")
    if not page.has_structured_data:
        fail("STRUCTURED_DATA_MISSING")

    # Konten
    if page.word_count < THIN_CONTENT_WORDS:
        fail("THIN_CONTENT", f"{page.word_count} kata")
    missing_alt = sum(1 for img in page.images if not img.get("alt"))
    if missing_alt:
        fail("IMG_ALT_MISSING", f"{missing_alt} dari {len(page.images)} gambar")
    if heading_skips(page.heading_levels):
        fail("HEADING_SKIP", " > ".join(f"H{l}" for l in page.heading_levels[:12]))
    ratio = len(page.text.encode("utf-8")) / page.size_bytes * 100 if page.size_bytes else 100
    if ratio < LOW_TEXT_RATIO:
        fail("LOW_TEXT_RATIO", f"{ratio:.1f}%")

    # Tautan
    broken = broken_by_source.get(url, [])
    if broken:
        fail("BROKEN_LINKS", f"{len(broken)} tautan rusak")
    if not any(is_internal(l["url"], start_url) for l in page.links):
        fail("NO_INTERNAL_LINKS")

    # Keyword
    focus = focus_keyword(page, targets) if targets else None
    if focus:
        applicable |= {c for c, r in RULES.items() if r.category == "Keyword"}
        kw = focus["keyword"]
        if not focus["di_title"]:
            fail("KW_NOT_IN_TITLE", kw)
        if not focus["di_h1"]:
            fail("KW_NOT_IN_H1", kw)
        if not focus["di_meta_description"]:
            fail("KW_NOT_IN_META", kw)
        if not focus["di_100_kata_awal"]:
            fail("KW_NOT_IN_INTRO", kw)
        if focus["density_persen"] > KW_STUFFING_DENSITY:
            fail("KW_STUFFING", f"{kw}: {focus['density_persen']}%")

    return PageAudit(page, applicable, issues)


def _duplicates(values: list[str]) -> set[str]:
    counts: dict[str, int] = defaultdict(int)
    for v in values:
        if v:
            counts[v] += 1
    return {v for v, c in counts.items() if c > 1}


def audit_site(crawl: CrawlResult, link_checks: list[LinkCheck], targets: list[str] | None = None) -> list[PageAudit]:
    targets = targets or []
    auditable = [p for p in crawl.pages if p.auditable]
    dup_titles = _duplicates([_norm_text(p.title) for p in auditable])
    dup_metas = _duplicates([_norm_text(p.meta_description) for p in auditable])
    broken_by_source: dict[str, list[LinkCheck]] = defaultdict(list)
    for lc in link_checks:
        if lc.is_problem:
            broken_by_source[lc.source_url].append(lc)
    return [
        audit_page(p, crawl.start_url, duplicate_titles=dup_titles, duplicate_metas=dup_metas,
                   broken_by_source=broken_by_source, targets=targets)
        for p in crawl.pages
    ]


# ---------------- SEO score ----------------

def site_score(audits: list[PageAudit]) -> float:
    """Rata-rata skor halaman. URL redirect ke halaman yang sudah dianalisis tidak dihitung dua kali."""
    counted = [a for a in audits if a.page.duplicate_of is None]
    if not counted:
        return 0.0
    return round(sum(a.score for a in counted) / len(counted), 1)


def category_scores(audits: list[PageAudit]) -> pd.DataFrame:
    """Skor per kategori: total bobot lulus / total bobot berlaku di semua halaman."""
    totals: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for a in audits:
        for code in a.applicable:
            rule = RULES[code]
            totals[rule.category][1] += rule.weight
            if code not in a.failed:
                totals[rule.category][0] += rule.weight
    rows = [
        {"kategori": cat, "skor": round(passed / total * 100, 1) if total else 100.0}
        for cat, (passed, total) in totals.items()
    ]
    order = ["Teknis", "Konten", "Tautan", "Keyword"]
    df = pd.DataFrame(rows, columns=["kategori", "skor"])
    df["urut"] = df["kategori"].map({c: i for i, c in enumerate(order)})
    return df.sort_values("urut").drop(columns="urut").reset_index(drop=True)


def rules_table(audits: list[PageAudit]) -> pd.DataFrame:
    """Rekap per aturan: berapa halaman berlaku dan berapa yang gagal."""
    rows = []
    for rule in RULE_LIST:
        applicable = sum(1 for a in audits if rule.code in a.applicable)
        failed = sum(1 for a in audits if rule.code in a.failed)
        rows.append({
            "kode": rule.code,
            "aturan": rule.title,
            "kategori": rule.category,
            "tingkat": rule.severity,
            "bobot": rule.weight,
            "halaman_berlaku": applicable,
            "halaman_gagal": failed,
            "lulus_persen": round((applicable - failed) / applicable * 100, 1) if applicable else None,
        })
    return pd.DataFrame(rows)
