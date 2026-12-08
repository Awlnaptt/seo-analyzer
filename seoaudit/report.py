"""Export Report: CSV dan JSON."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import __version__
from .analysis import AuditResult


def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    # utf-8-sig agar langsung terbaca benar saat dibuka di Excel
    return df.to_csv(index=False).encode("utf-8-sig")


def _records(df: pd.DataFrame) -> list[dict]:
    if df is None or df.empty:
        return []
    return json.loads(df.to_json(orient="records", date_format="iso"))


def build_json_report(result: AuditResult) -> dict:
    report = {
        "meta": {
            "aplikasi": "SEO Analyzer",
            "versi": __version__,
            "dibuat": datetime.now().isoformat(timespec="seconds"),
            "pengaturan": {
                "start_url": result.config.start_url,
                "max_pages": result.config.max_pages,
                "max_depth": result.config.max_depth,
                "respect_robots": result.config.respect_robots,
                "target_keywords": result.targets,
            },
        },
        "ringkasan": result.summary,
        "skor_kategori": _records(result.categories_df),
        "aturan": _records(result.rules_df),
        "halaman": _records(result.pages_df),
        "isu": _records(result.issues_df),
        "tautan_bermasalah": _records(result.links_df[result.links_df["hasil"].isin(["broken", "error", "restricted"])]) if not result.links_df.empty else [],
        "konten": _records(result.content_df),
        "keyword_teratas": _records(result.keywords_df),
        "frasa_teratas": _records(result.phrases_df),
        "target_keyword": _records(result.targets_df),
        "diblokir_robots": result.crawl.robots_blocked,
    }
    if result.gsc:
        report["search_console"] = {
            "site_url": result.gsc.get("site_url"),
            "periode": result.gsc.get("periode"),
            "total": result.gsc.get("totals"),
            "halaman": _records(result.gsc.get("pages", pd.DataFrame())),
            "query": _records(result.gsc.get("queries", pd.DataFrame())),
        }
    return report


def json_bytes(result: AuditResult) -> bytes:
    return json.dumps(build_json_report(result), ensure_ascii=False, indent=2).encode("utf-8")


def csv_tables(result: AuditResult) -> dict[str, pd.DataFrame]:
    tables = {
        "halaman.csv": result.pages_df,
        "isu.csv": result.issues_df,
        "tautan.csv": result.links_df,
        "konten.csv": result.content_df,
        "keyword.csv": result.keywords_df,
        "target_keyword.csv": result.targets_df,
        "aturan_skor.csv": result.rules_df,
    }
    if result.gsc and not result.gsc.get("pages", pd.DataFrame()).empty:
        tables["search_console_halaman.csv"] = result.gsc["pages"]
    return tables


def zip_bytes(result: AuditResult) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, df in csv_tables(result).items():
            zf.writestr(name, df_to_csv_bytes(df))
        zf.writestr("laporan.json", json_bytes(result))
    return buf.getvalue()


def save_all(result: AuditResult, out_dir: str | Path) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, df in csv_tables(result).items():
        path = out / name
        path.write_bytes(df_to_csv_bytes(df))
        written.append(path)
    path = out / "laporan.json"
    path.write_bytes(json_bytes(result))
    written.append(path)
    return written
