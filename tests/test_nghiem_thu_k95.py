"""Kiểm đọc sheet K95 giả lập và đối chiếu hợp đồng dữ liệu."""
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from openpyxl import Workbook

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from core.contract import validate
from tools import nghiem_thu_k95


def tao_bang(tep, tong=140):
    wb = Workbook()
    ws = wb.active
    ws.title = "Khoi luong"
    ws.append(["Bảng K95 giả lập"])
    for i, nhan in enumerate(("Tên cọc", "Lý trình", "K.Cách lẻ", "Diện tích", None, None, "Khối lượng"), 1):
        if nhan is not None:
            ws.cell(12, i, nhan)
    ws.merge_cells("D12:F12")
    ws.merge_cells("G12:I12")
    ws.append([None, None, None] + ["Thiết kế", "Thi công", "Nghiệm thu"] * 2)
    ws.append([None, None, "m", "m²", "m²", "m²", "m³", "m³", "m³"])
    ws.append([f"({i})" for i in range(1, 10)])
    ws.append(["C01", 0, None, 1, 1, 1])
    ws.append([None, None, 20, None, None, None, 40, 40, 40])
    ws.append(["C01", 20, None, 3, 3, 3])
    ws.append([None, None, 10, None, None, None, 40, 40, 45])
    ws.append([3, 30, None, 5, 5, 5])
    ws.append([None, None, 10, None, None, None, 55, 55, 55])
    ws.append(["C04", 40, None, 6, 6, 6])
    if tong is not None:
        ws.append(["Tổng", None, None, None, None, None, 135, 135, tong])
    with patch("tempfile.tempdir", str(tep.parent)):
        wb.save(tep)
    wb.close()


class TestNghiemThuK95(unittest.TestCase):
    def setUp(self):
        self.thu_muc = GOC / "out" / f"test_k95_{uuid4().hex}"
        self.thu_muc.mkdir(parents=True)
        self.xlsx = self.thu_muc / "gia_lap.xlsx"

    def test_doc_ghep_doan_va_bao_lech(self):
        tao_bang(self.xlsx)
        ket_qua = nghiem_thu_k95.phan_tich(self.xlsx)
        hm = ket_qua.du_lieu()["hang_muc"]
        self.assertEqual(len(hm), 3)
        self.assertEqual([h["id"] for h in hm], ["K95-C01", "K95-C01-2", "K95-3"])
        self.assertEqual([h["khoi_luong"] for h in hm], [40, 45, 55])
        self.assertEqual([h["cong_thuc"] for h in hm], ["2*20", None, "5.5*10"])
        self.assertEqual([h["do_tin_cay"] for h in hm], ["cao", "thap", "cao"])
        self.assertEqual(hm[0]["cau_kien"]["ly_trinh"], "Km00+000.00 - Km00+020.00")
        self.assertEqual(hm[0]["nguon"][0]["vung"], "'Khoi luong'!A16:I18")
        self.assertEqual(ket_qua.tong, Decimal(140))
        self.assertTrue(ket_qua.khop_tong)
        self.assertEqual(ket_qua.can_kiem, [])
        bao_cao = nghiem_thu_k95.bao_cao(ket_qua)
        self.assertIn("K95-C01-2` (dòng 19) có NT 45 m³, tính lại 40 m³", bao_cao)
        self.assertIn("K95-C01-2` (dòng 19) có TC 40 m³, NT 45 m³", bao_cao)
        self.assertIn("khớp ô I23", bao_cao)
        dich = self.thu_muc / "hang_muc.json"
        self.assertEqual(nghiem_thu_k95.main([str(self.xlsx), str(dich)]), 0)
        du_lieu = json.loads(dich.read_text(encoding="utf-8"))
        self.assertEqual(du_lieu, ket_qua.du_lieu())
        self.assertEqual(validate.kiem(du_lieu), [])

    def test_tong_lech(self):
        tao_bang(self.xlsx, tong=141)
        ket_qua = nghiem_thu_k95.phan_tich(self.xlsx)
        self.assertFalse(ket_qua.khop_tong)
        self.assertEqual(ket_qua.doan[0].hang_muc["do_tin_cay"], "vua")
        self.assertIn("lệch ô I23", nghiem_thu_k95.bao_cao(ket_qua))

    def test_thieu_dong_tong(self):
        tao_bang(self.xlsx, tong=None)
        ket_qua = nghiem_thu_k95.phan_tich(self.xlsx)
        self.assertFalse(ket_qua.khop_tong)
        self.assertEqual(ket_qua.doan[0].hang_muc["do_tin_cay"], "vua")
        self.assertIn("[?] Chưa xác định được tổng NT", nghiem_thu_k95.bao_cao(ket_qua))

    def test_sheet_thua_qua_gioi_han(self):
        wb = Workbook()
        wb.active.title = "Khoi luong"
        wb.active["I1048576"] = 1
        with patch("tempfile.tempdir", str(self.thu_muc)):
            wb.save(self.xlsx)
        wb.close()
        with self.assertRaisesRegex(ValueError, "giới hạn"):
            nghiem_thu_k95.phan_tich(self.xlsx)

    def test_cli_giu_so_va_khong_ghi_de(self):
        tao_bang(self.xlsx)
        dich = self.thu_muc / "hang_muc.json"
        dich.write_text("đã có", encoding="utf-8")
        nguon = self.xlsx.read_bytes()
        self.assertEqual(nghiem_thu_k95.main([str(self.xlsx), str(dich)]), 1)
        self.assertEqual(dich.read_text(encoding="utf-8"), "đã có")
        self.assertEqual(self.xlsx.read_bytes(), nguon)
        self.assertIsInstance(nghiem_thu_k95.phan_tich(self.xlsx).du_lieu()["hang_muc"][0]["khoi_luong"],
                              Decimal)

    def test_nguong_cli_va_api_giong_nhau(self):
        tao_bang(self.xlsx)
        kq = nghiem_thu_k95.phan_tich(self.xlsx)
        d = kq.doan[0]
        d.thi_cong, d.thiet_ke = Decimal("40.20"), Decimal("42")
        self.assertEqual(d.doi_chieu()["ket_qua"], "ĐẠT")
        self.assertIn("0,5% ở 2/3", nghiem_thu_k95.bao_cao(kq))
        self.assertIn("5% ở 2/3", nghiem_thu_k95.bao_cao(kq))
        d.thi_cong, d.thiet_ke = Decimal("40.21"), Decimal("42.01")
        self.assertEqual(d.doi_chieu()["ket_qua"], "LỆCH")
        self.assertIn("0,5% ở 1/3", nghiem_thu_k95.bao_cao(kq))
        self.assertIn("5% ở 1/3", nghiem_thu_k95.bao_cao(kq))


if __name__ == "__main__":
    unittest.main()
