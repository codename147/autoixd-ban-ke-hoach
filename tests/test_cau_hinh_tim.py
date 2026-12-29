"""Kiểm tự tìm trong cây giả và gọi route trong bộ nhớ."""
import io
import json
import shutil
import sys
import unittest
from pathlib import Path
from threading import Event, current_thread
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from app import cau_hinh_tim, may_chu
from modules.tra_cuu_ho_so import module as mod_tchs


class TestCauHinhTim(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / f".test-cau-hinh-tim-{uuid4().hex}"
        self.goc.mkdir()
        self.addCleanup(shutil.rmtree, self.goc)
        self.enterContext(patch.object(may_chu, "GOC", self.goc))
        self.enterContext(patch.dict(may_chu.os.environ, {
            "USERPROFILE": str(self.goc / "nguoi-dung"), "BO_BOC_KL": "", "BO_CONG_CU": "",
        }))
        self.enterContext(patch.object(cau_hinh_tim, "_o_co_dinh", return_value=[self.goc]))
        self.app = may_chu.UngDung(self.goc / "cau_hinh.json", self.goc / "phien")

    def tao_thu_muc(self, ten):
        tep = self.goc / ten
        tep.mkdir(parents=True, exist_ok=True)
        return tep

    def post(self, route, du_lieu, *, xac_thuc=True):
        noi_dung = json.dumps(du_lieu).encode()
        yeu_cau = (
            f"POST /api/cau-hinh/{route} HTTP/1.0\r\nHost: localhost:8765\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(noi_dung)}\r\n"
        )
        if xac_thuc:
            yeu_cau += f"X-Bo-Token: {self.app.token}\r\n"
        xu_ly = may_chu.XuLy.__new__(may_chu.XuLy)
        xu_ly.server = SimpleNamespace(ung_dung=self.app, server_port=8765)
        xu_ly.rfile = io.BytesIO(yeu_cau.encode() + b"\r\n" + noi_dung)
        xu_ly.wfile = io.BytesIO()
        xu_ly.dong_doc = Mock()
        xu_ly.han_doc = float("inf")
        xu_ly.handle_one_request()
        header, body = xu_ly.wfile.getvalue().split(b"\r\n\r\n", 1)
        return int(header.split()[1]), json.loads(body)

    def test_tim_theo_ten_mau_tren_o_gia(self):
        mong_doi = {
            "du_lieu": self.tao_thu_muc("Tools/nhom/BocKhoiLuong"),
            "tra_cuu": self.tao_thu_muc("Tools/tra-cuu"),
            "cad": self.tao_thu_muc("Tools/CAD"),
            "nhat_ky_zalo": self.tao_thu_muc("ZaloSync/baocao"),
            "dung_de": self.tao_thu_muc("Tools/bo-cong-cu-dung-de"),
        }
        de_xuat = cau_hinh_tim.tim(cac_o=[self.goc])
        self.assertEqual({k: d["duong_dan"] for k, d in de_xuat.items()},
                         {k: str(tep) for k, tep in mong_doi.items()})
        self.assertTrue(all(d["ly_do"] for d in de_xuat.values()))

    def test_khong_tim_thay_tra_none(self):
        self.tao_thu_muc("khac/cad")  # Nằm ngoài các gốc mẫu trên ổ.
        de_xuat = cau_hinh_tim.tim(cac_o=[self.goc])
        self.assertEqual(set(de_xuat), {*may_chu.THU_MUC, "dung_de"})
        self.assertTrue(all(d["duong_dan"] is None for d in de_xuat.values()))

    def test_gioi_han_do_sau(self):
        thu_muc = self.tao_thu_muc("Tools/a/b/cad")
        nong = cau_hinh_tim.tim(cac_o=[self.goc], do_sau=2)
        sau = cau_hinh_tim.tim(cac_o=[self.goc], do_sau=3)
        self.assertIsNone(nong["cad"]["duong_dan"])
        self.assertEqual(sau["cad"]["duong_dan"], str(thu_muc))

    def test_gioi_han_so_muc(self):
        thu_muc = self.tao_thu_muc("Tools/a/cad")
        it = cau_hinh_tim.tim(cac_o=[self.goc], so_muc=1)
        du = cau_hinh_tim.tim(cac_o=[self.goc], so_muc=2)
        self.assertIsNone(it["cad"]["duong_dan"])
        self.assertEqual(du["cad"]["duong_dan"], str(thu_muc))

    def test_gioi_han_thoi_gian(self):
        with patch.object(cau_hinh_tim, "monotonic", side_effect=[0, 0, 0.02]):
            with self.assertRaises(TimeoutError):
                cau_hinh_tim.tim(cac_o=[self.goc], gioi_han=0.01)

    def test_route_de_xuat_chi_vi_tri_tin_cay_va_khong_luu(self):
        cad = self.tao_thu_muc("out/CAD")
        self.tao_thu_muc("Tools/tra-cuu")  # Đúng tên nhưng nằm ngoài gốc tin cậy.
        zalo = self.tao_thu_muc("nguoi-dung/Documents/ZaloSync/baocao")
        exe = self.goc / "dung-de.exe"
        exe.touch()
        self.app.cong_cu_tin_cay["dung_de"] = str(exe)
        self.assertEqual(self.post("tu-tim", {}, xac_thuc=False)[0], 403)
        ma, noi_dung = self.post("tu-tim", {})
        self.assertEqual(ma, 200)
        de_xuat = noi_dung["de_xuat"]
        self.assertEqual(de_xuat["cad"]["duong_dan"], str(cad))
        self.assertEqual(de_xuat["nhat_ky_zalo"]["duong_dan"], str(zalo))
        self.assertEqual(de_xuat["dung_de"]["duong_dan"], str(exe))
        self.assertIsNone(de_xuat["tra_cuu"]["duong_dan"])
        self.assertFalse(self.app.tep_cau_hinh.exists())

    def _app_tach_rieng(self):
        """App nằm ở ung_dung/, các thư mục người dùng chọn nằm ngoài app."""
        self.enterContext(patch.object(may_chu, "GOC", self.goc / "ung_dung"))
        self.tao_thu_muc("ung_dung")
        return may_chu.UngDung(self.goc / "cau_hinh.json", self.goc / "ung_dung" / "out" / "phien")

    def test_thu_muc_nguoi_dung_chon_thanh_tin_cay(self):
        app = self._app_tach_rieng()
        du_lieu = self.tao_thu_muc("ben_ngoai/du_lieu")
        with self.assertRaises(may_chu.LoiNguoiDung):
            app.duong_dan_du_an(str(du_lieu / "a.json"))
        app.luu_cau_hinh({"du_lieu": str(du_lieu)})
        self.assertEqual(app.duong_dan_du_an(str(du_lieu / "a.json")), du_lieu / "a.json")
        with self.assertRaises(may_chu.LoiNguoiDung):
            app.duong_dan_du_an(str(du_lieu.parent / "b.json"))

    def test_thu_muc_cam_khong_luu_duoc(self):
        app = self._app_tach_rieng()
        ho_so = self.tao_thu_muc("nguoi-dung")
        cam = [self.goc.anchor, str(self.goc), str(self.goc / "ung_dung"), str(self.goc / "ung_dung" / "app"),
               str(ho_so), str(self.tao_thu_muc("nguoi-dung/AppData/x")), str(self.tao_thu_muc("nguoi-dung/.ssh")),
               may_chu.os.environ["SystemRoot"], str(self.goc / "khong-co")]
        for duong_dan in cam:
            with self.subTest(duong_dan=duong_dan), self.assertRaises(may_chu.LoiNguoiDung):
                app.luu_cau_hinh({"du_lieu": duong_dan})

    def test_tra_cuu_ngoai_vung_tin_cay_can_xac_nhan(self):
        app = self._app_tach_rieng()
        tra_cuu = self.tao_thu_muc("ben_ngoai/TraCuuHoSo")
        with self.assertRaises(may_chu.LoiNguoiDung):
            app.luu_cau_hinh({"tra_cuu": str(tra_cuu)})
        self.assertFalse(app._la_cong_cu_tin_cay("tra_cuu", tra_cuu))
        app.luu_cau_hinh({"tra_cuu": str(tra_cuu), "xac_nhan_chay_tra_cuu": True})
        self.assertTrue(app._la_cong_cu_tin_cay("tra_cuu", tra_cuu))
        app.luu_cau_hinh({"tra_cuu": str(tra_cuu)})  # lưu lại đúng giá trị cũ không hỏi nữa
        con = self.tao_thu_muc("ben_ngoai/TraCuuHoSo/con_phu")
        self.assertFalse(app._la_cong_cu_tin_cay("tra_cuu", con))
        with self.assertRaises(may_chu.LoiNguoiDung):
            app.luu_cau_hinh({"tra_cuu": str(con)})

    def test_tra_cuu_cau_hinh_cu_khong_co_dau_xac_nhan(self):
        app = self._app_tach_rieng()
        tra_cuu = self.tao_thu_muc("ben_ngoai/TraCuuHoSo")
        (tra_cuu / "cli_tracuu.py").touch()
        self.enterContext(patch.dict(may_chu.os.environ, {"BO_TRA_CUU": ""}))
        app.cong_cu_tin_cay["tra_cuu"] = ""
        app.tep_cau_hinh.write_text(json.dumps({"tra_cuu": str(tra_cuu)}), encoding="utf-8")
        ctx = may_chu.quan_ly_module.NguCanh(app.phien, app.doc_cau_hinh(), {}, app.goc_tin_cay)
        with self.subTest("module"):
            self.assertIsNone(mod_tchs._tim_thu_muc_tra_cuu(ctx)[0])
        with self.subTest("luu lai"), self.assertRaises(may_chu.LoiNguoiDung):
            app.luu_cau_hinh({"tra_cuu": str(tra_cuu)})

        dau = "tra_cuu_da_xac_nhan"
        with self.assertRaises(may_chu.LoiNguoiDung):
            app.luu_cau_hinh({"tra_cuu": str(tra_cuu), dau: str(tra_cuu)})
        app.luu_cau_hinh({"tra_cuu": str(tra_cuu), "xac_nhan_chay_tra_cuu": True})
        ctx.cau_hinh.update(app.doc_cau_hinh())
        with self.subTest("da xac nhan"):
            self.assertEqual(ctx.cau_hinh[dau], str(tra_cuu))
            self.assertEqual(mod_tchs._tim_thu_muc_tra_cuu(ctx), (tra_cuu, ""))

        con = self.tao_thu_muc("ben_ngoai/TraCuuHoSo/con_phu")
        (con / "cli_tracuu.py").touch()
        ctx.cau_hinh["tra_cuu"] = str(con)
        self.assertIsNone(mod_tchs._tim_thu_muc_tra_cuu(ctx)[0])

        tin_cay = self.tao_thu_muc("ung_dung/out/TraCuuHoSo")
        app.luu_cau_hinh({"tra_cuu": str(tin_cay)})
        self.assertFalse(app.doc_cau_hinh()[dau])
        with self.assertRaises(may_chu.LoiNguoiDung):
            app.luu_cau_hinh({"tra_cuu": str(tra_cuu)})

    def test_tra_cuu_giu_cac_nguon_tin_cay_san_co(self):
        tc_env = self.tao_thu_muc("ben_ngoai/TraCuuHoSo")
        with patch.dict(may_chu.os.environ, {"BO_TRA_CUU": str(tc_env)}):
            app = self._app_tach_rieng()
            ctx = may_chu.quan_ly_module.NguCanh(app.phien, {}, {}, app.goc_tin_cay + app.goc_cong_cu)
            for tep in (tc_env, *(self.tao_thu_muc(f"ung_dung/{ten}/TraCuuHoSo")
                                  for ten in ("links", "ngoai", "out"))):
                with self.subTest(tep=tep):
                    (tep / "cli_tracuu.py").touch()
                    if tep == tc_env:
                        self.assertEqual(mod_tchs._tim_thu_muc_tra_cuu(ctx), (tep, ""))
                    app.luu_cau_hinh({"tra_cuu": str(tep)})
                    ctx.cau_hinh.update(app.doc_cau_hinh())
                    self.assertEqual(mod_tchs._tim_thu_muc_tra_cuu(ctx), (tep, ""))

    def test_bo_data_khong_cho_luu_thu_muc_bao_ve(self):
        self._app_tach_rieng()
        ho_so = self.tao_thu_muc("nguoi-dung")
        he_thong = self.tao_thu_muc("he-thong")
        for goc, bien in ((ho_so, "USERPROFILE"), (he_thong, "SystemRoot")):
            with patch.dict(may_chu.os.environ, {"BO_DATA": str(goc), bien: str(goc)}):
                app = may_chu.UngDung(self.goc / "cau_hinh.json")
                thu_muc = goc / "du-an"
                thu_muc.mkdir()
                for khoa in may_chu.THU_MUC_TU_CHON:
                    with self.subTest(bien=bien, khoa=khoa), self.assertRaises(may_chu.LoiNguoiDung):
                        app.luu_cau_hinh({khoa: str(thu_muc), "xac_nhan_chay_tra_cuu": True})
        self.assertFalse(app.tep_cau_hinh.exists())

    def test_route_de_xuat_quet_o_cho_muc_con_thieu(self):
        app = self._app_tach_rieng()
        self.app = app
        du_lieu = self.tao_thu_muc("Tools/BocKhoiLuong")
        tra_cuu = self.tao_thu_muc("Tools/nhom/TraCuuHoSo_work")
        (tra_cuu / "CHAY_PHAN_MEM.bat").touch()
        self.tao_thu_muc("Tools/bo-cong-cu-dung-de")  # công cụ ngoài vùng tin cậy: không đề xuất
        de_xuat = app._tim_duong_dan_cau_hinh()
        self.assertEqual(de_xuat["du_lieu"]["duong_dan"], str(du_lieu))
        self.assertEqual(de_xuat["tra_cuu"]["duong_dan"], str(tra_cuu))
        self.assertTrue(de_xuat["tra_cuu"]["can_xac_nhan"])
        self.assertIsNone(de_xuat["dung_de"]["duong_dan"])

    def test_route_kiem_o(self):
        cad = self.tao_thu_muc("out/CAD")
        self.assertEqual(self.post("kiem-o", {"khoa": "cad", "duong_dan": str(cad)}),
                         (200, {"ok": True, "duong_dan": str(cad)}))
        for khoa, duong_dan in (("cad", cad / "thieu"), ("cad", self.goc), ("zalo_sync", cad)):
            with self.subTest(khoa=khoa, duong_dan=duong_dan):
                self.assertEqual(self.post("kiem-o", {"khoa": khoa, "duong_dan": str(duong_dan)})[0], 400)

    def test_route_giu_khoa_khi_luong_con_chay_sau_timeout(self):
        cho = Event()
        da_bat_dau = Event()
        cac_luong = []

        def tim_cham(**_):
            cac_luong.append(current_thread())
            da_bat_dau.set()
            cho.wait(5)
            return {}

        with (patch.object(cau_hinh_tim, "tim", side_effect=tim_cham) as tim,
              patch.object(cau_hinh_tim, "GIOI_HAN", 0.05)):
            try:
                self.assertEqual(self.post("tu-tim", {})[0], 408)
                self.assertTrue(da_bat_dau.wait(2))
                ma, noi_dung = self.post("tu-tim", {})
                self.assertEqual(ma, 409)
                self.assertIn("Đang chạy", noi_dung["loi"])
                tim.assert_called_once()
            finally:
                cho.set()
                for luong in cac_luong:
                    luong.join(2)
            self.assertEqual(self.post("tu-tim", {})[0], 200)
