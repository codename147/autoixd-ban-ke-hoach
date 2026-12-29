"""Kiểm thử Content-Security-Policy cho trang module và trang chính."""

from pathlib import Path
import shutil
import sys
from threading import Thread
import unittest
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from app.may_chu import tao_may_chu


class TestCspModule(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_csp_{uuid4().hex}"
        self.goc.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.goc, True)
        self.may_chu = tao_may_chu(
            0,
            cau_hinh=self.goc / "cau_hinh.json",
            phien=self.goc / "phien",
        )
        self.addCleanup(self.may_chu.server_close)
        self.luong = Thread(
            target=self.may_chu.serve_forever,
            kwargs={"poll_interval": 0.02},
            daemon=True,
        )
        self.luong.start()
        self.addCleanup(lambda: (self.may_chu.shutdown(), self.luong.join(2)))
        self.host = f"127.0.0.1:{self.may_chu.server_port}"
        self.http = build_opener(ProxyHandler({}))

    def _get(self, path):
        req = Request(f"http://{self.host}{path}")
        with self.http.open(req, timeout=10) as resp:
            return resp.status, dict(resp.headers.items())

    def test_csp_module_cho_phep_anh_data(self):
        ma_module, headers_module = self._get("/module/tra_cuu_ho_so/web/index.html")
        self.assertEqual(ma_module, 200)
        csp_module = headers_module.get("Content-Security-Policy", "")
        self.assertIn("img-src 'self' blob: data:", csp_module)
        self.assertIn("frame-ancestors 'self'", csp_module)

        ma_chinh, headers_chinh = self._get("/")
        self.assertEqual(ma_chinh, 200)
        csp_chinh = headers_chinh.get("Content-Security-Policy", "")
        self.assertIn("frame-ancestors 'none'", csp_chinh)
        self.assertNotIn("data:", csp_chinh)


if __name__ == "__main__":
    unittest.main()
