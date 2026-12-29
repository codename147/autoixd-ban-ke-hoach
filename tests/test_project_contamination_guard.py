import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.workbook.defined_name import DefinedName

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from tools import project_contamination_guard as guard


class TestProjectContaminationGuard(unittest.TestCase):
    def setUp(self):
        self.thu_muc = GOC / "out" / f"test_guard_{uuid4().hex}"
        self.thu_muc.mkdir(parents=True)
        self.dau = {"cam": ["Đồi Vải"], "cho_phep": ["Đồi Vải được phép"]}
        self.rules = self.thu_muc / "dau.json"
        self.rules.write_text(json.dumps(self.dau, ensure_ascii=False), encoding="utf-8")

    def test_van_ban_ten_tep_va_ngoai_le_theo_vi_tri(self):
        tep = self.thu_muc / "doi vai.md"
        tep.write_text("Đồi Vải được phép\nDOI VAI được phép, rồi ĐỒI VẢI", encoding="utf-16")
        kq, loi = guard.quet(self.thu_muc, guard.doc_dau(self.rules), bo_qua=(self.rules,))
        self.assertFalse(loi)
        self.assertEqual([x.vi_tri for x in kq], ["tên tệp", "dòng 2"])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(guard.main([str(self.thu_muc), "--dau", str(self.rules)]), 1)

    def test_xlsx_sheet_text_shared_strings_metadata_ten_comment(self):
        tep = self.thu_muc / "gia_lap.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.title = "DOI VAI"
        ws["A1"] = "Đồi Vải"
        ws["A2"] = "Chuỗi thay bằng shared string"
        ws["B1"].comment = Comment("Đồi Vải", "Tác giả giả lập")
        wb.properties.creator = "ĐỒI VẢI"
        wb.defined_names.add(DefinedName("DinhNghia", attr_text="'DOI VAI'!$A$1"))
        data = io.BytesIO()
        with patch("tempfile.tempdir", str(self.thu_muc)):
            wb.save(data)
        with ZipFile(data) as vao, ZipFile(tep, "x") as ra:
            for p in vao.namelist():
                noi_dung = vao.read(p)
                if p == "xl/worksheets/sheet1.xml":
                    text = noi_dung.decode("utf-8")
                    start, end = text.index('<c r="A2"'), text.index("</c>", text.index('<c r="A2"'))
                    noi_dung = (text[:start] + '<c r="A2" t="s"><v>0</v>' + text[end:]).encode()
                ra.writestr(p, noi_dung)
            ra.writestr("xl/sharedStrings.xml", "<sst><si><r><t>Đồi </t></r><r><t>Vải</t></r></si></sst>")
        kq, loi = guard.quet(tep, self.dau)
        self.assertFalse(loi)
        vitri = [x.vi_tri for x in kq]
        self.assertIn("DOI VAI!A1", vitri)
        self.assertIn("DOI VAI!A2", vitri)
        self.assertTrue(any("tên sheet" in x for x in vitri))
        self.assertTrue(any("sharedStrings.xml" in x for x in vitri))
        self.assertTrue(any("định nghĩa" in x for x in vitri))
        self.assertTrue(any("docProps/core.xml" in x for x in vitri))
        self.assertTrue(any("comment[B1]" in x for x in vitri))

    def test_docx_noi_run_va_nhan_xet(self):
        tep = self.thu_muc / "gia_lap.docx"
        with ZipFile(tep, "x") as goi:
            goi.writestr("word/document.xml", "<document><body><p><r><t>Đồi </t></r><r><t>Vải</t></r></p></body></document>")
            goi.writestr("word/comments.xml", '<comments><comment author="DOI VAI"><p><r><t>Đồi Vải</t></r></p></comment></comments>')
        kq, loi = guard.quet(tep, self.dau)
        self.assertFalse(loi)
        self.assertEqual(len(kq), 3)
        self.assertTrue(any("word/comments.xml" in x.vi_tri and "@author" in x.vi_tri for x in kq))
