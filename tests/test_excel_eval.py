import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from openpyxl import Workbook

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from tools import excel_eval


class TestExcelEval(unittest.TestCase):
    def test_loi_chi_co_trong_cong_thuc_va_cache(self):
        thu_muc = GOC / "out" / f"test_eval_{uuid4().hex}"
        thu_muc.mkdir(parents=True)
        tep = thu_muc / "gia_lap.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.title = "Giả lập"
        for i, loi in enumerate(excel_eval.LOI_EXCEL, 1):
            ws.cell(i, 1, loi)
        ws["B1"] = "=SUM(#REF!A1)"
        ws["B2"] = '="#REF!"'
        ws["B3"] = "=[5]Sheet1!C1"
        ws["B4"] = "='C:\\GiaLap\\[tep_cu.xlsx]Sheet1'!C1"
        ws["B5"] = "=SUM(BangGia[DonGia])"
        ws["B6"] = "42"
        ws["B7"] = "=SUM(BangGia[2024])"
        ws["B8"] = "='UngDungCu'|'TaiLieuCu'!A1"
        with patch("tempfile.tempdir", str(thu_muc)):
            wb.save(tep)
        o = excel_eval.doc_o(tep, ws.title, "B1")
        self.assertIsNone(o.gia_tri)
        self.assertEqual(o.cong_thuc, "=SUM(#REF!A1)")
        self.assertEqual(o.loi, ("REF",))
        self.assertEqual(excel_eval.doc_o(tep, ws.title, "D8").id, "Giả lập!D8")
        self.assertEqual(excel_eval.doc_o(tep, ws.title, "B6").gia_tri, "42")
        kq = excel_eval.quet(tep)[ws.title]
        self.assertEqual(kq["so_cong_thuc"], 7)
        self.assertEqual([d["loi"][0] for d in kq["loi"][:2]], ["REF", "REF"])
        self.assertEqual({d["loi"][0] for d in kq["loi"]}, set(excel_eval.LOI_EXCEL.values()))
        self.assertEqual(len(kq["loi"]), 8)
        self.assertEqual([x["id"] for x in kq["lien_ket_ngoai"]], ["Giả lập!B3", "Giả lập!B4", "Giả lập!B8"])

    def test_quet_khong_sap_khi_chieu_rong_hang_lech(self):
        from types import SimpleNamespace

        class _WsGia:
            def __init__(self, rows):
                self._rows = rows

            def reset_dimensions(self):
                pass

            def iter_rows(self):
                return iter(self._rows)

        class _WbGia:
            def __init__(self, ws):
                self.sheetnames = ["S1"]
                self._ws = ws

            def __getitem__(self, key):
                return self._ws

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        f1 = SimpleNamespace(data_type="f", value="=1+1", coordinate="A1")
        f2 = SimpleNamespace(data_type="f", value="=SUM(#REF!A1)", coordinate="B1")
        v1 = SimpleNamespace(data_type="n", value=2, coordinate="A1")
        wb_ct = _WbGia(_WsGia([(f1, f2)]))
        wb_v = _WbGia(_WsGia([(v1,)]))

        def _mo_gia(file, *, data_only):
            return wb_v if data_only else wb_ct

        with patch.object(excel_eval, "mo_workbook", side_effect=_mo_gia):
            kq = excel_eval.quet("gia.xlsx")["S1"]
        self.assertEqual(kq["so_cong_thuc"], 2)
        self.assertEqual(len(kq["loi"]), 1)
        self.assertEqual(kq["loi"][0]["id"], "S1!B1")
