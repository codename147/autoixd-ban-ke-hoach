"""Kiểm ranh giới đường dẫn và đích mở bằng tệp giả lập."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from app import may_chu


class TestDuongDan(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_g5f_path_{uuid4().hex}"
        self.goc.mkdir()
        self.config = self.goc / "cau_hinh.json"
        self.phien = self.goc / "phien"
        self.app = may_chu.UngDung(self.config, self.phien)


    def test_unc_bi_chan_truoc_khi_resolve(self):
        for tep in (r"/\may-mau\share\mau.csv", r"\/may-mau/share/mau.csv"):
            with (self.subTest(tep=tep),
                  patch.object(Path, "resolve", side_effect=AssertionError("Không được tra cứu UNC"))):
                with self.assertRaises(may_chu.LoiNguoiDung):
                    may_chu.duong_dan(tep)

    def test_cau_hinh_khong_tu_cap_quyen_doc_goc_o(self):
        tep = self.goc / "mau.csv"
        tep.touch()
        for khoa in ("du_lieu", "nhat_ky_zalo"):
            with self.subTest(khoa=khoa):
                with self.assertRaises(may_chu.LoiNguoiDung):
                    self.app.luu_cau_hinh({khoa: self.goc.anchor})
        self.config.write_text(json.dumps({"du_lieu": self.goc.anchor}), encoding="utf-8")
        with self.assertRaises(may_chu.LoiNguoiDung), self.app.tep_vao({"duong_dan": str(tep)}, {".csv"}):
            pass

    def tao_lien_ket(self, lien_ket, dich):
        if os.name == "nt":
            subprocess.run(
                f'cmd.exe /d /s /c "mklink /J "{lien_ket}" "{dich}""',
                check=True, capture_output=True, timeout=10,
            )
        else:
            lien_ket.symlink_to(dich, target_is_directory=True)

    def test_chan_junction_khi_doc_va_ghi(self):
        du_lieu = self.goc / "du_lieu"
        dich = self.goc / "dich"
        du_lieu.mkdir()
        dich.mkdir()
        tep = dich / "mau.csv"
        tep.write_text("mau", encoding="utf-8")
        lien_ket = du_lieu / "lien_ket"
        self.tao_lien_ket(lien_ket, dich)
        self.app.luu_cau_hinh({"du_lieu": str(du_lieu)})
        with (self.assertRaises(may_chu.LoiNguoiDung),
              self.app.tep_vao({"duong_dan": str(lien_ket / tep.name)}, {".csv"})):
            pass
        self.config.write_text(json.dumps({"du_lieu": str(lien_ket)}), encoding="utf-8")
        with self.assertRaises(may_chu.LoiNguoiDung), self.app.tep_vao({"duong_dan": str(tep)}, {".csv"}):
            pass
        self.tao_lien_ket(self.phien, dich)
        with self.assertRaises(may_chu.LoiNguoiDung):
            self.app.thu_muc_moi()
        ghi_qua_lien_ket = may_chu.UngDung(lien_ket / "ghi.json", self.goc / "phien_khac")
        with self.assertRaises(may_chu.LoiNguoiDung):
            ghi_qua_lien_ket.luu_cau_hinh({"mo_cung_windows": True})
        self.assertEqual(list(dich.iterdir()), [tep])
        self.assertEqual(tep.read_text(encoding="utf-8"), "mau")

