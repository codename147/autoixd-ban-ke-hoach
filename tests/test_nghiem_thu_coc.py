"""Kiểm số thập phân dấu phẩy khi xuất biên bản cọc khoan nhồi."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from modules.lap_bao_cao import dien_mau
from modules.lap_bao_cao.dien_mau import xuat_bao_cao
from modules.lap_bao_cao.kho_mau import LoiKhoMau, them_mau
from tools import nghiem_thu_coc

GIA_TRI = {"duong_kinh": "1.2"}


class TestDauPhayThapPhan(unittest.TestCase):
    def setUp(self):
        tam = tempfile.TemporaryDirectory()
        self.addCleanup(tam.cleanup)
        self.goc = Path(tam.name)

    def xuat_xlsx(self, noi_dung, bang=GIA_TRI, **tuy_chon):
        mau = self.goc / "mau.xlsx"
        wb = Workbook()
        wb.active.title = "wb"
        wb.active["B1"] = noi_dung
        wb.save(mau)
        wb.close()
        dich = xuat_bao_cao(mau, bang, self.goc / "ra.xlsx", **tuy_chon)
        wb = load_workbook(dich)
        self.addCleanup(wb.close)
        return wb["wb"]["B1"]

    def tao_docx(self, trong=False):
        mau = self.goc / "mau.docx"
        # Giữ cả thẻ trong bảng và thẻ Word chia thành ba run.
        than = "<w:p/>" if trong else (
            "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>{{duong_kinh}}</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
            "<w:p><w:r><w:t>D = {{duong</w:t></w:r><w:r><w:t>_ki</w:t></w:r>"
            "<w:r><w:t>nh}} m</w:t></w:r></w:p>"
        )
        with ZipFile(mau, "w") as goi:
            goi.writestr("word/document.xml",
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         f"<w:body>{than}</w:body></w:document>")
        return mau

    def xml_docx(self, tep):
        with ZipFile(tep) as goi:
            return goi.read("word/document.xml").decode()

    def test_o_the_don_xlsx_van_la_so(self):
        o = self.xuat_xlsx("{{duong_kinh}}", dau_phay_thap_phan=True)
        self.assertEqual(o.value, 1.2)
        self.assertEqual(o.data_type, "n")

    def test_the_trong_cau_xlsx_dau_phay(self):
        o = self.xuat_xlsx("D = {{duong_kinh}} m", dau_phay_thap_phan=True)
        self.assertEqual(o.value, "D = 1,2 m")

    def test_chi_doi_so_thuan_co_phan_thap_phan(self):
        bang = {"a": "-0.5", "b": "24", "c": "D1.2", "d": "08.12.2026"}
        o = self.xuat_xlsx("{{a}} | {{b}} | {{c}} | {{d}}", bang, dau_phay_thap_phan=True)
        self.assertEqual(o.value, "-0,5 | 24 | D1.2 | 08.12.2026")

    def test_inline_string_giu_o_so_va_doi_chu(self):
        xml = (b'<worksheet><sheetData><row><c r="A1" t="inlineStr"><is><t>{{duong_kinh}}</t></is></c>'
               b'<c r="B1" t="inlineStr"><is><t>D = {{duong_kinh}}</t></is></c></row></sheetData></worksheet>')
        ra = dien_mau._thay_the_inline_sheet_xlsx(xml, GIA_TRI, bang_chu={"duong_kinh": "1,2"}).decode()
        self.assertIn('<c r="A1"><v>1.2</v></c>', ra)
        self.assertIn("<t>D = 1,2</t>", ra)

    def test_docx_dau_phay_va_the_tach_run(self):
        dich = xuat_bao_cao(self.tao_docx(), GIA_TRI, self.goc / "ra.docx", dau_phay_thap_phan=True)
        xml = self.xml_docx(dich)
        self.assertEqual(xml.count("1,2"), 2)
        self.assertNotIn("1.2</w:t>", xml)
        self.assertNotIn("{{", xml)

    def test_lap_bao_cao_khong_doi(self):
        self.assertEqual(self.xuat_xlsx("D = {{duong_kinh}} m").value, "D = 1.2 m")
        dich = xuat_bao_cao(self.tao_docx(), GIA_TRI, self.goc / "ra.docx")
        self.assertIn("1.2", self.xml_docx(dich))

    def test_xuat_bien_ban_coc_dung_dau_phay(self):
        mau = self.tao_docx()
        thong_tin_mau = {"ma": "m", "ten": "mau", "loai": "docx", "danh_sach_the": ["duong_kinh"]}
        with patch.object(nghiem_thu_coc, "lay_duong_dan_mau", return_value=mau), \
                patch.object(nghiem_thu_coc, "liet_ke_mau", return_value=[thong_tin_mau]):
            tep, _, _ = nghiem_thu_coc.xuat(
                self.goc, self.goc,
                {"ma_mau": "m", "cot_ten": "coc", "hang": [{"coc": "C1", "duong_kinh": "1.2"}]}, {})
        self.assertIn("1,2", self.xml_docx(tep))

    def test_bien_ban_khong_the_canh_bao_va_chan_xuat(self):
        tep = self.tao_docx(trong=True)
        kho = self.goc / "kho"
        mau = nghiem_thu_coc.ban_ghi_mau(them_mau(kho, "Mẫu trống", tep.name, tep.read_bytes()))
        self.assertEqual(mau["the"], [])
        self.assertIn("app sẽ không điền gì", mau["canh_bao"])
        with self.assertRaisesRegex(LoiKhoMau, "app sẽ không điền gì"):
            nghiem_thu_coc.xuat(self.goc / "kho", self.goc, {
                "ma_mau": mau["ma"], "cot_ten": "coc", "hang": [{"coc": "C1"}],
            }, {})


if __name__ == "__main__":
    unittest.main()
