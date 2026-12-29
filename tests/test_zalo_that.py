"""Kiểm thử bộ đọc báo cáo Zalo Sync định dạng thật và API so-cong-truong."""

from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from app.may_chu import LoiNguoiDung, UngDung
from tools import zalo_nhat_ky

TEP_MAU = GOC / "tests" / "du_lieu_mau" / "DAILY_REPORT_20260101.md"


class TestZaloThat(unittest.TestCase):
    def setUp(self):
        self.thu_muc = GOC / "out" / f"test_zalo_that_{uuid4().hex}"
        self.thu_muc.mkdir(parents=True)

    def test_doc_bao_cao_that_dem_tin_bo_muc_1_va_2_2(self):
        kq = zalo_nhat_ky.doc_bao_cao_that(TEP_MAU, ngay="2026-01-01")
        self.assertEqual(kq["ngay"], "2026-01-01")
        self.assertEqual(kq["so_tin"], 5)
        self.assertEqual(kq["so_loi_dong"], 0)

        dem_nhom = {}
        for tin in kq["tin"]:
            dem_nhom[tin["nhom_zalo"]] = dem_nhom.get(tin["nhom_zalo"], 0) + 1
            self.assertIn("nhom_zalo", tin)
            self.assertIn("ma_nhom", tin)
            self.assertEqual(tin["nguon"], "zalo")
        self.assertEqual(dem_nhom, {"Nhóm A": 2, "Nhóm B": 2, "Nhóm C": 1})

        # Đảm bảo mục 1 (bảng tệp) và mục 2.2 (tổng hợp) bị bỏ qua
        tat_ca_nd = " ".join(t["noi_dung"] for t in kq["tin"])
        self.assertNotIn("20260101_nhom_a_01_anh_01.jpg", tat_ca_nd)
        self.assertNotIn("mục 2.2", tat_ca_nd)
        self.assertNotIn("Tổng số nhóm", tat_ca_nd)

    def test_tu_nhan_dang_dinh_dang_that_va_noi_dong(self):
        kq = zalo_nhat_ky.doc_bao_cao(TEP_MAU, ngay="2026-01-01", an_danh=True)
        self.assertEqual(kq["so_tin"], 5)

        tin_noi = kq["tin"][1]
        self.assertEqual(tin_noi["nhom_zalo"], "Nhóm A")
        self.assertEqual(tin_noi["ma_nhom"], "nhom_a_01")
        self.assertIn("@ten đã nghiệm thu cốt thép với TVGS", tin_noi["noi_dung"])
        self.assertIn("đính kèm bien_ban_nt.pdf đạt yêu cầu", tin_noi["noi_dung"])
        self.assertNotIn("\n", tin_noi["noi_dung"])
        self.assertEqual(tin_noi["nhan"], "nghiem_thu")

    def test_an_danh_khong_lo_ten_nguoi_gui(self):
        kq = zalo_nhat_ky.doc_bao_cao_that(TEP_MAU, ngay="2026-01-01", an_danh=True)
        chuoi_json = json.dumps(kq, ensure_ascii=False)
        self.assertNotIn("Nguoi 1", chuoi_json)
        self.assertNotIn("Nguoi 2", chuoi_json)
        for tin in kq["tin"]:
            self.assertTrue(tin["nguoi"].startswith("NGUOI_"))
        self.assertEqual(kq["tin"][0]["nguoi"], zalo_nhat_ky.an_danh_nguoi("Nguoi 1"))
        self.assertEqual(kq["tin"][1]["nguoi"], zalo_nhat_ky.an_danh_nguoi("Nguoi 2"))

    def test_dinh_kem_va_nhan(self):
        kq = zalo_nhat_ky.doc_bao_cao_that(TEP_MAU, ngay="2026-01-01")
        ds = kq["tin"]
        self.assertTrue(ds[0]["co_dinh_kem"])
        self.assertEqual(ds[0]["nhan"], "do_bt")
        self.assertTrue(ds[1]["co_dinh_kem"])
        self.assertEqual(ds[1]["nhan"], "nghiem_thu")
        self.assertFalse(ds[2]["co_dinh_kem"])
        self.assertEqual(ds[2]["nhan"], "vat_tu")
        self.assertFalse(ds[3]["co_dinh_kem"])
        self.assertEqual(ds[3]["nhan"], "an_toan")
        self.assertFalse(ds[4]["co_dinh_kem"])
        self.assertEqual(ds[4]["nhan"], "khac")

    def test_dong_cuc_dai_khong_treo(self):
        t0 = time.perf_counter()
        kq = zalo_nhat_ky.doc_bao_cao_that(TEP_MAU, ngay="2026-01-01")
        thoi_gian = time.perf_counter() - t0
        self.assertLess(thoi_gian, 1.0, f"Đọc dòng 30000 ký tự quá chậm: {thoi_gian:.3f}s")
        tin_dai = kq["tin"][3]
        self.assertLessEqual(len(tin_dai["noi_dung"]), zalo_nhat_ky.GIOI_HAN_DONG)

    def test_file_rong_va_thieu_muc_2(self):
        tep_rong = self.thu_muc / "DAILY_REPORT_20260102.md"
        tep_rong.write_text("", encoding="utf-8")
        kq_rong = zalo_nhat_ky.doc_bao_cao_that(tep_rong)
        self.assertEqual(kq_rong["so_tin"], 0)
        self.assertEqual(kq_rong["tin"], [])
        self.assertEqual(zalo_nhat_ky.doc_bao_cao(tep_rong)["tin"], [])
        self.assertEqual(zalo_nhat_ky.liet_ke_nhom(tep_rong), [])

        tep_thieu = self.thu_muc / "DAILY_REPORT_20260103.md"
        tep_thieu.write_text(
            "# Báo cáo giả lập\n"
            "**Báo cáo ngày:** 2026-01-03\n"
            "## 1. Thống kê tệp đính kèm\n"
            "### 1.nhom_x. Nhóm X (1 tệp)\n"
            "| Loại | Tên |\n"
            "| :--- | :--- |\n"
            "| `01` | tep_mau.pdf |\n",
            encoding="utf-8",
        )
        kq_thieu = zalo_nhat_ky.doc_bao_cao_that(tep_thieu)
        self.assertEqual(kq_thieu["ngay"], "2026-01-03")
        self.assertEqual(kq_thieu["so_tin"], 0)
        self.assertEqual(kq_thieu["tin"], [])
        self.assertEqual(zalo_nhat_ky.doc_bao_cao(tep_thieu)["tin"], [])
        self.assertEqual(zalo_nhat_ky.liet_ke_nhom(tep_thieu), [])

    def test_liet_ke_nhom(self):
        ds = zalo_nhat_ky.liet_ke_nhom(TEP_MAU)
        self.assertEqual(
            ds,
            [
                {"ma_nhom": "nhom_a_01", "ten": "Nhóm A", "so_tin": 2},
                {"ma_nhom": "nhom_b_02", "ten": "Nhóm B", "so_tin": 2},
                {"ma_nhom": "nhom_c_03", "ten": "Nhóm C", "so_tin": 1},
            ],
        )

    def test_dinh_dang_cu_van_doc_dung(self):
        tep_cu = self.thu_muc / "DAILY_REPORT_20260104.md"
        tep_cu.write_text(
            "# Báo cáo ngày 2026-01-04\n"
            "## Nhóm: NHOM_CU\n"
            "08:00 | NGUOI_A | Đổ bê tông dầm sàn 20 m3\n",
            encoding="utf-8",
        )
        kq = zalo_nhat_ky.doc_bao_cao(tep_cu, ngay="2026-01-04")
        self.assertEqual(kq["so_tin"], 1)
        self.assertEqual(
            set(kq["tin"][0].keys()),
            {"gio", "nguon", "nguoi", "noi_dung", "nhan", "co_dinh_kem"},
        )
        self.assertEqual(zalo_nhat_ky.liet_ke_nhom(tep_cu), [])

    def test_api_so_cong_truong_va_duong_dan_la(self):
        cau_hinh = self.thu_muc / "cau_hinh.json"
        phien = self.thu_muc / "phien"
        ung_dung = UngDung(cau_hinh=cau_hinh, phien=phien)

        # Đường dẫn lạ / leo thư mục bị từ chối
        for duong_la in ("../ngoai", "out/../ngoai", "//may-la/chia-se"):
            with self.subTest(duong_la=duong_la):
                with self.assertRaises(LoiNguoiDung):
                    ung_dung.luu_cau_hinh({"nhat_ky_zalo": duong_la})

        # Cấu hình thư mục hợp lệ trong out/ và chép tệp mẫu thật vào
        thu_muc_zalo = self.thu_muc / "zalo"
        thu_muc_zalo.mkdir()
        (thu_muc_zalo / "DAILY_REPORT_20260101.md").write_bytes(TEP_MAU.read_bytes())
        ung_dung.luu_cau_hinh({"nhat_ky_zalo": str(thu_muc_zalo)})

        kq = ung_dung.so_cong_truong()
        self.assertEqual(len(kq["nhat_ky"]), 5)
        self.assertEqual(kq["goi_y"], "")
        self.assertEqual(
            kq["nhom"],
            [
                {"ma_nhom": "nhom_a_01", "ten": "Nhóm A", "so_tin": 2},
                {"ma_nhom": "nhom_b_02", "ten": "Nhóm B", "so_tin": 2},
                {"ma_nhom": "nhom_c_03", "ten": "Nhóm C", "so_tin": 1},
            ],
        )
        for muc in kq["nhat_ky"]:
            self.assertIn("nhom_zalo", muc)
            self.assertIn(muc["nhom_zalo"], ("Nhóm A", "Nhóm B", "Nhóm C"))

        # Kiểm tra giữ giới hạn dung lượng 30 MB
        with patch("app.may_chu.TOI_DA_TEP", 100):
            with self.assertRaises(LoiNguoiDung):
                ung_dung.so_cong_truong()


if __name__ == "__main__":
    unittest.main()


class TestBaoCaoLuyKe(unittest.TestCase):
    def test_dem_nhom_khong_phu_thuoc_ngay_ten_tep(self):
        import shutil, tempfile
        from pathlib import Path
        goc = Path(__file__).parent / "du_lieu_mau" / "DAILY_REPORT_20260101.md"
        with tempfile.TemporaryDirectory() as tmp:
            tep = Path(tmp) / "DAILY_REPORT_29991231.md"  # ngày tên tệp khác ngày tin
            shutil.copy(goc, tep)
            tong = zalo_nhat_ky.doc_bao_cao(tep, ngay=None, an_danh=True)["so_tin"]
            self.assertGreater(tong, 0)
            self.assertEqual(sum(n["so_tin"] for n in zalo_nhat_ky.liet_ke_nhom(tep)), tong)
            self.assertTrue(all("ngay" in t for t in zalo_nhat_ky.doc_bao_cao(tep, ngay=None)["tin"]))
