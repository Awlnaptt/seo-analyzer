import json
import tempfile
import unittest
import zipfile
import io
from datetime import date

import pandas as pd

from seoaudit import gsc
from seoaudit.analysis import run_audit
from seoaudit.audit import RULES, grade
from seoaudit.crawler import CrawlConfig
from seoaudit.content import readability_score
from seoaudit.crawler import PageData
from seoaudit.keywords import count_phrase, keyword_cannibalization, parse_targets, stem_id
from seoaudit.report import build_json_report, save_all, zip_bytes
from seoaudit.utils import is_internal, looks_like_html, normalize_url
from tests.fixture_site import start_server


class TestUtils(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_url("HTTPS://Contoh.COM:443/a#x"), "https://contoh.com/a")
        self.assertEqual(normalize_url("../b?q=1", "http://x.com/a/c"), "http://x.com/b?q=1")
        self.assertEqual(normalize_url("http://x.com"), "http://x.com/")
        self.assertIsNone(normalize_url("mailto:a@b.c"))
        self.assertIsNone(normalize_url("javascript:void(0)"))

    def test_internal_and_html(self):
        self.assertTrue(is_internal("https://www.x.com/a", "https://x.com/"))
        self.assertFalse(is_internal("https://blog.x.com/a", "https://x.com/"))
        self.assertTrue(is_internal("https://blog.x.com/a", "https://x.com/", include_subdomains=True))
        self.assertFalse(looks_like_html("https://x.com/file.pdf"))
        self.assertTrue(looks_like_html("https://x.com/artikel/kopi"))

    def test_keywords(self):
        self.assertEqual(parse_targets("Kopi Arabika, kopi  gayo,kopi arabika"), ["kopi arabika", "kopi gayo"])
        self.assertEqual(count_phrase("Kopi arabika-gayo, KOPI ARABIKA!", "kopi arabika"), 2)
        self.assertEqual(count_phrase("kopikopi", "kopi"), 0)

    def test_stem_id(self):
        self.assertEqual(stem_id("kopinya"), "kopi")
        self.assertEqual(stem_id("berkopi"), "kopi")
        self.assertEqual(stem_id("kopi"), "kopi")

    def test_readability(self):
        self.assertEqual(readability_score(""), 0.0)
        self.assertGreater(readability_score("Kopi enak. Kopi baik."),
                           readability_score("Keterbacaan metodologis membutuhkan pemahaman mendalam terhadap konsep."))

    def test_cannibalization(self):
        def page(url):
            return PageData(url=url, final_url=url, depth=0, status=200, is_html=True,
                            text="kopi arabika gayo enak kopi arabika")
        pages = [page("https://x.com/a"), page("https://x.com/b")]
        df = keyword_cannibalization(pages, ["kopi arabika"])
        self.assertEqual(list(df["keyword"]), ["kopi arabika"])
        self.assertEqual(int(df.iloc[0]["jumlah_halaman"]), 2)
        self.assertTrue(keyword_cannibalization(pages[:1], ["kopi arabika"]).empty)

    def test_grade(self):
        self.assertEqual([grade(s) for s in (95, 85, 75, 60, 10)], ["A", "B", "C", "D", "E"])


class TestFullAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base, cls.servers = start_server()
        cfg = CrawlConfig(start_url=cls.base, max_pages=20, max_depth=3, delay=0, timeout=5)
        cls.stages = []
        cls.result = run_audit(cfg, parse_targets("kopi arabika, kopi"),
                               progress=lambda s, f, n: cls.stages.append(s))
        cls.issues = cls.result.issues_df

    @classmethod
    def tearDownClass(cls):
        for s in cls.servers:
            s.shutdown()

    def codes(self, path):
        url = self.base + path
        return set(self.issues.loc[self.issues["url"] == url, "kode"])

    def test_crawler(self):
        urls = {p.url for p in self.result.crawl.pages}
        b = self.base
        self.assertIn(b + "/", urls)
        self.assertIn(b + "/about", urls)
        self.assertIn(b + "/blog", urls)
        self.assertIn(b + "/missing", urls)
        self.assertNotIn(b + "/file.pdf", urls, "file non-HTML tidak di-crawl")
        self.assertNotIn(b + "/private", urls, "robots.txt dipatuhi")
        self.assertIn(b + "/private", self.result.crawl.robots_blocked)
        # /old redirect ke /about yang sudah di-crawl -> tidak di-crawl ulang sebagai halaman baru
        about_pages = [p for p in self.result.crawl.pages if p.final_url == b + "/about"]
        self.assertEqual(len([p for p in about_pages if p.auditable]), 1, "/about hanya dianalisis sekali")
        old = next(p for p in self.result.crawl.pages if p.url == b + "/old")
        self.assertEqual(old.duplicate_of, b + "/about")
        self.assertEqual(old.redirect_chain, [b + "/old"])
        self.assertEqual(self.codes("/old"), {"REDIRECT"})
        self.assertNotIn("REDIRECT", self.codes("/about"))
        self.assertFalse(self.result.content_df["url"].duplicated().any())
        self.assertEqual({"Crawling", "Cek tautan", "Audit & skor"}, set(self.stages))

    def test_parser_fields(self):
        home = next(p for p in self.result.crawl.pages if p.url == self.base + "/")
        self.assertEqual(home.title, "Kopi Arabika Gayo: Panduan Lengkap untuk Pemula")
        self.assertEqual(home.canonical, self.base + "/")
        self.assertTrue(home.viewport)
        self.assertEqual(home.lang, "id")
        self.assertGreater(home.word_count, 300)
        self.assertTrue(home.has_structured_data)

    def test_good_home_page(self):
        codes = self.codes("/")
        # Halaman utama hanya gagal karena http, punya tautan rusak, dan (mungkin) keyword di intro
        self.assertIn("NOT_HTTPS", codes)
        self.assertIn("BROKEN_LINKS", codes)
        for good in ("TITLE_MISSING", "TITLE_LENGTH", "META_DESC_MISSING", "H1_MISSING", "CANONICAL_MISSING",
                     "THIN_CONTENT", "IMG_ALT_MISSING", "VIEWPORT_MISSING", "KW_NOT_IN_TITLE"):
            self.assertNotIn(good, codes, good)

    def test_problem_pages(self):
        about = self.codes("/about")
        for expected in ("TITLE_DUPLICATE", "TITLE_LENGTH", "META_DESC_MISSING", "IMG_ALT_MISSING",
                         "HEADING_SKIP", "THIN_CONTENT", "CANONICAL_MISSING", "VIEWPORT_MISSING"):
            self.assertIn(expected, about, expected)
        blog = self.codes("/blog")
        for expected in ("H1_MULTIPLE", "NOINDEX", "KW_STUFFING", "TITLE_DUPLICATE"):
            self.assertIn(expected, blog, expected)
        self.assertEqual(self.codes("/missing"), {"HTTP_ERROR"})

    def test_alt_counts(self):
        row = self.result.content_df.set_index("url").loc[self.base + "/about"]
        self.assertEqual(row["gambar"], 2)
        self.assertEqual(row["gambar_tanpa_alt"], 2)  # tanpa alt dan alt kosong

    def test_links(self):
        df = self.result.links_df
        res = df.set_index("target_url")["hasil"].to_dict()
        self.assertEqual(res[self.base + "/missing"], "broken")
        self.assertEqual(res[self.base + "/old"], "redirect")
        self.assertEqual(res[self.base + "/about"], "ok")
        self.assertEqual(res[self.base + "/file.pdf"], "ok")
        ext = df[df["jenis"] == "external"].set_index("target_url")["hasil"].to_dict()
        self.assertEqual(sorted(ext.values()), ["broken", "ok"])
        self.assertFalse(df["target_url"].str.startswith("mailto").any())
        self.assertEqual(self.result.summary["tautan_rusak"], 2)

    def test_scores(self):
        pages = self.result.pages_df.set_index("url_awal")
        self.assertEqual(pages.loc[self.base + "/missing", "skor"], 0.0)
        self.assertGreater(pages.loc[self.base + "/", "skor"], pages.loc[self.base + "/about", "skor"])
        self.assertTrue(0 <= self.result.score <= 100)
        expected_site = round(pages.drop(index=self.base + "/old")["skor"].mean(), 1)
        self.assertAlmostEqual(self.result.score, expected_site, places=1)
        cats = set(self.result.categories_df["kategori"])
        self.assertTrue({"Teknis", "Konten", "Tautan", "Keyword"} <= cats)
        # Rumus skor: bobot lulus / bobot berlaku
        audit = next(a for a in self.result.audits if a.page.url == self.base + "/")
        total = sum(RULES[c].weight for c in audit.applicable)
        passed = sum(RULES[c].weight for c in audit.applicable - audit.failed)
        self.assertAlmostEqual(audit.score, round(passed / total * 100, 1))

    def test_keyword_tables(self):
        kws = list(self.result.keywords_df["keyword"])
        self.assertIn("kopi", kws[:3])
        self.assertNotIn("yang", kws)
        tdf = self.result.targets_df
        row = tdf[(tdf["url"] == self.base + "/") & (tdf["keyword"] == "kopi arabika")].iloc[0]
        self.assertTrue(row["di_title"] and row["di_h1"] and row["di_meta_description"])

    def test_export(self):
        report = build_json_report(self.result)
        json.dumps(report, ensure_ascii=False)  # harus bisa diserialisasi
        self.assertEqual(report["ringkasan"]["halaman_dicrawl"], len(self.result.crawl.pages))
        self.assertTrue(report["tautan_bermasalah"])
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes(self.result)))
        self.assertIn("halaman.csv", zf.namelist())
        self.assertIn("laporan.json", zf.namelist())
        with tempfile.TemporaryDirectory() as d:
            paths = save_all(self.result, d)
            self.assertEqual(len(paths), 8)
            df = pd.read_csv(paths[0], encoding="utf-8-sig")
            self.assertIn("skor", df.columns)


class FakeGSC:
    """Tiruan client Search Console API untuk uji tanpa akun Google."""

    def __init__(self):
        self.calls = []

    def sites(self):
        outer = self

        class S:
            def list(self):
                class R:
                    def execute(self_inner):
                        return {"siteEntry": [{"siteUrl": "sc-domain:contoh.com", "permissionLevel": "siteOwner"},
                                              {"siteUrl": "https://x.com/", "permissionLevel": "siteUnverifiedUser"}]}
                return R()
        return S()

    def searchanalytics(self):
        outer = self

        class SA:
            def query(self, siteUrl, body):
                outer.calls.append(body)

                class R:
                    def execute(self_inner):
                        dims = body.get("dimensions")
                        if not dims:
                            return {"rows": [{"clicks": 30, "impressions": 1000, "ctr": 0.03, "position": 7.5}]}
                        if dims == ["page"]:
                            start = body["startRow"]
                            limit = body["rowLimit"]
                            total = 3
                            rows = [{"keys": [f"https://contoh.com/p{i}"], "clicks": i, "impressions": 10 * i,
                                     "ctr": 0.1, "position": 3.0} for i in range(start, min(start + limit, total))]
                            return {"rows": rows}
                        return {"rows": []}
                return R()
        return SA()


class TestGSC(unittest.TestCase):
    def test_gsc_functions(self):
        svc = FakeGSC()
        self.assertEqual(gsc.list_sites(svc), [{"site_url": "sc-domain:contoh.com", "permission": "siteOwner"}])
        t = gsc.totals(svc, "sc-domain:contoh.com", date(2026, 9, 1), date(2026, 9, 30))
        self.assertEqual(t, {"clicks": 30, "impressions": 1000, "ctr": 0.03, "position": 7.5})
        df = gsc.query(svc, "sc-domain:contoh.com", date(2026, 9, 1), date(2026, 9, 30), ["page"], max_rows=2)
        self.assertEqual(len(df), 2)  # dibatasi max_rows
        df = gsc.query(svc, "sc-domain:contoh.com", date(2026, 9, 1), date(2026, 9, 30), ["page"])
        self.assertEqual(list(df.columns), ["page", "clicks", "impressions", "ctr", "position"])
        self.assertEqual(len(df), 3)
        pages_df = pd.DataFrame([
            {"url": "https://contoh.com/p1/", "skor": 80.0, "grade": "B", "jumlah_isu": 3, "duplikat_dari": ""},
            {"url": "https://contoh.com/p1/", "skor": 99.0, "grade": "A", "jumlah_isu": 0,
             "duplikat_dari": "https://contoh.com/p1/"},  # baris redirect, tidak boleh ikut
        ])
        merged = gsc.merge_with_audit(df, pages_df)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged.iloc[0]["skor"], 80.0)


if __name__ == "__main__":
    unittest.main()
