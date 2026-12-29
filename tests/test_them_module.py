import json
import sys
import tempfile
import unittest
from pathlib import Path

GOC = Path(__file__).resolve().parents[1]
if str(GOC) not in sys.path:
    sys.path.insert(0, str(GOC))

from app import quan_ly_module, them_module  # noqa: E402
from app.them_module import LoiThemModule  # noqa: E402


class TestThemModule(unittest.TestCase):
    def setUp(self):
        self.tam = tempfile.TemporaryDirectory(dir=str(GOC / "out") if (GOC / "out").is_dir() else None)
        self.addCleanup(self.tam.cleanup)
        self.goc = Path(self.tam.name).resolve() / "code_nguoi_dung"
        (self.goc / "node_modules").mkdir(parents=True)
        (self.goc / "app.py").write_text("print('xin chao')\n", encoding="utf-8")
        (self.goc / "README.md").write_text("# Công cụ thử\nChạy app.py\n", encoding="utf-8")
        (self.goc / ".env").write_text("MAT_KHAU=khong_duoc_doc\n", encoding="utf-8")
        (self.goc / "api_key.txt").write_text("khong_duoc_doc\n", encoding="utf-8")
        (self.goc / "node_modules" / "x.js").write_text("// bo qua\n", encoding="utf-8")
        self.tt = them_module.doc_thu_muc(str(self.goc))

    def ai(self, **ghi_de):
        du_lieu = {"phu_hop": True, "ly_do": "Có app.py lắng nghe cổng 8800.", "id": "Cong Cu Thu!",
                   "ten": "Công cụ thử", "nhom": "QS", "mo_ta": "Công cụ thử của người dùng.",
                   "lenh": ["python", "-u", "app.py"], "cong": 8800, "ghi_chu": ""}
        du_lieu.update(ghi_de)
        return du_lieu

    def test_doc_thu_muc_bo_qua_tep_nhay_cam_va_thu_muc_phu(self):
        self.assertEqual(sorted(self.tt["cay"]), ["README.md", "app.py"])
        noi_dung = " ".join(d["noi_dung"] for d in self.tt["doan"])
        self.assertNotIn("khong_duoc_doc", noi_dung)
        self.assertIn("xin chao", noi_dung)
        for sai in ("", "relative\\dir", "C:\\khong\\ton\\tai\\xyz", None):
            with self.assertRaises(LoiThemModule):
                them_module.doc_thu_muc(sai)

    def test_prompt_khong_chua_tep_bi_mat_va_co_khung_json(self):
        prompt = them_module.tao_prompt(self.tt)
        self.assertNotIn("khong_duoc_doc", prompt)
        self.assertIn('"phu_hop"', prompt)
        self.assertIn("app.py", prompt)

    def test_de_xuat_hop_le_doi_thanh_duong_dan_tuyet_doi(self):
        kq = them_module.kiem_de_xuat(self.ai(), self.tt, 8765, {"cat_thep", "cong_cu_thu"})
        self.assertTrue(kq["phu_hop"])
        self.assertEqual(kq["id"], "cong_cu_thu_2")  # chuẩn hoá và tránh trùng
        self.assertEqual(kq["lenh"][:2], ["python", "-u"])
        self.assertEqual(Path(kq["lenh"][2]), self.goc / "app.py")
        self.assertEqual(kq["nhom"], "QS")
        self.assertEqual(kq["cong"], 8800)

    def test_nhom_la_chon_duoc_va_nhom_la_ve_khac(self):
        for nhom in ("QS", "KCS", "Nội nghiệp", "Khác"):
            self.assertEqual(them_module.kiem_de_xuat(self.ai(nhom=nhom), self.tt, 8765)["nhom"], nhom)
        self.assertEqual(them_module.kiem_de_xuat(self.ai(nhom="Bất kỳ"), self.tt, 8765)["nhom"], "Khác")

    def test_tu_choi_de_xuat_nguy_hiem(self):
        sai = [
            self.ai(lenh=["python", "-c", "print(1)"]),
            self.ai(lenh=["python", "-m", "http.server"]),
            self.ai(lenh=["cmd", "/c", "app.py"]),
            self.ai(lenh=["powershell", "app.py"]),
            self.ai(lenh=["python", "..\\ngoai.py"]),
            self.ai(lenh=["python", "khong_co_tep.py"]),
            self.ai(cong=8765),
            self.ai(cong=80),
            self.ai(cong="8800"),
            self.ai(lenh="python app.py"),
        ]
        for du_lieu in sai:
            with self.subTest(du_lieu=du_lieu):
                with self.assertRaises(LoiThemModule):
                    them_module.kiem_de_xuat(du_lieu, self.tt, 8765)
        with self.assertRaises(LoiThemModule):
            them_module.kiem_de_xuat(["khong", "phai", "dict"], self.tt, 8765)

    def test_tep_ngoai_thu_muc_code_bi_tu_choi(self):
        ngoai = self.goc.parent / "ngoai.py"
        ngoai.write_text("print(1)\n", encoding="utf-8")
        with self.assertRaises(LoiThemModule):
            them_module.kiem_de_xuat(self.ai(lenh=["python", str(ngoai)]), self.tt, 8765)

    def test_ai_noi_khong_phu_hop(self):
        kq = them_module.kiem_de_xuat({"phu_hop": False, "ly_do": "Chỉ là script chạy một lần."}, self.tt, 8765)
        self.assertEqual(kq, {"phu_hop": False, "ly_do": "Chỉ là script chạy một lần."})
        with self.assertRaises(LoiThemModule):
            them_module.kiem_de_xuat({"phu_hop": "co"}, self.tt, 8765)

    def test_ghi_module_hop_le_khong_ghi_de_va_khong_sua_code_nguoi_dung(self):
        de_xuat = them_module.kiem_de_xuat(self.ai(), self.tt, 8765)
        # người dùng đổi nhóm sang Nội nghiệp trên giao diện
        de_xuat["nhom"] = "Nội nghiệp"
        muc = them_module.chuan_hoa_de_xuat_nguoi_dung(de_xuat, 8765, {"cat_thep"})
        truoc = sorted(p.name for p in self.goc.iterdir())
        goc_nd = self.goc.parent / "modules_nguoi_dung"
        thu_muc = them_module.ghi_module(muc, str(self.goc), goc_nd)
        self.assertEqual(sorted(p.name for p in self.goc.iterdir()), truoc)  # code người dùng không đổi
        manifest = json.loads((thu_muc / "module.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["nhom"], "Nội nghiệp")
        self.assertEqual(manifest["chay"]["dia_chi"], "http://127.0.0.1:8800")
        self.assertFalse(manifest["bat_mac_dinh"])
        # app nhận module này như module hợp lệ
        quan_ly_module.kiem_manifest(manifest, manifest["id"], thu_muc)
        danh_sach = quan_ly_module.quet(goc_nd.parent / "khong_co", thu_muc_them=[thu_muc])
        self.assertFalse(danh_sach[manifest["id"]].loi)
        self.assertIsNotNone(danh_sach[manifest["id"]].app_ngoai)
        with self.assertRaises(FileExistsError):
            them_module.ghi_module(muc, str(self.goc), goc_nd)

    def test_nguoi_dung_sua_sai_bi_chan(self):
        de_xuat = them_module.kiem_de_xuat(self.ai(), self.tt, 8765)
        for ghi_de in ({"id": "Sai Ma"}, {"nhom": "Khác nữa"}, {"ten": ""}, {"cong": 8765},
                       {"lenh": ["python", "-c", "x"]}, {"lenh": ["python", "tuong_doi.py"]}):
            with self.subTest(ghi_de=ghi_de):
                with self.assertRaises(LoiThemModule):
                    them_module.chuan_hoa_de_xuat_nguoi_dung({**de_xuat, **ghi_de}, 8765)
        with self.assertRaises(LoiThemModule):
            them_module.chuan_hoa_de_xuat_nguoi_dung(de_xuat, 8765, {de_xuat["id"]})


    def test_che_gia_tri_bi_mat_truoc_khi_gui_ai(self):
        ma_khoa = "sk-" + "a1b2c3d4e5f6g7h8i9j0k1l2"
        (self.goc / "cau_hinh.py").write_text(
            f'password = "MatKhauThat123"\nTOKEN: "abcdefghijk"\nkhoa = "{ma_khoa}"\nport = 8800\n', encoding="utf-8")  # gitguard:ignore
        (self.goc / "khoa.py").write_text("-----BEGIN RSA PRIVATE KEY-----\nxxxx\n", encoding="utf-8")  # gitguard:ignore
        tt = them_module.doc_thu_muc(str(self.goc))
        gop = " ".join(d["noi_dung"] for d in tt["doan"])
        for ro_ri in ("MatKhauThat123", "abcdefghijk", ma_khoa, "BEGIN RSA PRIVATE KEY"):
            self.assertNotIn(ro_ri, gop)
        self.assertIn("port = 8800", gop)
        self.assertNotIn("khoa.py", [d["tep"] for d in tt["doan"]])

    def test_thu_muc_cam(self):
        for sai in (self.goc.anchor, str(Path.home() / "AppData" / "Local"), str(Path.home() / ".ssh"),
                    "C:\\Windows\\System32"):
            with self.subTest(sai=sai):
                with self.assertRaises(LoiThemModule):
                    them_module.doc_thu_muc(sai)

    def test_lenh_chi_chay_tep_trong_thu_muc_code_va_khong_nap_ma_ngoai(self):
        de_xuat = them_module.kiem_de_xuat(self.ai(), self.tt, 8765)
        ngoai = self.goc.parent / "ngoai.py"
        ngoai.write_text("print(1)\n", encoding="utf-8")
        with self.assertRaises(LoiThemModule):
            them_module.chuan_hoa_de_xuat_nguoi_dung({**de_xuat, "lenh": ["python", str(ngoai)]}, 8765, (), self.goc)
        with self.assertRaises(LoiThemModule):
            them_module.chuan_hoa_de_xuat_nguoi_dung(
                {**de_xuat, "lenh": ["node", "--require", str(ngoai), str(self.goc / "app.py")]}, 8765, (), self.goc)
        them_module.chuan_hoa_de_xuat_nguoi_dung(de_xuat, 8765, (), self.goc)

    def test_chi_mot_yeu_cau_ai_moi_luc(self):
        self.assertTrue(them_module.KHOA_DE_XUAT.acquire(blocking=False))
        try:
            self.assertFalse(them_module.KHOA_DE_XUAT.acquire(blocking=False))
        finally:
            them_module.KHOA_DE_XUAT.release()

if __name__ == "__main__":
    unittest.main()
