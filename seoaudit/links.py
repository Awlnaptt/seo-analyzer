"""Broken link checker: memeriksa status setiap tautan yang ditemukan saat crawling."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable

import requests

from .crawler import DEFAULT_USER_AGENT, CrawlResult
from .utils import is_internal, normalize_url

# Status yang biasanya berarti server menolak bot, bukan halaman rusak.
RESTRICTED_STATUS = {401, 403, 429, 999}


@dataclass
class LinkCheck:
    source_url: str
    target_url: str
    anchor: str
    link_type: str          # internal / external
    nofollow: bool
    status: int | None
    final_url: str
    result: str             # ok / redirect / broken / restricted / error / skipped
    error: str = ""

    @property
    def is_problem(self) -> bool:
        return self.result in ("broken", "error")


def classify(status: int | None, redirected: bool, error: str = "") -> str:
    if error or status is None:
        return "error"
    if status in RESTRICTED_STATUS:
        return "restricted"
    if status >= 400:
        return "broken"
    if redirected or 300 <= status < 400:
        return "redirect"
    return "ok"


def check_url(session: requests.Session, url: str, timeout: float) -> tuple[int | None, str, bool, str]:
    """Cek satu URL. Coba HEAD dulu (ringan), lalu GET kalau server tidak mendukung HEAD."""
    try:
        r = session.head(url, timeout=timeout, allow_redirects=True)
        if r.status_code >= 400:  # sebagian server menolak HEAD (405/403), pastikan dengan GET
            r = session.get(url, timeout=timeout, allow_redirects=True, stream=True)
            r.close()
        return r.status_code, normalize_url(r.url) or r.url, bool(r.history), ""
    except requests.RequestException as exc:
        return None, url, False, f"{type(exc).__name__}: {exc}"[:300]


def check_links(
    crawl: CrawlResult,
    *,
    check_external: bool = True,
    include_subdomains: bool = False,
    timeout: float = 8.0,
    max_workers: int = 8,
    user_agent: str = DEFAULT_USER_AGENT,
    session: requests.Session | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> list[LinkCheck]:
    session = session or requests.Session()
    session.headers.update({"User-Agent": user_agent})

    # 1) Status halaman yang sudah di-crawl dipakai ulang, tidak perlu request lagi.
    known: dict[str, tuple[int | None, str, bool, str]] = {}
    for p in crawl.pages:
        info = (p.status, p.final_url, bool(p.redirect_chain), p.error or "")
        known[p.url] = info
        known.setdefault(p.final_url, (p.status, p.final_url, False, p.error or ""))

    # 2) Kumpulkan semua tautan dari halaman yang berhasil di-crawl.
    occurrences = []
    targets: set[str] = set()
    for page in crawl.pages:
        if not page.auditable:
            continue
        for link in page.links:
            internal = is_internal(link["url"], crawl.start_url, include_subdomains)
            occurrences.append((page.final_url, link, internal))
            if link["url"] not in known and (internal or check_external):
                targets.add(link["url"])

    # 3) Cek URL yang belum diketahui statusnya secara paralel.
    targets_list = sorted(targets)
    done = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(check_url, session, u, timeout): u for u in targets_list}
        for fut in as_completed(futures):
            url = futures[fut]
            known[url] = fut.result()
            done += 1
            if progress:
                progress(done, len(targets_list), url)

    # 4) Satu baris per kemunculan tautan (halaman sumber -> tujuan).
    results: list[LinkCheck] = []
    for source, link, internal in occurrences:
        url = link["url"]
        if url in known:
            status, final, redirected, error = known[url]
            result = classify(status, redirected, error)
        else:
            status, final, error, result = None, url, "", "skipped"
        results.append(LinkCheck(
            source_url=source,
            target_url=url,
            anchor=link.get("anchor", ""),
            link_type="internal" if internal else "external",
            nofollow=bool(link.get("nofollow")),
            status=status,
            final_url=final,
            result=result,
            error=error,
        ))
    return results
