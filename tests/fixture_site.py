"""Website tiruan lokal untuk pengujian (sengaja berisi berbagai masalah SEO)."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOREM = ("Kopi arabika gayo ditanam di dataran tinggi Aceh dengan cita rasa yang khas dan aroma kuat. "
         "Proses pascapanen menentukan kualitas biji kopi sebelum disangrai oleh roaster lokal. ") * 20


def page(title, body, head_extra="", lang="id"):
    t = f"<title>{title}</title>" if title is not None else ""
    return (f"<!DOCTYPE html><html lang='{lang}'><head><meta charset='utf-8'>{t}{head_extra}</head>"
            f"<body>{body}</body></html>")


GOOD_HEAD = ("<meta name='description' content='Panduan lengkap kopi arabika gayo: asal-usul, proses, "
             "dan cara menyeduh agar rasanya maksimal di rumah.'>"
             "<meta name='viewport' content='width=device-width, initial-scale=1'>"
             "<link rel='canonical' href='/'>"
             "<meta property='og:title' content='Kopi'><meta property='og:description' content='Kopi'>"
             "<script type='application/ld+json'>{}</script>")


def build_routes(ext_base):
    return {
        "/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /private\n"),
        "/": (200, "text/html; charset=utf-8", page(
            "Kopi Arabika Gayo: Panduan Lengkap untuk Pemula",
            "<h1>Kopi Arabika Gayo</h1><h2>Asal</h2><p>" + LOREM + "</p>"
            "<img src='/a.jpg' alt='biji kopi'>"
            "<a href='/about'>Tentang</a> <a href='/blog'>Blog</a> <a href='/missing'>Hilang</a>"
            "<a href='/old'>Lama</a> <a href='/private'>Privat</a> <a href='/file.pdf'>PDF</a>"
            "<a href='mailto:a@b.c'>Email</a> <a href='#top'>Atas</a>"
            f"<a href='{ext_base}/ext-ok'>Eksternal OK</a> <a href='{ext_base}/ext-broken'>Eksternal rusak</a>",
            GOOD_HEAD)),
        "/about": (200, "text/html; charset=utf-8", page(
            "Blog Kopi",  # sama dengan /blog -> duplikat, juga terlalu pendek
            "<h1>Tentang</h1><h3>Lompat</h3><p>Halaman singkat.</p><img src='/b.jpg'><img src='/c.jpg' alt=''>"
            "<a href='/'>Beranda</a>")),
        "/blog": (200, "text/html; charset=utf-8", page(
            "Blog Kopi",
            "<h1>Blog</h1><h1>Kedua</h1><p>" + "kopi " * 60 + "</p><a href='/'>Beranda</a>",
            "<meta name='robots' content='noindex'>")),
        "/old": (301, None, "/about"),
        "/missing": (404, "text/html", page("404", "<h1>Tidak ada</h1>")),
        "/private": (200, "text/html", page("Privat", "<h1>Privat</h1>")),
        "/file.pdf": (200, "application/pdf", "%PDF-1.4"),
        "/ext-ok": (200, "text/html", page("Ext", "<h1>Ext</h1>")),
        "/ext-broken": (404, "text/html", "not found"),
    }


class _Handler(BaseHTTPRequestHandler):
    routes: dict = {}

    def log_message(self, *args):  # diam
        pass

    def _serve(self, with_body):
        path = self.path.split("?")[0]
        status, ctype, body = self.routes.get(path, (404, "text/html", "not found"))
        self.send_response(status)
        if 300 <= status < 400:
            self.send_header("Location", body)
            self.end_headers()
            return
        data = body.encode("utf-8")
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if with_body:
            self.wfile.write(data)

    def do_GET(self):
        self._serve(True)

    def do_HEAD(self):
        self._serve(False)


def start_server(routes_factory=build_routes):
    """Jalankan dua server: situs utama (127.0.0.1) dan 'eksternal' (localhost)."""
    ext = ThreadingHTTPServer(("127.0.0.1", 0), type("Ext", (_Handler,), {}))
    ext_base = f"http://localhost:{ext.server_address[1]}"
    ext.RequestHandlerClass.routes = routes_factory(ext_base)
    main = ThreadingHTTPServer(("127.0.0.1", 0), type("Main", (_Handler,), {}))
    main.RequestHandlerClass.routes = routes_factory(ext_base)
    for srv in (ext, main):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{main.server_address[1]}"
    return base, (main, ext)
