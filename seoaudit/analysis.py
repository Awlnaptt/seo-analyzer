"""Menjalankan seluruh alur audit dan menyiapkan tabel untuk dashboard & export."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import pandas as pd

from .audit import (RULES, SEVERITY_ORDER, PageAudit, audit_site, category_scores, grade, rules_table,
                    site_score)
from .content import content_table, missing_alt_images
from .crawler import CrawlConfig, Crawler, CrawlResult
from .keywords import keyword_cannibalization, page_top_keywords, target_keyword_table, top_keywords, top_phrases
from .links import LinkCheck, check_links

Progress = Callable[[str, float, str], None]  # (tahap, 0..1, keterangan)


@dataclass
class AuditResult:
    config: CrawlConfig
    targets: list[str]
    crawl: CrawlResult
    link_checks: list[LinkCheck]
    audits: list[PageAudit]
    score: float
    grade: str
    pages_df: pd.DataFrame
    issues_df: pd.DataFrame
    links_df: pd.DataFrame
    content_df: pd.DataFrame
    missing_alt_df: pd.DataFrame
    keywords_df: pd.DataFrame
    phrases_df: pd.DataFrame
    targets_df: pd.DataFrame
    categories_df: pd.DataFrame
    rules_df: pd.DataFrame
    gsc: dict = field(default_factory=dict)   # diisi tab Search Console
    kanibal_df: pd.DataFrame = field(default_factory=pd.DataFrame)

    @property
    def summary(self) -> dict:
        issues = self.issues_df
        links = self.links_df
        auditable = [a for a in self.audits if a.page.auditable]
        return {
            "start_url": self.crawl.start_url,
            "skor_situs": self.score,
            "grade": self.grade,
            "halaman_dicrawl": len(self.crawl.pages),
            "halaman_html_ok": len(auditable),
            "diblokir_robots": len(self.crawl.robots_blocked),
            "jumlah_isu": int(len(issues)),
            "error": int((issues["tingkat"] == "error").sum()) if not issues.empty else 0,
            "warning": int((issues["tingkat"] == "warning").sum()) if not issues.empty else 0,
            "notice": int((issues["tingkat"] == "notice").sum()) if not issues.empty else 0,
            "tautan_diperiksa": int(links["target_url"].nunique()) if not links.empty else 0,
            "tautan_rusak": int(links.loc[links["hasil"].isin(["broken", "error"]), "target_url"].nunique()) if not links.empty else 0,
            "rata_rata_kata": round(sum(a.page.word_count for a in auditable) / len(auditable)) if auditable else 0,
            "rata_rata_respons_ms": round(sum(p.response_time_ms for p in self.crawl.pages) / len(self.crawl.pages)) if self.crawl.pages else 0,
            "mulai": self.crawl.started_at.isoformat(timespec="seconds"),
            "selesai": self.crawl.finished_at.isoformat(timespec="seconds"),
        }


def build_pages_df(audits: list[PageAudit]) -> pd.DataFrame:
    rows = []
    for a in audits:
        p = a.page
        sev = [RULES[c].severity for c in a.failed]
        rows.append({
            "url": p.final_url,
            "url_awal": p.url,
            "depth": p.depth,
            "status": p.status,
            "redirect": len(p.redirect_chain),
            "waktu_respons_ms": round(p.response_time_ms),
            "ukuran_kb": round(p.size_bytes / 1024, 1),
            "title": p.title or "",
            "panjang_title": len(p.title or ""),
            "meta_description": p.meta_description or "",
            "panjang_meta": len(p.meta_description or ""),
            "h1": " | ".join(p.headings.get("h1", [])),
            "jumlah_h1": len(p.headings.get("h1", [])),
            "canonical": p.canonical or "",
            "meta_robots": p.meta_robots or "",
            "lang": p.lang,
            "jumlah_kata": p.word_count,
            "keyword_utama": page_top_keywords(p) if p.auditable else "",
            "skor": a.score,
            "grade": grade(a.score),
            "jumlah_isu": len(a.issues),
            "error": sev.count("error"),
            "warning": sev.count("warning"),
            "notice": sev.count("notice"),
            "keterangan_error": p.error or "",
            "duplikat_dari": p.duplicate_of or "",
        })
    return pd.DataFrame(rows)


def build_issues_df(audits: list[PageAudit]) -> pd.DataFrame:
    rows = [
        {
            "url": i.url,
            "kode": i.code,
            "kategori": i.rule.category,
            "tingkat": i.rule.severity,
            "bobot": i.rule.weight,
            "isu": i.rule.title,
            "detail": i.detail,
        }
        for a in audits for i in a.issues
    ]
    df = pd.DataFrame(rows, columns=["url", "kode", "kategori", "tingkat", "bobot", "isu", "detail"])
    if not df.empty:
        df["_s"] = df["tingkat"].map(SEVERITY_ORDER)
        df = df.sort_values(["_s", "bobot", "url"], ascending=[True, False, True]).drop(columns="_s").reset_index(drop=True)
    return df


def build_links_df(checks: list[LinkCheck]) -> pd.DataFrame:
    rows = [
        {
            "halaman_sumber": c.source_url,
            "target_url": c.target_url,
            "anchor": c.anchor,
            "jenis": c.link_type,
            "nofollow": c.nofollow,
            "status": c.status,
            "url_akhir": c.final_url,
            "hasil": c.result,
            "error": c.error,
        }
        for c in checks
    ]
    return pd.DataFrame(rows, columns=["halaman_sumber", "target_url", "anchor", "jenis", "nofollow",
                                       "status", "url_akhir", "hasil", "error"])


def run_audit(
    config: CrawlConfig,
    targets: list[str] | None = None,
    *,
    check_external: bool = True,
    progress: Progress | None = None,
    session=None,
) -> AuditResult:
    targets = targets or []

    def report(stage: str, frac: float, note: str = "") -> None:
        if progress:
            progress(stage, max(0.0, min(1.0, frac)), note)

    crawler = Crawler(config, session=session)
    crawl = crawler.crawl(progress=lambda done, total, url: report("Crawling", done / max(total, 1), url))

    link_checks = check_links(
        crawl,
        check_external=check_external,
        include_subdomains=config.include_subdomains,
        timeout=config.timeout,
        user_agent=config.user_agent,
        session=session,
        progress=lambda done, total, url: report("Cek tautan", done / max(total, 1), url),
    )

    report("Audit & skor", 0.5, "")
    audits = audit_site(crawl, link_checks, targets)
    pages_df = build_pages_df(audits)
    score = site_score(audits)
    report("Audit & skor", 1.0, "")

    return AuditResult(
        config=config,
        targets=targets,
        crawl=crawl,
        link_checks=link_checks,
        audits=audits,
        score=score,
        grade=grade(score),
        pages_df=pages_df,
        issues_df=build_issues_df(audits),
        links_df=build_links_df(link_checks),
        content_df=content_table(crawl.pages, crawl.start_url),
        missing_alt_df=missing_alt_images(crawl.pages),
        keywords_df=top_keywords(crawl.pages),
        phrases_df=top_phrases(crawl.pages),
        targets_df=target_keyword_table(crawl.pages, targets),
        categories_df=category_scores(audits),
        rules_df=rules_table(audits),
        kanibal_df=keyword_cannibalization(crawl.pages, targets),
    )
