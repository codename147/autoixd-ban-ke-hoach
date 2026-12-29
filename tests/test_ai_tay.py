"""Bộ kiểm thử unittest cho lõi tools/ai_tay/ (chỉ dùng thư viện chuẩn)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

_GOC_DU_AN = str(Path(__file__).resolve().parent.parent)
if _GOC_DU_AN not in sys.path:
    sys.path.insert(0, _GOC_DU_AN)

from tools.ai_tay import (
    BANG_KY_TU_MA_PHIEN,
    GIOI_HAN_BYTE_MAC_DINH,
    TRANG_THAI_KHONG_CO_MA,
    TRANG_THAI_KHOP,
    TRANG_THAI_PHIEN_KHAC,
    LoiDocTraLoi,
    TepDinhKem,
    doc_tra_loi,
    kiem_tra_ma_phien,
    sinh_ma_phien,
    soan_goi,
    tach_json_tu_tra_loi,
)


class TestSoanGoi(unittest.TestCase):
    def test_sinh_ma_phien_ngau_nhien_va_do_dai(self) -> None:
        ma_1 = sinh_ma_phien()
        ma_2 = sinh_ma_phien()
        self.assertEqual(len(ma_1), 8)
        self.assertTrue(all(ch in BANG_KY_TU_MA_PHIEN for ch in ma_1))
        self.assertNotEqual(ma_1, ma_2)

        ma_dai = sinh_ma_phien(12)
        self.assertEqual(len(ma_dai), 12)

        for gia_tri_sai in (0, 3, -5, True, "8"):
            with self.assertRaises(ValueError):
                sinh_ma_phien(gia_tri_sai)  # type: ignore[arg-type]

    def test_soan_goi_co_tep_va_yeu_cau_ma_phien(self) -> None:
        with tempfile.TemporaryDirectory() as thu_muc_tam:
            tep_that = Path(thu_muc_tam) / "ban_ve_ket_cau.pdf"
            tep_that.write_bytes(b"%PDF-1.4 noi dung gia")
            tep_ao = Path(thu_muc_tam) / "khong_ton_tai.xlsx"

            goi = soan_goi(
                "Hãy bóc khối lượng bê tông theo bản vẽ đính kèm.",
                [tep_that, str(tep_ao)],
            )

            self.assertTrue(goi.ma_phien)
            self.assertEqual(goi.ten_truong_ma_phien, "ma_phien")
            self.assertIn("Hãy bóc khối lượng bê tông", goi.cau_lenh_day_du)
            self.assertIn('"ma_phien"', goi.cau_lenh_day_du)
            self.assertIn(goi.ma_phien, goi.cau_lenh_day_du)
            self.assertIn("ban_ve_ket_cau.pdf", goi.cau_lenh_day_du)
            self.assertIn("khong_ton_tai.xlsx", goi.cau_lenh_day_du)
            self.assertNotIn(thu_muc_tam, goi.cau_lenh_day_du)

            self.assertEqual(len(goi.danh_sach_tep), 2)
            self.assertIsInstance(goi.danh_sach_tep[0], TepDinhKem)
            self.assertTrue(goi.danh_sach_tep[0].ton_tai)
            self.assertEqual(goi.danh_sach_tep[0].kich_thuoc_byte, len(b"%PDF-1.4 noi dung gia"))
            self.assertFalse(goi.danh_sach_tep[1].ton_tai)
            self.assertIsNone(goi.danh_sach_tep[1].kich_thuoc_byte)

    def test_soan_goi_khong_co_tep_va_ma_co_dinh(self) -> None:
        goi = soan_goi("Kiểm tra cắt thép.", ma_phien="PHIEN999")
        self.assertEqual(goi.ma_phien, "PHIEN999")
        self.assertEqual(goi.danh_sach_tep, ())
        self.assertIn('"ma_phien": "PHIEN999"', goi.cau_lenh_day_du)

    def test_soan_goi_tu_choi_dau_vao_rong(self) -> None:
        with self.assertRaises(ValueError):
            soan_goi("   ")
        with self.assertRaises(ValueError):
            soan_goi("Câu lệnh hợp lệ", ma_phien="   ")


class TestTachJson(unittest.TestCase):
    def test_json_thuan_khong_fence(self) -> None:
        du_lieu = tach_json_tu_tra_loi('{"ma_phien": "ABCD1234", "tong": 12.5}')
        self.assertEqual(du_lieu, {"ma_phien": "ABCD1234", "tong": 12.5})

    def test_json_trong_fence_json_co_loi_dan_truoc_sau(self) -> None:
        van_ban = (
            "Chào bạn, dưới đây là kết quả bóc khối lượng:\n\n"
            "```json\n"
            '{"ma_phien": "ABCD1234", "hang_muc": [{"ten": "Cột C1", "kl": 3.2}]}\n'
            "```\n\n"
            "Bạn kiểm tra lại số liệu nhé!"
        )
        du_lieu = tach_json_tu_tra_loi(van_ban)
        self.assertEqual(
            du_lieu,
            {"ma_phien": "ABCD1234", "hang_muc": [{"ten": "Cột C1", "kl": 3.2}]},
        )

    def test_json_trong_fence_khong_nhan_co_loi_dan(self) -> None:
        van_ban = (
            "Kết quả như sau:\n"
            "```\n"
            '{"ma_phien": "ABCD1234", "ok": true}\n'
            "```\n"
            "Hết."
        )
        du_lieu = tach_json_tu_tra_loi(van_ban)
        self.assertEqual(du_lieu, {"ma_phien": "ABCD1234", "ok": True})

    def test_json_khong_fence_co_loi_dan_va_trich_dan(self) -> None:
        van_ban = (
            "Theo mục [1] và ghi chú {xem bản vẽ}, kết quả là:\n"
            '{"ma_phien": "ABCD1234", "so_luong": 5}\n'
            "Cảm ơn bạn đã sử dụng."
        )
        du_lieu = tach_json_tu_tra_loi(van_ban)
        self.assertEqual(du_lieu, {"ma_phien": "ABCD1234", "so_luong": 5})

    def test_json_co_bom_utf8(self) -> None:
        du_lieu = tach_json_tu_tra_loi('\ufeff{"ma_phien": "ABCD1234", "a": 1}')
        self.assertEqual(du_lieu, {"ma_phien": "ABCD1234", "a": 1})

    def test_hai_khoi_json_khac_nhau_trong_fence_bi_tu_choi(self) -> None:
        van_ban = (
            "```json\n"
            '{"ma_phien": "ABCD1234", "tong": 10}\n'
            "```\n"
            "Hoặc phương án 2:\n"
            "```json\n"
            '{"ma_phien": "ABCD1234", "tong": 20}\n'
            "```"
        )
        with self.assertRaises(LoiDocTraLoi) as ctx:
            tach_json_tu_tra_loi(van_ban)
        self.assertEqual(ctx.exception.ma_loi, "nhieu_khoi_json")
        self.assertTrue(ctx.exception.ly_do)

    def test_hai_khoi_json_khac_nhau_khong_fence_bi_tu_choi(self) -> None:
        van_ban = 'Kết quả 1: {"a": 1}\nKết quả 2: {"a": 2}'
        with self.assertRaises(LoiDocTraLoi) as ctx:
            tach_json_tu_tra_loi(van_ban)
        self.assertEqual(ctx.exception.ma_loi, "nhieu_khoi_json")

    def test_mot_khoi_fence_va_mot_khoi_ngoai_khac_nhau_bi_tu_choi(self) -> None:
        van_ban = 'Nháp: {"a": 1}\n```json\n{"a": 2}\n```'
        with self.assertRaises(LoiDocTraLoi) as ctx:
            tach_json_tu_tra_loi(van_ban)
        self.assertEqual(ctx.exception.ma_loi, "nhieu_khoi_json")

    def test_hai_khoi_json_giong_het_nhau_duoc_chap_nhan(self) -> None:
        van_ban = '```json\n{"a": 1, "b": 2}\n```\n```json\n{"b": 2, "a": 1}\n```'
        self.assertEqual(tach_json_tu_tra_loi(van_ban), {"a": 1, "b": 2})

    def test_json_hong_bi_tu_choi(self) -> None:
        cac_mau_hong = [
            '{"a": 1,}',
            "{'a': 1}",
            '{"a": 1, "b": {"c": 2}',
            'Kết quả:\n{"a": 1, "b": {"c": 2}',
            '{"a": 1}}',
            '{"a": NaN}',
            '{"a": Infinity}',
            "```json\n\n```",
            '```json\n{"a": 1,}\n```',
        ]
        for mau in cac_mau_hong:
            with self.subTest(mau=mau):
                with self.assertRaises(LoiDocTraLoi) as ctx:
                    tach_json_tu_tra_loi(mau)
                self.assertEqual(ctx.exception.ma_loi, "json_hong")

    def test_rong_hoac_khong_co_json_bi_tu_choi(self) -> None:
        for mau_rong in ("", "   \n\t  "):
            with self.assertRaises(LoiDocTraLoi) as ctx:
                tach_json_tu_tra_loi(mau_rong)
            self.assertEqual(ctx.exception.ma_loi, "rong")

        with self.assertRaises(LoiDocTraLoi) as ctx:
            tach_json_tu_tra_loi("Xin lỗi, tôi không đọc được tệp PDF này.")
        self.assertEqual(ctx.exception.ma_loi, "khong_co_json")

    def test_qua_lon_bi_tu_choi(self) -> None:
        self.assertGreater(GIOI_HAN_BYTE_MAC_DINH, 0)
        chuoi_lon = '{"a": "' + ("x" * 200) + '"}'
        with self.assertRaises(LoiDocTraLoi) as ctx:
            tach_json_tu_tra_loi(chuoi_lon, gioi_han_byte=100)
        self.assertEqual(ctx.exception.ma_loi, "qua_lon")
        self.assertIn("100", ctx.exception.ly_do)

        # Kiểm tra giới hạn theo byte UTF-8 (tiếng Việt nhiều byte hơn số ký tự)
        chuoi_utf8 = '{"t": "' + ("ệ" * 40) + '"}'
        self.assertLess(len(chuoi_utf8), 100)
        self.assertGreater(len(chuoi_utf8.encode("utf-8")), 100)
        with self.assertRaises(LoiDocTraLoi) as ctx_utf8:
            tach_json_tu_tra_loi(chuoi_utf8, gioi_han_byte=100)
        self.assertEqual(ctx_utf8.exception.ma_loi, "qua_lon")

    def test_khong_thuc_thi_bieu_thuc_python_va_khong_crash_long_sau(self) -> None:
        with self.assertRaises(LoiDocTraLoi):
            tach_json_tu_tra_loi('__import__("os").system("echo hacked")')

        sau_qua_muc = "[" * 2000 + "]" * 2000
        with self.assertRaises(LoiDocTraLoi) as ctx:
            tach_json_tu_tra_loi(sau_qua_muc)
        self.assertEqual(ctx.exception.ma_loi, "json_hong")


class TestPhanLoaiMaPhienVaDocTraLoi(unittest.TestCase):
    def test_kiem_tra_ma_phien_cac_trang_thai(self) -> None:
        self.assertEqual(
            kiem_tra_ma_phien({"ma_phien": "ABC12345", "x": 1}, "ABC12345"),
            (TRANG_THAI_KHOP, "ABC12345"),
        )
        self.assertEqual(
            kiem_tra_ma_phien({"ma_phien": "ZZZ99999", "x": 1}, "ABC12345"),
            (TRANG_THAI_PHIEN_KHAC, "ZZZ99999"),
        )
        self.assertEqual(
            kiem_tra_ma_phien({"x": 1}, "ABC12345"),
            (TRANG_THAI_KHONG_CO_MA, None),
        )
        self.assertEqual(
            kiem_tra_ma_phien({"ma_phien": None, "x": 1}, "ABC12345"),
            (TRANG_THAI_KHONG_CO_MA, None),
        )
        self.assertEqual(
            kiem_tra_ma_phien({"ma_phien": "   ", "x": 1}, "ABC12345"),
            (TRANG_THAI_KHONG_CO_MA, None),
        )

    def test_ma_phien_khop_duoc_nhan_va_bo_truong_ma_phien(self) -> None:
        tra_loi = 'Kết quả:\n```json\n{"ma_phien": "K9M2P4Q7", "tong_kl": 45.6, "don_vi": "m3"}\n```'
        kq = doc_tra_loi(tra_loi, "K9M2P4Q7")

        self.assertTrue(kq.hop_le)
        self.assertEqual(kq.trang_thai_ma_phien, TRANG_THAI_KHOP)
        self.assertEqual(kq.ma_phien_nhan_duoc, "K9M2P4Q7")
        self.assertFalse(kq.can_xac_nhan)
        self.assertEqual(kq.ly_do, "")
        self.assertEqual(kq.du_lieu, {"tong_kl": 45.6, "don_vi": "m3"})
        self.assertNotIn("ma_phien", kq.du_lieu)
        self.assertIsNotNone(kq.json_sach)
        self.assertEqual(json.loads(kq.json_sach or ""), {"tong_kl": 45.6, "don_vi": "m3"})

    def test_ma_phien_phien_khac_chan_han_khong_co_duong_cho_qua(self) -> None:
        tra_loi = '{"ma_phien": "PHIEN_CU", "tong_kl": 10}'

        kq_mac_dinh = doc_tra_loi(tra_loi, "PHIEN_MOI")
        self.assertFalse(kq_mac_dinh.hop_le)
        self.assertIsNone(kq_mac_dinh.du_lieu)
        self.assertIsNone(kq_mac_dinh.json_sach)
        self.assertEqual(kq_mac_dinh.trang_thai_ma_phien, TRANG_THAI_PHIEN_KHAC)
        self.assertEqual(kq_mac_dinh.ma_phien_nhan_duoc, "PHIEN_CU")
        self.assertFalse(kq_mac_dinh.can_xac_nhan)
        self.assertIn("PHIEN_CU", kq_mac_dinh.ly_do)

        # Kể cả khi người gọi bật cờ xác nhận, phien_khac VẪN BỊ CHẶN HẲN.
        kq_co_xac_nhan = doc_tra_loi(tra_loi, "PHIEN_MOI", nguoi_dung_da_xac_nhan=True)
        self.assertFalse(kq_co_xac_nhan.hop_le)
        self.assertIsNone(kq_co_xac_nhan.du_lieu)
        self.assertEqual(kq_co_xac_nhan.trang_thai_ma_phien, TRANG_THAI_PHIEN_KHAC)
        self.assertFalse(kq_co_xac_nhan.can_xac_nhan)

    def test_khong_co_ma_chi_nhan_khi_nguoi_dung_da_xac_nhan(self) -> None:
        for tra_loi in (
            '{"tong_kl": 88}',
            '{"ma_phien": null, "tong_kl": 88}',
            '{"ma_phien": "", "tong_kl": 88}',
        ):
            with self.subTest(tra_loi=tra_loi):
                kq_chua = doc_tra_loi(tra_loi, "K9M2P4Q7", nguoi_dung_da_xac_nhan=False)
                self.assertFalse(kq_chua.hop_le)
                self.assertIsNone(kq_chua.du_lieu)
                self.assertEqual(kq_chua.trang_thai_ma_phien, TRANG_THAI_KHONG_CO_MA)
                self.assertTrue(kq_chua.can_xac_nhan)
                self.assertTrue(kq_chua.ly_do)

                kq_roi = doc_tra_loi(tra_loi, "K9M2P4Q7", nguoi_dung_da_xac_nhan=True)
                self.assertTrue(kq_roi.hop_le)
                self.assertEqual(kq_roi.trang_thai_ma_phien, TRANG_THAI_KHONG_CO_MA)
                self.assertFalse(kq_roi.can_xac_nhan)
                self.assertEqual(kq_roi.du_lieu, {"tong_kl": 88})
                self.assertNotIn("ma_phien", kq_roi.du_lieu)

    def test_ma_phien_khac_long_sau_viet_khac_hoac_trong_van_ban_bi_chan(self) -> None:
        for tra_loi in (
            '{"du_lieu": [{"meta": {"ma_phien": "ZZZ99999"}}]}',
            '{"ma_phien": "K9M2P4Q7", "meta": {"ma_phien": "ZZZ99999"}}',
            '{"maPhien": "ZZZ99999", "x": 1}',
            '{"ma_phien ": "ZZZ99999", "x": 1}',
            '{"ma phien": "ZZZ99999", "x": 1}',
            'Mã phiên: ZZZ99999\n```json\n{"x": 1}\n```',
            '**ma_phien** = `ZZZ99999`\n{"ma_phien": "K9M2P4Q7"}',
            '{"ma_phien": "ZZZ99999", "ma_phien": "K9M2P4Q7"}',
            'Mã phiên là ZZZ99999. {"x": 1}',
        ):
            with self.subTest(tra_loi=tra_loi):
                kq = doc_tra_loi(tra_loi, "K9M2P4Q7", nguoi_dung_da_xac_nhan=True)
                self.assertFalse(kq.hop_le)
                self.assertEqual(kq.trang_thai_ma_phien, TRANG_THAI_PHIEN_KHAC)
                self.assertEqual(kq.ma_phien_nhan_duoc, "ZZZ99999")

    def test_kiem_tra_ma_phien_thay_ma_long_sau(self) -> None:
        self.assertEqual(
            kiem_tra_ma_phien({"meta": {"ma_phien": "ZZZ99999"}}, "K9M2P4Q7"),
            (TRANG_THAI_PHIEN_KHAC, "ZZZ99999"),
        )

    def test_cau_tra_loi_dung_ma_khong_bi_chan_nham(self) -> None:
        for tra_loi in (
            'Mã phiên: K9M2P4Q7\n```json\n{"ma_phien": "K9M2P4Q7", "x": 1}\n```',
            'Mã phiên là K9M2P4Q7. {"ma_phien": "K9M2P4Q7", "x": 1}',
            'Mã phiên của bạn nằm trong JSON.\n{"ma_phien": "K9M2P4Q7", "x": 1}',
            'MÃ PHIÊN BẮT BUỘC: xem bên dưới\n{"ma_phien": "K9M2P4Q7", "x": 1}',
            '{"ma_phien": "K9M2P4Q7", "meta": {"maPhien": "K9M2P4Q7", "ma_phien_cu": "ZZZ99999"}}',
        ):
            with self.subTest(tra_loi=tra_loi):
                kq = doc_tra_loi(tra_loi, "K9M2P4Q7")
                self.assertTrue(kq.hop_le, kq.ly_do)
                self.assertEqual(kq.trang_thai_ma_phien, TRANG_THAI_KHOP)

    def test_doc_tra_loi_khong_nem_ngoai_le_khi_json_loi(self) -> None:
        kq = doc_tra_loi('{"a": 1,}', "K9M2P4Q7")
        self.assertFalse(kq.hop_le)
        self.assertIsNone(kq.du_lieu)
        self.assertIsNone(kq.trang_thai_ma_phien)
        self.assertFalse(kq.can_xac_nhan)
        self.assertEqual(kq.ma_loi, "json_hong")
        self.assertTrue(kq.ly_do)

    def test_luong_khep_kin_soan_goi_va_doc_tra_loi(self) -> None:
        goi = soan_goi("Lập báo cáo kiểm tra.", ["ho_so.pdf"])
        tra_loi_gia = (
            "Đây là kết quả:\n"
            "```json\n"
            + json.dumps({"ma_phien": goi.ma_phien, "ket_luan": "Đạt"}, ensure_ascii=False)
            + "\n```"
        )
        kq = doc_tra_loi(tra_loi_gia, goi.ma_phien)
        self.assertTrue(kq.hop_le)
        self.assertEqual(kq.trang_thai_ma_phien, TRANG_THAI_KHOP)
        self.assertEqual(kq.du_lieu, {"ket_luan": "Đạt"})


if __name__ == "__main__":
    unittest.main()
