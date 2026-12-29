"""Kiểm thử cho tools/quet_goi_tang.py."""
import hashlib
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from shutil import rmtree
from uuid import uuid4

from tools.quet_goi_tang import (
    DANH_SACH_TRANG_NHI_PHAN,
    LUAT,
    bam_sha256_theo_doan,
    main,
    quet_repo,
)


class TestQuetGoiTang(unittest.TestCase):
    def _tao_repo(self, tep_dict):
        goc = Path(__file__).resolve().parents[1] / "out" / f"test_quet_{uuid4().hex}"
        goc.mkdir(parents=True)
        self.addCleanup(rmtree, goc)
        for rel, noi_dung in tep_dict.items():
            p = goc / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(noi_dung, bytes):
                p.write_bytes(noi_dung)
            else:
                p.write_text(noi_dung, encoding="utf-8")
        return goc

    def test_so_dai_bat_va_khong_nham(self):
        so_7 = "123" + "4567"
        goc = self._tao_repo({
            "co_loi.txt": f"ma so {so_7} o day\n",
            "sach.txt": "ma so 123456 va 999999 la an toan\n",
        })
        vp, loi = quet_repo(goc)
        self.assertEqual(loi, [])
        luat_co_loi = [x for x in vp if x.tep == "co_loi.txt" and x.luat == "so_dai"]
        self.assertEqual(len(luat_co_loi), 1)
        self.assertNotIn(so_7, luat_co_loi[0].trich)
        self.assertEqual([x for x in vp if x.tep == "sach.txt"], [])

    def test_sdt_vn_bat_va_khong_nham(self):
        sdt = "09" + "1234" + "5678"
        sdt_dau = "+84 " + "38." + "123." + "4567"
        goc = self._tao_repo({
            "co_loi.txt": f"lien he {sdt} hoac {sdt_dau}\n",
            "sach.txt": "so 012345 va ma 100200 khong phai sdt\n",
        })
        vp, loi = quet_repo(goc)
        self.assertEqual(loi, [])
        sdt_vp = [x for x in vp if x.tep == "co_loi.txt" and x.luat == "sdt_vn"]
        self.assertEqual(len(sdt_vp), 2)
        for item in sdt_vp:
            self.assertNotIn(sdt, item.trich)
        self.assertEqual([x for x in vp if x.tep == "sach.txt"], [])

    def test_email_bat_va_khong_nham(self):
        mail = "ky.su" + "@" + "congty.vn"
        goc = self._tao_repo({
            "co_loi.txt": f"gui ve {mail}\n",
            "sach.txt": "nhac @ten_nguoi va chuoi a@khongduoi\n",
        })
        vp, loi = quet_repo(goc)
        self.assertEqual(loi, [])
        em = [x for x in vp if x.luat == "email"]
        self.assertEqual(len(em), 1)
        self.assertEqual(em[0].tep, "co_loi.txt")
        self.assertNotIn(mail, em[0].trich)
        self.assertEqual([x for x in vp if x.tep == "sach.txt"], [])

    def test_duong_dan_o_dia_bat_ngoai_docs_va_bo_qua_trong_docs(self):
        duong_dan = "D:" + "\\" + "DuAn" + "\\" + "file.xlsx"
        goc = self._tao_repo({
            "src/app.py": f'PATH = r"{duong_dan}"\n',
            "docs/vi_du.md": f"Vi du duong dan: `{duong_dan}`\n",
            "src/sach.py": 'PATH = "tools/file.xlsx"\n',
        })
        vp, loi = quet_repo(goc)
        self.assertEqual(loi, [])
        dd = [x for x in vp if x.luat == "duong_dan_o_dia"]
        self.assertEqual(len(dd), 1)
        self.assertEqual(dd[0].tep, "src/app.py")
        self.assertNotIn("DuAn", dd[0].trich)

    def test_tu_khoa_nhay_cam_bat_va_khong_nham(self):
        dong_loi_1 = "api_" + "key = 'sk-test-xyz99'"
        dong_loi_2 = "pass" + "word: MatKhau123"
        dong_sach = "pass" + "word = None\n" + "tok" + "en = ''\nkhong luu secret o day\n"
        goc = self._tao_repo({
            "cau_hinh.py": f"{dong_loi_1}\n{dong_loi_2}\n",
            "sach.py": dong_sach,
        })
        vp, loi = quet_repo(goc)
        self.assertEqual(loi, [])
        tk = [x for x in vp if x.luat == "tu_khoa_nhay_cam"]
        self.assertEqual(len(tk), 2)
        self.assertTrue(all(x.tep == "cau_hinh.py" for x in tk))
        self.assertTrue(all("sk-test" not in x.trich and "MatKhau" not in x.trich for x in tk))
        self.assertEqual([x for x in vp if x.tep == "sach.py"], [])

    def test_dau_du_an_theo_json_va_cho_phep(self):
        goc = self._tao_repo({
            "co_dau.txt": "Bao cao Du An Alpha thang 5\n",
            "duoc_phep.txt": "Mau chuan Du An Alpha (gia lap)\n",
            "sach.txt": "Noi dung trung tinh\n",
        })
        dau_file = goc / "dau.json"
        dau_file.write_text(
            json.dumps({"cam": ["Dự Án Alpha"], "cho_phep": ["Du An Alpha (gia lap)"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        vp, loi = quet_repo(
            goc,
            dau={"cam": ["Dự Án Alpha"], "cho_phep": ["Du An Alpha (gia lap)"]},
            bo_qua_tep=(dau_file,),
        )
        self.assertEqual(loi, [])
        dau_vp = [x for x in vp if x.luat == "dau_du_an"]
        self.assertEqual(len(dau_vp), 1)
        self.assertEqual(dau_vp[0].tep, "co_dau.txt")

    def test_tep_nhay_cam_bat_va_khong_nham(self):
        goc = self._tao_repo({
            ".env": "A=1\n",
            "cau_hinh.local.json": "{}\n",
            "tg_config_test.json": "{}\n",
            "config.json": "{}\n",
            "env_mau.txt": "A=1\n",
        })
        vp, loi = quet_repo(goc)
        self.assertEqual(loi, [])
        ten_vp = sorted(x.tep for x in vp if x.luat == "tep_nhay_cam")
        self.assertEqual(ten_vp, [".env", "cau_hinh.local.json", "tg_config_test.json"])

    def test_tep_nhi_phan_ben_thu_ba_bat_va_khong_nham(self):
        goc = self._tao_repo({
            "bin/lib.dll": b"\x00\x01",
            "cad/tien_ich.vlx": b"\x00\x02",
            "excel/bo_sung.xla": b"\x00\x03",
            "excel/mau.xlsm": b"\x00\x04",
            "excel/mau.xlsx": b"\x00\x05",
            "README.md": "Sach\n",
        })
        vp, loi = quet_repo(goc)
        self.assertEqual(loi, [])
        ten_vp = sorted(x.tep for x in vp if x.luat == "tep_nhi_phan_ben_thu_ba")
        self.assertEqual(ten_vp, ["bin/lib.dll", "cad/tien_ich.vlx", "excel/bo_sung.xla", "excel/mau.xlsm"])

    def test_bo_qua_thu_muc_mac_dinh_va_ma_thoat_cli(self):
        so_7 = "987" + "6543"
        goc = self._tao_repo({
            "out/bao_cao.txt": f"so {so_7}\n",
            ".git/config": f"so {so_7}\n",
            "__pycache__/tam.txt": f"so {so_7}\n",
            "sach.txt": "khong co vi pham\n",
        })
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main([str(goc)])
        self.assertEqual(code, 0)
        self.assertIn("Sạch", buf.getvalue())

        (goc / "co_loi.txt").write_text(f"so {so_7}\n", encoding="utf-8")
        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            code2 = main([str(goc)])
        self.assertEqual(code2, 1)
        self.assertIn("tệp:dòng | luật | trích đã che", buf2.getvalue())
        self.assertIn("so_dai", buf2.getvalue())
        self.assertNotIn(so_7, buf2.getvalue())

    def test_tat_ca_luat_nam_trong_dict(self):
        mong_doi = {
            "so_dai",
            "sdt_vn",
            "email",
            "duong_dan_o_dia",
            "tu_khoa_nhay_cam",
            "dau_du_an",
            "tep_nhay_cam",
            "tep_nhi_phan_ben_thu_ba",
        }
        self.assertTrue(mong_doi.issubset(set(LUAT.keys())))

    def test_danh_sach_trang_zalo_sync_exe(self):
        self.assertEqual(
            DANH_SACH_TRANG_NHI_PHAN,
            {"ngoai/ZaloSync/ZaloSync.exe": "181eaff934620926c4518c44c9fcfff3b633214a258f1fb4cb363c981397f040"},
        )
        noi_dung_mau = b"MZ\x00\x01" + b"du_lieu_nhi_phan_mau" * 20
        ma_mau = hashlib.sha256(noi_dung_mau).hexdigest()

        # 1. Đúng đường dẫn và đúng mã băm -> qua
        goc_ok = self._tao_repo({"ngoai/ZaloSync/ZaloSync.exe": noi_dung_mau})
        self.assertEqual(
            bam_sha256_theo_doan(goc_ok / "ngoai/ZaloSync/ZaloSync.exe", kich_thuoc_doan=16),
            ma_mau,
        )
        vp_ok, loi_ok = quet_repo(goc_ok, danh_sach_trang={"ngoai/ZaloSync/ZaloSync.exe": ma_mau})
        self.assertEqual(loi_ok, [])
        self.assertEqual(vp_ok, [])

        # 2. Đúng đường dẫn nhưng sai mã băm -> bị chặn
        goc_sai_bam = self._tao_repo({"ngoai/ZaloSync/ZaloSync.exe": b"MZ\x00sai_noi_dung"})
        vp_sai, loi_sai = quet_repo(goc_sai_bam)
        self.assertEqual(loi_sai, [])
        self.assertEqual(
            [(x.tep, x.luat) for x in vp_sai],
            [("ngoai/ZaloSync/ZaloSync.exe", "tep_nhi_phan_ben_thu_ba")],
        )

        # 3. Tệp .exe khác (dù có cùng nội dung/mã băm) -> vẫn bị chặn
        goc_exe_khac = self._tao_repo({
            "ngoai/ZaloSync/Khac.exe": noi_dung_mau,
            "tools/tien_ich.exe": noi_dung_mau,
        })
        vp_khac, loi_khac = quet_repo(goc_exe_khac, danh_sach_trang={"ngoai/ZaloSync/ZaloSync.exe": ma_mau})
        self.assertEqual(loi_khac, [])
        self.assertEqual(
            sorted(x.tep for x in vp_khac if x.luat == "tep_nhi_phan_ben_thu_ba"),
            ["ngoai/ZaloSync/Khac.exe", "tools/tien_ich.exe"],
        )

        # 4. Thiếu tệp ngoai/ZaloSync/ZaloSync.exe -> không lỗi
        goc_thieu = self._tao_repo({"README.md": "Khong co file exe.\n"})
        vp_thieu, loi_thieu = quet_repo(goc_thieu)
        self.assertEqual(loi_thieu, [])
        self.assertEqual(vp_thieu, [])


if __name__ == "__main__":
    unittest.main()
