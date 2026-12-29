"""App ngoài mẫu (kiểu b) cho AutoIXD."""
import os
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from secrets import compare_digest
from urllib.parse import parse_qs, urlsplit

CONG = 8866
TEN_COOKIE = "app_ngoai_mau_phien"
MA = os.environ.get("AUTOIXD_MA_PHIEN", "")


def khop(gia_tri):
    return bool(MA) and compare_digest(gia_tri.encode(), MA.encode())


class XuLy(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Không in URL có mã k ra log.

    def do_GET(self):
        ma_url = parse_qs(urlsplit(self.path).query).get("k", [""])[0]
        ck = SimpleCookie(self.headers.get("Cookie", ""))
        ma_ck = ck[TEN_COOKIE].value if TEN_COOKIE in ck else ""
        if not (khop(ma_url) or khop(ma_ck)):
            self.send_error(403, "Thieu hoac sai ma phien")
            return
        body = (
            "<!doctype html><meta charset=utf-8>"
            "<h1>App ngoài mẫu</h1><p>Đã xác thực mã phiên.</p>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if khop(ma_url):
            self.send_header("Set-Cookie", f"{TEN_COOKIE}={MA}; HttpOnly; SameSite=Lax; Path=/")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", CONG), XuLy).serve_forever()
