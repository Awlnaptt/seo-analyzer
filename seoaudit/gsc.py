"""Google Search Console: klik, impresi, CTR, dan posisi rata-rata.

Autentikasi memakai Service Account:
1. Buat Service Account di Google Cloud Console, aktifkan "Google Search Console API",
   lalu unduh key JSON-nya.
2. Di Search Console > Setelan > Pengguna dan izin, tambahkan email service account
   (xxx@yyy.iam.gserviceaccount.com) sebagai pengguna properti.
3. Unggah file JSON di tab "Search Console" pada aplikasi.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
MAX_ROWS = 25000  # batas rowLimit per request Search Analytics API


def build_service(service_account_info: dict):
    """Buat client Search Console API dari isi file JSON service account."""
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
    except ImportError as exc:  # pragma: no cover - tergantung instalasi
        raise ImportError(
            "Library Google belum terpasang. Jalankan: pip install google-api-python-client google-auth"
        ) from exc
    creds = service_account.Credentials.from_service_account_info(service_account_info, scopes=SCOPES)
    return build("searchconsole", "v1", credentials=creds, cache_discovery=False)


def list_sites(service) -> list[dict]:
    resp = service.sites().list().execute()
    return [
        {"site_url": s.get("siteUrl"), "permission": s.get("permissionLevel")}
        for s in resp.get("siteEntry", [])
        if s.get("permissionLevel") != "siteUnverifiedUser"
    ]


def query(
    service,
    site_url: str,
    start_date: date,
    end_date: date,
    dimensions: list[str] | None = None,
    search_type: str = "web",
    max_rows: int = 100_000,
) -> pd.DataFrame:
    """Search Analytics query dengan pagination. dimensions: [], ['page'], ['query'], ['date'], ..."""
    dimensions = list(dimensions or [])
    rows: list[dict] = []
    start_row = 0
    while True:
        body = {
            "startDate": start_date.isoformat(),
            "endDate": end_date.isoformat(),
            "type": search_type,
            "rowLimit": min(MAX_ROWS, max_rows - start_row),
            "startRow": start_row,
        }
        if dimensions:
            body["dimensions"] = dimensions
        resp = service.searchanalytics().query(siteUrl=site_url, body=body).execute()
        batch = resp.get("rows", [])
        for r in batch:
            item = dict(zip(dimensions, r.get("keys", [])))
            item.update({
                "clicks": r.get("clicks", 0),
                "impressions": r.get("impressions", 0),
                "ctr": r.get("ctr", 0.0),
                "position": r.get("position", 0.0),
            })
            rows.append(item)
        start_row += len(batch)
        if not dimensions or len(batch) < body["rowLimit"] or start_row >= max_rows:
            break
    df = pd.DataFrame(rows, columns=dimensions + ["clicks", "impressions", "ctr", "position"])
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
    return df


def totals(service, site_url: str, start_date: date, end_date: date) -> dict:
    """Total properti (tanpa dimensi) supaya sama persis dengan angka di Search Console."""
    df = query(service, site_url, start_date, end_date, dimensions=[])
    if df.empty:
        return {"clicks": 0, "impressions": 0, "ctr": 0.0, "position": 0.0}
    row = df.iloc[0]
    return {
        "clicks": int(row["clicks"]),
        "impressions": int(row["impressions"]),
        "ctr": float(row["ctr"]),
        "position": float(row["position"]),
    }


def merge_with_audit(gsc_pages: pd.DataFrame, pages_df: pd.DataFrame) -> pd.DataFrame:
    """Gabungkan performa GSC per halaman dengan skor audit (berdasarkan URL)."""
    if gsc_pages.empty or pages_df.empty:
        return pd.DataFrame()
    left = gsc_pages.copy()
    left["url_key"] = left["page"].str.rstrip("/").str.lower()
    if "duplikat_dari" in pages_df.columns:
        # baris URL redirect (mis. /lama -> /about) jangan ikut digabung, agar tiap halaman muncul sekali
        pages_df = pages_df[pages_df["duplikat_dari"] == ""]
    right = pages_df[["url", "skor", "grade", "jumlah_isu"]].drop_duplicates("url").copy()
    right["url_key"] = right["url"].str.rstrip("/").str.lower()
    merged = left.merge(right, on="url_key", how="inner").drop(columns=["url_key", "url"])
    return merged.sort_values("impressions", ascending=False).reset_index(drop=True)
