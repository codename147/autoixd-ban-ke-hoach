"""Mọi đời Excel/Word đi qua cùng một lối chuẩn hoá. Tệp định dạng cũ do Excel/Word thật tạo ra."""

import io
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook

from modules.lap_bao_cao import chuyen_dinh_dang, kho_mau
from modules.lap_bao_cao.dien_mau import xuat_bao_cao
from modules.lap_bao_cao.doc_nguon import doc_nhieu_nguon
from tools import nghiem_thu_coc, nghiem_thu_k95

EXCEL = {".xlsx": 51, ".xlsm": 52, ".xls": 56, ".xlsb": 50, ".xltx": 54, ".xltm": 53}
WORD = {".docx": 16, ".docm": 13, ".dotx": 14, ".dotm": 15, ".doc": 0, ".rtf": 6, ".odt": 23}
NGAY = datetime(2026, 11, 5)


def _com(ten):
    try:
        import win32com.client

        app = win32com.client.DispatchEx(ten)
    except Exception:
        return None
    app.DisplayAlerts = 0
    return app


def tao_tep_excel(thu_muc, ten, cac_sheet):
    """cac_sheet: {tên sheet: {(dòng, cột): giá trị}}; lưu đủ sáu định dạng bằng Excel."""
    app = _com("Excel.Application")
    if app is None:
        return {}
    try:
        goc = Path(thu_muc) / f"_{ten}.xlsx"
        wb = Workbook()
        wb.remove(wb.active)
        for ten_sheet, o in cac_sheet.items():
            ws = wb.create_sheet(ten_sheet)
            for (dong, cot), gia_tri in o.items():
                ws.cell(dong, cot, gia_tri)
        wb.save(goc)
        ket_qua = {}
        for duoi, ma in EXCEL.items():
            book = app.Workbooks.Open(str(goc))
            dich = Path(thu_muc) / f"{ten}{duoi}"
            book.SaveAs(str(dich), ma)
            book.Close(False)
            ket_qua[duoi] = dich
        return ket_qua
    finally:
        app.Quit()


def tao_tep_word(thu_muc, ten, noi_dung):
    app = _com("Word.Application")
    if app is None:
        return {}
    try:
        ket_qua = {}
        for duoi, ma in WORD.items():
            doc = app.Documents.Add()
            doc.Content.Text = noi_dung
            dich = Path(thu_muc) / f"{ten}{duoi}"
            doc.SaveAs2(str(dich), ma)
            doc.Close(0)
            ket_qua[duoi] = dich
        return ket_qua
    finally:
        app.Quit(0)


def bang_coc():
    return {"Coc": {(1, 1): "Cọc", (1, 2): "Đường kính", (1, 3): "Chiều dài", (1, 4): "Ngày",
                    (2, 1): "M1-C1", (2, 2): 1.2, (2, 3): 35.75, (2, 4): NGAY}}


def bang_k95():
    dong = [["C01", 0, None, 1, 2, 3], [None, None, 10, None, None, None, 42, 40.2, 40],
            ["C02", 10, None, 3, 4, 5], ["Tổng", None, None, None, None, None, None, None, 40]]
    o = {(15, 1): "DẤU GIẢ LẬP"}
    for i, gia_tri in enumerate(dong, 16):
        o.update({(i, j): v for j, v in enumerate(gia_tri, 1) if v is not None})
    return {"Khoi luong": o}


def chu(tep):
    if tep.suffix.lower().startswith(".x"):
        wb = load_workbook(tep)
        return " ".join(str(o.value) for ws in wb for d in ws.iter_rows() for o in d)
    with ZipFile(tep) as goi:
        return goi.read("word/document.xml").decode("utf-8")


class DinhDangOffice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tam = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        goc = Path(cls.tam.name)
        cls.coc = tao_tep_excel(goc, "coc", bang_coc())
        cls.k95 = tao_tep_excel(goc, "k95", bang_k95())
        cls.mau_excel = tao_tep_excel(goc, "mau_e", {"BB": {(1, 1): "Cọc {{coc}}", (2, 1): "{{chieu_dai}}"}})
        cls.mau_word = tao_tep_word(goc, "mau_w", "Cọc {{coc}} dài {{chieu_dai}}\r")
        cls.nguon_word = tao_tep_word(goc, "nguon_w", "Chiều dài: 35,75\r")

    @classmethod
    def tearDownClass(cls):
        cls.tam.cleanup()

    def can(self, cac_tep):
        if not cac_tep:
            self.skipTest("Máy không có Excel/Word")
        return cac_tep.items()

    def test_doc_so_lieu_coc_moi_dinh_dang(self):
        for duoi, tep in self.can(self.coc):
            with self.subTest(duoi):
                self.assertEqual(nghiem_thu_coc.doc_bang(tep)["hang"],
                                 [{"coc": "M1-C1", "duong_kinh": "1.2", "chieu_dai": "35.75", "ngay": "2026-11-05"}])

    def test_doc_k95_moi_dinh_dang(self):
        for duoi, tep in self.can(self.k95):
            with self.subTest(duoi):
                kq = nghiem_thu_k95.phan_tich(tep)
                self.assertEqual((len(kq.doan), kq.tong, kq.khop_tong), (1, 40, True))
                self.assertEqual(kq.doan[0].hang_muc["nguon"][0]["file"], tep.name)

    def test_mau_moi_dinh_dang_dien_duoc(self):
        kho = Path(self.tam.name) / "kho"
        cac_mau = dict(self.can(self.mau_excel)) | {f"w{d}": t for d, t in self.can(self.mau_word)}
        for khoa, tep in cac_mau.items():
            with self.subTest(khoa):
                mau = kho_mau.them_mau(kho, "", tep.name, tep.read_bytes())
                duoi = tep.suffix.lower()
                mong = {".xls": "xlsx", ".xlsb": "xlsx", ".xltx": "xlsx", ".xltm": "xlsm", ".doc": "docx",
                        ".rtf": "docx", ".odt": "docx", ".dotx": "docx", ".dotm": "docm"}.get(duoi, duoi[1:])
                self.assertEqual((mau["loai"], mau["danh_sach_the"]), (mong, ["coc", "chieu_dai"]))
                self.assertIn(mong, kho_mau.MIME_MAU)
                ra = xuat_bao_cao(kho_mau.lay_duong_dan_mau(kho, mau["ma"]), {"coc": "M1-C1", "chieu_dai": "35.75"},
                                  Path(self.tam.name) / f"ra_{mau['ma']}.{mau['loai']}")
                self.assertIn("M1-C1", chu(ra))
                self.assertNotIn("{{", chu(ra))

    def test_nguon_lap_bao_cao(self):
        for duoi, tep in list(self.can(self.coc)) + list(self.can(self.nguon_word)):
            with self.subTest(duoi):
                kq = doc_nhieu_nguon([tep])
                self.assertIn("35", str(kq["van_ban_nguon"]))
                self.assertEqual(kq["canh_bao"], [])


class KhongCanOffice(unittest.TestCase):
    def test_macro_con_nguyen_va_dung_duoi(self):
        """vbaProject giả: chỉ kiểm byte macro đi qua bộ điền mẫu không đổi."""
        wb = Workbook()
        wb.active["A1"] = "{{coc}}"
        raw = io.BytesIO()
        wb.save(raw)
        word = io.BytesIO()
        with ZipFile(word, "w") as goi:
            goi.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                         'wordprocessingml/2006/main"><w:p><w:r><w:t>{{coc}}</w:t></w:r></w:p></w:document>')
            goi.writestr("[Content_Types].xml", "<Types/>")
        with tempfile.TemporaryDirectory() as tam:
            for duoi, du_lieu, phan in ((".xlsm", raw, "xl/vbaProject.bin"), (".docm", word, "word/vbaProject.bin")):
                with ZipFile(du_lieu, "a") as goi:
                    goi.writestr(phan, b"macro gia")
                mau = kho_mau.them_mau(tam, "", "mau" + duoi, du_lieu.getvalue())
                ra = xuat_bao_cao(kho_mau.lay_duong_dan_mau(tam, mau["ma"]), {"coc": "C1"}, Path(tam) / ("ra" + duoi))
                with ZipFile(ra) as goi:
                    self.assertEqual(goi.read(phan), b"macro gia")

    def test_khong_co_office_thi_bao_cach_luu(self):
        with mock.patch.object(chuyen_dinh_dang, "_chuyen_bang_office", return_value=False):
            for duoi, cach in ((".xls", "Excel và lưu thành .xlsx"), (".doc", "Word và lưu thành .docx")):
                with self.assertRaisesRegex(kho_mau.LoiKhoMau, cach):
                    chuyen_dinh_dang.chuan_hoa_mau(b"rac", duoi)
            with tempfile.TemporaryDirectory() as tam:
                tep = Path(tam) / "a.xlsb"
                tep.write_bytes(b"rac")
                with self.assertRaisesRegex(kho_mau.LoiKhoMau, "lưu thành .xlsx"):
                    nghiem_thu_coc.doc_bang(tep)


if __name__ == "__main__":
    unittest.main()
