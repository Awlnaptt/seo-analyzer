# SEO Analyzer

Aplikasi analisis SEO berbasis **Python + Streamlit**.

| Fitur | Modul | Isi |
| --- | --- | --- |
| Website Crawler | `seoaudit/crawler.py` | Menelusuri halaman satu situs (BFS), patuh robots.txt, mencatat redirect & waktu respons |
| Technical SEO Audit | `seoaudit/audit.py` | Title, meta description, H1, canonical, status HTTP, HTTPS, noindex, lang, viewport, Open Graph, structured data, format URL |
| Broken Link Checker | `seoaudit/links.py` | Cek semua tautan internal/eksternal secara paralel (HEAD lalu GET) |
| Keyword Analysis | `seoaudit/keywords.py` | Keyword & frasa teratas (stopword ID + EN), density, posisi target keyword |
| Content Analysis | `seoaudit/content.py` | Jumlah kata, paragraf, struktur heading, gambar & alt text, rasio teks/HTML |
| SEO Score | `seoaudit/audit.py` | Skor 0-100 berbasis aturan berbobot, per halaman, per kategori, dan situs |
| Analytics Dashboard | `app.py` | Grafik & ringkasan (Plotly) |
| Export Report | `seoaudit/report.py` | CSV per tabel, laporan JSON, atau semuanya dalam ZIP |
| Google Search Console | `seoaudit/gsc.py` | Klik, impresi, CTR, posisi rata-rata (service account) |

## Instalasi dan menjalankan

Butuh Python 3.10 atau lebih baru.

```bash
pip install -r requirements.txt
streamlit run app.py
```

Buka http://localhost:8501, isi URL di sidebar, lalu klik **Mulai Audit**.

Tanpa dashboard (terminal):

```bash
python cli.py https://contoh.com --max-pages 30 --keywords "kopi arabika, kopi gayo" --out hasil
```

## Cara menghitung SEO Score

Setiap aturan punya **bobot** (lihat `RULE_LIST` di `seoaudit/audit.py`).

- Skor halaman = total bobot aturan yang **lulus** ÷ total bobot aturan yang **berlaku** × 100
- Skor situs = rata-rata skor halaman (URL redirect ke halaman yang sama tidak dihitung dua kali)
- Grade: A ≥ 90, B ≥ 80, C ≥ 70, D ≥ 50, E < 50
- Halaman 4xx/5xx/gagal hanya dinilai aturan `HTTP_ERROR`, sehingga skornya 0
- Aturan keyword hanya berlaku pada halaman yang memuat salah satu target keyword. Keyword yang paling sering muncul di halaman itu dipakai sebagai *focus keyword*

Ambang batas (title 30-60 karakter, meta description 70-160, konten tipis < 300 kata, respons lambat > 1.500 ms, keyword stuffing > 3%) adalah pedoman umum praktisi SEO, **bukan aturan resmi Google**. Semua ambang bisa diubah di bagian atas `seoaudit/audit.py`.

## Menghubungkan Google Search Console

1. Google Cloud Console → buat project → aktifkan **Google Search Console API**.
2. Buat **Service Account** → tab Keys → Add key → JSON (file terunduh).
3. Search Console → Setelan → **Pengguna dan izin** → tambahkan email service account (`...@...iam.gserviceaccount.com`).
4. Di aplikasi, buka tab **Search Console**, unggah file JSON, pilih properti dan periode, lalu klik **Ambil data**.

Total klik/impresi diambil dengan query tanpa dimensi agar sama dengan angka di Search Console. Data GSC terlambat sekitar 2-3 hari, jadi periode default berakhir 3 hari sebelum hari ini.

## Pengujian

```bash
python -m unittest discover -s tests -t .
```

Tes menjalankan server website tiruan lokal (`tests/fixture_site.py`) yang sengaja berisi halaman 404, redirect, title duplikat, gambar tanpa alt, noindex, keyword stuffing, dan URL yang diblokir robots.txt. Search Console diuji dengan client tiruan, jadi tidak butuh akun Google.

## Catatan etika

Crawl hanya website milik sendiri atau yang sudah diizinkan. Biarkan opsi **Patuhi robots.txt** aktif dan beri jeda antar request agar tidak membebani server.
