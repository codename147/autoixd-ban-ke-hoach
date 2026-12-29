"""Cổng app ngoài bận thì tự sang cổng trống."""
import socket
import unittest

from app.chay_app_ngoai import AppNgoai


class TestDoiCong(unittest.TestCase):
    def test_doi_cong_khi_ban(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            cong = sock.getsockname()[1]
            app = AppNgoai(".", ["x", "--cong", str(cong)], cong, doi_cong=True)
            self.assertTrue(app._sang_cong_khac())
            self.assertNotEqual(app.dia_chi[1], cong)
            self.assertEqual(app.lenh[-1], str(app.dia_chi[1]))
            self.assertFalse(AppNgoai(".", ["x"], cong, doi_cong=True)._sang_cong_khac())
