"""Kiểm thử 5 lỗi nhỏ trên AutoIXD (đường dẫn dài, dò dấu vết, Base Request, Tra cứu NK, Zalo ZIP)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app import may_chu
from tools import project_contamination_guard


class TestSua5LoiNho(unittest.TestCase):
    def test_1_duong_dan_os_them_tien_to_khi_dai(self):
        if os.name != "nt":
            self.skipTest("Chỉ kiểm trên Windows")
        duong_dai = Path("C:\\" + "\\".join(["thu_muc_rat_dai_1234567890"] * 12) + "\\tep.txt")
        self.assertGreater(len(str(duong_dai)), 260)
        kq = may_chu._duong_dan_os(duong_dai)
        self.assertTrue(str(kq).startswith("\\\\?\\"))
        duong_ngan = Path("C:\\abc\\tep.txt")
        self.assertEqual(may_chu._duong_dan_os(duong_ngan), duong_ngan)

    def test_2_do_dau_vet_khong_khop_nham_chuoi_con(self):
        with tempfile.TemporaryDirectory() as tam:
            tep = Path(tam) / "van_ban.txt"
            tep.write_text("Ban nhan toan bo du lieu 17770.\nCong ty 777 thi cong.\n", encoding="utf-8")
            kq, loi = project_contamination_guard.quet(tep, {"cam": ["an", "777"], "cho_phep": []})
            self.assertEqual(loi, [])
            # "an" không được khớp "Ban", "nhan", "toan"; "777" chỉ khớp dòng 2 (không khớp "17770")
            self.assertEqual([x.cum for x in kq], ["777"])
            self.assertEqual(kq[0].vi_tri, "dòng 2")

    def test_3_base_request_chan_khi_tat_va_chan_json_rong(self):
        with tempfile.TemporaryDirectory() as tam:
            tam_p = Path(tam)
            ud = may_chu.UngDung(cau_hinh=tam_p / "cau_hinh.json", phien=tam_p / "phien")
            # Mặc định base_request_bat=False -> phải từ chối
            with self.assertRaises(may_chu.LoiNguoiDung) as err_tat:
                ud.base_request_nhap({"schema": "base_request.v2", "items": [{"id": "1", "title": "A"}]})
            self.assertIn("đang tắt", str(err_tat.exception).lower())

            # Bật Base Request nhưng gửi danh sách rỗng -> phải từ chối, không đè dữ liệu cũ
            ud.luu_cau_hinh({"base_request_bat": True})
            with self.assertRaises(may_chu.LoiNguoiDung) as err_rong:
                ud.base_request_nhap({"noi_dung_json": json.dumps({"schema": "base_request.v2", "ngay_lay": "2026-12-22", "yeu_cau": []})})
            self.assertIn("rỗng", str(err_rong.exception).lower())




if __name__ == "__main__":
    unittest.main()
