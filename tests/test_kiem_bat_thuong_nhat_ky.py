"""Kiểm thử chuẩn hóa trường nhom_viec và bộ phát hiện bất thường Sổ công trường."""

from pathlib import Path
import sys
import unittest
from uuid import uuid4

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from tools import kiem_bat_thuong_nhat_ky, nhat_ky_cong_truong


class TestKiemBatThuongNhatKy(unittest.TestCase):
    def test_zalo_xuat_nhom_viec_thong_nhat(self):
        goc = GOC / "out" / f"test_nk_nv_{uuid4().hex}"
        goc.mkdir(parents=True)
        (goc / "DAILY_REPORT_20260410.md").write_text(
            "## Nhóm: NHOM_MAU\n| Giờ | Người gửi | Nội dung |\n|---|---|---|\n"
            "| 08:00 | NGUOI_A | Đổ bê tông cọc CM2-9 xong 40 m3 |\n",
            encoding="utf-8",
        )
        kq = nhat_ky_cong_truong.doc_va_gop_nhat_ky(
            [goc], cong_truong=[{"id": "ct_a", "ten": "Công trường A", "bat": True}]
        )
        self.assertEqual(len(kq["nhat_ky"]), 1)
        self.assertEqual(kq["nhat_ky"][0]["nhom_viec"], "do_bt")
        self.assertEqual(kq["nhat_ky"][0]["nhom"], "concrete")

    def test_phat_hien_sai_ma_trung_ngay_thieu_kl(self):
        hang_muc = {
            "schema_version": "1.0",
            "du_an": "DU-AN-MAU",
            "hang_muc": [
                {
                    "id": "HM-01",
                    "ten": "Bê tông cọc CM2-9",
                    "cau_kien": {"loai": "coc", "so_hieu": "CM2-9", "vi_tri": "M2", "ly_trinh": "Km10+200"},
                    "don_vi": "m3",
                    "khoi_luong": 40.0,
                    "nguon": [{"loai": "ban_ve", "mo_ta": "Bản vẽ mẫu", "file": "mau.pdf", "trang": 1}],
                    "do_tin_cay": "cao",
                    "trang_thai": "boc",
                },
                {
                    "id": "HM-02",
                    "ten": "Bê tông cọc CM1-10",
                    "cau_kien": {"loai": "coc", "so_hieu": "CM1-10", "vi_tri": "M1"},
                    "don_vi": "m3",
                    "khoi_luong": 42.0,
                    "nguon": [{"loai": "ban_ve", "mo_ta": "Bản vẽ mẫu", "file": "mau.pdf", "trang": 2}],
                    "do_tin_cay": "cao",
                    "trang_thai": "boc",
                },
            ],
        }
        nhat_ky = [
            {"ngay": "2026-04-10", "gio": "08:00", "nhom_viec": "do_bt", "noi_dung": "Đổ bê tông cọc CM2-9 xong 40 m3"},
            {"ngay": "2026-04-11", "gio": "09:00", "nhom_viec": "do_bt", "noi_dung": "Đổ bê tông cọc CM2-9 xong"},
            {"ngay": "2026-04-12", "gio": "10:00", "nhom_viec": "do_bt", "noi_dung": "Đổ bê tông cọc CL1-10 được 42 m3"},
        ]
        kq = kiem_bat_thuong_nhat_ky.kiem_bat_thuong(nhat_ky, hang_muc_data=hang_muc)
        loai_ds = [c["loai"] for c in kq["canh_bao_chuan_hoa"]]
        self.assertIn("sai_ma_cau_kien", loai_ds)
        self.assertIn("thieu_khoi_luong", loai_ds)
        self.assertIn("trung_ngay_cau_kien", loai_ds)

        sai_ma = next(c for c in kq["canh_bao_chuan_hoa"] if c["loai"] == "sai_ma_cau_kien")
        self.assertEqual(sai_ma["ma_phat_hien"], "CL1-10")
        self.assertIn("CM1-10", sai_ma["goi_y"])

    def test_m3_don_vi_khong_la_cau_kien(self):
        self.assertEqual(
            kiem_bat_thuong_nhat_ky._trich_ma_trong_tin("Đổ bê tông cọc T1 được 25 m3"),
            ["T1"],
        )
        self.assertEqual(
            kiem_bat_thuong_nhat_ky._trich_ma_trong_tin("Láng vữa lót 12 m2"),
            [],
        )
        self.assertEqual(
            kiem_bat_thuong_nhat_ky.lay_danh_muc_chuan(
                {"hang_muc": [{"ten": "Bê tông thân mố (m3)"}, {"ten": "Ván khuôn (m2)"}]}
            ),
            {},
        )

    def test_M3_viet_hoa_van_la_cau_kien(self):
        self.assertIn(
            "M3",
            kiem_bat_thuong_nhat_ky._trich_ma_trong_tin("Mố M3 đổ bê tông"),
        )
        self.assertEqual(
            kiem_bat_thuong_nhat_ky.lay_danh_muc_chuan(
                {"hang_muc": [{"ten": "Bê tông thân mố M3"}]}
            ),
            {"M3": "M3"},
        )


if __name__ == "__main__":
    unittest.main()
