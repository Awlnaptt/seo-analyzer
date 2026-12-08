"""Website crawler: menelusuri halaman dalam satu situs secara otomatis (BFS)."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable
from urllib import robotparser
from urllib.parse import urlparse, urlunparse

import requests

from .parser import parse_page
from .utils import is_internal, looks_like_html, normalize_url

DEFAULT_USER_AGENT = "SEOAuditBot/1.0 (+aplikasi analisis SEO edukasi)"


@dataclass
class CrawlConfig:
    start_url: str
    max_pages: int = 50
    max_depth: int = 3
    delay: float = 0.2              # jeda antar request (detik) agar tidak membebani server
    timeout: float = 10.0
    user_agent: str = DEFAULT_USER_AGENT
    respect_robots: bool = True
    include_subdomains: bool = False
    max_html_bytes: int = 5_000_000


@dataclass
class PageData:
    url: str
    final_url: str
    depth: int
    status: int | None = None
    redirect_chain: list[str] = field(default_factory=list)
    content_type: str = ""
    response_time_ms: float = 0.0
    size_bytes: int = 0
    error: str | None = None
    is_html: bool = False
    duplicate_of: str | None = None   # URL ini redirect ke halaman yang sudah dianalisis
    # Hasil parsing (hanya untuk halaman HTML)
    title: str | None = None
    meta_description: str | None = None
    meta_robots: str | None = None
    viewport: bool = False
    canonical: str | None = None
    lang: str = ""
    headings: dict = field(default_factory=dict)
    heading_levels: list[int] = field(default_factory=list)
    og_title: str | None = None
    og_description: str | None = None
    has_structured_data: bool = False
    hreflang_count: int = 0
    images: list[dict] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)
    text: str = ""
    word_count: int = 0
    paragraphs: int = 0

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300 and self.error is None

    @property
    def auditable(self) -> bool:
        """Halaman HTML yang berhasil diambil sehingga elemen SEO-nya bisa diperiksa."""
        return self.ok and self.is_html and self.duplicate_of is None


@dataclass
class CrawlResult:
    start_url: str
    pages: list[PageData]
    robots_blocked: list[str]
    started_at: datetime
    finished_at: datetime

    def page_by_url(self) -> dict[str, PageData]:
        index: dict[str, PageData] = {}
        for p in self.pages:
            index[p.url] = p
            index.setdefault(p.final_url, p)
        return index


class Crawler:
    def __init__(self, config: CrawlConfig, session: requests.Session | None = None):
        self.cfg = config
        start = normalize_url(config.start_url)
        if not start:
            raise ValueError("URL awal tidak valid. Contoh: https://contoh.com")
        self.start_url = start
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": config.user_agent, "Accept": "text/html,*/*;q=0.8"})
        self._robots: robotparser.RobotFileParser | None = None

    # ---------------- robots.txt ----------------
    def _load_robots(self) -> None:
        p = urlparse(self.start_url)
        robots_url = urlunparse((p.scheme, p.netloc, "/robots.txt", "", "", ""))
        rp = robotparser.RobotFileParser()
        try:
            r = self.session.get(robots_url, timeout=self.cfg.timeout)
            if r.status_code >= 400:
                rp.parse([])          # tidak ada robots.txt = semua boleh
            else:
                rp.parse(r.text.splitlines())
        except requests.RequestException:
            rp.parse([])
        self._robots = rp

    def allowed(self, url: str) -> bool:
        if not self.cfg.respect_robots:
            return True
        if self._robots is None:
            self._load_robots()
        return self._robots.can_fetch(self.cfg.user_agent, url)

    # ---------------- fetch satu URL ----------------
    def fetch(self, url: str, depth: int) -> PageData:
        page = PageData(url=url, final_url=url, depth=depth)
        t0 = time.perf_counter()
        try:
            r = self.session.get(url, timeout=self.cfg.timeout, allow_redirects=True)
        except requests.RequestException as exc:
            page.response_time_ms = (time.perf_counter() - t0) * 1000
            page.error = f"{type(exc).__name__}: {exc}"[:300]
            return page
        page.response_time_ms = (time.perf_counter() - t0) * 1000
        page.status = r.status_code
        page.final_url = normalize_url(r.url) or url
        page.redirect_chain = [normalize_url(h.url) or h.url for h in r.history]
        page.content_type = r.headers.get("Content-Type", "")
        page.size_bytes = len(r.content)
        page.is_html = "html" in page.content_type.lower()

        if page.is_html and page.ok and page.size_bytes <= self.cfg.max_html_bytes:
            if r.encoding is None or (r.encoding.lower() == "iso-8859-1" and "charset" not in page.content_type.lower()):
                r.encoding = r.apparent_encoding
            parsed = parse_page(r.text, page.final_url)
            for key, value in parsed.items():
                setattr(page, key, value)
        return page

    # ---------------- crawl BFS ----------------
    def crawl(self, progress: Callable[[int, int, str], None] | None = None) -> CrawlResult:
        started = datetime.now()
        queue: deque[tuple[str, int]] = deque([(self.start_url, 0)])
        seen: set[str] = {self.start_url}
        pages: list[PageData] = []
        blocked: list[str] = []
        analyzed: set[str] = set()   # final URL yang sudah dianalisis



        while queue and len(pages) < self.cfg.max_pages:
            url, depth = queue.popleft()
            if not self.allowed(url):
                blocked.append(url)
                continue
            if progress:
                progress(len(pages), self.cfg.max_pages, url)
            page = self.fetch(url, depth)
            if page.final_url in analyzed:
                # mis. /lama -> 301 -> /about yang sudah dianalisis: catat redirect-nya saja
                page.duplicate_of = page.final_url
            elif page.auditable:
                analyzed.add(page.final_url)
            pages.append(page)
            seen.add(page.final_url)

            if page.auditable and depth < self.cfg.max_depth and is_internal(page.final_url, self.start_url, self.cfg.include_subdomains):
                for link in page.links:
                    target = link["url"]
                    if target in seen:
                        continue
                    if not is_internal(target, self.start_url, self.cfg.include_subdomains):
                        continue
                    if not looks_like_html(target):
                        continue
                    seen.add(target)
                    queue.append((target, depth + 1))

            if self.cfg.delay and queue:
                time.sleep(self.cfg.delay)

        if progress:
            progress(len(pages), len(pages), "selesai")
        return CrawlResult(
            start_url=self.start_url,
            pages=pages,
            robots_blocked=blocked,
            started_at=started,
            finished_at=datetime.now(),
        )
