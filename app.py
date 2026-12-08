"""SEO Analyzer: dashboard Streamlit.

Jalankan:  streamlit run app.py
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from seoaudit import gsc, report
from seoaudit.analysis import AuditResult, run_audit
from seoaudit.crawler import CrawlConfig
from seoaudit.keywords import parse_targets

st.set_page_config(page_title="SEO Analyzer", page_icon="🔎", layout="wide")

SEV_COLORS = {"error": "#d64545", "warning": "#e8a33d", "notice": "#5b8def"}
LINK_COLORS = {"ok": "#2e9e6a", "redirect": "#5b8def", "broken": "#d64545", "error": "#8b1e1e",
               "restricted": "#e8a33d", "skipped": "#9e9e9e"}


# ======================= Sidebar =======================

def sidebar() -> tuple[dict, bool]:
    with st.sidebar:
        st.header("Pengaturan audit")
        url = st.text_input("URL website", placeholder="https://contoh.com")
        max_pages = st.slider("Maks. halaman", 5, 500, 50, step=5)
        max_depth = st.slider("Kedalaman crawl", 1, 10, 3)
        delay = st.number_input("Jeda antar request (detik)", min_value=0.0, max_value=5.0, value=0.3, step=0.1)
        keywords = st.text_area("Target keyword (pisahkan dengan koma)", placeholder="kopi arabika, kopi gayo")
        check_external = st.checkbox("Cek tautan eksternal", value=True)
        respect_robots = st.checkbox("Patuhi robots.txt", value=True)
        include_sub = st.checkbox("Ikutkan subdomain", value=False)
        start = st.button("Mulai Audit", type="primary")
        st.caption("Crawl hanya website milik sendiri atau yang sudah diizinkan.")
    settings = {
        "url": url.strip(),
        "max_pages": int(max_pages),
        "max_depth": int(max_depth),
        "delay": float(delay),
        "keywords": keywords,
        "check_external": check_external,
        "respect_robots": respect_robots,
        "include_subdomains": include_sub,
    }
    return settings, start


def start_audit(s: dict) -> None:
    url = s["url"]
    if not url:
        st.sidebar.error("Isi URL website terlebih dahulu.")
        return
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    cfg = CrawlConfig(start_url=url, max_pages=s["max_pages"], max_depth=s["max_depth"], delay=s["delay"],
                      respect_robots=s["respect_robots"], include_subdomains=s["include_subdomains"])
    bar = st.progress(0.0, text="Menyiapkan crawler...")

    def progress(stage: str, frac: float, note: str) -> None:
        bar.progress(frac, text=f"{stage}: {note[:90]}")

    try:
        result = run_audit(cfg, parse_targets(s["keywords"]), check_external=s["check_external"], progress=progress)
    except ValueError as exc:
        bar.empty()
        st.error(str(exc))
        return
    bar.empty()
    st.session_state["result"] = result
    if not result.crawl.pages:
        st.warning("Tidak ada halaman yang bisa di-crawl. Cek URL atau robots.txt.")
    elif not any(p.auditable for p in result.crawl.pages):
        first = result.crawl.pages[0]
        st.error(f"Halaman awal tidak bisa dianalisis: {first.error or f'HTTP {first.status}'}")


# ======================= Tab: Dashboard =======================

def tab_dashboard(r: AuditResult) -> None:
    s = r.summary
    c = st.columns(6)
    c[0].metric("Skor SEO", f"{s['skor_situs']} ({s['grade']})")
    c[1].metric("Halaman di-crawl", s["halaman_dicrawl"])
    c[2].metric("Error", s["error"])
    c[3].metric("Warning", s["warning"])
    c[4].metric("Tautan rusak", s["tautan_rusak"])
    c[5].metric("Rata-rata kata", s["rata_rata_kata"])
    st.caption(f"{s['start_url']} · {s['mulai']} s.d. {s['selesai']} · "
               f"diblokir robots.txt: {s['diblokir_robots']} · rata-rata respons {s['rata_rata_respons_ms']} ms")

    left, right = st.columns(2)
    with left:
        cat = r.categories_df
        if not cat.empty:
            fig = px.bar(cat, x="kategori", y="skor", text="skor", range_y=[0, 100], title="Skor per kategori")
            st.plotly_chart(fig)
        if not r.issues_df.empty:
            top = (r.issues_df.groupby(["isu", "tingkat"]).size().reset_index(name="halaman")
                   .sort_values("halaman", ascending=False).head(10))
            fig = px.bar(top, x="halaman", y="isu", color="tingkat", orientation="h",
                         color_discrete_map=SEV_COLORS, title="10 isu terbanyak")
            fig.update_layout(yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(fig)
    with right:
        pages = r.pages_df
        if not pages.empty:
            fig = px.histogram(pages, x="skor", nbins=10, range_x=[0, 100], title="Sebaran skor halaman")
            st.plotly_chart(fig)
            status = pages["status"].fillna(0).astype(int).astype(str).replace("0", "gagal")
            counts = status.value_counts().reset_index()
            counts.columns = ["status", "jumlah"]
            fig = px.pie(counts, names="status", values="jumlah", title="Status HTTP halaman")
            st.plotly_chart(fig)
    if not r.links_df.empty:
        lk = r.links_df.drop_duplicates("target_url")["hasil"].value_counts().reset_index()
        lk.columns = ["hasil", "jumlah"]
        fig = px.bar(lk, x="hasil", y="jumlah", color="hasil", color_discrete_map=LINK_COLORS,
                     title="Hasil pemeriksaan tautan (URL unik)")
        st.plotly_chart(fig)


# ======================= Tab: Technical SEO Audit =======================

def tab_technical(r: AuditResult) -> None:
    st.subheader("Isu yang ditemukan")
    issues = r.issues_df
    if issues.empty:
        st.success("Tidak ada isu. 🎉")
    else:
        c1, c2 = st.columns(2)
        sev = c1.multiselect("Tingkat", ["error", "warning", "notice"], default=["error", "warning", "notice"])
        cats = c2.multiselect("Kategori", sorted(issues["kategori"].unique()), default=sorted(issues["kategori"].unique()))
        st.dataframe(issues[issues["tingkat"].isin(sev) & issues["kategori"].isin(cats)], hide_index=True)

    st.subheader("Elemen SEO per halaman")
    cols = ["url", "status", "redirect", "waktu_respons_ms", "title", "panjang_title", "meta_description",
            "panjang_meta", "jumlah_h1", "h1", "canonical", "meta_robots", "lang", "skor", "grade", "jumlah_isu"]
    st.dataframe(r.pages_df[cols], hide_index=True)

    if not r.pages_df.empty:
        st.subheader("Detail halaman")
        url = st.selectbox("Pilih halaman", r.pages_df["url_awal"].tolist())
        row = r.pages_df[r.pages_df["url_awal"] == url].iloc[0]
        a, b, c = st.columns(3)
        a.metric("Skor", f"{row['skor']} ({row['grade']})")
        b.metric("Status", "gagal" if pd.isna(row["status"]) else int(row["status"]))
        c.metric("Jumlah kata", int(row["jumlah_kata"]))
        st.write(f"**Title:** {row['title'] or '—'}")
        st.write(f"**Meta description:** {row['meta_description'] or '—'}")
        st.write(f"**H1:** {row['h1'] or '—'}")
        urls = [url] if row["duplikat_dari"] else [url, row["url"]]
        page_issues = issues[issues["url"].isin(urls)] if not issues.empty else issues
        if row["duplikat_dari"]:
            st.caption(f"URL ini redirect ke {row['duplikat_dari']} yang sudah dianalisis di baris lain.")
        st.dataframe(page_issues, hide_index=True)

    if r.crawl.robots_blocked:
        with st.expander(f"URL diblokir robots.txt ({len(r.crawl.robots_blocked)})"):
            st.write(r.crawl.robots_blocked)


# ======================= Tab: Broken Links =======================

def tab_links(r: AuditResult) -> None:
    df = r.links_df
    if df.empty:
        st.info("Tidak ada tautan yang ditemukan.")
        return
    unique = df.drop_duplicates("target_url")
    c = st.columns(4)
    c[0].metric("URL unik diperiksa", len(unique))
    c[1].metric("Rusak (4xx/5xx)", int((unique["hasil"] == "broken").sum()))
    c[2].metric("Gagal diakses", int((unique["hasil"] == "error").sum()))
    c[3].metric("Redirect", int((unique["hasil"] == "redirect").sum()))
    st.caption("restricted = server menolak bot (401/403/429/999), perlu dicek manual di browser.")
    pilihan = st.multiselect("Tampilkan hasil", list(LINK_COLORS), default=["broken", "error", "restricted"])
    jenis = st.multiselect("Jenis tautan", ["internal", "external"], default=["internal", "external"])
    st.dataframe(df[df["hasil"].isin(pilihan) & df["jenis"].isin(jenis)], hide_index=True)


# ======================= Tab: Keyword =======================

def tab_keywords(r: AuditResult) -> None:
    left, right = st.columns(2)
    with left:
        st.subheader("Keyword teratas (seluruh situs)")
        if not r.keywords_df.empty:
            fig = px.bar(r.keywords_df.head(15), x="jumlah", y="keyword", orientation="h")
            fig.update_layout(yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(fig)
            st.dataframe(r.keywords_df, hide_index=True)
    with right:
        st.subheader("Frasa 2 kata teratas")
        st.dataframe(r.phrases_df, hide_index=True)
        st.subheader("Keyword utama per halaman")
        st.dataframe(r.pages_df[["url", "keyword_utama"]], hide_index=True)

    st.subheader("Target keyword")
    if not r.targets:
        st.info("Isi 'Target keyword' di sidebar untuk melihat posisi keyword di title, H1, meta, URL, dan intro.")
    else:
        t = r.targets_df
        st.dataframe(t[t["jumlah"] > 0], hide_index=True)
        tidak_muncul = sorted(set(r.targets) - set(t.loc[t["jumlah"] > 0, "keyword"]))
        if tidak_muncul:
            st.warning("Keyword tidak muncul di halaman mana pun: " + ", ".join(tidak_muncul))


# ======================= Tab: Content =======================

def tab_content(r: AuditResult) -> None:
    df = r.content_df
    if df.empty:
        st.info("Tidak ada halaman HTML yang bisa dianalisis.")
        return
    c = st.columns(4)
    c[0].metric("Rata-rata kata", int(df["jumlah_kata"].mean()))
    c[1].metric("Halaman < 300 kata", int((df["jumlah_kata"] < 300).sum()))
    c[2].metric("Total gambar", int(df["gambar"].sum()))
    c[3].metric("Gambar tanpa alt", int(df["gambar_tanpa_alt"].sum()))
    left, right = st.columns(2)
    with left:
        st.plotly_chart(px.histogram(df, x="jumlah_kata", nbins=20, title="Sebaran panjang konten (kata)"))
    with right:
        heads = df[["h1", "h2", "h3", "h4", "h5", "h6"]].sum().reset_index()
        heads.columns = ["heading", "jumlah"]
        st.plotly_chart(px.bar(heads, x="heading", y="jumlah", title="Jumlah heading di seluruh situs"))
    st.dataframe(df, hide_index=True)
    if not r.missing_alt_df.empty:
        st.subheader("Gambar tanpa alt text")
        st.dataframe(r.missing_alt_df, hide_index=True)


# ======================= Tab: SEO Score =======================

def tab_score(r: AuditResult) -> None:
    st.markdown(
        f"### Skor situs: **{r.score} / 100** (grade {r.grade})\n"
        "Skor halaman = bobot aturan yang **lulus** ÷ bobot aturan yang **berlaku** × 100. "
        "Skor situs = rata-rata skor halaman. Grade: A ≥ 90, B ≥ 80, C ≥ 70, D ≥ 50, E < 50. "
        "Aturan keyword hanya berlaku pada halaman yang memuat salah satu target keyword."
    )
    st.dataframe(r.categories_df, hide_index=True)
    st.subheader("Aturan dan bobot")
    st.dataframe(r.rules_df, hide_index=True)
    st.subheader("Skor per halaman")
    st.dataframe(r.pages_df[["url_awal", "skor", "grade", "error", "warning", "notice"]]
                 .sort_values("skor"), hide_index=True)


# ======================= Tab: Search Console =======================

def tab_gsc(r: AuditResult) -> None:
    st.markdown(
        "Hubungkan **Google Search Console** memakai *service account*:\n"
        "1. Google Cloud Console → buat project → aktifkan **Google Search Console API** → buat service account → unduh key JSON.\n"
        "2. Search Console → Setelan → Pengguna dan izin → tambahkan email service account.\n"
        "3. Unggah file JSON di bawah."
    )
    uploaded = st.file_uploader("Key JSON service account", type=["json"])
    if uploaded is None:
        return
    try:
        info = json.loads(uploaded.getvalue().decode("utf-8"))
        if st.session_state.get("gsc_key_id") != info.get("private_key_id"):
            st.session_state["gsc_service"] = gsc.build_service(info)
            st.session_state["gsc_sites"] = gsc.list_sites(st.session_state["gsc_service"])
            st.session_state["gsc_key_id"] = info.get("private_key_id")
    except Exception as exc:  # kredensial salah, library belum terpasang, API belum aktif, dll.
        st.error(f"Gagal terhubung ke Search Console: {exc}")
        return

    sites = st.session_state.get("gsc_sites", [])
    if not sites:
        st.warning("Akun ini belum punya akses ke properti mana pun. Tambahkan email service account di Search Console.")
        return
    site = st.selectbox("Properti", [s["site_url"] for s in sites])
    end_default = date.today() - timedelta(days=3)  # data GSC terlambat ±2-3 hari
    period = st.date_input("Periode", value=(end_default - timedelta(days=27), end_default))
    if not isinstance(period, (list, tuple)) or len(period) != 2:
        st.info("Pilih tanggal mulai dan selesai.")
        return
    start, end = period
    if st.button("Ambil data Search Console"):
        svc = st.session_state["gsc_service"]
        try:
            with st.spinner("Mengambil data..."):
                r.gsc = {
                    "site_url": site,
                    "periode": f"{start.isoformat()} s.d. {end.isoformat()}",
                    "totals": gsc.totals(svc, site, start, end),
                    "trend": gsc.query(svc, site, start, end, ["date"]),
                    "pages": gsc.query(svc, site, start, end, ["page"]),
                    "queries": gsc.query(svc, site, start, end, ["query"], max_rows=1000),
                }
        except Exception as exc:
            st.error(f"Gagal mengambil data: {exc}")
            return

    data = r.gsc
    if not data or data.get("site_url") != site:
        return
    t = data["totals"]
    c = st.columns(4)
    c[0].metric("Klik", f"{t['clicks']:,}".replace(",", "."))
    c[1].metric("Impresi", f"{t['impressions']:,}".replace(",", "."))
    c[2].metric("CTR", f"{t['ctr'] * 100:.2f}%")
    c[3].metric("Posisi rata-rata", f"{t['position']:.1f}")
    st.caption(f"{data['site_url']} · {data['periode']}")
    trend = data["trend"]
    if not trend.empty:
        long = trend.melt(id_vars="date", value_vars=["clicks", "impressions"], var_name="metrik", value_name="nilai")
        st.plotly_chart(px.line(long, x="date", y="nilai", color="metrik", title="Klik dan impresi harian"))
    left, right = st.columns(2)
    with left:
        st.subheader("Halaman")
        st.dataframe(data["pages"], hide_index=True)
    with right:
        st.subheader("Query (maks. 1.000)")
        st.dataframe(data["queries"], hide_index=True)
    merged = gsc.merge_with_audit(data["pages"], r.pages_df)
    st.subheader("Performa vs skor audit")
    if merged.empty:
        st.info("Belum ada URL yang cocok antara hasil crawl dan Search Console (cek http/https dan www).")
    else:
        st.plotly_chart(px.scatter(merged, x="skor", y="clicks", size="impressions", hover_name="page",
                                   title="Skor audit vs klik"))
        st.dataframe(merged, hide_index=True)


# ======================= Tab: Export =======================

def tab_export(r: AuditResult) -> None:
    st.write("Unduh hasil audit:")
    stamp = date.today().isoformat()
    for name, df in report.csv_tables(r).items():
        st.download_button(f"⬇ {name}", report.df_to_csv_bytes(df), file_name=f"{stamp}_{name}",
                           mime="text/csv", key=f"dl_{name}")
    st.download_button("⬇ laporan.json", report.json_bytes(r), file_name=f"{stamp}_laporan_seo.json",
                       mime="application/json", key="dl_json")
    st.download_button("⬇ Semua (ZIP)", report.zip_bytes(r), file_name=f"{stamp}_audit_seo.zip",
                       mime="application/zip", key="dl_zip")


# ======================= Main =======================

def main() -> None:
    st.title("🔎 SEO Analyzer")
    settings, start = sidebar()
    if start:
        start_audit(settings)

    result: AuditResult | None = st.session_state.get("result")
    if result is None:
        st.info("Masukkan URL website di sidebar lalu klik **Mulai Audit**.")
        st.markdown(
            "Fitur: crawler · technical SEO audit · broken link checker · keyword analysis · "
            "content analysis · SEO score · dashboard · export CSV/JSON · Google Search Console."
        )
        return

    tabs = st.tabs(["Dashboard", "Technical Audit", "Broken Links", "Keyword", "Konten",
                    "SEO Score", "Search Console", "Export"])
    with tabs[0]:
        tab_dashboard(result)
    with tabs[1]:
        tab_technical(result)
    with tabs[2]:
        tab_links(result)
    with tabs[3]:
        tab_keywords(result)
    with tabs[4]:
        tab_content(result)
    with tabs[5]:
        tab_score(result)
    with tabs[6]:
        tab_gsc(result)
    with tabs[7]:
        tab_export(result)


main()
