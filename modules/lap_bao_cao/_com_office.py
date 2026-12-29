"""Đổi tệp Office trong worker có hạn giờ riêng, tách khỏi tiến trình gọi."""

import gc
import os
import sys
import threading
import uuid
from contextlib import ExitStack
from pathlib import Path

_HAN = 40
_MAT_KHAU_SAI = "khong-co-mat-khau"


def _khong_con_tai_lieu(app, loai):
    """Chỉ cho phép thoát phiên ẩn khi không còn tài liệu nào đang mở."""
    if app.UserControl or app.ProtectedViewWindows.Count:
        return False
    tai_lieu = app.Workbooks if loai == "excel" else app.Documents
    return not any(True for _ in tai_lieu)


def _pid_tu_cua_so(hwnd):
    import win32process

    return win32process.GetWindowThreadProcessId(hwnd)[1] if hwnd else None


def _hwnd_word(app):
    import win32gui

    caption_cu = app.Caption
    nhan = f"autoixd-{uuid.uuid4().hex}"
    try:
        app.Caption = nhan
        tim_thay = []

        def tim(hwnd, _):
            if win32gui.GetClassName(hwnd) == "OpusApp" and nhan in win32gui.GetWindowText(hwnd):
                tim_thay.append(hwnd)
            return True

        win32gui.EnumWindows(tim, None)
        return tim_thay[0] if tim_thay else None
    finally:
        app.Caption = caption_cu


def _pid_word(app):
    if app.UserControl or app.Documents.Count or app.ProtectedViewWindows.Count:
        return None
    hwnd = _hwnd_word(app)
    if hwnd:
        return _pid_tu_cua_so(hwnd)
    # Một số bản Word ẩn chỉ tạo OpusApp sau khi có tài liệu.
    doc = app.Documents.Add(Visible=False)
    try:
        return _pid_tu_cua_so(_hwnd_word(app))
    finally:
        doc.Close(0)


def _co_cua_so_hien(pid, lop):
    """Người dùng mở tệp vào phiên này thì cửa sổ chính sẽ hiện ra."""
    import win32gui
    import win32process

    hien = []

    def tim(hwnd, _):
        if (win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == lop
                and win32process.GetWindowThreadProcessId(hwnd)[1] == pid):
            hien.append(hwnd)
        return True

    win32gui.EnumWindows(tim, None)
    return bool(hien)


class _TheoDoiOffice:
    def __init__(self, loai):
        self.loai = loai
        self.phien = None
        self.dung = threading.Event()

    def gan_phien(self, app, pid, truoc, sau, handle):
        if not pid or pid in truoc or pid not in sau or not _khong_con_tai_lieu(app, self.loai):
            return
        # Giữ handle của tiến trình đã xác minh, không tác động qua PID có thể bị tái sử dụng.
        self.phien = handle, pid

    def _con_song(self, cho_ms=0):
        import win32event

        return win32event.WaitForSingleObject(self.phien[0], cho_ms) == win32event.WAIT_TIMEOUT

    def co_the_thoat(self, app):
        return self.phien is not None and self._con_song() and _khong_con_tai_lieu(app, self.loai)

    def diet_neu_an(self):
        # Không gọi COM: Office treo thì COM không trả lời.
        import win32api

        if self.phien and not _co_cua_so_hien(self.phien[1], "XLMAIN" if self.loai == "excel" else "OpusApp"):
            win32api.TerminateProcess(self.phien[0], 3)

    def cho_thoat(self):
        if self._con_song(5000):
            self.diet_neu_an()

    def qua_han(self):
        try:
            if not self.dung.is_set():
                self.diet_neu_an()
        finally:
            if not self.dung.wait(3):
                os._exit(3)


def _dat_tam(stack, app, ten, gia_tri):
    cu = getattr(app, ten)
    if cu != gia_tri:
        stack.callback(setattr, app, ten, cu)
        setattr(app, ten, gia_tri)


def _chuyen_excel(app, stack, nguon, dich):
    import pythoncom

    _dat_tam(stack, app, "EnableEvents", False)
    _dat_tam(stack, app, "AskToUpdateLinks", False)
    if app.Workbooks.Count == 0:
        # Workbook trống giúp đặt chế độ tính trước khi mở tệp cần đọc.
        trong = app.Workbooks.Add(-4167)  # xlWBATWorksheet
        stack.callback(trong.Close, False)
    _dat_tam(stack, app, "Calculation", -4135)  # xlCalculationManual
    _dat_tam(stack, app, "CalculateBeforeSave", False)

    # Không cập nhật liên kết, mở chỉ đọc, truyền cả mật khẩu mở và mật khẩu ghi.
    # Tham số Format phải bỏ trống bằng Missing: truyền None thì Excel từ chối mở.
    book = app.Workbooks.Open(nguon, 0, True, pythoncom.Missing, _MAT_KHAU_SAI, _MAT_KHAU_SAI,
                              IgnoreReadOnlyRecommended=True, AddToMru=False)
    try:
        # Hai tham số sau định dạng là mật khẩu mở và mật khẩu ghi của bản xuất.
        book.SaveAs(dich, 51, "", "")
    finally:
        book.Close(False)


def _chuyen_word(app, nguon, dich):
    doc = app.Documents.Open(nguon, ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False,
                             PasswordDocument=_MAT_KHAU_SAI, WritePasswordDocument=_MAT_KHAU_SAI,
                             Visible=False, NoEncodingDialog=True)
    try:
        doc.SaveAs2(dich, 16, AddToRecentFiles=False)
    finally:
        doc.Close(0)


def _chuyen(loai, nguon, dich, theo_doi):
    import pywintypes
    import win32api
    import win32com.client
    import win32con
    import win32file
    import win32process

    truoc = set(win32process.EnumProcesses())
    app = win32com.client.DispatchEx("Excel.Application" if loai == "excel" else "Word.Application")
    try:
        with ExitStack() as stack:
            _dat_tam(stack, app, "AutomationSecurity", 3)
            _dat_tam(stack, app, "DisplayAlerts", False if loai == "excel" else 0)
            sau = set(win32process.EnumProcesses())
            if sau - truoc:
                try:
                    pid = _pid_tu_cua_so(app.Hwnd) if loai == "excel" else _pid_word(app)
                    if pid in sau - truoc:
                        handle = win32api.OpenProcess(win32con.PROCESS_TERMINATE | win32con.SYNCHRONIZE, False, pid)
                        theo_doi.gan_phien(app, pid, truoc, sau, handle)
                except (pywintypes.error, pywintypes.com_error):
                    pass  # Không xác minh được phiên thì chỉ xử lý tài liệu của lượt này.
            if theo_doi.phien is None:
                # Phiên dùng chung có thể đã mở chính tệp gốc. Dùng bản sao
                # riêng để Close() chỉ tác động tới tài liệu của lượt chuyển.
                thu_muc = Path(dich).parent / f"nguon-{uuid.uuid4().hex}"
                thu_muc.mkdir()
                ban_sao = str(thu_muc / Path(nguon).name)
                win32file.CopyFile(nguon, ban_sao, True)
                nguon = ban_sao

            if loai == "excel":
                _chuyen_excel(app, stack, nguon, dich)
            else:
                _chuyen_word(app, nguon, dich)
    finally:
        if theo_doi.co_the_thoat(app):
            if loai == "excel":
                app.Quit()
            else:
                app.Quit(0)
            # Còn tham chiếu COM thì Office không chịu thoát.
            del app
            gc.collect()
            theo_doi.cho_thoat()


def _chay(loai, nguon, dich):
    import win32event

    theo_doi = _TheoDoiOffice(loai)
    hen = threading.Timer(_HAN, theo_doi.qua_han)
    hen.daemon = True
    khoa = win32event.CreateMutex(None, False, f"Local\\AutoIXD.ChuyenOffice.{loai}")
    hen.start()
    try:
        # Tuần tự hóa các lượt cùng loại, kể cả từ hai ứng dụng gọi khác nhau.
        win32event.WaitForSingleObject(khoa, win32event.INFINITE)
        try:
            _chuyen(loai, nguon, dich, theo_doi)
        finally:
            win32event.ReleaseMutex(khoa)
    finally:
        theo_doi.dung.set()
        hen.cancel()


if __name__ == "__main__":
    _chay(*sys.argv[1:])
