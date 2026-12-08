"""Fungsi bantu untuk normalisasi dan klasifikasi URL."""

from __future__ import annotations

from urllib.parse import urldefrag, urljoin, urlparse, urlunparse

SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "data:", "ftp:", "sms:", "whatsapp:", "file:")

# Ekstensi yang tidak perlu di-crawl sebagai halaman HTML (tetap dicek di broken link checker).
NON_HTML_EXTENSIONS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".bmp", ".avif",
    ".zip", ".rar", ".7z", ".gz", ".tar", ".mp4", ".mp3", ".avi", ".mov", ".webm", ".wav",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".csv", ".css", ".js", ".xml",
    ".json", ".txt", ".woff", ".woff2", ".ttf", ".eot", ".exe", ".apk", ".dmg",
}


def normalize_url(url: str, base: str | None = None) -> str | None:
    """Ubah URL menjadi bentuk absolut yang seragam.

    - relatif -> absolut (berdasarkan ``base``)
    - fragment (#...) dibuang
    - scheme dan host huruf kecil, port default dibuang
    - path kosong menjadi "/"
    Mengembalikan None untuk URL non-HTTP (mailto, tel, javascript, dll.) atau yang rusak.
    """
    if url is None:
        return None
    url = url.strip()
    if not url or url.lower().startswith(SKIP_SCHEMES):
        return None
    if base:
        url = urljoin(base, url)
    url, _ = urldefrag(url)
    try:
        p = urlparse(url)
        port = p.port
    except ValueError:
        return None
    scheme = p.scheme.lower()
    if scheme not in ("http", "https") or not p.hostname:
        return None
    netloc = p.hostname.lower()
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{netloc}:{port}"
    path = p.path or "/"
    return urlunparse((scheme, netloc, path, "", p.query, ""))


def host_of(url: str) -> str:
    """Host tanpa awalan www., huruf kecil."""
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def site_key(url: str) -> str:
    """Host + port, dipakai untuk menentukan apakah dua URL berada di situs yang sama."""
    p = urlparse(url)
    host = host_of(url)
    return f"{host}:{p.port}" if p.port else host


def is_internal(url: str, root_url: str, include_subdomains: bool = False) -> bool:
    a, b = site_key(url), site_key(root_url)
    if a == b:
        return True
    if include_subdomains:
        return a.endswith("." + b)
    return False


def looks_like_html(url: str) -> bool:
    """True jika URL kemungkinan berupa halaman (bukan file statis/unduhan)."""
    path = urlparse(url).path.lower()
    last = path.rsplit("/", 1)[-1]
    if "." not in last:
        return True
    ext = "." + last.rsplit(".", 1)[-1]
    return ext not in NON_HTML_EXTENSIONS
