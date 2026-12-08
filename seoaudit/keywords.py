"""Keyword analysis: kata/frasa dominan dan pengecekan target keyword per halaman."""

from __future__ import annotations

import re
from collections import Counter
from urllib.parse import unquote, urlparse

import pandas as pd

from .crawler import PageData

TOKEN_RE = re.compile(r"[^\W\d_]{3,}", re.UNICODE)

STOPWORDS_ID = set("""
yang dan di ke dari ini itu untuk dengan pada adalah dalam tidak akan juga atau ada sebagai oleh karena
bisa dapat kami kita anda saya mereka dia telah sudah belum lebih sangat agar jika maka namun tetapi
serta para hal secara setiap semua banyak satu dua tiga tersebut yaitu yakni bagi hanya masih harus apa
siapa bagaimana kapan mana mengapa kenapa saat ketika sehingga bahwa pun lagi lain seperti antara oleh
dua hingga sampai setelah sebelum selama tanpa melalui terhadap tentang kepada daripada begitu sini
sana situ nya kamu engkau beliau mau ingin perlu boleh tak bukan jadi menjadi membuat dibuat buat
klik baca selengkapnya beranda home menu cari login daftar
""".split())

STOPWORDS_EN = set("""
the and for are but not you all any can has have had with this that from was were will your our they
their them its into about more most other some such than then there these those what when where which
who whom why how also been being did does doing each few here his her him she nor off once only own
same should too very just out over under again further both between through during before after above
below while because until against would could may might must shall upon via per amp http https www com
read more click here home menu search login sign
""".split())

STOPWORDS = STOPWORDS_ID | STOPWORDS_EN


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall((text or "").lower())


def content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in STOPWORDS]


PARTIKEL_AKHIR_ID = ("nya", "lah", "kah", "pun", "ku", "mu")
AWALAN_ID = ("meng", "peng", "men", "mem", "pen", "ber", "ter", "per", "me", "pe", "di", "ke", "se")


def stem_id(word: str) -> str:
    """Stemmer ringan Bahasa Indonesia: buang partikel akhir lalu awalan umum.
    shortcut: aturan sederhana, bukan Sastrawi; bentuk seperti 'mengopi' belum dikenali penuh, upgrade bila hasilnya sering meleset."""
    w = word
    for s in PARTIKEL_AKHIR_ID:
        if w.endswith(s) and len(w) - len(s) >= 4:
            w = w[: -len(s)]
            break
    for p in AWALAN_ID:
        if w.startswith(p) and len(w) - len(p) >= 4:
            w = w[len(p):]
            break
    return w


def top_keywords(pages: list[PageData], n: int = 30, stem: bool = False) -> pd.DataFrame:
    """Kata terbanyak di seluruh situs (tanpa stopword). stem=True menggabungkan bentuk berimbuhan."""
    total = Counter()
    doc_freq = Counter()
    total_words = 0
    for p in pages:
        if not p.auditable:
            continue
        all_tokens = tokenize(p.text)
        total_words += len(all_tokens)
        toks = [t for t in all_tokens if t not in STOPWORDS]
        if stem:
            toks = [stem_id(t) for t in toks]
        total.update(toks)
        doc_freq.update(set(toks))
    rows = [
        {
            "keyword": kw,
            "jumlah": cnt,
            "jumlah_halaman": doc_freq[kw],
            "density_persen": round(cnt / total_words * 100, 2) if total_words else 0.0,
        }
        for kw, cnt in total.most_common(n)
    ]
    return pd.DataFrame(rows, columns=["keyword", "jumlah", "jumlah_halaman", "density_persen"])


def top_phrases(pages: list[PageData], n: int = 20, size: int = 2) -> pd.DataFrame:
    """Frasa (n-gram) terbanyak. Frasa yang diawali/diakhiri stopword dibuang."""
    counter = Counter()
    for p in pages:
        if not p.auditable:
            continue
        toks = tokenize(p.text)
        for i in range(len(toks) - size + 1):
            gram = toks[i:i + size]
            if gram[0] in STOPWORDS or gram[-1] in STOPWORDS:
                continue
            counter[" ".join(gram)] += 1
    rows = [{"frasa": k, "jumlah": v} for k, v in counter.most_common(n) if v > 1]
    return pd.DataFrame(rows, columns=["frasa", "jumlah"])


def page_top_keywords(page: PageData, n: int = 5) -> str:
    return ", ".join(k for k, _ in Counter(content_tokens(page.text)).most_common(n))


def count_phrase(text: str, phrase: str) -> int:
    phrase = " ".join(tokenize(phrase)) if tokenize(phrase) else phrase.lower().strip()
    if not phrase:
        return 0
    normalized = " ".join(tokenize(text))
    return len(re.findall(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", normalized))


def _contains(text: str | None, phrase: str) -> bool:
    return bool(text) and count_phrase(text, phrase) > 0


def parse_targets(raw: str) -> list[str]:
    """'kopi arabika, kopi gayo' -> ['kopi arabika', 'kopi gayo']"""
    seen, out = set(), []
    for part in re.split(r"[,\n;]", raw or ""):
        kw = " ".join(part.lower().split())
        if kw and kw not in seen:
            seen.add(kw)
            out.append(kw)
    return out


def analyze_target(page: PageData, keyword: str) -> dict:
    words = tokenize(page.text)
    total = len(words) or 1
    count = count_phrase(page.text, keyword)
    kw_len = max(1, len(tokenize(keyword)))
    intro = " ".join(words[:100])
    slug = unquote(urlparse(page.final_url).path).replace("-", " ").replace("_", " ").replace("/", " ")
    h1 = " ".join(page.headings.get("h1", []))
    return {
        "url": page.final_url,
        "keyword": keyword,
        "jumlah": count,
        "density_persen": round(count * kw_len / total * 100, 2),
        "di_title": _contains(page.title, keyword),
        "di_meta_description": _contains(page.meta_description, keyword),
        "di_h1": _contains(h1, keyword),
        "di_url": _contains(slug, keyword),
        "di_100_kata_awal": _contains(intro, keyword),
    }


def target_keyword_table(pages: list[PageData], targets: list[str]) -> pd.DataFrame:
    rows = [analyze_target(p, kw) for p in pages if p.auditable for kw in targets]
    cols = ["url", "keyword", "jumlah", "density_persen", "di_title", "di_meta_description",
            "di_h1", "di_url", "di_100_kata_awal"]
    return pd.DataFrame(rows, columns=cols)


def keyword_cannibalization(pages: list[PageData], targets: list[str]) -> pd.DataFrame:
    """Target keyword yang focus keyword-nya ada di lebih dari satu halaman (halaman saling memperebutkan)."""
    by_kw: dict[str, list[str]] = {}
    for p in pages:
        if not p.auditable:
            continue
        best = focus_keyword(p, targets)
        if best:
            by_kw.setdefault(best["keyword"], []).append(p.final_url)
    rows = [{"keyword": kw, "jumlah_halaman": len(urls), "halaman": " | ".join(urls)}
            for kw, urls in by_kw.items() if len(urls) > 1]
    return pd.DataFrame(rows, columns=["keyword", "jumlah_halaman", "halaman"])


def focus_keyword(page: PageData, targets: list[str]) -> dict | None:
    """Target keyword yang paling sering muncul di halaman (None jika tidak ada yang muncul)."""
    best = None
    for kw in targets:
        info = analyze_target(page, kw)
        if info["jumlah"] > 0 and (best is None or info["jumlah"] > best["jumlah"]):
            best = info
    return best
