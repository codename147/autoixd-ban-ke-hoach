"""Kiểm thử bộ đọc báo cáo Zalo hằng ngày (dữ liệu giả lập tự dựng)."""

from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path
from uuid import uuid4

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from tools import zalo_nhat_ky

MAU_BAO_CAO = """# Báo cáo Zalo ngày 2026-04-10
> Nguồn: NHOM_GIA_LAP_A
---

## Nhóm: NHOM_THI_CONG_GIA_LAP
| Giờ | Người gửi | Nội dung |
|---|---|---|
| 07:30 | NGUOI_A | Bắt đầu đổ bê tông dầm sàn 40 m3, xe trộn số 1 đã tới [Ảnh] |
| 08:15 | NGUOI_B | Đã nghiệm thu cốt thép cột trục A với TVGS, đạt yêu cầu biên bản.pdf |
| 09:00 | NGUOI_C | Nhập vật tư 15 tấn thép thanh và 30 bao xi măng về bãi |
| 09:45 | NGUOI_D | Nhắc nhở an toàn lao động: công nhân tầng 2 bắt buộc đeo dây an toàn |
| 10:10 | NGUOI_E | Hôm nay trời nắng nhẹ, anh em nghỉ trưa lúc 11h30 |
| 10:20 | Hệ thống | NGUOI_F đã tham gia nhóm |
| 10:25 | NGUOI_A |   |
| 10:30 | NGUOI_B | NGUOI_B đã thu hồi tin nhắn |
[11:05] **NGUOI_G**: DO BE TONG coc khoan nhoi dot 2 xong, khong dinh kem
[2026-04-09 16:40] NGUOI_H: Tin hôm qua đổ bê tông móng (phải bị lọc bỏ)

# Ngày 2026-04-11
08:00 | NGUOI_A | Tin ngày mai nhập vật tư cát đá (phải bị lọc bỏ)

## Dòng lỗi cố ý
25:99 | NGUOI_X | Giờ không hợp lệ
08:50 | ThieuCotNoiDung
Dòng rác không có cấu trúc thời gian hay người gửi
"""


class TestZaloNhatKy(unittest.TestCase):
    def setUp(self):
        self.thu_muc = GOC / "out" / f"test_zalo_{uuid4().hex}"
        self.thu_muc.mkdir(parents=True)
        self.tep = self.thu_muc / "DAILY_REPORT_20260410.md"
        self.tep.write_text(MAU_BAO_CAO, encoding="utf-8")

    def test_cau_truc_va_loc_theo_ngay(self):
        kq = zalo_nhat_ky.doc_bao_cao(self.tep, ngay="2026-04-10")
        self.assertEqual(kq["ngay"], "2026-04-10")
        self.assertEqual(kq["so_tin"], 6)
        self.assertEqual(kq["so_loi_dong"], 3)
        self.assertEqual(len(kq["tin"]), 6)

        khoa_chuan = {"gio", "nguon", "nguoi", "noi_dung", "nhan", "co_dinh_kem"}
        for tin in kq["tin"]:
            self.assertEqual(set(tin.keys()), khoa_chuan)
            self.assertEqual(tin["nguon"], "zalo")
            self.assertIsInstance(tin["co_dinh_kem"], bool)

        # Kiểm tra không lọt tin ngày 09 và ngày 11
        ds_noi_dung = [t["noi_dung"] for t in kq["tin"]]
        self.assertFalse(any("hôm qua" in s for s in ds_noi_dung))
        self.assertFalse(any("ngày mai" in s for s in ds_noi_dung))

        # Kiểm tra cờ đính kèm
        self.assertTrue(kq["tin"][0]["co_dinh_kem"])
        self.assertTrue(kq["tin"][1]["co_dinh_kem"])
        self.assertFalse(kq["tin"][2]["co_dinh_kem"])
        self.assertFalse(kq["tin"][5]["co_dinh_kem"])

    def test_gan_nhan_co_dau_va_khong_dau(self):
        kq = zalo_nhat_ky.doc_bao_cao(self.tep, ngay="2026-04-10")
        nhan_list = [t["nhan"] for t in kq["tin"]]
        self.assertEqual(
            nhan_list,
            ["do_bt", "nghiem_thu", "vat_tu", "an_toan", "khac", "do_bt"],
        )
        self.assertEqual(zalo_nhat_ky.gan_nhan("NGHIEM THU K95 lop 3"), "nghiem_thu")
        self.assertEqual(zalo_nhat_ky.gan_nhan("Nhập CỐP PHA và giàn giáo"), "vat_tu")
        self.assertEqual(zalo_nhat_ky.gan_nhan("Cảnh báo sự cố rào chắn"), "an_toan")
        self.assertEqual(zalo_nhat_ky.gan_nhan("Chào buổi sáng cả nhóm"), "khac")

    def test_an_danh_va_cli(self):
        dich_thuong = self.thu_muc / "nhat_ky_thuong.json"
        ma_ra = zalo_nhat_ky.main(
            [
                "--thu-muc",
                str(self.thu_muc),
                "--ngay",
                "2026-04-10",
                "--ra",
                str(dich_thuong),
            ]
        )
        self.assertEqual(ma_ra, 0)
        dl_thuong = json.loads(dich_thuong.read_text(encoding="utf-8"))
        self.assertEqual(dl_thuong["tin"][0]["nguoi"], "NGUOI_A")

        dich_an = self.thu_muc / "nhat_ky_an_danh.json"
        ma_ra_an = zalo_nhat_ky.main(
            [
                "--thu-muc",
                str(self.thu_muc),
                "--ngay",
                "2026-04-10",
                "--ra",
                str(dich_an),
                "--an-danh",
            ]
        )
        self.assertEqual(ma_ra_an, 0)
        dl_an = json.loads(dich_an.read_text(encoding="utf-8"))
        self.assertEqual(dl_an["so_tin"], dl_thuong["so_tin"])
        self.assertNotEqual(dl_an["tin"][0]["nguoi"], "NGUOI_A")
        self.assertTrue(dl_an["tin"][0]["nguoi"].startswith("NGUOI_"))
        self.assertEqual(
            dl_an["tin"][0]["nguoi"],
            zalo_nhat_ky.an_danh_nguoi("NGUOI_A"),
        )

    def test_ma_hoa_co_dau_va_byte_loi(self):
        tep_utf8 = self.thu_muc / "DAILY_REPORT_20260412.md"
        # Ghi byte không hợp lệ UTF-8 xen kẽ dòng tiếng Việt có dấu
        noi_dung_bytes = (
            "08:00 | NGUOI_VIET | Đổ bê tông mác M350 trụ cầu giả lập\n".encode("utf-8")
            + b"08:05 | NGUOI_LOI | Noi dung co byte la \xff\xfe van doc duoc\n"
        )
        tep_utf8.write_bytes(noi_dung_bytes)
        kq = zalo_nhat_ky.doc_bao_cao(tep_utf8)
        self.assertEqual(kq["ngay"], "2026-04-12")
        self.assertEqual(kq["so_tin"], 2)
        self.assertEqual(kq["so_loi_dong"], 0)
        self.assertIn("Đổ bê tông", kq["tin"][0]["noi_dung"])

    def test_hieu_nang_file_450kb(self):
        tep_lon = self.thu_muc / "DAILY_REPORT_20260415.md"
        dong_mau = (
            "08:15 | NGUOI_A | Đổ bê tông sàn tầng giả lập 50 m3, xe trộn số 2 [Ảnh]\n"
            "08:20 | NGUOI_B | Nghiệm thu cốt thép và cốp pha dầm trục B với TVGS\n"
            "08:25 | NGUOI_C | Nhập vật tư thép thanh và xi măng về kho bãi\n"
            "08:30 | NGUOI_D | Kiểm tra an toàn lao động và rào chắn khu vực hố đào\n"
            "08:35 | NGUOI_E | Cập nhật tiến độ chung buổi sáng, thời tiết khô ráo\n"
        )
        so_lan = 1200  # ~450 KB
        tep_lon.write_text(dong_mau * so_lan, encoding="utf-8")
        self.assertGreater(tep_lon.stat().st_size, 430_000)

        t0 = time.perf_counter()
        kq = zalo_nhat_ky.doc_bao_cao(tep_lon, ngay="2026-04-15")
        thoi_gian = time.perf_counter() - t0
        self.assertEqual(kq["so_tin"], 5 * so_lan)
        self.assertLess(thoi_gian, 2.0, f"Đọc file lớn quá chậm: {thoi_gian:.3f}s")

    def test_cli_loi_dau_vao(self):
        ma_loi_ngay = zalo_nhat_ky.main(
            [
                "--thu-muc",
                str(self.thu_muc),
                "--ngay",
                "2026-99-99",
                "--ra",
                str(self.thu_muc / "loi.json"),
            ]
        )
        self.assertNotEqual(ma_loi_ngay, 0)

        ma_loi_dir = zalo_nhat_ky.main(
            [
                "--thu-muc",
                str(self.thu_muc / "khong_ton_tai"),
                "--ngay",
                "2026-04-10",
                "--ra",
                str(self.thu_muc / "loi2.json"),
            ]
        )
        self.assertNotEqual(ma_loi_dir, 0)


if __name__ == "__main__":
    unittest.main()
