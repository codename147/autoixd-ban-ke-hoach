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
from modules.tra_cuu_ho_so import module as mod_tra_cuu
from tools import nhat_ky_cong_truong, project_contamination_guard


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

    def test_4_tra_cuu_nhat_ky_khong_khop_nham_cong_voi_cong(self):
        ds_tin = [
            {"ngay": "2026-12-20", "gio": "08:00", "nhom_zalo": "Nhom A", "cong_truong": "ct1",
             "noi_dung": "Thi công mặt đường công trình và công ty họp giao ban."},
            {"ngay": "2026-12-21", "gio": "09:00", "nhom_zalo": "Nhom A", "cong_truong": "ct1",
             "noi_dung": "Đổ bê tông đáy cống hộp Km45."},
        ]
        ctx = SimpleNamespace(cau_hinh={"cong_truong": [{"id": "ct1", "ten": "CT 1"}]})
        with patch.object(mod_tra_cuu, "_doc_so_cong_truong", return_value=ds_tin):
            kq = mod_tra_cuu._tim_trong_nhat_ky(ctx, "cống")
        self.assertEqual(len(kq), 1)
        self.assertIn("cống hộp", kq[0]["doan_trich"])

    def test_5_zalo_tai_zip_hong_tra_loi_nhat_ky(self):
        with tempfile.TemporaryDirectory() as tam:
            with self.assertRaises(nhat_ky_cong_truong.LoiNhatKy):
                nhat_ky_cong_truong.tai_len_bao_cao("hong.zip", b"not-a-valid-zip", Path(tam))


if __name__ == "__main__":
    unittest.main()
