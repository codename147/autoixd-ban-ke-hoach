"""Khởi động và dừng tiến trình của một module kiểu app ngoài."""

import os
import re
import signal
import socket
import subprocess
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from secrets import token_urlsafe

from core.ai_agent import _mo


THOI_HAN_MO = 30
BIEN_HE_THONG = (
    "SystemRoot", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP",
    "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "SystemDrive",
)


class LoiAppNgoai(RuntimeError):
    pass


class AppNgoai:
    """Mỗi module dùng một thể hiện. mo() chờ mã phiên, tat() dừng cả cây."""

    def __init__(self, thu_muc, lenh, cong, doi_cong=False):
        if type(cong) is not int or not 1 <= cong <= 65535:
            raise ValueError("Cổng app ngoài phải nằm trong khoảng 1 đến 65535.")
        self.thu_muc = thu_muc
        self.lenh = tuple(lenh)
        self.dia_chi = ("127.0.0.1", cong)
        self.doi_cong = doi_cong
        self._goc = (self.lenh, self.dia_chi)
        self._khoa = threading.Lock()
        self._proc = None
        self._trang_thai = {"trang_thai": "da_dung"}

    def _kiem_cong_trong(self):
        with socket.socket() as sock:
            if os.name == "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind(self.dia_chi)
            except OSError as exc:
                raise LoiAppNgoai(f"Không mở được app: cổng đã có dịch vụ khác ({self.dia_chi[1]}).") from exc

    def _sang_cong_khac(self):
        """Cổng khai trong manifest đang bận (thường do AutoIXD cũ còn mở): lấy cổng trống."""
        cu = str(self.dia_chi[1])
        if not self.doi_cong or cu not in self.lenh:
            return False
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            moi = sock.getsockname()[1]
        self.lenh = tuple(str(moi) if phan == cu else phan for phan in self.lenh)
        self.dia_chi = ("127.0.0.1", moi)
        return True

    def _cong_da_mo(self, thoi_han):
        with socket.socket() as sock:
            sock.settimeout(thoi_han)
            return sock.connect_ex(self.dia_chi) == 0

    def _doc_stderr(self, stderr):
        with stderr:
            for dong in stderr:
                self._dong_loi = dong.rstrip("\r\n")

    def _bao_loi(self, ket_qua, trang_thai, loi, **them):
        self._trang_thai = {"trang_thai": trang_thai, "loi": str(loi), **them}
        if not ket_qua.done():
            ket_qua.set_exception(loi)

    def _khoi_dong(self, *, cong_da_giu=False):
        if self._proc is not None:
            if self._proc.poll() is None:
                return self._ket_qua
            self._ghi_thoat(self._ket_qua)
        ket_qua = self._ket_qua = Future()
        self.lenh, self.dia_chi = self._goc
        if cong_da_giu:
            self._bao_loi(ket_qua, "cong_bi_chiem",
                          LoiAppNgoai(f"Module khác đang dùng cổng {self.dia_chi[1]}."))
            return ket_qua
        try:
            self._kiem_cong_trong()
        except LoiAppNgoai as exc:
            if not self._sang_cong_khac():
                self._bao_loi(ket_qua, "cong_bi_chiem", exc)
                return ket_qua
        self._ma_phien = token_urlsafe(32)
        moi_truong = {k: os.environ[k] for k in BIEN_HE_THONG if k in os.environ}
        moi_truong["AUTOIXD_MA_PHIEN"] = self._ma_phien
        moi_truong["AUTOIXD_GOC"] = str(Path(__file__).resolve().parents[1])
        try:
            self._proc, self._job = _mo(
                self.lenh, cwd=self.thu_muc, env=moi_truong, shell=False,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                encoding="utf-8", errors="replace",
            )
        except (OSError, ValueError):
            self._bao_loi(ket_qua, "loi_khoi_dong", LoiAppNgoai("Không khởi động được app ngoài."))
            return ket_qua
        self._dong_loi = ""
        self._luong_doc = threading.Thread(target=self._doc_stderr, args=(self._proc.stderr,), daemon=True)
        self._luong_doc.start()
        self._trang_thai = {"trang_thai": "dang_cho"}
        threading.Thread(target=self._theo_doi, args=(ket_qua,), daemon=True).start()
        return ket_qua

    def _ghi_thoat(self, ket_qua):
        ma_thoat = self._proc.returncode
        self._dung()
        dong = self._dong_loi.replace(self._ma_phien, "[mã phiên]")
        dong = re.sub(r"[^\s/:@'\"]+:[^\s/'\"]*@", "***:***@", dong)
        loi = LoiAppNgoai(f"App thoát với mã {ma_thoat}." + (f" App báo: {dong}" if dong else ""))
        self._bao_loi(ket_qua, "da_thoat" if ket_qua.done() else "thoat_som", loi,
                      ma_thoat=ma_thoat, dong_loi_cuoi=dong)

    def _theo_doi(self, ket_qua):
        han = time.monotonic() + THOI_HAN_MO
        while True:
            with self._khoa:
                if self._proc is None or self._ket_qua is not ket_qua:
                    return
                if self._proc.poll() is not None:
                    self._ghi_thoat(ket_qua)
                    return
                if not ket_qua.done():
                    con_lai = han - time.monotonic()
                    if con_lai <= 0:
                        self._dung()
                        loi = LoiAppNgoai(f"App không mở cổng {self.dia_chi[1]} trong {THOI_HAN_MO} giây.")
                        self._bao_loi(ket_qua, "het_han", loi)
                        return
                    try:
                        da_mo = self._cong_da_mo(min(con_lai, 0.1))
                    except OSError:
                        da_mo = False
                    if da_mo and time.monotonic() <= han:
                        # Cổng mở có thể là của dịch vụ khác: app mình phải còn sống thêm một nhịp.
                        try:
                            self._proc.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            self._trang_thai = {"trang_thai": "san_sang", "ma_phien": self._ma_phien}
                            ket_qua.set_result(self._ma_phien)
            time.sleep(0.2 if ket_qua.done() else 0.05)

    def mo(self):
        with self._khoa:
            ket_qua = self._khoi_dong()
        return ket_qua.result()

    def khoi_dong(self, *, cong_da_giu=False):
        with self._khoa:
            self._khoi_dong(cong_da_giu=cong_da_giu)
            return self._trang_thai.copy()

    def trang_thai(self):
        with self._khoa:
            if self._proc is not None and self._proc.poll() is not None:
                self._ghi_thoat(self._ket_qua)
            return self._trang_thai.copy()

    def _dung(self):
        proc = self._proc
        if proc is None:
            return
        if self._job is not None:
            try:
                if proc.poll() is None:
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], shell=False,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=3, creationflags=subprocess.CREATE_NO_WINDOW)
            except (OSError, subprocess.TimeoutExpired):
                pass
            finally:
                # Job còn giữ các tiến trình con nếu tiến trình gốc đã thoát.
                self._job.dung()
                self._job.dong()
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        self._luong_doc.join(timeout=3)
        self._proc = None

    def tat(self):
        with self._khoa:
            if self._proc is not None:
                self._dung()
                if not self._ket_qua.done():
                    self._ket_qua.set_exception(LoiAppNgoai("App đã được dừng."))
            self._trang_thai = {"trang_thai": "da_dung"}
            return self._trang_thai.copy()
