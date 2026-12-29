"""Kiểm giới hạn tài nguyên bằng tệp và cấu hình giả lập."""
import base64
import json
import os
import socket
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4
from zipfile import BadZipFile

from openpyxl import Workbook

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from app import may_chu


class TestGioiHan(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_g5f_tai_nguyen_{uuid4().hex}"
        self.goc.mkdir()
        self.cau_hinh = self.goc / "cau_hinh.json"
        self.phien = self.goc / "phien"
        self.ung_dung = may_chu.UngDung(self.cau_hinh, self.phien)

    def _bat_may_chu(self):
        server = may_chu.tao_may_chu(0, cau_hinh=self.cau_hinh, phien=self.phien)
        self.addCleanup(server.server_close)
        luong = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        luong.start()

        def dung():
            server.shutdown()
            luong.join(2)

        self.addCleanup(dung)
        return server

    def test_chan_tep_cuc_bo_truoc_khi_phan_tich(self):
        self.phien.mkdir()
        tep = self.phien / "mau.csv"
        tep.write_bytes(b"mau\n")
        with (patch.object(may_chu, "TOI_DA_TEP", 3),
              patch.object(may_chu.project_contamination_guard, "quet") as doc):
            with self.assertRaises(may_chu.LoiNguoiDung):
                self.ung_dung.dau_vet({"duong_dan": str(tep), "dau": ["mau"]})
            doc.assert_not_called()

    def test_upload_duoc_don_sau_khi_xu_ly(self):
        with patch.object(may_chu.project_contamination_guard, "quet", return_value=([], [])):
            self.ung_dung.dau_vet({"tai_len": {"ten": "mau.csv", "base64": "bWF1Cg=="}, "dau": ["mau"]})
        self.assertFalse(list(self.phien.rglob("*.csv")))

    def test_upload_hong_duoc_don_sach(self):
        ma = base64.b64encode(b"du lieu hong khong phai zip").decode("ascii")
        with self.assertRaises(BadZipFile):
            self.ung_dung.cong_thuc({"tai_len": {"ten": "hong.xlsx", "base64": ma}})
        self.assertFalse(list(self.phien.rglob("*.xlsx")))
        self.assertFalse(list(self.phien.glob("tai-len-*")))

    def test_han_va_han_ngach_ban_sach(self):
        cu_dir = self.phien / ("a" * 32)
        cu_dir.mkdir(parents=True)
        cu = cu_dir / "cu_sach.xlsx"
        cu.write_bytes(b"123456")
        moc_cu = time.time() - may_chu.HAN_TEP_SACH - 60
        os.utime(cu, (moc_cu, moc_cu))

        moi = self.ung_dung.luu_tep_sach("moi_sach.xlsx", lambda d: d.write_bytes(b"1234"))
        self.assertFalse(cu.exists())
        self.assertFalse(cu_dir.exists())
        self.assertTrue(moi.is_file())

        with patch.object(may_chu, "HAN_NGACH_TEP_SACH", 5):
            with self.assertRaises(may_chu.LoiNguoiDung):
                self.ung_dung.luu_tep_sach("qua_sach.xlsx", lambda d: d.write_bytes(b"123456"))
        self.assertEqual([p.name for p in self.phien.rglob("*_sach.xlsx")], ["moi_sach.xlsx"])

    def test_hai_instance_giu_ca_hai_thay_doi(self):
        khac = may_chu.UngDung(self.cau_hinh, self.phien)
        bat_dau = Barrier(2)

        def luu(app, cap_nhat):
            bat_dau.wait(timeout=3)
            return app.luu_cau_hinh(cap_nhat)

        with ThreadPoolExecutor(2) as executor:
            a = executor.submit(luu, self.ung_dung, {"mo_cung_windows": True})
            b = executor.submit(luu, khac, {"cad": str(self.goc)})
            a.result(timeout=5)
            b.result(timeout=5)
        cau_hinh = json.loads(self.cau_hinh.read_bytes())
        self.assertTrue(cau_hinh["mo_cung_windows"])
        self.assertEqual(cau_hinh["cad"], str(self.goc))

    def test_than_http_qua_co_413_va_ngat_ket_noi_som_400(self):
        server = self._bat_may_chu()
        cong = server.server_port
        token = server.ung_dung.token
        http = build_opener(ProxyHandler({}))

        with patch.object(may_chu, "TOI_DA_JSON", 16):
            req = Request(
                f"http://127.0.0.1:{cong}/api/cau-hinh",
                data=json.dumps({"mo_cung_windows": True}).encode(),
                headers={"Content-Type": "application/json", "X-Bo-Token": token},
            )
            with self.assertRaises(HTTPError) as err:
                http.open(req, timeout=5)
            self.assertEqual(err.exception.code, 413)
            err.exception.close()

        body = b'{"mo_cung_windows": true}'
        raw = (
            f"POST /api/cau-hinh HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{cong}\r\n"
            f"Content-Type: application/json\r\n"
            f"X-Bo-Token: {token}\r\n"
            f"Content-Length: {len(body) + 20}\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii") + body
        with socket.create_connection(("127.0.0.1", cong), timeout=5) as sock:
            sock.sendall(raw)
            sock.shutdown(socket.SHUT_WR)
            phan_hoi = sock.recv(4096)
        self.assertIn(b" 400 ", phan_hoi.splitlines()[0])
        self.assertFalse(self.cau_hinh.exists())

    def test_ghi_song_song_lam_sach_ra_hai_dau_ra_rieng(self):
        server = self._bat_may_chu()
        cong = server.server_port
        token = server.ung_dung.token
        tep = self.goc / "song_song.xlsx"
        wb = Workbook()
        wb.properties.creator = "TÁC GIẢ MẪU"
        with patch("tempfile.tempdir", str(self.goc)):
            wb.save(tep)
        wb.close()
        truoc = tep.read_bytes()
        server.ung_dung.luu_cau_hinh({"du_lieu": str(self.goc)})

        bat_dau = Barrier(2)
        payload = json.dumps({"duong_dan": str(tep), "che_do": "ghi", "xac_nhan": True}).encode()

        def goi():
            http = build_opener(ProxyHandler({}))
            bat_dau.wait(timeout=5)
            req = Request(
                f"http://127.0.0.1:{cong}/api/kiem-file/lam-sach",
                data=payload,
                headers={"Content-Type": "application/json", "X-Bo-Token": token},
            )
            with http.open(req, timeout=20) as res:
                return json.loads(res.read().decode("utf-8"))

        with ThreadPoolExecutor(2) as executor:
            kq1 = executor.submit(goi)
            kq2 = executor.submit(goi)
            r1, r2 = kq1.result(timeout=25), kq2.result(timeout=25)
        self.assertTrue(r1["ok"] and r2["ok"])
        p1, p2 = Path(r1["tep_sach"]), Path(r2["tep_sach"])
        self.assertNotEqual(p1, p2)
        self.assertTrue(p1.is_file() and p2.is_file())
        self.assertEqual(tep.read_bytes(), truoc)

    def test_tai_lai_trang_nhieu_ket_noi_cung_luc_khong_bi_cat(self):
        server = self._bat_may_chu()
        cong = server.server_port
        # Trình duyệt mở tới 6 kết nối một lúc, cộng yêu cầu của trang cũ chưa xong khi tải lại.
        cho = [socket.create_connection(("127.0.0.1", cong), timeout=5) for _ in range(11)]
        try:
            with socket.create_connection(("127.0.0.1", cong), timeout=5) as sock:
                try:
                    sock.sendall(f"GET /giao_dien.js HTTP/1.1\r\nHost: 127.0.0.1:{cong}\r\n\r\n".encode("ascii"))
                    dau = sock.recv(64)
                except OSError:
                    dau = b""
            self.assertIn(b" 200 ", dau)
        finally:
            for s in cho:
                s.close()

    def test_han_doc_http_gioi_han_dong_thoi_va_han_tac_vu(self):
        with patch.object(may_chu, "TOI_DA_KET_NOI", 1):
            server = self._bat_may_chu()
        cong = server.server_port
        token = server.ung_dung.token

        def cho_may_chu_ranh():
            # Phản hồi có thể tới trước khi luồng máy chủ nhả chỗ kết nối.
            self.assertTrue(server.cho_trong.acquire(timeout=2))
            server.cho_trong.release()

        with patch.object(may_chu, "HAN_DOC_HTTP", 0.25):
            raw = (
                f"POST /api/cau-hinh HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{cong}\r\n"
                f"Content-Type: application/json\r\n"
                f"X-Bo-Token: {token}\r\n"
                f"Content-Length: 50\r\n"
                f"Connection: close\r\n\r\n"
                f'{{"a":'
            ).encode("ascii")
            with socket.create_connection(("127.0.0.1", cong), timeout=5) as sock:
                sock.settimeout(3)
                sock.sendall(raw)
                phan_hoi = sock.recv(4096)
            self.assertIn(b" 408 ", phan_hoi.splitlines()[0])

        cho_may_chu_ranh()
        with socket.create_connection(("127.0.0.1", cong), timeout=5) as giu:
            giu.sendall(f"GET /api/trang-thai HTTP/1.1\r\nHost: 127.0.0.1:{cong}\r\n".encode("ascii"))
            time.sleep(0.1)
            with socket.create_connection(("127.0.0.1", cong), timeout=5) as thu_hai:
                thu_hai.settimeout(2)
                try:
                    thu_hai.sendall(
                        f"GET /api/trang-thai HTTP/1.1\r\nHost: 127.0.0.1:{cong}\r\n"
                        f"X-Bo-Token: {token}\r\nConnection: close\r\n\r\n".encode("ascii")
                    )
                    du_lieu = thu_hai.recv(1024)
                except OSError:
                    du_lieu = b""
                self.assertEqual(du_lieu, b"")

        cho_may_chu_ranh()
        http = build_opener(ProxyHandler({}))
        with (patch.object(may_chu, "HAN_TAC_VU", 0.25),
              patch.object(may_chu, "lenh_tac_vu",
                           return_value=[sys.executable, "-I", "-u", "-B", "-c", "import time; time.sleep(5)"])):
            req = Request(
                f"http://127.0.0.1:{cong}/api/kiem-file/cong-thuc",
                data=b'{"duong_dan": "mau.xlsx"}',
                headers={"Content-Type": "application/json", "X-Bo-Token": token},
            )
            with self.assertRaises(HTTPError) as err:
                http.open(req, timeout=5)
            self.assertEqual(err.exception.code, 504)
            err.exception.close()
        self.assertFalse(list(self.phien.glob("tac-vu-*")) if self.phien.exists() else [])

        cho_may_chu_ranh()
        req_so = Request(
            f"http://127.0.0.1:{cong}/api/kiem-file/cong-thuc",
            data=b'{"duong_dan": "khong-co.xlsx"}',
            headers={"Content-Type": "application/json", "X-Bo-Token": token},
        )
        with self.assertRaises(HTTPError) as err:
            http.open(req_so, timeout=5)
        self.assertEqual(err.exception.code, 400)
        err.exception.close()
