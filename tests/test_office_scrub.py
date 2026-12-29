import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.packaging.custom import StringProperty
from openpyxl.packaging.relationship import Relationship
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.workbook.external_link.external import ExternalBook, ExternalLink

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from tools import office_scrub


class TestOfficeScrub(unittest.TestCase):
    def setUp(self):
        self.thu_muc = GOC / "out" / f"test_scrub_{uuid4().hex}"
        self.thu_muc.mkdir(parents=True)
        self.goc = self.thu_muc / "gia_lap.xlsx"
        self.sach = self.thu_muc / "gia_lap_sach.xlsx"

    def tao_tep(self, ct="=1+2", them_thread=False):
        wb = Workbook()
        ws = wb.active
        ws.title = "Giả lập"
        ws["B1"] = ct
        ws["B2"] = 42
        ws["B2"].number_format = "0.00"
        ws["B2"].comment = Comment("Nhận xét giả", "Tác giả nhận xét giả")
        ws.row_dimensions[9].hidden = True
        ws.column_dimensions["J"].hidden = True
        wb.create_sheet("Bảng phụ").sheet_state = "veryHidden"
        wb.properties.creator = "Tác giả giả"
        wb.properties.lastModifiedBy = "Người sửa giả"
        wb.properties.description = "Biểu mẫu giả"
        wb.custom_doc_props.append(StringProperty(name="Company", value="Công ty giả"))
        wb.custom_doc_props.append(StringProperty(name="CacheLocation", value="C:\\GiaLap\\tep.xlsx"))
        wb.custom_doc_props.append(StringProperty(name="Description", value="Chuỗi giả"))
        nk = DefinedName("Ngoai", attr_text="'[1]Sheet1'!$A$1")
        wb.defined_names.add(nk)
        link = ExternalLink(externalBook=ExternalBook(id="rId1"))
        link.file_link = Relationship(type="externalLinkPath", Target="file:///C:/GiaLap/tep.xlsx",
                                      TargetMode="External", Id="rId1")
        wb._external_links.append(link)
        with patch("tempfile.tempdir", str(self.thu_muc)):
            if not them_thread:
                wb.save(self.goc)
                return
            data = io.BytesIO()
            wb.save(data)

        # Gắn phần nhận xét theo luồng và rId ngay trong XML sheet giả.
        thread = "xl/threadedComments/threadedComment1.xml"
        rel = "xl/worksheets/_rels/sheet1.xml.rels"
        sheet = "xl/worksheets/sheet1.xml"
        types = "[Content_Types].xml"
        with ZipFile(data) as vao, ZipFile(self.goc, "x") as ra:
            for part in vao.namelist():
                noi_dung = vao.read(part)
                if part == rel:
                    noi_dung = noi_dung.replace(b"</Relationships>", (
                        b'<Relationship Id="rIdThread" Target="../threadedComments/threadedComment1.xml" '
                        b'Type="http://schemas.microsoft.com/office/2017/10/relationships/threadedComment"/>'
                        b'</Relationships>'
                    ))
                if part == sheet:
                    noi_dung = noi_dung.replace(b"</worksheet>", (
                        b'<extLst><ext uri="urn:gia-lap"><link xmlns:r="http://schemas.openxmlformats.org/'
                        b'officeDocument/2006/relationships" r:id="rIdThread"/></ext></extLst></worksheet>'
                    ))
                if part == types:
                    noi_dung = noi_dung.replace(b"</Types>", (
                        b'<Override PartName="/xl/threadedComments/threadedComment1.xml" '
                        b'ContentType="application/vnd.ms-excel.threadedcomments+xml"/></Types>'
                    ))
                ra.writestr(part, noi_dung)
            ra.writestr(thread, '<ThreadedComments><ThreadedComment ref="A1">Nội dung giả</ThreadedComment></ThreadedComments>')

    def test_metadata_comment_an_va_lien_ket_khong_dung(self):
        self.tao_tep()
        truoc = self.goc.read_bytes()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(office_scrub.main([str(self.goc), "--bao-cao"]), 0)
        self.assertFalse(self.sach.exists())
        with ZipFile(self.goc) as goi:
            ke_hoach = office_scrub.kiem_ke(goi)
            self.assertTrue(any("veryHidden" in x for x in ke_hoach.quan_sat))
            self.assertTrue(any("hàng ẩn" in x for x in ke_hoach.quan_sat))
            self.assertTrue(any("cột ẩn" in x for x in ke_hoach.quan_sat))
            self.assertFalse(ke_hoach.dang_dung_lien_ket)
            office_scrub.ghi_goi(goi, ke_hoach, self.sach)
            with self.assertRaises(FileExistsError):
                office_scrub.ghi_goi(goi, ke_hoach, self.sach)
        self.assertEqual(self.goc.read_bytes(), truoc)
        with ZipFile(self.goc) as fo, ZipFile(self.sach) as fc:
            for p in ("xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"):
                self.assertEqual(fo.read(p), fc.read(p))
            self.assertFalse(any("/externalLinks/" in p or "/comments/" in p for p in fc.namelist()))
            self.assertTrue(all(b"ObjectType=\"Note\"" not in fc.read(p) for p in fc.namelist() if p.endswith(".vml")))
        wb = load_workbook(self.sach)
        try:
            self.assertIn(wb.properties.creator, ("", None))
            self.assertIn(wb.properties.lastModifiedBy, ("", None))
            self.assertEqual(wb.properties.description, "Biểu mẫu giả")
            self.assertEqual(wb.custom_doc_props.names, ["Description"])
            self.assertNotIn("Ngoai", wb.defined_names)
            self.assertEqual(wb["Giả lập"]["B1"].value, "=1+2")
            self.assertEqual(wb["Giả lập"]["B2"].value, 42)
            self.assertEqual(wb["Giả lập"]["B2"].number_format, "0.00")
            self.assertIsNone(wb["Giả lập"]["B2"].comment)
        finally:
            wb.close()

    def test_threaded_comment_bo_quan_he_va_khai_bao(self):
        self.tao_tep(them_thread=True)
        with ZipFile(self.goc) as goi:
            office_scrub.ghi_goi(goi, office_scrub.kiem_ke(goi), self.sach)
        with ZipFile(self.sach) as goi:
            self.assertFalse(any("threadedComment" in p for p in goi.namelist()))
            self.assertNotIn(b"rIdThread", goi.read("xl/worksheets/sheet1.xml"))
            self.assertNotIn(b"rIdThread", goi.read("xl/worksheets/_rels/sheet1.xml.rels"))
            self.assertNotIn(b"threadedComment", goi.read("[Content_Types].xml"))

    def test_cong_thuc_dung_lien_ket_chi_bao(self):
        self.tao_tep("=Ngoai+1")
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(office_scrub.main([str(self.goc), "--ra", str(self.sach)]), 2)
        self.assertIn("Giả lập!B1", stdout.getvalue())
        self.assertFalse(self.sach.exists())

    def test_chan_xml_doctype_va_zip_bomb(self):
        from tools import ooxml

        tep_dtd = self.thu_muc / "co_dtd.xlsx"
        with ZipFile(tep_dtd, "x") as zf:
            zf.writestr("xl/workbook.xml", '<!DOCTYPE x [<!ENTITY a "1">]><workbook/>')
            zf.writestr("xl/_rels/workbook.xml.rels", "<Relationships/>")
        with ZipFile(tep_dtd) as goi:
            with self.assertRaisesRegex(ValueError, "DOCTYPE"):
                office_scrub.kiem_ke(goi)

        self.tao_tep()
        with ZipFile(self.goc) as goi:
            with patch.object(ooxml, "TOI_DA_GIAI_NEN_ZIP", 100):
                with self.assertRaisesRegex(ValueError, "vượt quá"):
                    ooxml.kiem_tra_zip(goi, toi_da_byte=100)
