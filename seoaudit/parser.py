"""Mengurai HTML menjadi data yang dibutuhkan audit SEO."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .utils import normalize_url

WORD_RE = re.compile(r"[^\W\d_]+(?:[-'][^\W\d_]+)*", re.UNICODE)
HEADING_RE = re.compile(r"^h[1-6]$")


def count_words(text: str) -> int:
    return len(WORD_RE.findall(text or ""))


def _meta_content(soup: BeautifulSoup, *, name: str | None = None, prop: str | None = None) -> str | None:
    if name:
        tag = soup.find("meta", attrs={"name": re.compile(f"^{re.escape(name)}$", re.I)})
    else:
        tag = soup.find("meta", attrs={"property": re.compile(f"^{re.escape(prop)}$", re.I)})
    if tag is None:
        return None
    content = tag.get("content")
    return content.strip() if content is not None else ""


def parse_page(html: str, page_url: str) -> dict:
    """Ambil elemen SEO dari satu halaman HTML."""
    soup = BeautifulSoup(html, "lxml")

    base_tag = soup.find("base", href=True)
    base_url = normalize_url(base_tag["href"], page_url) if base_tag else None
    base_url = base_url or page_url

    title_tag = soup.find("title")
    title = title_tag.get_text(" ", strip=True) if title_tag else None

    canonical = None
    for link in soup.find_all("link", href=True):
        rel = [r.lower() for r in (link.get("rel") or [])]
        if "canonical" in rel:
            canonical = normalize_url(link["href"], base_url)
            break

    html_tag = soup.find("html")
    lang = (html_tag.get("lang") or "").strip() if html_tag else ""

    headings = {f"h{i}": [h.get_text(" ", strip=True) for h in soup.find_all(f"h{i}")] for i in range(1, 7)}
    heading_levels = [int(t.name[1]) for t in soup.find_all(HEADING_RE)]

    images = []
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or ""
        alt = img.get("alt")
        images.append({
            "src": normalize_url(src, base_url) or src,
            "alt": alt.strip() if alt is not None else None,
        })

    links = []
    for a in soup.find_all("a", href=True):
        target = normalize_url(a["href"], base_url)
        if not target:
            continue
        rel = [r.lower() for r in (a.get("rel") or [])]
        links.append({
            "url": target,
            "anchor": a.get_text(" ", strip=True)[:200],
            "nofollow": "nofollow" in rel,
        })

    has_structured_data = bool(
        soup.find("script", attrs={"type": re.compile("ld\\+json", re.I)})
        or soup.find(attrs={"itemtype": True})
    )
    hreflang_count = len([l for l in soup.find_all("link", hreflang=True)])

    # Teks yang terlihat: buang elemen yang bukan konten.
    for tag in soup(["script", "style", "noscript", "template", "svg", "iframe"]):
        tag.decompose()
    body = soup.body or soup
    text = re.sub(r"\s+", " ", body.get_text(" ", strip=True)).strip()
    paragraphs = len([p for p in body.find_all("p") if p.get_text(strip=True)])

    return {
        "title": title,
        "meta_description": _meta_content(soup, name="description"),
        "meta_robots": _meta_content(soup, name="robots"),
        "viewport": _meta_content(soup, name="viewport") is not None,
        "canonical": canonical,
        "lang": lang,
        "headings": headings,
        "heading_levels": heading_levels,
        "og_title": _meta_content(soup, prop="og:title"),
        "og_description": _meta_content(soup, prop="og:description"),
        "has_structured_data": has_structured_data,
        "hreflang_count": hreflang_count,
        "images": images,
        "links": links,
        "text": text,
        "word_count": count_words(text),
        "paragraphs": paragraphs,
    }
