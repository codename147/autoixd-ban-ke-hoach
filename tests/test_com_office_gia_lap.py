"""Kiểm quyền sở hữu và hạn giờ Office với tiến trình, cửa sổ và COM giả."""

import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from openpyxl import load_workbook

GOC = Path(__file__).resolve().parents[1]
if str(GOC) not in sys.path:
    sys.path.insert(0, str(GOC))

from modules.lap_bao_cao import _com_office as office, chuyen_dinh_dang as dinh_dang


class ComOfficeGiaLap(unittest.TestCase):
    def setUp(self):
        self.app = mock.Mock(UserControl=False, Documents=mock.MagicMock(), Workbooks=mock.MagicMock())
        self.app.ProtectedViewWindows.Count = 0
        self.app.Workbooks.Count = 1
        self.app.Calculation = -4105
        self.client = mock.Mock()
        self.client.DispatchEx.return_value = self.app
        self.client.Dispatch.return_value = self.app
        self.api = mock.Mock()
        self.file = mock.Mock()
        self.process = mock.Mock()
        self.event = mock.Mock(WAIT_TIMEOUT=258)
        self.event.WaitForSingleObject.return_value = 258
        self.com = mock.Mock()
        gia = {
            "win32com": SimpleNamespace(client=self.client),
            "win32com.client": self.client,
            "win32api": self.api,
            "win32file": self.file,
            "win32process": self.process,
            "win32event": self.event,
            "win32gui": mock.Mock(),
            "win32con": SimpleNamespace(PROCESS_TERMINATE=1, SYNCHRONIZE=2),
            "pythoncom": self.com,
            "pywintypes": SimpleNamespace(error=OSError, com_error=RuntimeError),
        }
        self.enterContext(mock.patch.dict(sys.modules, gia))
        self.tam = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.nguon = self.tam / "goc.xlsb"
        self.nguon.write_bytes(b"tep gia")
        self.dich = self.tam / "dich.xlsx"

    def chuyen(self, loai, truoc, pid):
        self.process.EnumProcesses.side_effect = [truoc, [12, 23]]
        self.process.GetWindowThreadProcessId.return_value = (1, pid)
        theo_doi = office._TheoDoiOffice(loai)
        with mock.patch.object(office, "_pid_word", return_value=pid):
            office._chuyen(loai, str(self.nguon), str(self.dich), theo_doi)
        return theo_doi

    def test_pid_word_chua_co_cua_so(self):
        self.app.Documents.Count = 0
        self.process.GetWindowThreadProcessId.return_value = (1, 23)
        with mock.patch.object(office, "_hwnd_word", side_effect=[None, 99]):
            self.assertEqual(office._pid_word(self.app), 23)
        self.app.Documents.Add.assert_called_once_with(Visible=False)
        self.app.Documents.Add.return_value.Close.assert_called_once_with(0)

    def test_word_pid_cu_khi_co_them_tien_trinh_khac(self):
        theo_doi = self.chuyen("word", [12], 12)
        self.assertNotEqual(self.app.Documents.Open.call_args.args[0], str(self.nguon))
        self.file.CopyFile.assert_called_once_with(str(self.nguon), self.app.Documents.Open.call_args.args[0], True)
        self.app.Documents.Open.return_value.Close.assert_called_once_with(0)
        self.app.Quit.assert_not_called()
        self.api.OpenProcess.assert_not_called()
        theo_doi.diet_neu_an()
        self.api.TerminateProcess.assert_not_called()

    def test_excel_tat_tinh_truoc_khi_mo_va_khoi_phuc_cau_hinh(self):
        def mo(*args, **kw):
            self.assertEqual(self.app.Calculation, -4135)
            self.assertFalse(self.app.CalculateBeforeSave)
            self.assertEqual(args[1:4], (0, True, self.com.Missing))
            self.assertEqual(args[4:6], (office._MAT_KHAU_SAI, office._MAT_KHAU_SAI))
            self.assertTrue(kw["IgnoreReadOnlyRecommended"])
            return book

        book = mock.Mock()
        self.app.Workbooks.Open.side_effect = mo
        self.chuyen("excel", [12], 23)
        book.SaveAs.assert_called_once_with(str(self.dich), 51, "", "")
        book.Close.assert_called_once_with(False)
        self.assertEqual(self.app.Calculation, -4105)
        self.app.Quit.assert_called_once_with()

    def test_excel_pid_moi_co_workbook_la_thi_chi_dong_ban_sao(self):
        self.app.Workbooks.__iter__.return_value = [SimpleNamespace(FullName=str(self.nguon))]
        theo_doi = self.chuyen("excel", [12], 23)
        self.assertNotEqual(self.app.Workbooks.Open.call_args.args[0], str(self.nguon))
        self.app.Workbooks.Open.return_value.Close.assert_called_once_with(False)
        self.app.Quit.assert_not_called()
        theo_doi.diet_neu_an()
        self.api.TerminateProcess.assert_not_called()

    def test_qua_han_chi_diet_khi_phien_van_an(self):
        theo_doi = office._TheoDoiOffice("word")
        handle = object()
        theo_doi.gan_phien(self.app, 23, {12}, {12, 23}, handle)
        with mock.patch.object(office, "_co_cua_so_hien", return_value=True):
            theo_doi.diet_neu_an()
        self.api.TerminateProcess.assert_not_called()
        with mock.patch.object(office, "_co_cua_so_hien", return_value=False):
            theo_doi.diet_neu_an()
        self.api.TerminateProcess.assert_called_once_with(handle, 3)

    def test_worker_het_han_du_khong_xac_dinh_duoc_pid(self):
        theo_doi = office._TheoDoiOffice("word")
        with mock.patch.object(theo_doi.dung, "wait", return_value=False), mock.patch.object(office.os, "_exit") as thoat:
            theo_doi.qua_han()
        thoat.assert_called_once_with(3)
        self.api.TerminateProcess.assert_not_called()

    def test_tien_trinh_cha_tra_loi_khi_worker_khong_phan_hoi(self):
        with (
            mock.patch.object(dinh_dang.sys, "platform", "win32"),
            mock.patch.object(dinh_dang.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True),
            mock.patch.object(dinh_dang.subprocess, "run", side_effect=subprocess.TimeoutExpired("worker", 45)) as chay,
        ):
            self.assertFalse(dinh_dang._chuyen_bang_office(self.nguon, self.dich))
        chay.assert_called_once()
        self.assertEqual(chay.call_args.args[0][0], sys.executable)
        self.assertEqual(chay.call_args.kwargs["timeout"], 45)


class DuLieuDinhDangCu(unittest.TestCase):
    def test_xlsb_giu_hang_va_cot_neu_iterator_bo_o_trong(self):
        o = SimpleNamespace
        sheet = mock.Mock()
        sheet.rows.return_value = [[o(r=1, c=1, v=20), o(r=1, c=4, v=5850)], [o(r=3, c=0, v="")]]
        self.assertEqual(list(dinh_dang._dong_xlsb(sheet)), [[], [None, 20, None, None, 5850], [], [None]])

    def test_xls_phan_biet_cache_rong_va_so_khong_da_tinh(self):
        def record(ma, du_lieu=b""):
            return struct.pack("<HH", ma, len(du_lieu)) + du_lieu

        def bof(loai):
            return record(0x0809, struct.pack("<HHHHII", 0x0600, loai, 0x0DBB, 0x07CC, 0x41, 0x06))

        def thong_tin_sheet(vi_tri):
            return record(0x0085, struct.pack("<IBBBB", vi_tri, 0, 0, 1, 0) + b"S")

        def cong_thuc(cot, cache):
            return record(0x0006, struct.pack("<HHH", 2, cot, 0) + cache
                          + struct.pack("<HIH", 0, 0, 3) + b"\x1e\x01\x00")

        dau_sheet = len(bof(5) + thong_tin_sheet(0) + record(0x000A))
        cache_so_khong = struct.pack("<d", 0)
        stream = (
            bof(5) + thong_tin_sheet(dau_sheet) + record(0x000A) + bof(0x0010)
            + cong_thuc(1, cache_so_khong)
            + record(0x005E, b"\x00\x00")
            + cong_thuc(2, cache_so_khong)
            + cong_thuc(3, b"\x03\x00\x00\x00\x00\x00\xff\xff")
            + record(0x000A)
        )
        with tempfile.TemporaryDirectory() as tam:
            nguon = Path(tam) / "cache.xls"
            nguon.write_bytes(stream)
            for kiem, mong_doi in ((False, (0, 0, None)), (True, (0, "#GETTING_DATA", "#GETTING_DATA"))):
                with dinh_dang.mo_de_doc(nguon, kiem_cache_cong_thuc=kiem) as xlsx:
                    wb = load_workbook(xlsx, read_only=True, data_only=True)
                    try:
                        dong = next(wb.active.iter_rows(min_row=3, max_row=3, min_col=2, max_col=4, values_only=True))
                        self.assertEqual(dong, mong_doi)
                    finally:
                        wb.close()
