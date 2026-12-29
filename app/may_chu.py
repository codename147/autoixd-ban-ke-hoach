"""Máy chủ cục bộ cho AutoIXD."""
import ntpath
import base64
import binascii
import copy
import json
import math
import os
import re
import secrets
import socket
import stat
import subprocess
import sys
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal, DecimalException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PureWindowsPath
from threading import BoundedSemaphore, Lock, Thread, Timer
from urllib.parse import parse_qs, unquote, urlsplit
from zipfile import BadZipFile, ZipFile

APP = Path(__file__).resolve().parent
GOC = APP.parent
if str(GOC) not in sys.path:
    sys.path.insert(0, str(GOC))

from app import cau_hinh_tim, quan_ly_module, them_module
from core import ai_agent
from modules.lap_bao_cao import kho_mau
from modules.lap_bao_cao.chuyen_dinh_dang import DUOI_BANG_TINH, DUOI_GOI_ZIP
from tools import base_request, base_tep, excel_eval, kiem_bat_thuong_nhat_ky, kpi_tong_hop, nghiem_thu_k95, office_scrub, rfi_nhap
from tools import nghiem_thu_coc, nhat_ky_cong_truong, project_contamination_guard, zalo_nhat_ky
from tools.money import so_thap_phan

MIB = 1024 * 1024
TOI_DA_TEP = 30 * MIB
TOI_DA_JSON = 4 * ((TOI_DA_TEP + 2) // 3) + MIB
HAN_TEP_SACH = 7 * 24 * 60 * 60
HAN_NGACH_TEP_SACH = 512 * MIB
# Quá số này thì kết nối bị đóng ngay; trình duyệt mở tới 6 kết nối cùng lúc, tải lại trang còn chồng thêm.
TOI_DA_KET_NOI = 32
HAN_DOC_HTTP = 20
HAN_TAC_VU = 60
EXCEL = {".xlsx", ".xlsm"}
DUOI_TEP = EXCEL | {".csv", ".json", ".docx"}
THU_MUC = ("du_lieu", "tra_cuu", "cad", "nhat_ky_zalo")
UNG_DUNG = ("dung_de", "tra_cuu", "zalo_sync")
# Người dùng tự bấm Dùng/Lưu thì thư mục thành tin cậy (anh chốt 07/12/2026).
THU_MUC_TU_CHON = ("du_lieu", "tra_cuu", "cad")
BIEN_CONG_CU = {"dung_de": "BO_CONG_CU", "tra_cuu": "BO_TRA_CUU"}
TRA_CUU_DA_XAC_NHAN = "tra_cuu_da_xac_nhan"
MAC_DINH = dict.fromkeys((*THU_MUC, "dung_de"), "") | {
    "mo_cung_windows": False,
    "base_request_bat": False,
    "base_request_mien": base_request.BASE_HOST,
    "base_request_thu_muc_tu_dong": "",
    "base_request_thu_muc_tep": "",
    "module_bat": {},
    "thu_muc_module_them": [],
    "ai_agent": {},
    "ai_mang": ai_agent.MANG_MAC_DINH,
    "cong_truong": [],
    "nhom_cong_truong": {},
}
MAU_MIEN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+")
TINH = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/giao_dien.js": ("giao_dien.js", "text/javascript"),
    "/dinh_tuyen_module.js": ("dinh_tuyen_module.js", "text/javascript"),
    "/cau_hinh_ai.js": ("cau_hinh_ai.js", "text/javascript"),
    "/giao_dien.css": ("giao_dien.css", "text/css"),
    "/logo.png": ("logo.png", "image/png"),
}
TINH_AI_TAY = {
    "/ai_tay/hoi_ai_web.js": ("hoi_ai_web.js", "text/javascript"),
    "/ai_tay/hoi_ai_web.css": ("hoi_ai_web.css", "text/css"),
}
MAU_BAO_CAO = re.compile(r"DAILY_REPORT_([0-9]{8})\.md\Z")
NHOM_ZALO = {"do_bt": "concrete", "nghiem_thu": "accept", "vat_tu": "material",
             "an_toan": "safety", "khac": "other"}


def _bi_danh_rieng(ten):
    """Tên thiết bị Windows (CON, NUL...); Python 3.15 đã bỏ PureWindowsPath.is_reserved."""
    kiem = getattr(ntpath, "isreserved", None)
    return kiem(ten) if kiem else PureWindowsPath(ten).is_reserved()


def _thoi_diem_tu_mtime(mtime):
    return datetime.fromtimestamp(mtime).isoformat()


def _iso_sang_timestamp(gia_tri):
    if not isinstance(gia_tri, str) or not gia_tri.strip():
        return None
    try:
        moc = datetime.fromisoformat(gia_tri.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moc.timestamp()


def thu_muc_downloads():
    """Thư mục Downloads theo Windows (người dùng có thể đã dời sang ổ khác)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as khoa:
            return Path(os.path.expandvars(winreg.QueryValueEx(khoa, "{374DE290-123F-4565-9164-39C4925E467B}")[0]))
    except (ImportError, OSError):
        return Path.home() / "Downloads"


class LoiNguoiDung(ValueError):
    pass


class LoiTimCauHinh(LoiNguoiDung):
    def __init__(self, ma, thong_bao):
        super().__init__(thong_bao)
        self.ma = ma


def ten_cam(phan):
    if hasattr(os.path, "isreserved"):
        return os.path.isreserved(phan)
    return _bi_danh_rieng(phan)


def duong_dan(gia_tri):
    if not isinstance(gia_tri, str) or not gia_tri.strip():
        raise LoiNguoiDung("Hãy nhập đường dẫn hoặc chọn tệp.")
    gia_tri = gia_tri.strip()
    win = PureWindowsPath(gia_tri)
    if (win.drive and (os.name != "nt" or not re.fullmatch(r"[A-Za-z]:", win.drive))
            or (win.drive and not win.root)
            or (win.root and not win.drive and (os.name == "nt" or not gia_tri.startswith("/")))
            or gia_tri.startswith(("\\", "//"))
            or ".." in win.parts
            or any(c in gia_tri[len(win.drive):] for c in ':<>"|?*')
            or any(ord(c) < 32 for c in gia_tri)
            or any(ten_cam(p) or p.endswith((" ", "."))
                   for p in win.parts if p not in (win.anchor, "."))):
        raise LoiNguoiDung("Đường dẫn không hợp lệ hoặc chứa thành phần '..'.")
    tep = Path(gia_tri)
    return tep if tep.is_absolute() else GOC / tep


_GET_DRIVE_TYPE = None
_GET_LOGICAL_DRIVES = None
if os.name == "nt":
    import ctypes
    _KERNEL32 = ctypes.WinDLL("kernel32")
    _GET_DRIVE_TYPE = _KERNEL32.GetDriveTypeW
    _GET_DRIVE_TYPE.argtypes = [ctypes.c_wchar_p]
    _GET_DRIVE_TYPE.restype = ctypes.c_uint
    _GET_LOGICAL_DRIVES = _KERNEL32.GetLogicalDrives
    _GET_LOGICAL_DRIVES.argtypes = []
    _GET_LOGICAL_DRIVES.restype = ctypes.c_uint32

TOI_DA_THU_MUC_DUYET = 2000


def _o_dia_cuc_bo():
    if os.name != "nt" or _GET_LOGICAL_DRIVES is None or _GET_DRIVE_TYPE is None:
        return ["/"]
    mask = _GET_LOGICAL_DRIVES()
    ket_qua = []
    for i in range(26):
        if mask & (1 << i):
            goc = f"{chr(65 + i)}:\\"
            if _GET_DRIVE_TYPE(goc) in (2, 3, 5, 6):
                ket_qua.append(goc)
    return ket_qua


def _la_thu_muc_an_hoac_he_thong(ten, thong_tin):
    if not ten or ten.startswith(".") or ten.startswith("$"):
        return True
    if os.name == "nt":
        if ten.casefold() in ("system volume information", "recovery", "config.msi"):
            return True
        attrs = getattr(thong_tin, "st_file_attributes", 0)
        if attrs & (getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0x2) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0x4)):
            return True
    return False


def kiem_o_cuc_bo(tep):
    if _GET_DRIVE_TYPE is not None:
        if (not re.fullmatch(r"[A-Za-z]:\\", tep.anchor)
                or _GET_DRIVE_TYPE(tep.anchor) not in (2, 3, 5, 6)):
            raise LoiNguoiDung("Chỉ hỗ trợ đường dẫn trên ổ đĩa cục bộ.")


def _duong_dan_os(tep):
    """Thêm tiền tố \\\\?\\ trên Windows cho đường dẫn dài >= 248 ký tự khi LongPaths chưa bật."""
    tep = Path(tep)
    if os.name == "nt":
        chuoi = str(tep)
        if len(chuoi) >= 248 and not chuoi.startswith("\\\\?\\") and re.match(r"^[A-Za-z]:\\", chuoi):
            return Path("\\\\?\\" + chuoi)
    return tep


def duong_dan_an_toan(tep):
    tep = tep.absolute()
    kiem_o_cuc_bo(tep)
    for thanh_phan in (*reversed(tep.parents), tep):
        try:
            thong_tin = _duong_dan_os(thanh_phan).lstat()
        except FileNotFoundError:
            break
        if (stat.S_ISLNK(thong_tin.st_mode)
                or getattr(thong_tin, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise LoiNguoiDung("Đường dẫn không được đi qua liên kết hoặc junction.")
    dich = tep.resolve()
    if os.name == "nt":
        chuoi = str(dich)
        if re.match(r"\\\\\?\\[A-Za-z]:\\", chuoi):
            dich = Path(chuoi[4:])
    kiem_o_cuc_bo(dich)
    if dich != tep:
        raise LoiNguoiDung("Đường dẫn đã đổi đích khi chuẩn hóa.")
    return dich


def _kiem_thu_muc_bao_ve(dich, *, cho_con_ho_so=False):
    cam = LoiNguoiDung("Không được chọn gốc ổ đĩa, thư mục hệ thống hoặc thư mục người dùng.")
    if dich == Path(dich.anchor):
        raise cam
    for bien in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        goc = os.environ.get(bien)
        if goc and (dich.is_relative_to(goc) or Path(goc).is_relative_to(dich)):
            raise cam
    ho_so = os.environ.get("USERPROFILE")
    if cho_con_ho_so and ho_so and dich.is_relative_to(ho_so):
        phan = dich.relative_to(ho_so).parts
        if len(phan) >= 2 and phan[0].casefold() in ("downloads", "desktop", "documents"):
            return
    # Chặn cả cây thư mục người dùng (AppData, khoá SSH, tài liệu riêng...).
    for goc in (os.environ.get("USERPROFILE"), os.environ.get("SystemDrive", "C:") + "\\Users"):
        if goc and (dich.is_relative_to(goc) or Path(goc).is_relative_to(dich)):
            raise cam


def kiem_thu_muc_tu_chon(tep):
    """Thư mục ngoài dự án mà người dùng được phép tự chọn làm nơi tin cậy."""
    dich = duong_dan_an_toan(tep)
    _kiem_thu_muc_bao_ve(dich)
    if dich.is_relative_to(GOC) or GOC.is_relative_to(dich):
        raise LoiNguoiDung("Không được chọn thư mục của ứng dụng.")
    if not dich.is_dir():
        raise LoiNguoiDung("Không tìm thấy thư mục.")
    return dich


def doc_json(du_lieu, **kwargs):
    def khong_huu_han(_):
        raise LoiNguoiDung("JSON phải dùng số hữu hạn.")

    return json.loads(du_lieu, parse_constant=khong_huu_han, **kwargs)


def ma_hoa(gia_tri):
    if isinstance(gia_tri, Decimal):
        return format(so_thap_phan(gia_tri), "f")
    if isinstance(gia_tri, datetime):
        return gia_tri.isoformat()
    raise TypeError


def gioi_han_goi(tep):
    if tep.suffix.lower() in DUOI_GOI_ZIP:
        with ZipFile(tep) as goi:
            if sum(info.file_size for info in goi.infolist()) > 256 * MIB:
                raise LoiNguoiDung("Nội dung Office sau giải nén vượt quá 256 MB.")


@contextmanager
def khoa_tep(tep):
    with tep.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt

            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        yield


class UngDung:
    def __init__(self, cau_hinh=None, phien=None):
        self.tep_cau_hinh = Path(cau_hinh or APP / "out" / "cau_hinh.json").absolute()
        bo_data = os.environ.get("BO_DATA") if phien is None else None
        self.bo_data = duong_dan_an_toan(duong_dan(bo_data)) if bo_data else None
        if self.bo_data is not None and self.bo_data == Path(self.bo_data.anchor):
            raise LoiNguoiDung("BO_DATA cần chỉ tới một thư mục dự án, không phải gốc ổ đĩa.")
        goc_phien = (self.bo_data or APP / "out") / "phien"
        self.phien = duong_dan_an_toan(Path(phien or goc_phien))
        if self.phien == Path(self.phien.anchor):
            raise LoiNguoiDung("Thư mục phiên không được là gốc ổ đĩa.")
        self.goc_noi_bo = (GOC / "out", self.phien)
        self.goc_tin_cay = self.goc_noi_bo + ((self.bo_data,) if self.bo_data is not None else ())
        self.goc_cong_cu = (GOC / "links", GOC / "ngoai")
        self.cong_cu_tin_cay = {ma: os.environ.get(bien) for ma, bien in BIEN_CONG_CU.items()}
        self.khoa_dang_tim = Lock()
        self.token = secrets.token_urlsafe(32)  # gitguard:ignore
        self.thu_muc_tac_vu = None
        self.danh_sach_module = {}
        self.khoa_module = Lock()
        self.da_dong_module = False
        self.phien_module = self.phien / f"module-{secrets.token_hex(16)}"

    def doc_cau_hinh(self):
        mac_dinh = copy.deepcopy(MAC_DINH)
        mac_dinh[TRA_CUU_DA_XAC_NHAN] = ""
        try:
            noi_dung = duong_dan_an_toan(self.tep_cau_hinh).read_bytes()
        except FileNotFoundError:
            return mac_dinh
        du_lieu = doc_json(noi_dung)
        if not isinstance(du_lieu, dict):
            raise LoiNguoiDung("Tệp cấu hình phải chứa một đối tượng JSON.")
        # Khóa danh sách/đối tượng sai kiểu (sửa tay, bản cũ) thì dùng mặc định, tránh hỏng cả tab.
        return mac_dinh | {k: du_lieu[k] for k in mac_dinh if k in du_lieu
                           and (not isinstance(mac_dinh[k], (list, dict)) or type(du_lieu[k]) is type(mac_dinh[k]))}

    def _thu_muc_zalo_tin_cay(self):
        user_profile = os.environ.get("USERPROFILE", "").strip()
        if not user_profile:
            return None
        try:
            goc = duong_dan(user_profile)
        except LoiNguoiDung:
            return None
        return (goc / "Documents" / "ZaloSync" / "baocao").absolute()

    def _la_thu_muc_zalo_tin_cay(self, tep):
        muc_tieu = self._thu_muc_zalo_tin_cay()
        if muc_tieu is None:
            return False
        return (
            os.path.normcase(os.path.normpath(str(tep.absolute())))
            == os.path.normcase(os.path.normpath(str(muc_tieu)))
        )

    def duong_dan_du_an(self, gia_tri, *, cho_phep_zalo_tin_cay=False):
        tep = duong_dan(gia_tri)
        trong_goc = any(tep.is_relative_to(goc) for goc in self.goc_tin_cay)
        la_zalo_tin_cay = cho_phep_zalo_tin_cay and self._la_thu_muc_zalo_tin_cay(tep)
        if cho_phep_zalo_tin_cay and not trong_goc and not la_zalo_tin_cay:
            da_luu = self.doc_cau_hinh()["nhat_ky_zalo"]
            if da_luu and tep == duong_dan(da_luu):
                return kiem_thu_muc_tu_chon(tep)
        if not trong_goc and not la_zalo_tin_cay and not any(
                tep.is_relative_to(goc) for goc in self._thu_muc_da_chon().values()):
            raise LoiNguoiDung("Đường dẫn nằm ngoài các thư mục dự án tin cậy.")
        dich = duong_dan_an_toan(tep)
        if la_zalo_tin_cay:
            real = os.path.realpath(str(dich))
            if os.name == "nt" and re.match(r"\\\\\?\\[A-Za-z]:\\", real):
                real = real[4:]
            if os.path.normcase(real) != os.path.normcase(str(dich)):
                raise LoiNguoiDung("Đường dẫn không được đi qua liên kết hoặc junction.")
        return dich

    def _thu_muc_da_chon(self, cau_hinh=None):
        if cau_hinh is None:
            cau_hinh = self.doc_cau_hinh()
        ket_qua = {}
        for khoa in THU_MUC_TU_CHON:
            if cau_hinh[khoa]:
                try:
                    ket_qua[khoa] = kiem_thu_muc_tu_chon(duong_dan(cau_hinh[khoa]))
                except (LoiNguoiDung, OSError):
                    continue
        return ket_qua

    def _trong_goc_san_co(self, tep):
        return any(tep.is_relative_to(goc) for goc in self.goc_tin_cay)

    def _la_cong_cu_san_co(self, ma, dich):
        tin_cay = self.cong_cu_tin_cay.get(ma)
        dung_module = bool(tin_cay and dich == duong_dan(tin_cay))
        return dung_module or any(dich.is_relative_to(g) for g in self.goc_cong_cu)

    def _la_cong_cu_tin_cay(self, ma, dich):
        if self._la_cong_cu_san_co(ma, dich):
            return True
        if ma != "tra_cuu":
            return False
        cau_hinh = self.doc_cau_hinh()
        if cau_hinh[ma] != cau_hinh[TRA_CUU_DA_XAC_NHAN]:
            return False
        da_chon = self._thu_muc_da_chon(cau_hinh).get(ma)
        # Chỉ đúng thư mục đã xác nhận (và tệp nằm ngay trong đó), không lan sang thư mục con.
        return bool(da_chon and not self._trong_goc_san_co(da_chon)
                    and (str(dich) == str(da_chon) or str(dich.parent) == str(da_chon) and dich.is_file()))

    def dich_cong_cu(self, ma, gia_tri):
        dich = duong_dan(gia_tri)
        tin_cay = self._la_cong_cu_tin_cay(ma, dich)
        duoi = dich.suffix.lower()
        if duoi == ".exe":
            if tin_cay:
                return duong_dan_an_toan(dich)
        elif duoi != ".lnk":
            if tin_cay:
                dich = duong_dan_an_toan(dich)
            else:
                dich = self.duong_dan_du_an(gia_tri)
            if dich.is_dir() or not duoi and not dich.exists():
                return dich
        raise LoiNguoiDung("Hãy chọn thư mục hoặc tệp EXE của công cụ tin cậy.")

    def _duong_dan_cau_hinh(self, khoa, gia_tri):
        if khoa == "base_request_thu_muc_tep":  # chỉ là nơi ghi, không thành gốc tin cậy để đọc
            return kiem_thu_muc_tu_chon(duong_dan(gia_tri))
        if khoa in THU_MUC_TU_CHON:
            tep = duong_dan(gia_tri)
            if (self.bo_data is not None and tep.is_relative_to(self.bo_data)
                    and not any(tep.is_relative_to(goc) for goc in self.goc_noi_bo)):
                _kiem_thu_muc_bao_ve(duong_dan_an_toan(tep))
            if not (self._trong_goc_san_co(tep) or khoa == "tra_cuu" and self._la_cong_cu_tin_cay(khoa, tep)):
                return kiem_thu_muc_tu_chon(tep)
        if khoa == "nhat_ky_zalo":
            tep = duong_dan(gia_tri)
            if not (self._trong_goc_san_co(tep) or self._la_thu_muc_zalo_tin_cay(tep)):
                return kiem_thu_muc_tu_chon(tep)
        if khoa in UNG_DUNG:
            return self.dich_cong_cu(khoa, gia_tri)
        return self.duong_dan_du_an(gia_tri, cho_phep_zalo_tin_cay=(khoa == "nhat_ky_zalo"))

    def _thu_muc_luu_moi(self, khoa, gia_tri):
        duong_dan(gia_tri)  # chặn trước giá trị không phải chuỗi, '..', ký tự cấm
        if not Path(gia_tri.strip()).is_absolute():
            raise LoiNguoiDung("Cần đường dẫn đầy đủ (ví dụ D:\\Thu muc).")
        tep = self._duong_dan_cau_hinh(khoa, gia_tri)
        # Chỉ giá trị mới mới đòi thư mục tồn tại: mục đã lưu mà bị mất không được chặn lần lưu.
        if (str(tep) != self.doc_cau_hinh()[khoa] and not tep.is_dir()
                and not (khoa in UNG_DUNG and tep.suffix.lower() == ".exe" and tep.is_file())):
            raise LoiNguoiDung("Không tìm thấy thư mục.")
        return str(tep)

    def cau_hinh_kiem_o(self, du_lieu):
        khoa = du_lieu.get("khoa")
        if khoa not in (*THU_MUC, "dung_de", "base_request_thu_muc_tu_dong"):
            raise LoiNguoiDung("Mục cấu hình đường dẫn không hợp lệ.")
        tep = self._duong_dan_cau_hinh(khoa, du_lieu.get("duong_dan"))
        if not (tep.is_dir() or khoa in UNG_DUNG and tep.suffix.lower() == ".exe" and tep.is_file()):
            raise LoiNguoiDung("Không tìm thấy thư mục hoặc tệp công cụ phù hợp.")
        return {"duong_dan": str(tep)}

    def _can_xac_nhan_tra_cuu(self, tep, cau_hinh=None):
        if self._trong_goc_san_co(tep) or self._la_cong_cu_san_co("tra_cuu", tep):
            return False
        if cau_hinh is None:
            cau_hinh = self.doc_cau_hinh()
        return str(tep) != cau_hinh["tra_cuu"] or str(tep) != cau_hinh[TRA_CUU_DA_XAC_NHAN]

    def _tim_duong_dan_cau_hinh(self):
        def chap_nhan(khoa, gia_tri):
            try:
                self._duong_dan_cau_hinh(khoa, gia_tri)
            except TimeoutError:
                raise
            except (LoiNguoiDung, OSError):
                return False
            return True

        de_xuat = cau_hinh_tim.tim(
            cac_goc=(*self.goc_tin_cay, GOC / "links"),
            vi_tri_da_biet={"du_lieu": self.bo_data, "nhat_ky_zalo": self._thu_muc_zalo_tin_cay(),
                           **self.cong_cu_tin_cay},
            chap_nhan=chap_nhan, gioi_han=cau_hinh_tim.GIOI_HAN,
        )

        def chap_nhan_quet(khoa, gia_tri):
            if khoa not in THU_MUC_TU_CHON or de_xuat.get(khoa, {}).get("duong_dan"):
                return False
            try:
                tep = kiem_thu_muc_tu_chon(duong_dan(gia_tri))
            except (LoiNguoiDung, OSError):
                return False
            return khoa != "tra_cuu" or any((tep / ten).is_file() for ten in ("cli_tracuu.py", "CHAY_PHAN_MEM.bat"))

        # Ưu tiên vùng tin cậy ở trên; mục còn thiếu mới quét ổ đĩa.
        if any(not de_xuat.get(k, {}).get("duong_dan") for k in THU_MUC_TU_CHON):
            for khoa, muc in cau_hinh_tim.tim(chap_nhan=chap_nhan_quet).items():
                if muc["duong_dan"]:
                    de_xuat[khoa] = muc
        tra_cuu = de_xuat.get("tra_cuu", {})
        if tra_cuu.get("duong_dan"):
            tra_cuu["can_xac_nhan"] = self._can_xac_nhan_tra_cuu(Path(tra_cuu["duong_dan"]))
        return de_xuat

    def cau_hinh_tu_tim(self, _du_lieu):
        if not self.khoa_dang_tim.acquire(blocking=False):
            raise LoiTimCauHinh(409, "Đang chạy tự tìm đường dẫn.")
        ket_qua = Future()

        def tim_nen():
            try:
                try:
                    de_xuat = self._tim_duong_dan_cau_hinh()
                finally:
                    # Giữ khóa đến khi luồng dò kết thúc, kể cả khi HTTP đã hết giờ.
                    self.khoa_dang_tim.release()
            except Exception as exc:
                ket_qua.set_exception(exc)
            else:
                ket_qua.set_result(de_xuat)

        try:
            Thread(target=tim_nen, daemon=True).start()
        except RuntimeError:
            self.khoa_dang_tim.release()
            raise
        try:
            return {"de_xuat": ket_qua.result(timeout=cau_hinh_tim.GIOI_HAN)}
        except TimeoutError as exc:
            raise LoiTimCauHinh(408, "Đã hết thời gian tự tìm đường dẫn.") from exc

    def luu_cau_hinh(self, du_lieu):
        du_lieu = dict(du_lieu)
        xac_nhan = du_lieu.pop("xac_nhan_chay_tra_cuu", False)
        if not du_lieu or du_lieu.keys() - MAC_DINH.keys():
            raise LoiNguoiDung("Có mục cấu hình không hợp lệ.")
        cap_nhat = {}
        for khoa, gia_tri in du_lieu.items():
            if khoa in ("mo_cung_windows", "base_request_bat"):
                if not isinstance(gia_tri, bool):
                    raise LoiNguoiDung("Tùy chọn bật/tắt cần giá trị đúng hoặc sai.")
                cap_nhat[khoa] = gia_tri
            elif khoa == "module_bat":
                if not isinstance(gia_tri, dict) or not gia_tri or any(
                    not isinstance(ma, str) or not quan_ly_module.MAU_ID.fullmatch(ma) or type(bat) is not bool
                    for ma, bat in gia_tri.items()
                ):
                    raise LoiNguoiDung("Tùy chọn module cần id hợp lệ và giá trị bật hoặc tắt.")
                cap_nhat[khoa] = gia_tri
            elif khoa == "thu_muc_module_them":
                if not isinstance(gia_tri, list) or not all(map(quan_ly_module.chuoi_hop_le, gia_tri)):
                    raise LoiNguoiDung("Thư mục module thêm cần là danh sách đường dẫn.")
                cap_nhat[khoa] = gia_tri
            elif khoa == "ai_agent":
                if not isinstance(gia_tri, dict) or not gia_tri or gia_tri.keys() - ai_agent.AGENTS.keys():
                    raise LoiNguoiDung("Danh sách agent không hợp lệ.")
                try:
                    for ma, muc in gia_tri.items():
                        ai_agent.tuy_chon(muc)
                        if muc.get("bat") and not ai_agent.kiem_cai_dat(ma):
                            raise LoiNguoiDung("Chưa cài agent hoặc lệnh phiên bản không phản hồi.")
                except ai_agent.LoiAI as exc:
                    raise LoiNguoiDung(str(exc)) from exc
                cap_nhat[khoa] = gia_tri
            elif khoa == "ai_mang":
                try:
                    cap_nhat[khoa] = ai_agent.tuy_chon_mang(gia_tri)
                except ai_agent.LoiAI as exc:
                    raise LoiNguoiDung(str(exc)) from exc
            elif khoa == "base_request_mien":
                if not isinstance(gia_tri, str):
                    raise LoiNguoiDung("Tên miền Base Request không hợp lệ.")
                mien = gia_tri.strip().lower()
                if not mien:
                    cap_nhat[khoa] = base_request.BASE_HOST
                elif MAU_MIEN.fullmatch(mien):
                    cap_nhat[khoa] = mien
                else:
                    raise LoiNguoiDung("Tên miền Base Request phải là tên miền hợp lệ, không kèm giao thức.")
            elif khoa in ("cong_truong", "nhom_cong_truong"):
                continue
            else:
                if gia_tri == "":
                    cap_nhat[khoa] = ""
                elif khoa in (*THU_MUC, "dung_de", "base_request_thu_muc_tep"):
                    cap_nhat[khoa] = self._thu_muc_luu_moi(khoa, gia_tri)
                else:
                    cap_nhat[khoa] = str(self._duong_dan_cau_hinh(khoa, gia_tri))
        tra_cuu = cap_nhat.get("tra_cuu")
        tep = duong_dan_an_toan(self.tep_cau_hinh)
        tep.parent.mkdir(parents=True, exist_ok=True)
        khoa = duong_dan_an_toan(tep.with_name(f"{tep.name}.lock"))
        with self.khoa_module, khoa_tep(khoa):
            cau_hinh = self.doc_cau_hinh()
            if "thu_muc_module_them" in cap_nhat:
                cu = cau_hinh["thu_muc_module_them"]
                cu = cu if isinstance(cu, list) else []
                # Giữ được mục đã lưu khi thư mục hoặc ổ đĩa tạm thời không còn.
                cap_nhat["thu_muc_module_them"] = [
                    d if d in cu else str(self._kiem_thu_muc_module_them(d))
                    for d in cap_nhat["thu_muc_module_them"]
                ]
            if tra_cuu is not None:
                if tra_cuu and xac_nhan is not True and self._can_xac_nhan_tra_cuu(Path(tra_cuu), cau_hinh):
                    raise LoiNguoiDung("Cần xác nhận cho ứng dụng chạy chương trình trong thư mục Tra cứu này.")
                if tra_cuu != cau_hinh["tra_cuu"] or xac_nhan is True:
                    cap_nhat[TRA_CUU_DA_XAC_NHAN] = tra_cuu if xac_nhan is True else ""
            try:
                if "cong_truong" in du_lieu:
                    cap_nhat["cong_truong"] = nhat_ky_cong_truong.chuan_hoa_cong_truong(
                        du_lieu["cong_truong"], cau_hinh.get("cong_truong")
                    )
                ds_ct_sau = cap_nhat.get("cong_truong", cau_hinh.get("cong_truong", []))
                hop_le_ids = {c["id"] for c in ds_ct_sau if isinstance(c, dict) and "id" in c}
                if "nhom_cong_truong" in du_lieu:
                    cap_nhat["nhom_cong_truong"] = nhat_ky_cong_truong.chuan_hoa_nhom_cong_truong(
                        du_lieu["nhom_cong_truong"], hop_le_ids
                    )
                elif "cong_truong" in cap_nhat:
                    cap_nhat["nhom_cong_truong"] = nhat_ky_cong_truong.don_nhom_theo_cong_truong(
                        cau_hinh.get("nhom_cong_truong", {}), hop_le_ids
                    )
            except nhat_ky_cong_truong.LoiNhatKy as exc:
                raise LoiNguoiDung(str(exc)) from exc
            if "module_bat" in cap_nhat:
                cu = cau_hinh["module_bat"]
                cap_nhat["module_bat"] = (cu if isinstance(cu, dict) else {}) | cap_nhat["module_bat"]
            if "ai_agent" in cap_nhat:
                cu = cau_hinh["ai_agent"]
                cap_nhat["ai_agent"] = (cu if isinstance(cu, dict) else {}) | {
                    ma: ai_agent.cai_dat(cau_hinh, ma) | muc for ma, muc in cap_nhat["ai_agent"].items()
                }
            cau_hinh.update(cap_nhat)
            tam = tep.with_name(f"{tep.name}.{secrets.token_hex(8)}.tmp")
            try:
                with tam.open("x", encoding="utf-8") as stream:
                    json.dump(cau_hinh, stream, ensure_ascii=False, indent=2)
                tam.replace(duong_dan_an_toan(tep))
            finally:
                tam.unlink(missing_ok=True)
            for ma, bat in du_lieu.get("module_bat", {}).items():
                muc = self.danh_sach_module.get(ma)
                if not bat and muc is not None and muc.app_ngoai is not None:
                    muc.app_ngoai.tat()
        return {"cau_hinh": cau_hinh}

    def _kiem_thu_muc_module_them(self, gia_tri):
        dich = duong_dan_an_toan(duong_dan(gia_tri))
        _kiem_thu_muc_bao_ve(dich, cho_con_ho_so=True)
        if not dich.is_dir():
            raise LoiNguoiDung("Không tìm thấy thư mục module.")
        return dich

    def _ai_dang_bat_de_them_module(self, cau_hinh, ma_chon=None):
        # agy không dùng ở đây: cấu hình quyền của agy cho phép chạy lệnh, mà code người dùng là dữ liệu không tin cậy.
        thu_tu = [ma for ma in ("codex", "claude") if ma in ai_agent.AGENTS]
        dang_bat = [ma for ma in thu_tu if ai_agent.the_agent(cau_hinh, ma)["bat"]]
        if not dang_bat:
            raise LoiNguoiDung("Chưa bật Codex hoặc Claude. Hãy bật một trong hai ở phần cài đặt AI (agy không dùng để đọc code lạ).")
        if ma_chon is None:
            return dang_bat[0]
        if ma_chon not in dang_bat:
            raise LoiNguoiDung("AI này chưa được bật.")
        return ma_chon

    def them_module_de_xuat(self, du_lieu):
        """Đọc thư mục code của người dùng, nhờ AI đang bật đề xuất thẻ module (chưa ghi gì)."""
        import tempfile
        if not isinstance(du_lieu, dict) or du_lieu.keys() - {"thu_muc", "ai"}:
            raise LoiNguoiDung("Dữ liệu không hợp lệ.")
        cau_hinh = self.doc_cau_hinh()
        ma = self._ai_dang_bat_de_them_module(cau_hinh, du_lieu.get("ai"))
        if not them_module.KHOA_DE_XUAT.acquire(blocking=False):
            raise LoiNguoiDung("Đang đọc code cho yêu cầu trước. Hãy chờ xong rồi thử lại.")
        try:
            tt = them_module.doc_thu_muc(du_lieu.get("thu_muc"))
            cfg_ai = ai_agent.cai_dat(cau_hinh, ma)
            with tempfile.TemporaryDirectory(prefix="them_module_") as tam:
                tra_loi = ai_agent.chay_prompt(ma, cfg_ai["model"], them_module.tao_prompt(tt), Path(tam),
                                               thoi_han=min(int(cfg_ai.get("thoi_han_bang") or 100), 100))
            de_xuat = them_module.kiem_de_xuat(tra_loi, tt, getattr(self, "cong_may_chu", 8765),
                                               self.danh_sach_module.keys())
        except (them_module.LoiThemModule, ai_agent.LoiAI) as exc:
            raise LoiNguoiDung(str(exc)) from exc
        finally:
            them_module.KHOA_DE_XUAT.release()
        return {"de_xuat": de_xuat, "thu_muc": tt["goc"], "ai": ma,
                "so_tep": tt["so_tep"], "so_tep_da_doc": len(tt["doan"])}

    def them_module_them(self, du_lieu):
        """Ghi module từ đề xuất người dùng đã duyệt và nạp ngay vào danh sách."""
        if not isinstance(du_lieu, dict) or du_lieu.keys() != {"de_xuat", "thu_muc"}:
            raise LoiNguoiDung("Dữ liệu không hợp lệ.")
        try:
            thu_muc_nguon = them_module._kiem_thu_muc(du_lieu["thu_muc"])
            muc = them_module.chuan_hoa_de_xuat_nguoi_dung(
                du_lieu["de_xuat"], getattr(self, "cong_may_chu", 8765), self.danh_sach_module.keys(), thu_muc_nguon)
            thu_muc = them_module.ghi_module(muc, str(thu_muc_nguon), GOC / "modules_nguoi_dung")
        except (them_module.LoiThemModule, FileExistsError, ValueError) as exc:
            raise LoiNguoiDung(str(exc)) from exc
        cau_hinh = self.doc_cau_hinh()
        cu = cau_hinh["thu_muc_module_them"] if isinstance(cau_hinh["thu_muc_module_them"], list) else []
        self.luu_cau_hinh({"thu_muc_module_them": [*cu, str(thu_muc)]})
        moi = quan_ly_module.quet(GOC / "__khong_co__", tuy_chon=cau_hinh["module_bat"],
                                  thu_muc_them=[thu_muc], cong_may_chu=getattr(self, "cong_may_chu", 8765))
        with self.khoa_module:
            self.danh_sach_module.update(moi)
        return {"module": muc["id"], "thu_muc": str(thu_muc), "loi": moi[muc["id"]].loi}

    def the_module(self):
        tuy_chon = self.doc_cau_hinh()["module_bat"]
        return {"modules": [muc.the(tuy_chon) for muc in self.danh_sach_module.values()]}

    def nguon_khung_module(self):
        try:
            tuy_chon = self.doc_cau_hinh()["module_bat"]
        except (OSError, ValueError, RecursionError):
            return []
        nguon = sorted({muc.nguon_khung() for muc in self.danh_sach_module.values()
                        if muc.app_ngoai is not None and muc.bat(tuy_chon)})
        # App ngoài có thể phải đổi cổng sau khi trang đã tải.
        return nguon + ["http://127.0.0.1:*"] if nguon else nguon

    def dieu_khien_app_ngoai(self, ma, thao_tac):
        with self.khoa_module:
            tuy_chon = self.doc_cau_hinh()["module_bat"]
            muc = self.danh_sach_module.get(ma)
            if self.da_dong_module or muc is None or muc.app_ngoai is None or not muc.bat(tuy_chon):
                return None
            app = muc.app_ngoai
            if thao_tac == "mo":
                cong_da_giu = any(
                    khac is not muc and khac.app_ngoai is not None and khac.app_ngoai.dia_chi == app.dia_chi
                    and khac.app_ngoai.trang_thai()["trang_thai"] in ("dang_cho", "san_sang")
                    for khac in self.danh_sach_module.values()
                )
                ket_qua = app.khoi_dong(cong_da_giu=cong_da_giu)
            elif thao_tac == "dung":
                ket_qua = app.tat()
            else:
                ket_qua = app.trang_thai()
            if ket_qua["trang_thai"] == "san_sang":
                url = urlsplit(muc.manifest["chay"]["dia_chi"])
                ket_qua["url"] = url._replace(netloc=f"127.0.0.1:{app.dia_chi[1]}").geturl()
            return ket_qua

    def dong_module(self):
        with self.khoa_module:
            self.da_dong_module = True
            for muc in self.danh_sach_module.values():
                if muc.app_ngoai is not None:
                    muc.app_ngoai.tat()

    def trang_thai(self):
        cau_hinh = self.doc_cau_hinh()
        muc = {}
        for k in (*THU_MUC, "dung_de"):
            path = cau_hinh[k]
            ton_tai = False
            if path:
                try:
                    ton_tai = (self.dich_cong_cu(k, path).exists() if k in UNG_DUNG
                               else self.duong_dan_du_an(path, cho_phep_zalo_tin_cay=(k == "nhat_ky_zalo")).is_dir())
                except LoiNguoiDung:
                    pass
            muc[k] = {"da_cau_hinh": bool(path), "ton_tai": ton_tai}
        muc.update(dict.fromkeys(("k95", "kiem_file"),
                                 {"san_sang": True}))
        muc["so_cong_truong"] = muc["nhat_ky_zalo"]
        muc["base_request"] = {"san_sang": bool(cau_hinh["base_request_bat"])}
        return {"module": muc}

    def thu_muc_moi(self, tien_to=""):
        dich = duong_dan_an_toan(self.phien / f"{tien_to}{secrets.token_hex(16)}")
        dich.mkdir(parents=True)
        return duong_dan_an_toan(dich)

    @contextmanager
    def tep_vao(self, du_lieu, dinh_dang, *, toi_da=None):
        toi_da = TOI_DA_TEP if toi_da is None else min(toi_da, TOI_DA_TEP)
        gioi_han_mb = toi_da // MIB
        if "tai_len" in du_lieu:
            if "duong_dan" in du_lieu:
                raise LoiNguoiDung("Chỉ chọn một nguồn tệp.")
            tai_len = du_lieu["tai_len"]
            ten = tai_len["ten"]
            if not isinstance(ten, str) or ten != PureWindowsPath(ten).name:
                raise LoiNguoiDung("Tên tệp tải lên không hợp lệ.")
            duong_dan(ten)
            tep = Path(ten)
        else:
            tep = duong_dan(du_lieu.get("duong_dan"))
        if tep.suffix.lower() not in dinh_dang:
            raise LoiNguoiDung("Đuôi tệp không được hỗ trợ cho thao tác này.")

        if "tai_len" in du_lieu:
            ma = tai_len["base64"]
            if not isinstance(ma, str) or len(ma) > 4 * ((toi_da + 2) // 3):
                raise LoiNguoiDung(f"Tệp tải lên vượt quá {gioi_han_mb} MB hoặc sai định dạng.")
            noi_dung = base64.b64decode(ma, validate=True)
            if len(noi_dung) > toi_da:
                raise LoiNguoiDung(f"Tệp tải lên vượt quá {gioi_han_mb} MB.")
            tep = (self.thu_muc_tac_vu or self.thu_muc_moi("tai-len-")) / tep
            try:
                with duong_dan_an_toan(tep).open("xb") as stream:
                    stream.write(noi_dung)
                gioi_han_goi(tep)
                yield tep
            finally:
                duong_dan_an_toan(tep).unlink(missing_ok=True)
                if self.thu_muc_tac_vu is None:
                    duong_dan_an_toan(tep.parent).rmdir()
            return
        else:
            cau_hinh = self.doc_cau_hinh()
            goc = [self.phien, GOC / "out" / "input"]
            if self.bo_data is not None:
                goc.append(self.bo_data)
            for k in (*THU_MUC, "base_request_thu_muc_tu_dong"):
                if k != "nhat_ky_zalo" and cau_hinh[k]:
                    try:
                        duoc_phep = self.duong_dan_du_an(cau_hinh[k])
                    except LoiNguoiDung:
                        continue
                    if duoc_phep.is_dir():
                        goc.append(duoc_phep)
            tep = self.duong_dan_du_an(str(tep))
            if not any(tep.is_relative_to(p) for p in goc):
                raise LoiNguoiDung("Tệp nằm ngoài các thư mục hoặc ổ đã cho phép trong cấu hình.")
            tep_os = _duong_dan_os(tep)
            if tep.suffix.lower() not in dinh_dang or not tep_os.is_file():
                raise LoiNguoiDung("Không tìm thấy tệp hợp lệ ở đường dẫn đã nhập.")
            tep = tep_os
        if tep.stat().st_size > toi_da:
            raise LoiNguoiDung(f"Tệp cục bộ vượt quá {gioi_han_mb} MB.")
        gioi_han_goi(tep)
        yield tep

    def k95(self, du_lieu):
        with self.tep_vao(du_lieu, set(DUOI_BANG_TINH)) as tep:
            try:
                kq = nghiem_thu_k95.phan_tich(tep)
            except ValueError as exc:
                if "sheet Khoi luong" not in str(exc):
                    raise
                raise LoiNguoiDung(f"{exc}. Hãy chọn đúng tệp bảng khối lượng K95.") from exc
        if not kq.doan:
            raise LoiNguoiDung("Không đọc được đoạn K95 nào từ bảng khối lượng.")
        return {"doan": [d.doi_chieu() for d in kq.doan], "tong": kq.tong,
                "tong_sheet": kq.tong_sheet, "dong_tong": kq.dong_tong,
                "khop_tong": kq.khop_tong, "can_kiem": kq.can_kiem}

    def _kho_nghiem_thu_coc(self):
        return duong_dan_an_toan(self.phien / "nghiem-thu-coc" / "mau")

    def nghiem_thu_coc_mau(self):
        return {"mau": [nghiem_thu_coc.ban_ghi_mau(m) for m in kho_mau.liet_ke_mau(self._kho_nghiem_thu_coc())]}

    def nghiem_thu_coc_tai_mau(self, du_lieu):
        with self.tep_vao(du_lieu, set(kho_mau.DUOI_CHO_PHEP), toi_da=kho_mau.GIOI_HAN_BYTE) as tep:
            try:
                nghiem_thu_coc.kiem_khong_macro(tep)
                with tep.open("rb") as stream:
                    noi_dung = stream.read(kho_mau.GIOI_HAN_BYTE + 1)
                mau = kho_mau.them_mau(self._kho_nghiem_thu_coc(), "", tep.name, noi_dung)
            except (kho_mau.LoiKhoMau, OSError):
                raise
            except Exception as exc:
                raise LoiNguoiDung("Không đọc được mẫu biên bản. Hãy kiểm tra cấu trúc tệp Office.") from exc
        return {"mau": nghiem_thu_coc.ban_ghi_mau(mau)}

    def nghiem_thu_coc_doc(self, du_lieu):
        with self.tep_vao(du_lieu, set(DUOI_BANG_TINH), toi_da=kho_mau.TOI_DA_TONG_NGUON) as tep:
            return nghiem_thu_coc.doc_bang(tep)

    def _tep_thong_tin_coc(self, cong_truong):
        if not isinstance(cong_truong, str) or (cong_truong and (
            not nhat_ky_cong_truong.MAU_ID_CT.fullmatch(cong_truong)
            or not any(ct.get("id") == cong_truong and ct.get("bat", True)
                       for ct in self.doc_cau_hinh()["cong_truong"] if isinstance(ct, dict))
        )):
            raise LoiNguoiDung("Công trường đã chọn không hợp lệ.")
        ten = f"thong-tin-{cong_truong}.json" if cong_truong else "thong-tin.json"
        return duong_dan_an_toan(self.phien / "nghiem-thu-coc" / ten)

    def _doc_thong_tin_coc(self, cong_truong):
        tep = self._tep_thong_tin_coc(cong_truong)
        try:
            du_lieu = doc_json(tep.read_bytes())
        except FileNotFoundError:
            du_lieu = {}
        return nghiem_thu_coc.thong_tin_chung(du_lieu)

    def nghiem_thu_coc_thong_tin(self, truy_van):
        ma = parse_qs(truy_van, keep_blank_values=True).get("cong_truong", [""])[0]
        return {"thong_tin": self._doc_thong_tin_coc(ma)}

    def nghiem_thu_coc_luu_thong_tin(self, du_lieu):
        tep = self._tep_thong_tin_coc(du_lieu.get("cong_truong", ""))
        thong_tin = nghiem_thu_coc.thong_tin_chung(du_lieu.get("thong_tin"))
        tep.parent.mkdir(parents=True, exist_ok=True)
        tam = tep.with_name(f"{tep.name}.{secrets.token_hex(8)}.tmp")
        try:
            with tam.open("x", encoding="utf-8") as stream:
                json.dump(thong_tin, stream, ensure_ascii=False)
            tam.replace(tep)
        finally:
            tam.unlink(missing_ok=True)
        return {"thong_tin": thong_tin}

    def nghiem_thu_coc_xuat(self, du_lieu):
        thong_tin = self._doc_thong_tin_coc(du_lieu.get("cong_truong", ""))
        tep, loai, can_xem = nghiem_thu_coc.xuat(self._kho_nghiem_thu_coc(), self.thu_muc_tac_vu, du_lieu, thong_tin)
        return {"ten_tep": tep.name, "loai_noi_dung": loai, "can_xem": can_xem,
                "noi_dung_base64": base64.b64encode(tep.read_bytes()).decode("ascii")}

    def lam_sach(self, du_lieu):
        che_do = du_lieu.get("che_do", "bao-cao")
        if che_do not in ("bao-cao", "ghi"):
            raise LoiNguoiDung("Chế độ làm sạch không hợp lệ.")
        if che_do == "ghi" and du_lieu.get("xac_nhan") is not True:
            raise LoiNguoiDung("Cần xác nhận ghi bản sạch.")
        with self.tep_vao(du_lieu, EXCEL) as tep, ZipFile(tep) as goi:
            ke_hoach = office_scrub.kiem_ke(goi)
            ket_qua = {"se_xoa": ke_hoach.se_xoa, "quan_sat": ke_hoach.quan_sat,
                       "dang_dung_lien_ket": ke_hoach.dang_dung_lien_ket}
            if che_do == "ghi":
                if ke_hoach.dang_dung_lien_ket:
                    raise LoiNguoiDung("Tệp có công thức đang dùng liên kết ngoài.")
                ket_qua["tep_sach"] = str(self.ghi_tep_sach(tep, goi, ke_hoach))
        return ket_qua

    def ghi_tep_sach(self, tep, goi, ke_hoach):
        ten = f"{tep.stem}_sach{tep.suffix}"
        if self.thu_muc_tac_vu is not None:
            dich = duong_dan_an_toan(self.thu_muc_tac_vu / ten)
            office_scrub.ghi_goi(goi, ke_hoach, dich)
            return dich
        return self.luu_tep_sach(ten, lambda dich: office_scrub.ghi_goi(goi, ke_hoach, dich))

    def luu_tep_sach(self, ten, ghi):
        duong_dan_an_toan(self.phien).mkdir(parents=True, exist_ok=True)
        with khoa_tep(duong_dan_an_toan(self.phien / ".tep_sach.lock")):
            moc = time.time() - HAN_TEP_SACH
            dung_luong = 0
            for thu_muc in self.phien.iterdir():
                if not re.fullmatch(r"[0-9a-f]{32}", thu_muc.name):
                    continue
                if thu_muc.is_symlink() or thu_muc.is_junction() or not thu_muc.is_dir():
                    continue
                for sach in thu_muc.iterdir():
                    if (sach.suffix.lower() not in EXCEL or not sach.stem.endswith("_sach")
                            or sach.is_symlink() or not sach.is_file()):
                        continue
                    thong_tin = sach.stat()
                    if thong_tin.st_mtime < moc:
                        sach.unlink()
                        if not any(thu_muc.iterdir()):
                            thu_muc.rmdir()
                    else:
                        dung_luong += thong_tin.st_size
            if dung_luong >= HAN_NGACH_TEP_SACH:
                raise LoiNguoiDung("Kho bản sạch đã hết dung lượng.")
            dich = self.thu_muc_moi() / ten
            try:
                ghi(duong_dan_an_toan(dich))
                if dung_luong + dich.stat().st_size > HAN_NGACH_TEP_SACH:
                    raise LoiNguoiDung("Kho bản sạch đã hết dung lượng.")
            except BaseException:
                duong_dan_an_toan(dich).unlink(missing_ok=True)
                duong_dan_an_toan(dich.parent).rmdir()
                raise
        return dich

    def dau_vet(self, du_lieu):
        dau = du_lieu.get("dau")
        if (not isinstance(dau, list) or not dau or len(dau) > 100
                or any(not isinstance(c, str) or not 0 < len(c.strip()) <= 300 for c in dau)):
            raise LoiNguoiDung("Hãy nhập từ 1 đến 100 cụm từ cần dò, tối đa 300 ký tự mỗi cụm.")
        with self.tep_vao(du_lieu, DUOI_TEP) as tep:
            ket_qua, loi = project_contamination_guard.quet(
                tep, {"cam": [c.strip() for c in dau], "cho_phep": []})
        if loi:
            raise LoiNguoiDung("Không đọc được nội dung tệp để dò dấu vết.")
        return {"dau_vet": [asdict(x) for x in ket_qua]}

    def cong_thuc(self, du_lieu):
        with self.tep_vao(du_lieu, EXCEL) as tep, ZipFile(tep) as goi:
            sheets = excel_eval.quet(tep)
            so_goi_ngoai = sum(x.startswith("xl/externalLinks/") and "/_rels/" not in x
                              and x.endswith(".xml") for x in goi.namelist())
        loi = [o for s in sheets.values() for o in s["loi"]]
        lien_ket = [o for s in sheets.values() for o in s["lien_ket_ngoai"]]
        return {"so_cong_thuc": sum(s["so_cong_thuc"] for s in sheets.values()),
                "so_o_loi": len(loi), "loi_o": [
                    {k: o[k] for k in ("sheet", "o", "loi", "cong_thuc")} for o in loi],
                "so_lien_ket_ngoai": len(lien_ket), "lien_ket_ngoai": lien_ket,
                "so_goi_lien_ket_ngoai": so_goi_ngoai}

    def _thu_muc_du_lieu_nhat_ky(self, tao=False):
        cau_hinh = self.doc_cau_hinh()
        goc = None
        if cau_hinh["du_lieu"]:
            try:
                thu_muc_dl = self.duong_dan_du_an(cau_hinh["du_lieu"])
                if thu_muc_dl.is_dir():
                    goc = thu_muc_dl
            except LoiNguoiDung:
                goc = None
        if goc is None:
            goc = self.phien
        dich = duong_dan_an_toan(goc / "du_lieu_nhat_ky")
        if tao:
            dich.mkdir(parents=True, exist_ok=True)
            dich = duong_dan_an_toan(dich)
        return dich

    def _nguon_zalo(self, cau_hinh):
        thu_muc_nguon = []
        path = cau_hinh["nhat_ky_zalo"]
        da_cau_hinh = bool(path)
        ton_tai = False
        if path:
            try:
                goc = self.duong_dan_du_an(path, cho_phep_zalo_tin_cay=True)
            except LoiNguoiDung:
                goc = None
            if goc is not None and goc.is_dir():
                ton_tai = True
                thu_muc_nguon.append(goc)
        thu_muc_tai_len = self._thu_muc_du_lieu_nhat_ky(tao=False) / "zalo"
        if thu_muc_tai_len.is_dir():
            an_toan = duong_dan_an_toan(thu_muc_tai_len)
            if an_toan not in thu_muc_nguon:
                thu_muc_nguon.append(an_toan)
        return thu_muc_nguon, da_cau_hinh, ton_tai

    def so_cong_truong(self, truy_van=""):
        cau_hinh = self.doc_cau_hinh()
        thu_muc_nguon, da_cau_hinh, ton_tai = self._nguon_zalo(cau_hinh)
        thu_muc_ghi_tay = self._thu_muc_du_lieu_nhat_ky(tao=False) / "ghi_tay"
        qs = parse_qs(truy_van, keep_blank_values=False) if truy_van else {}
        ct_loc = nhat_ky_cong_truong.tach_tham_so_ct(qs.get("ct")) if "ct" in qs else None
        ngay_loc = qs["ngay"][0].strip() if qs.get("ngay") else None
        try:
            return nhat_ky_cong_truong.doc_va_gop_nhat_ky(
                thu_muc_nguon,
                thu_muc_ghi_tay=thu_muc_ghi_tay,
                cong_truong=cau_hinh["cong_truong"],
                nhom_cong_truong=cau_hinh["nhom_cong_truong"],
                ct_loc=ct_loc,
                ngay_loc=ngay_loc,
                toi_da_byte=TOI_DA_TEP,
                kiem_duong_dan=duong_dan_an_toan,
                da_cau_hinh_zalo=da_cau_hinh,
                thu_muc_zalo_ton_tai=ton_tai,
            )
        except nhat_ky_cong_truong.LoiNhatKy as exc:
            raise LoiNguoiDung(str(exc)) from exc

    def so_cong_truong_kiem_bat_thuong(self, truy_van=""):
        kq = self.so_cong_truong(truy_van)
        cau_hinh = self.doc_cau_hinh()
        du_lieu_dir = None
        if cau_hinh["du_lieu"]:
            try:
                thu_muc_dl = self.duong_dan_du_an(cau_hinh["du_lieu"])
                if thu_muc_dl.is_dir():
                    du_lieu_dir = thu_muc_dl
            except LoiNguoiDung:
                du_lieu_dir = None
        if du_lieu_dir is None and self.bo_data is not None and self.bo_data.is_dir():
            du_lieu_dir = self.bo_data
        hang_muc_data = None
        if du_lieu_dir is not None:
            _, ten_tep = kpi_tong_hop._tim_hang_muc_moi_nhat(du_lieu_dir, duong_dan_an_toan)
            if ten_tep:
                for goc in (du_lieu_dir, du_lieu_dir / "hop_dong"):
                    tep = goc / ten_tep
                    if tep.is_file():
                        try:
                            hang_muc_data = json.loads(duong_dan_an_toan(tep).read_text(encoding="utf-8"))
                        except (OSError, ValueError, LoiNguoiDung):
                            hang_muc_data = None
                        break
        return kiem_bat_thuong_nhat_ky.kiem_bat_thuong(
            kq.get("nhat_ky") or [], hang_muc_data=hang_muc_data
        )

    def so_cong_truong_xuat_excel(self, du_lieu):
        if not isinstance(du_lieu, dict):
            raise LoiNguoiDung("Dữ liệu xuất Excel không hợp lệ.")

        ngay_tho = du_lieu.get("ngay")
        if ngay_tho is None or ngay_tho == "":
            ngay_loc = None
        elif isinstance(ngay_tho, str):
            ngay_loc = ngay_tho.strip() or None
        else:
            raise LoiNguoiDung("Ngày lọc không hợp lệ (cần YYYY-MM-DD).")

        try:
            ngay_loc = nhat_ky_cong_truong.kiem_tra_ngay_loc(ngay_loc)
            if du_lieu.get("ma_tran") is not None:
                ma_tran = nhat_ky_cong_truong.chuan_hoa_ma_tran_tong_hop(du_lieu["ma_tran"])
            elif du_lieu.get("nhat_ky") is not None:
                nhat_ky_tho = du_lieu["nhat_ky"]
                if not isinstance(nhat_ky_tho, list) or not all(
                    isinstance(x, dict) for x in nhat_ky_tho
                ):
                    raise LoiNguoiDung("Danh sách nhật ký không hợp lệ.")

                ct_tho = du_lieu.get("ct")
                if ct_tho is None:
                    ct_loc = None
                elif isinstance(ct_tho, list) and all(isinstance(x, str) for x in ct_tho):
                    ct_loc = [x.strip() for x in ct_tho if x.strip()]
                else:
                    raise LoiNguoiDung("Danh sách công trường lọc không hợp lệ.")

                ds_ct_tho = du_lieu.get("cong_truong")
                if ds_ct_tho is None:
                    ds_ct = []
                elif isinstance(ds_ct_tho, list) and all(isinstance(x, dict) for x in ds_ct_tho):
                    ds_ct = ds_ct_tho
                else:
                    raise LoiNguoiDung("Danh sách công trường không hợp lệ.")

                ma_tran = nhat_ky_cong_truong.dung_ma_tran_tong_hop(
                    nhat_ky_tho, ds_ct, ct_loc=ct_loc, ngay_loc=ngay_loc
                )
            else:
                raise LoiNguoiDung(
                    "Thiếu dữ liệu bảng tổng hợp (ma_tran hoặc nhat_ky) đang hiển thị để xuất Excel."
                )

            noi_dung = nhat_ky_cong_truong.xuat_excel_tong_hop(ma_tran, ngay=ngay_loc)
        except nhat_ky_cong_truong.LoiNhatKy as exc:
            raise LoiNguoiDung(str(exc)) from exc

        ten_tep = (
            f"so-cong-truong-tong-hop-{ngay_loc}.xlsx"
            if ngay_loc
            else "so-cong-truong-tong-hop.xlsx"
        )
        return {
            "ten_tep": ten_tep,
            "loai_noi_dung": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "noi_dung_base64": base64.b64encode(noi_dung).decode("ascii"),
        }

    def so_cong_truong_tai_len(self, du_lieu):
        if "tai_len" not in du_lieu or not isinstance(du_lieu["tai_len"], dict):
            raise LoiNguoiDung("Hãy chọn tệp báo cáo DAILY_REPORT_YYYYMMDD.md hoặc .zip để tải lên.")
        tai_len = du_lieu["tai_len"]
        ten = tai_len.get("ten")
        if not isinstance(ten, str) or ten != PureWindowsPath(ten).name:
            raise LoiNguoiDung("Tên tệp tải lên không hợp lệ.")
        duong_dan(ten)
        ma = tai_len.get("base64")
        if not isinstance(ma, str) or len(ma) > 4 * ((TOI_DA_TEP + 2) // 3):
            raise LoiNguoiDung("Tệp tải lên vượt quá 30 MB hoặc sai định dạng.")
        noi_dung = base64.b64decode(ma, validate=True)
        if len(noi_dung) > TOI_DA_TEP:
            raise LoiNguoiDung("Tệp tải lên vượt quá 30 MB.")

        cau_hinh = self.doc_cau_hinh()
        thu_muc_nguon, _, _ = self._nguon_zalo(cau_hinh)
        goc_dl = self._thu_muc_du_lieu_nhat_ky(tao=True)
        thu_muc_zalo = duong_dan_an_toan(goc_dl / "zalo")
        if thu_muc_zalo not in thu_muc_nguon:
            thu_muc_nguon.append(thu_muc_zalo)
        with khoa_tep(duong_dan_an_toan(goc_dl / ".zalo_tai_len.lock")):
            try:
                return nhat_ky_cong_truong.tai_len_bao_cao(
                    ten,
                    noi_dung,
                    thu_muc_zalo,
                    thu_muc_hien_co=thu_muc_nguon,
                    toi_da_byte=TOI_DA_TEP,
                    kiem_duong_dan=duong_dan_an_toan,
                )
            except nhat_ky_cong_truong.LoiNhatKy as exc:
                raise LoiNguoiDung(str(exc)) from exc

    def ghi_tay_liet_ke(self, truy_van=""):
        cau_hinh = self.doc_cau_hinh()
        ct_ids = {c["id"] for c in cau_hinh["cong_truong"] if isinstance(c, dict) and "id" in c}
        qs = parse_qs(truy_van, keep_blank_values=False) if truy_van else {}
        ct_loc = nhat_ky_cong_truong.tach_tham_so_ct(qs.get("ct")) if "ct" in qs else None
        ngay_loc = qs["ngay"][0].strip() if qs.get("ngay") else None
        thu_muc_ghi_tay = self._thu_muc_du_lieu_nhat_ky(tao=False) / "ghi_tay"
        try:
            ds = nhat_ky_cong_truong.liet_ke_ghi_tay(
                thu_muc_ghi_tay,
                ngay=ngay_loc,
                cong_truong_ids=ct_ids,
                ct_loc=ct_loc,
                kiem_duong_dan=duong_dan_an_toan,
            )
        except nhat_ky_cong_truong.LoiNhatKy as exc:
            raise LoiNguoiDung(str(exc)) from exc
        return {"muc": ds}

    def ghi_tay_tao(self, du_lieu):
        cau_hinh = self.doc_cau_hinh()
        ct_ids = {c["id"] for c in cau_hinh["cong_truong"] if isinstance(c, dict) and "id" in c}
        goc_dl = self._thu_muc_du_lieu_nhat_ky(tao=True)
        thu_muc_ghi_tay = duong_dan_an_toan(goc_dl / "ghi_tay")
        thu_muc_ghi_tay.mkdir(parents=True, exist_ok=True)
        with khoa_tep(duong_dan_an_toan(thu_muc_ghi_tay / ".ghi_tay.lock")):
            try:
                muc = nhat_ky_cong_truong.tao_ghi_tay(
                    thu_muc_ghi_tay, du_lieu, ct_ids, kiem_duong_dan=duong_dan_an_toan
                )
            except nhat_ky_cong_truong.LoiNhatKy as exc:
                raise LoiNguoiDung(str(exc)) from exc
        return {"muc": muc}

    def ghi_tay_sua(self, du_lieu):
        cau_hinh = self.doc_cau_hinh()
        ct_ids = {c["id"] for c in cau_hinh["cong_truong"] if isinstance(c, dict) and "id" in c}
        goc_dl = self._thu_muc_du_lieu_nhat_ky(tao=True)
        thu_muc_ghi_tay = duong_dan_an_toan(goc_dl / "ghi_tay")
        thu_muc_ghi_tay.mkdir(parents=True, exist_ok=True)
        with khoa_tep(duong_dan_an_toan(thu_muc_ghi_tay / ".ghi_tay.lock")):
            try:
                muc = nhat_ky_cong_truong.sua_ghi_tay(
                    thu_muc_ghi_tay, du_lieu, ct_ids, kiem_duong_dan=duong_dan_an_toan
                )
            except nhat_ky_cong_truong.LoiNhatKy as exc:
                raise LoiNguoiDung(str(exc)) from exc
        return {"muc": muc}

    def ghi_tay_xoa(self, du_lieu):
        goc_dl = self._thu_muc_du_lieu_nhat_ky(tao=True)
        thu_muc_ghi_tay = duong_dan_an_toan(goc_dl / "ghi_tay")
        thu_muc_ghi_tay.mkdir(parents=True, exist_ok=True)
        with khoa_tep(duong_dan_an_toan(thu_muc_ghi_tay / ".ghi_tay.lock")):
            try:
                ket_qua = nhat_ky_cong_truong.xoa_ghi_tay(
                    thu_muc_ghi_tay, du_lieu.get("id"), kiem_duong_dan=duong_dan_an_toan
                )
            except nhat_ky_cong_truong.LoiNhatKy as exc:
                raise LoiNguoiDung(str(exc)) from exc
        return ket_qua

    def zalo_sync_trang_thai(self):
        cau_hinh = self.doc_cau_hinh()
        path = cau_hinh["nhat_ky_zalo"]
        thu_muc_nguon = []
        ton_tai = False
        if path:
            try:
                goc = self.duong_dan_du_an(path, cho_phep_zalo_tin_cay=True)
                if goc.is_dir():
                    ton_tai = True
                    thu_muc_nguon.append(goc)
            except LoiNguoiDung:
                ton_tai = False
        thu_muc_tai_len = self._thu_muc_du_lieu_nhat_ky(tao=False) / "zalo"
        if thu_muc_tai_len.is_dir():
            an_toan = duong_dan_an_toan(thu_muc_tai_len)
            if an_toan not in thu_muc_nguon:
                thu_muc_nguon.append(an_toan)
        thu_muc_ghi_tay = self._thu_muc_du_lieu_nhat_ky(tao=False) / "ghi_tay"

        goi_y_thu_muc = ""
        ung_vien = self._thu_muc_zalo_tin_cay()
        if ung_vien is not None:
            try:
                an_toan = self.duong_dan_du_an(str(ung_vien), cho_phep_zalo_tin_cay=True)
                if an_toan.is_dir():
                    goi_y_thu_muc = str(an_toan)
            except (LoiNguoiDung, OSError):
                goi_y_thu_muc = ""

        try:
            return nhat_ky_cong_truong.trang_thai_zalo_sync(
                thu_muc_nguon,
                thu_muc_cau_hinh=path,
                thu_muc_ton_tai=ton_tai,
                thu_muc_ghi_tay=thu_muc_ghi_tay,
                goi_y_thu_muc=goi_y_thu_muc,
                toi_da_byte=TOI_DA_TEP,
                kiem_duong_dan=duong_dan_an_toan,
            )
        except nhat_ky_cong_truong.LoiNhatKy as exc:
            raise LoiNguoiDung(str(exc)) from exc

    def mo_cong_cu(self, du_lieu):
        ma = du_lieu.get("module")
        if ma == "zalo_sync":
            dich = duong_dan_an_toan(GOC / "ngoai" / "ZaloSync" / "ZaloSync.exe")
            if not dich.is_file():
                raise LoiNguoiDung("Chưa có Zalo Sync trong thư mục ngoai.")
            if not hasattr(os, "startfile"):
                raise LoiNguoiDung("Mở công cụ từ ứng dụng cần Windows.")
            os.startfile(str(dich))
            return {}
        if ma not in UNG_DUNG:
            raise LoiNguoiDung("Công cụ ngoài không hợp lệ.")
        gia_tri = self.doc_cau_hinh()[ma]
        if not gia_tri:
            raise LoiNguoiDung("Chưa có đường dẫn công cụ. Hãy vào Cấu hình để chọn.")
        dich = self.dich_cong_cu(ma, gia_tri)
        if not (dich.is_dir() or dich.is_file() and dich.suffix.lower() == ".exe"):
            raise LoiNguoiDung("Không tìm thấy công cụ ở đường dẫn đã cấu hình.")
        if not hasattr(os, "startfile"):
            raise LoiNguoiDung("Mở công cụ từ ứng dụng cần Windows.")
        muc_mo = dich
        if ma == "dung_de" and dich.is_dir() and self._la_cong_cu_tin_cay(ma, dich):
            mo_app = dich / "MO_APP.bat"
            if mo_app.is_file():
                muc_mo = duong_dan_an_toan(mo_app)
        elif ma == "tra_cuu" and dich.is_dir() and self._la_cong_cu_tin_cay(ma, dich):
            mo_app = dich / "CHAY_PHAN_MEM.bat"
            if mo_app.is_file():
                muc_mo = duong_dan_an_toan(mo_app)
        os.startfile(str(muc_mo))
        return {}

    # shortcut: theo thư mục Downloads của Windows, thêm ô chọn khi có máy đổi nơi tải riêng trong Chrome.
    thu_muc_tai_ve = thu_muc_downloads()

    def _thu_muc_base_request(self, tao=False):
        cau_hinh = self.doc_cau_hinh()
        goc = None
        if cau_hinh["du_lieu"]:
            try:
                thu_muc_dl = self.duong_dan_du_an(cau_hinh["du_lieu"])
                if thu_muc_dl.is_dir():
                    goc = thu_muc_dl
            except LoiNguoiDung:
                goc = None
        if goc is None:
            goc = self.phien
        dich = duong_dan_an_toan(goc / "base_request")
        if tao:
            dich.mkdir(parents=True, exist_ok=True)
            dich = duong_dan_an_toan(dich)
        return dich

    def _tep_base_moi_nhat(self):
        thu_muc = self._thu_muc_base_request(tao=False)
        if not thu_muc.is_dir():
            return None
        ung_vien = []
        for tep in thu_muc.glob("*.json"):
            try:
                an_toan = duong_dan_an_toan(tep)
            except LoiNguoiDung:
                continue
            if an_toan.is_file():
                ung_vien.append((an_toan.stat().st_mtime_ns, an_toan.name, an_toan))
        if not ung_vien:
            return None
        ung_vien.sort()
        return ung_vien[-1][2]

    def _ten_khong_ghi_de(self, thu_muc, tien_to, duoi):
        ngay = date.today().isoformat()
        thu_tu = 1
        while True:
            hau_to = "" if thu_tu == 1 else f"_{thu_tu}"
            dich = duong_dan_an_toan(thu_muc / f"{tien_to}_{ngay}{hau_to}{duoi}")
            if not dich.exists():
                return dich
            thu_tu += 1

    def _script_base_request(self):
        tep = GOC / "plugins" / "base_request" / "thu_thap.js"
        try:
            ma = tep.read_text(encoding="utf-8") if tep.is_file() else ""
        except OSError:
            return ""
        try:  # nhét danh sách tệp đã lưu để nút tải chỉ lấy tệp mới; lỗi thì tải đủ như cũ
            da_chon = self.doc_cau_hinh()["base_request_thu_muc_tep"]
            goc = (self._duong_dan_cau_hinh("base_request_thu_muc_tep", da_chon) if da_chon
                   else self._thu_muc_base_request())
            ds = json.dumps(base_tep.da_co(goc), ensure_ascii=True)
        except (LoiNguoiDung, ValueError, OSError, KeyError):
            return ma
        return ma.replace("const DA_TAI = [];", f"const DA_TAI = {ds};", 1)

    def _duyet_thu_muc_mac_dinh(self):
        ung_vien = []
        try:
            ung_vien.append(Path.home())
        except RuntimeError:
            pass
        if self.bo_data is not None:
            ung_vien.append(self.bo_data)
        ung_vien.extend((GOC / "out", GOC))
        for goc in ung_vien:
            try:
                dich = duong_dan_an_toan(duong_dan(str(goc)))
                return self._doc_thu_muc_duyet(dich)
            except (LoiNguoiDung, OSError):
                continue
        raise LoiNguoiDung("Không xác định được thư mục bắt đầu hợp lệ để duyệt.")

    def duyet_thu_muc(self, truy_van=""):
        qs = parse_qs(truy_van, keep_blank_values=True) if truy_van else {}
        duong_dan_tho = qs.get("duong_dan", [""])[0].strip()
        if not duong_dan_tho:
            return self._duyet_thu_muc_mac_dinh()
        return self._doc_thu_muc_duyet(duong_dan_an_toan(duong_dan(duong_dan_tho)))

    def _doc_thu_muc_duyet(self, dich):
        if not dich.exists():
            raise LoiNguoiDung("Không tìm thấy thư mục đã chọn.")
        if not dich.is_dir():
            raise LoiNguoiDung("Đường dẫn đã chọn là tệp, không phải thư mục.")

        thu_muc_con = []
        try:
            with os.scandir(dich) as it:
                for muc in it:
                    try:
                        if muc.is_symlink():
                            continue
                        st = muc.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if not stat.S_ISDIR(st.st_mode):
                        continue
                    if os.name == "nt" and getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue
                    if _la_thu_muc_an_hoac_he_thong(muc.name, st):
                        continue
                    thu_muc_con.append(muc.name)
                    if len(thu_muc_con) >= TOI_DA_THU_MUC_DUYET:
                        break
        except PermissionError as exc:
            raise LoiNguoiDung("Không có quyền truy cập thư mục này.") from exc
        except OSError as exc:
            raise LoiNguoiDung("Không thể đọc nội dung thư mục này.") from exc

        thu_muc_con.sort(key=lambda ten: ten.casefold())
        la_goc = dich == dich.parent or dich == Path(dich.anchor)
        return {
            "duong_dan": str(dich),
            "cha": None if la_goc else str(dich.parent),
            "thu_muc": thu_muc_con,
            "o_dia": _o_dia_cuc_bo(),
        }

    def base_request_tu_tim_json(self):
        cau_hinh = self.doc_cau_hinh()
        path = cau_hinh.get("base_request_thu_muc_tu_dong", "")
        if not isinstance(path, str) or not path.strip():
            return {"tep": None}
        thu_muc = self._duong_dan_cau_hinh("base_request_thu_muc_tu_dong", path)
        if thu_muc == Path(thu_muc.anchor):
            raise LoiNguoiDung("Thư mục tự động dò Base Request không được là gốc ổ đĩa.")
        if not thu_muc.is_dir():
            raise LoiNguoiDung("Không tìm thấy thư mục tự động dò Base Request.")
        ung_vien = []
        for tep in thu_muc.glob("base_request_*.json"):
            try:
                an_toan = duong_dan_an_toan(tep)
            except LoiNguoiDung:
                continue
            if an_toan.is_file():
                thong_tin = an_toan.stat()
                ung_vien.append((thong_tin.st_mtime_ns, an_toan.name, an_toan, thong_tin.st_mtime))
        if not ung_vien:
            return {"tep": None}
        ung_vien.sort()
        _, _, chon, mtime = ung_vien[-1]
        return {
            "tep": chon.name,
            "duong_dan": str(chon),
            "thoi_diem_sua": _thoi_diem_tu_mtime(mtime),
        }

    def base_request_doc(self):
        cau_hinh = self.doc_cau_hinh()
        bat = bool(cau_hinh["base_request_bat"])
        mien = cau_hinh["base_request_mien"] or base_request.BASE_HOST
        bay_gio = datetime.now()
        ket_qua = {
            "bat": bat,
            "mien": mien,
            "co_du_lieu": False,
            "ten_tep": None,
            "thoi_diem_sua": None,
            "tong_hop": None,
            "tien_do": None,
            "bay_gio": bay_gio.isoformat(),
            "script_thu_thap": self._script_base_request(),
        }
        if not bat:
            return ket_qua
        tep = self._tep_base_moi_nhat()
        if tep is None:
            return ket_qua
        try:
            du_lieu = base_request.doc(tep, mien_cho_phep=mien)
            th = base_request.tong_hop(du_lieu, mien_cho_phep=mien)
            tien_do = base_request.tong_hop_tien_do(du_lieu, bay_gio, mien_cho_phep=mien)
        except ValueError as exc:
            raise LoiNguoiDung(str(exc)) from exc
        thoi_diem_sua = du_lieu.get("_thoi_diem_nguon")
        if _iso_sang_timestamp(thoi_diem_sua) is None:
            thoi_diem_sua = _thoi_diem_tu_mtime(tep.stat().st_mtime)
        ket_qua.update({
            "co_du_lieu": True, "ten_tep": tep.name,
            "thoi_diem_sua": thoi_diem_sua,
            "tong_hop": th, "tien_do": tien_do,
        })
        return ket_qua

    def tong_quan(self):
        cau_hinh = self.doc_cau_hinh()
        du_lieu_dir = None
        if cau_hinh["du_lieu"]:
            try:
                thu_muc_dl = self.duong_dan_du_an(cau_hinh["du_lieu"])
                if thu_muc_dl.is_dir():
                    du_lieu_dir = thu_muc_dl
            except LoiNguoiDung:
                du_lieu_dir = None
        if du_lieu_dir is None and self.bo_data is not None and self.bo_data.is_dir():
            du_lieu_dir = self.bo_data
        try:
            thu_muc_zalo, da_cau_hinh_zalo, ton_tai = self._nguon_zalo(cau_hinh)
        except LoiNguoiDung:
            thu_muc_zalo, da_cau_hinh_zalo, ton_tai = [], bool(cau_hinh["nhat_ky_zalo"]), False
        thu_muc_ghi_tay = self._thu_muc_du_lieu_nhat_ky(tao=False) / "ghi_tay"
        try:
            tep_base = self._tep_base_moi_nhat()
        except LoiNguoiDung:
            tep_base = None
        return kpi_tong_hop.tong_hop_kpi(
            cau_hinh=cau_hinh,
            tep_base=tep_base,
            thu_muc_zalo=thu_muc_zalo,
            thu_muc_ghi_tay=thu_muc_ghi_tay,
            du_lieu_dir=du_lieu_dir,
            da_cau_hinh_zalo=da_cau_hinh_zalo,
            thu_muc_zalo_ton_tai=ton_tai,
            kiem_duong_dan=duong_dan_an_toan,
        )

    def base_request_nhap(self, du_lieu):
        cau_hinh = self.doc_cau_hinh()
        if not cau_hinh["base_request_bat"]:
            raise LoiNguoiDung("Base Request đang tắt. Hãy bật công tắc Base Request trước khi nhập dữ liệu.")
        mien = cau_hinh["base_request_mien"] or base_request.BASE_HOST
        moc_toi_thieu = du_lieu.get("chi_nhap_neu_moi_hon")
        moc_toi_thieu_ts = None
        if moc_toi_thieu is not None and moc_toi_thieu != "":
            moc_toi_thieu_ts = _iso_sang_timestamp(moc_toi_thieu)
            if moc_toi_thieu_ts is None:
                raise LoiNguoiDung("Mốc thời gian đối chiếu không hợp lệ.")
        thoi_diem_nguon = None
        try:
            if "tai_len" in du_lieu or "duong_dan" in du_lieu:
                with self.tep_vao(du_lieu, {".json"}) as tep:
                    if "duong_dan" in du_lieu:
                        for _ in range(3):
                            with tep.open("rb") as stream:
                                st_truoc = os.fstat(stream.fileno())
                                if st_truoc.st_size > TOI_DA_TEP:
                                    raise LoiNguoiDung("Tệp cục bộ vượt quá 30 MB.")
                                raw_bytes = stream.read(TOI_DA_TEP + 1)
                                if len(raw_bytes) > TOI_DA_TEP:
                                    raise LoiNguoiDung("Tệp cục bộ vượt quá 30 MB.")
                                st_sau = os.fstat(stream.fileno())
                            if (st_truoc.st_mtime_ns == st_sau.st_mtime_ns
                                    and st_truoc.st_size == st_sau.st_size):
                                nguon_mtime = st_sau.st_mtime
                                break
                        else:
                            return {
                                "bat": bool(cau_hinh["base_request_bat"]),
                                "mien": mien,
                                "co_du_lieu": False,
                                "da_bo_qua": True,
                                "ly_do": "tep_khong_on_dinh",
                                "ten_tep": None,
                                "thoi_diem_sua": None,
                                "bay_gio": datetime.now().isoformat(),
                            }
                        thoi_diem_nguon = _thoi_diem_tu_mtime(nguon_mtime)
                        if moc_toi_thieu_ts is not None:
                            nguon_ts = _iso_sang_timestamp(thoi_diem_nguon)
                            if nguon_ts is not None and nguon_ts <= moc_toi_thieu_ts:
                                return {
                                    "bat": bool(cau_hinh["base_request_bat"]),
                                    "mien": mien,
                                    "co_du_lieu": False,
                                    "da_bo_qua": True,
                                    "ten_tep": None,
                                    "thoi_diem_sua": thoi_diem_nguon,
                                    "bay_gio": datetime.now().isoformat(),
                                }
                        tam_dir = self.thu_muc_moi("base-nhap-")
                        tam = duong_dan_an_toan(tam_dir / "nhap.json")
                        try:
                            tam.write_bytes(raw_bytes)
                            chuan = base_request.chuyen_tu_du_lieu_cu(tam, mien_cho_phep=mien)
                        finally:
                            tam.unlink(missing_ok=True)
                            tam_dir.rmdir()
                    else:
                        tai_len = du_lieu["tai_len"]
                        lm = tai_len.get("last_modified_ms") if isinstance(tai_len, dict) else None
                        if (isinstance(lm, (int, float)) and not isinstance(lm, bool)
                                and math.isfinite(lm) and 0 <= lm <= 4_102_444_800_000):
                            try:
                                thoi_diem_nguon = _thoi_diem_tu_mtime(lm / 1000.0)
                            except (OSError, OverflowError, ValueError):
                                thoi_diem_nguon = None
                        chuan = base_request.chuyen_tu_du_lieu_cu(tep, mien_cho_phep=mien)
            elif "noi_dung_json" in du_lieu:
                van_ban = du_lieu["noi_dung_json"]
                if not isinstance(van_ban, str) or not van_ban.strip():
                    raise LoiNguoiDung("Hãy dán nội dung JSON hợp lệ.")
                raw_bytes = van_ban.encode("utf-8")
                if len(raw_bytes) > TOI_DA_TEP:
                    raise LoiNguoiDung("Nội dung JSON vượt quá 30 MB.")
                tam_dir = self.thu_muc_moi("base-nhap-")
                tam = duong_dan_an_toan(tam_dir / "nhap.json")
                try:
                    tam.write_bytes(raw_bytes)
                    chuan = base_request.chuyen_tu_du_lieu_cu(tam, mien_cho_phep=mien)
                finally:
                    tam.unlink(missing_ok=True)
                    tam_dir.rmdir()
            elif "schema" in du_lieu or "items" in du_lieu:
                raw_bytes = json.dumps(du_lieu, ensure_ascii=False, allow_nan=False).encode("utf-8")
                if len(raw_bytes) > TOI_DA_TEP:
                    raise LoiNguoiDung("Nội dung JSON vượt quá 30 MB.")
                tam_dir = self.thu_muc_moi("base-nhap-")
                tam = duong_dan_an_toan(tam_dir / "nhap.json")
                try:
                    tam.write_bytes(raw_bytes)
                    chuan = base_request.chuyen_tu_du_lieu_cu(tam, mien_cho_phep=mien)
                finally:
                    tam.unlink(missing_ok=True)
                    tam_dir.rmdir()
            else:
                raise LoiNguoiDung("Hãy chọn tệp JSON hoặc dán dữ liệu thu thập từ Base Request.")
            if not (chuan.get("yeu_cau") or chuan.get("items")):
                raise LoiNguoiDung("Tệp JSON không có phiếu yêu cầu nào (danh sách rỗng); dữ liệu cũ được giữ nguyên.")
            bay_gio = datetime.now()
            if thoi_diem_nguon is None:
                thoi_diem_nguon = bay_gio.isoformat()
            th = base_request.tong_hop(chuan, mien_cho_phep=mien)
            tien_do = base_request.tong_hop_tien_do(chuan, bay_gio, mien_cho_phep=mien)
        except LoiNguoiDung:
            raise
        except ValueError as exc:
            raise LoiNguoiDung(str(exc)) from exc

        ban_luu = {**chuan, "_thoi_diem_nguon": thoi_diem_nguon}
        thu_muc = self._thu_muc_base_request(tao=True)
        with khoa_tep(duong_dan_an_toan(thu_muc / ".base_request.lock")):
            dich = self._ten_khong_ghi_de(thu_muc, "base_request", ".json")
            tam = duong_dan_an_toan(dich.with_name(f"{dich.name}.{secrets.token_hex(8)}.tmp"))
            try:
                with tam.open("x", encoding="utf-8") as stream:
                    json.dump(ban_luu, stream, ensure_ascii=False, indent=2)
                tam.replace(dich)
            finally:
                tam.unlink(missing_ok=True)
        return {
            "bat": bool(cau_hinh["base_request_bat"]),
            "mien": mien,
            "co_du_lieu": True,
            "ten_tep": dich.name,
            "thoi_diem_sua": thoi_diem_nguon,
            "tong_hop": th,
            "tien_do": tien_do,
            "bay_gio": bay_gio.isoformat(),
        }

    def base_request_xep_tep(self, du_lieu):
        cau_hinh = self.doc_cau_hinh()
        if not cau_hinh["base_request_bat"]:
            raise LoiNguoiDung("Base Request đang tắt.")
        da_chon = cau_hinh["base_request_thu_muc_tep"]
        goc = (self._duong_dan_cau_hinh("base_request_thu_muc_tep", da_chon) if da_chon
               else self._thu_muc_base_request(tao=True))
        if not goc.is_dir():
            raise LoiNguoiDung("Không tìm thấy thư mục lưu tệp đính kèm.")
        khoa = self._thu_muc_base_request(tao=True) / ".base_tep.lock"
        try:
            with khoa_tep(duong_dan_an_toan(khoa)):
                return base_tep.xep(self.thu_muc_tai_ve, goc)
        except (ValueError, OSError) as exc:
            raise LoiNguoiDung(str(exc)) from exc

    def base_request_xuat(self, du_lieu):
        dinh_dang = du_lieu.get("dinh_dang")
        if dinh_dang not in ("xlsx", "html", "xlsx_tien_do"):
            raise LoiNguoiDung("Chỉ hỗ trợ xuất Excel, HTML hoặc Excel tiến độ.")
        cau_hinh = self.doc_cau_hinh()
        mien = cau_hinh["base_request_mien"] or base_request.BASE_HOST
        tep = self._tep_base_moi_nhat()
        if tep is None:
            raise LoiNguoiDung("Chưa có dữ liệu Base Request để xuất báo cáo.")
        try:
            ban_chup = base_request.doc(tep, mien_cho_phep=mien)
        except ValueError as exc:
            raise LoiNguoiDung(str(exc)) from exc

        thu_muc = self._thu_muc_base_request(tao=True)
        with khoa_tep(duong_dan_an_toan(thu_muc / ".base_request.lock")):
            if dinh_dang == "html":
                dich = self._ten_khong_ghi_de(thu_muc, "bao_cao_base", ".html")
                base_request.xuat_html(ban_chup, dich, mien_cho_phep=mien)
                loai = "text/html; charset=utf-8"
            else:
                tien_to = "tien_do_base" if dinh_dang == "xlsx_tien_do" else "bao_cao_base"
                dich = self._ten_khong_ghi_de(thu_muc, tien_to, ".xlsx")
                if dinh_dang == "xlsx_tien_do":
                    base_request.xuat_xlsx_tien_do(ban_chup, dich, datetime.now(), mien_cho_phep=mien)
                else:
                    base_request.xuat_xlsx(ban_chup, dich, mien_cho_phep=mien)
                loai = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return {
            "dinh_dang": dinh_dang,
            "ten_tep": dich.name,
            "loai_noi_dung": loai,
            "noi_dung_base64": base64.b64encode(dich.read_bytes()).decode("ascii"),
        }

    def _thu_muc_rfi(self, tao=False):
        dich = duong_dan_an_toan(self._thu_muc_base_request(tao=tao) / "rfi_nhap")
        if tao:
            dich.mkdir(parents=True, exist_ok=True)
            dich = duong_dan_an_toan(dich)
        return dich

    def rfi_danh_sach(self):
        return {"danh_sach": rfi_nhap.liet_ke_nhap_rfi(self._thu_muc_rfi(tao=False), kiem_duong_dan=duong_dan_an_toan)}

    def rfi_tao(self, du_lieu):
        try:
            nhap = rfi_nhap.tao_nhap_rfi(
                tieu_de=str(du_lieu.get("tieu_de") or ""),
                loai=str(du_lieu.get("loai") or "rfi"),
                noi_dung=str(du_lieu.get("noi_dung") or ""),
                nguon_trich=du_lieu.get("nguon_trich") if isinstance(du_lieu.get("nguon_trich"), list) else [],
                bat_thuong=du_lieu.get("bat_thuong") if isinstance(du_lieu.get("bat_thuong"), list) else [],
                k95_lech=du_lieu.get("k95_lech") if isinstance(du_lieu.get("k95_lech"), list) else [],
                danh_sach_tep=du_lieu.get("danh_sach_tep") if isinstance(du_lieu.get("danh_sach_tep"), list) else [],
                cong_truong=str(du_lieu.get("cong_truong") or ""),
            )
        except ValueError as exc:
            raise LoiNguoiDung(str(exc)) from exc
        thu_muc = self._thu_muc_rfi(tao=True)
        with khoa_tep(duong_dan_an_toan(thu_muc / ".rfi.lock")):
            rfi_nhap.luu_nhap_rfi(thu_muc, nhap, kiem_duong_dan=duong_dan_an_toan)
        return {"nhap": nhap, "markdown": rfi_nhap.xuat_rfi_markdown(nhap)}

    def rfi_xuat(self, du_lieu):
        ma = str(du_lieu.get("id") or "").strip()
        dinh_dang = str(du_lieu.get("dinh_dang") or "docx").strip().lower()
        if dinh_dang not in ("md", "docx"):
            raise LoiNguoiDung("Chỉ hỗ trợ xuất RFI định dạng md hoặc docx.")
        ds = rfi_nhap.liet_ke_nhap_rfi(self._thu_muc_rfi(tao=False), kiem_duong_dan=duong_dan_an_toan)
        nhap = next((x for x in ds if x.get("id") == ma), None)
        if nhap is None:
            raise LoiNguoiDung("Không tìm thấy phiếu RFI nháp cần xuất.")
        if dinh_dang == "md":
            raw = rfi_nhap.xuat_rfi_markdown(nhap).encode("utf-8")
            return {
                "dinh_dang": "md",
                "ten_tep": f"{ma}.md",
                "loai_noi_dung": "text/markdown; charset=utf-8",
                "noi_dung_base64": base64.b64encode(raw).decode("ascii"),
            }
        tam_dir = self.thu_muc_moi("rfi-out-")
        dich = duong_dan_an_toan(tam_dir / f"{ma}.docx")
        try:
            rfi_nhap.xuat_rfi_docx(nhap, dich)
            raw = dich.read_bytes()
        finally:
            dich.unlink(missing_ok=True)
            tam_dir.rmdir()
        return {
            "dinh_dang": "docx",
            "ten_tep": f"{ma}.docx",
            "loai_noi_dung": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "noi_dung_base64": base64.b64encode(raw).decode("ascii"),
        }


def the_agent(app, data=None):
    cfg = app.doc_cau_hinh()
    if data is None:
        try:
            ai_mang = ai_agent.tuy_chon_mang(cfg["ai_mang"])
        except ai_agent.LoiAI:
            ai_mang = ai_agent.MANG_MAC_DINH
        # Mỗi agent chạy thử `--version` (tới 2 giây), chạy song song thay vì lần lượt.
        luu = _doc_models_luu(app)
        with ThreadPoolExecutor(len(ai_agent.AGENTS)) as nhom:
            agents = list(nhom.map(lambda ma: ai_agent.the_agent(cfg, ma, models_luu=luu), ai_agent.AGENTS))
        return {"agents": agents, "ai_mang": ai_mang}
    ma = data.get("ma")
    if not isinstance(ma, str) or ma not in ai_agent.AGENTS:
        raise LoiNguoiDung("Agent không hợp lệ.")
    return {"agents": [ai_agent.the_agent(cfg, ma, lam_moi=True, models_luu=_doc_models_luu(app))]}


def _tep_models_luu(app):
    return app.tep_cau_hinh.with_name("models_ai.json")


def _doc_models_luu(app):
    try:
        du_lieu = json.loads(_tep_models_luu(app).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return du_lieu if isinstance(du_lieu, dict) else {}


def cap_nhat_model_agent(app, data):
    """Hỏi CLI của agent danh sách model hiện có rồi lưu lại cạnh cau_hinh.json."""
    ma = data.get("ma") if isinstance(data, dict) else None
    if not isinstance(ma, str) or ma not in ai_agent.AGENTS:
        raise LoiNguoiDung("Agent không hợp lệ.")
    try:
        ds = ai_agent.lay_models_cli(ma)
    except ai_agent.LoiAI as loi:
        raise LoiNguoiDung(f"Không cập nhật được danh sách model: {loi}") from loi
    luu = _doc_models_luu(app)
    luu[ma] = {"models": ds, "luc": datetime.now().strftime("%d/%m/%Y %H:%M")}
    tep = _tep_models_luu(app)
    tam = tep.with_name(f"{tep.name}.{secrets.token_hex(8)}.tmp")
    tam.write_text(json.dumps(luu, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tam, tep)
    cfg = app.doc_cau_hinh()
    return {"agents": [ai_agent.the_agent(cfg, ma, models_luu=luu)], "so_model": len(ds)}


DOC = {
    "/api/trang-thai": UngDung.trang_thai,
    "/api/tong-quan": UngDung.tong_quan,
    "/api/cau-hinh": lambda app: {"cau_hinh": app.doc_cau_hinh()},
    "/api/ai-agent": the_agent,
    "/api/modules": UngDung.the_module,
    "/api/so-cong-truong": UngDung.so_cong_truong,
    "/api/so-cong-truong/kiem-bat-thuong": UngDung.so_cong_truong_kiem_bat_thuong,
    "/api/so-cong-truong/ghi-tay": UngDung.ghi_tay_liet_ke,
    "/api/zalo-sync/trang-thai": UngDung.zalo_sync_trang_thai,
    "/api/base-request": UngDung.base_request_doc,
    "/api/rfi/danh-sach": UngDung.rfi_danh_sach,
    "/api/base-request/tu-tim": UngDung.base_request_tu_tim_json,
    "/api/thu-muc/duyet": UngDung.duyet_thu_muc,
    "/api/nghiem-thu-coc/mau": UngDung.nghiem_thu_coc_mau,
    "/api/nghiem-thu-coc/thong-tin": UngDung.nghiem_thu_coc_thong_tin,
}
DOC_CO_TRUY_VAN = frozenset({
    "/api/so-cong-truong",
    "/api/so-cong-truong/kiem-bat-thuong",
    "/api/so-cong-truong/ghi-tay",
    "/api/thu-muc/duyet",
    "/api/nghiem-thu-coc/thong-tin",
})
GHI = {
    "/api/cau-hinh": UngDung.luu_cau_hinh,
    "/api/cau-hinh/tu-tim": UngDung.cau_hinh_tu_tim,
    "/api/cau-hinh/kiem-o": UngDung.cau_hinh_kiem_o,
    "/api/them-module/de-xuat": UngDung.them_module_de_xuat,
    "/api/them-module/them": UngDung.them_module_them,
    "/api/ai-agent": the_agent,
    "/api/ai-agent/cap-nhat-model": cap_nhat_model_agent,
    "/api/k95/doc": UngDung.k95,
    "/api/nghiem-thu-coc/mau": UngDung.nghiem_thu_coc_tai_mau,
    "/api/nghiem-thu-coc/doc": UngDung.nghiem_thu_coc_doc,
    "/api/nghiem-thu-coc/thong-tin": UngDung.nghiem_thu_coc_luu_thong_tin,
    "/api/nghiem-thu-coc/xuat": UngDung.nghiem_thu_coc_xuat,
    "/api/kiem-file/lam-sach": UngDung.lam_sach,
    "/api/kiem-file/dau-vet": UngDung.dau_vet,
    "/api/kiem-file/cong-thuc": UngDung.cong_thuc,
    "/api/mo-cong-cu": UngDung.mo_cong_cu,
    "/api/so-cong-truong/tai-len": UngDung.so_cong_truong_tai_len,
    "/api/so-cong-truong/xuat-excel": UngDung.so_cong_truong_xuat_excel,
    "/api/so-cong-truong/ghi-tay/tao": UngDung.ghi_tay_tao,
    "/api/so-cong-truong/ghi-tay/sua": UngDung.ghi_tay_sua,
    "/api/so-cong-truong/ghi-tay/xoa": UngDung.ghi_tay_xoa,
    "/api/base-request/nhap": UngDung.base_request_nhap,
    "/api/base-request/xuat": UngDung.base_request_xuat,
    "/api/base-request/xep-tep": UngDung.base_request_xep_tep,
    "/api/rfi/tao": UngDung.rfi_tao,
    "/api/rfi/xuat": UngDung.rfi_xuat,
}
TAC_VU_NANG = frozenset({
    "/api/k95/doc",
    "/api/nghiem-thu-coc/doc",
    "/api/nghiem-thu-coc/xuat",
    "/api/kiem-file/lam-sach",
    "/api/kiem-file/dau-vet",
    "/api/kiem-file/cong-thuc",
    "/api/so-cong-truong",
})


def _don_thu_muc_tam(thu_muc):
    goc = duong_dan_an_toan(thu_muc)
    if not goc.exists():
        return
    for duong, thu_muc_con, tep_con in os.walk(goc, topdown=False, followlinks=False):
        hien_tai = duong_dan_an_toan(Path(duong))
        for ten in tep_con:
            (hien_tai / ten).unlink(missing_ok=True)
        for ten in thu_muc_con:
            (hien_tai / ten).rmdir()
    goc.rmdir()


def lenh_tac_vu(ung_dung, dia_chi, thu_muc_tac_vu, truy_van=""):
    lenh = [
        sys.executable, "-I", "-u", "-B", str(Path(__file__).resolve()),
        "--tac-vu", dia_chi,
        "--cau-hinh", str(ung_dung.tep_cau_hinh),
        "--phien", str(ung_dung.phien),
        "--thu-muc-tac-vu", str(thu_muc_tac_vu),
        "--toi-da-tep", str(TOI_DA_TEP),
    ]
    if truy_van:
        lenh.extend(["--truy-van", truy_van])
    if ung_dung.bo_data is not None:
        lenh.extend(["--bo-data", str(ung_dung.bo_data)])
    return lenh


class MayChu(ThreadingHTTPServer):
    def __init__(self, *args):
        super().__init__(*args)
        self.cho_trong = BoundedSemaphore(TOI_DA_KET_NOI)

    def server_close(self):
        try:
            if hasattr(self, "ung_dung"):
                self.ung_dung.dong_module()
        finally:
            super().server_close()

    def process_request(self, request, client_address):
        if not self.cho_trong.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.cho_trong.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.cho_trong.release()


class XuLy(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(HAN_DOC_HTTP)
        super().setup()
        self.han_doc = time.monotonic() + HAN_DOC_HTTP
        self.dong_doc = Timer(HAN_DOC_HTTP, self.het_han_doc)
        self.dong_doc.daemon = True
        self.dong_doc.start()

    def het_han_doc(self):
        try:
            self.request.shutdown(socket.SHUT_RD)
        except OSError:
            pass

    def finish(self):
        self.dong_doc.cancel()
        super().finish()

    def log_message(self, *args):
        pass

    def gui(self, ma, noi_dung, content_type="application/json", *, module=False, trang_chinh=False):
        self.send_response(ma)
        if content_type.startswith("text/") or content_type == "application/json":
            content_type += "; charset=utf-8"
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(noi_dung)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        csp = "default-src 'self'; object-src 'none'; base-uri 'none'; "
        if module:
            csp += "frame-ancestors 'self'; frame-src 'self' blob:; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'"
        else:
            csp += "frame-ancestors 'none'"
            if trang_chinh:
                nguon = self.server.ung_dung.nguon_khung_module()
                csp += "; frame-src " + " ".join(["'self'", *nguon])
        self.send_header("Content-Security-Policy", csp)
        try:
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(noi_dung)
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def json(self, ma, ket_qua):
        noi_dung = json.dumps(ket_qua, ensure_ascii=False, allow_nan=False, default=ma_hoa)
        self.gui(ma, noi_dung.encode("utf-8"))

    def loi(self, ma, thong_bao):
        self.json(ma, {"ok": False, "loi": thong_bao})

    def host(self):
        hosts = self.headers.get_all("Host", [])
        cong = self.server.server_port
        if len(hosts) == 1 and hosts[0] in (f"127.0.0.1:{cong}", f"localhost:{cong}"):
            return hosts[0]
        self.loi(403, "Máy chủ chỉ nhận địa chỉ cục bộ hợp lệ.")
        return None

    def api(self, ham, *tham_so):
        try:
            self.json(200, {"ok": True, **ham(self.server.ung_dung, *tham_so)})
        except LoiTimCauHinh as exc:
            self.loi(exc.ma, str(exc))
        except (LoiNguoiDung, kho_mau.LoiKhoMau) as exc:
            self.loi(400, str(exc))
        except (UnicodeError, binascii.Error, BadZipFile):
            self.loi(400, "Không đọc được tệp. Hãy kiểm tra định dạng và mã hóa.")
        except (ValueError, TypeError, KeyError, AttributeError, DecimalException, ArithmeticError):
            self.loi(400, "Dữ liệu thiếu trường bắt buộc hoặc sai định dạng.")
        except OSError:
            self.loi(400, "Không thể đọc hoặc ghi tệp. Hãy kiểm tra đường dẫn và quyền truy cập.")
        except Exception:
            self.loi(500, "Công cụ gặp lỗi khi xử lý tệp.")

    def xac_thuc(self, host):
        origin = self.headers.get_all("Origin", [])
        if origin and origin != [f"http://{host}"]:
            self.loi(403, "Nguồn gửi yêu cầu khác địa chỉ máy chủ.")
            return False
        token = self.headers.get_all("X-Bo-Token", [])
        if (len(token) != 1 or not token[0].isascii()
                or not secrets.compare_digest(token[0], self.server.ung_dung.token)):
            self.loi(403, "Thiếu mã phiên hợp lệ. Hãy mở địa chỉ do trình chạy cấp.")
            return False
        return True

    def tim_module(self, tien_to):
        ung_dung = self.server.ung_dung
        try:
            dia_chi = unquote(self.path.split("?", 1)[0], errors="strict")
            ma, _, duoi = dia_chi[len(tien_to):].partition("/")
            if ("\\" in dia_chi or "%" in dia_chi or "#" in dia_chi
                    or any(ord(c) < 32 for c in dia_chi)
                    or any(p in (".", "..") for p in dia_chi.split("/"))):
                raise ValueError
        except ValueError:
            self.loi(400, "Đường dẫn module không hợp lệ.")
            return None
        try:
            cau_hinh = ung_dung.doc_cau_hinh()
        except (OSError, ValueError, RecursionError):
            self.loi(400, "Không đọc được cấu hình module.")
            return None
        muc = ung_dung.danh_sach_module.get(ma)
        if muc is None or muc.xu_ly is None or not muc.bat(cau_hinh["module_bat"]):
            self.loi(404, "Không tìm thấy module đã nạp và đang bật.")
            return None
        return muc, duoi, cau_hinh

    def phuc_vu_module(self):
        if self.command != "GET":
            self.loi(405, "Tài nguyên module chỉ hỗ trợ GET.")
            return
        thong_tin = self.tim_module("/module/")
        if thong_tin is None:
            return
        muc, duoi, _ = thong_tin
        try:
            noi_dung, loai = muc.tep_web(duoi)
        except ValueError:
            self.loi(400, "Đường dẫn tài nguyên module không hợp lệ.")
        except (OSError, RuntimeError):
            self.loi(404, "Không tìm thấy tài nguyên module.")
        else:
            self.gui(200, noi_dung, loai, module=True)

    def api_module(self, thong_tin, du_lieu):
        muc, duoi, cau_hinh = thong_tin
        try:
            ung_dung = self.server.ung_dung
            phien = duong_dan_an_toan(ung_dung.phien_module / muc.id)
            ctx = quan_ly_module.NguCanh(phien, cau_hinh, muc.trang_thai,
                                        ung_dung.goc_tin_cay + ung_dung.goc_cong_cu)
            ma, ket_qua = muc.xu_ly(ctx, self.command, "/" + duoi, du_lieu)
            if type(ma) is not int or not 200 <= ma <= 599 or not isinstance(ket_qua, dict):
                raise ValueError
            self.json(ma, {**ket_qua, "ok": ma < 400})
        except (Exception, SystemExit):
            self.loi(500, "Module gặp lỗi khi xử lý yêu cầu.")

    def api_app_ngoai(self, *, du_lieu=None):
        duong_dan = self.path[len("/api/app-ngoai/"):]
        ma, gach_cheo, thao_tac = duong_dan.partition("/")
        if (not quan_ly_module.MAU_ID.fullmatch(ma)
                or (gach_cheo and thao_tac not in ("mo", "dung"))):
            self.loi(404, "Không tìm thấy địa chỉ app ngoài.")
            return
        if self.command != ("POST" if thao_tac else "GET"):
            self.loi(405, "Dùng GET để đọc trạng thái và POST để mở hoặc dừng app.")
            return
        if du_lieu:
            self.loi(400, "Yêu cầu mở hoặc dừng app chỉ nhận đối tượng JSON rỗng.")
            return
        try:
            ket_qua = self.server.ung_dung.dieu_khien_app_ngoai(ma, thao_tac)
        except (OSError, ValueError, RecursionError):
            self.loi(400, "Không đọc được cấu hình module hoặc không điều khiển được app.")
            return
        if ket_qua is None:
            self.loi(404, "Không tìm thấy app ngoài đang bật.")
        else:
            self.json(200, {"ok": True, **ket_qua})

    def chay_tac_vu(self, dia_chi, noi_dung=b"", truy_van=""):
        ung_dung = self.server.ung_dung
        tao_phien = not ung_dung.phien.exists()
        thu_muc_tac_vu = None
        ma, than = 500, None
        thong_bao = "Công cụ gặp lỗi khi xử lý tệp."
        try:
            thu_muc_tac_vu = ung_dung.thu_muc_moi("tac-vu-")
            env = os.environ.copy()
            env["TMP"] = env["TEMP"] = str(thu_muc_tac_vu)
            tien_trinh = subprocess.run(
                lenh_tac_vu(ung_dung, dia_chi, thu_muc_tac_vu, truy_van=truy_van),
                input=noi_dung,
                capture_output=True,
                timeout=HAN_TAC_VU,
                env=env,
            )
            if tien_trinh.returncode == 0 and tien_trinh.stdout:
                phan_hoi = json.loads(tien_trinh.stdout.decode("utf-8"))
                ma = phan_hoi["ma"]
                than = phan_hoi["than"]
                if dia_chi == "/api/kiem-file/lam-sach" and ma == 200:
                    ket_qua = json.loads(than)
                    tep_tam = ket_qua.get("tep_sach")
                    if tep_tam:
                        nguon = duong_dan_an_toan(Path(tep_tam))
                        if not nguon.is_relative_to(thu_muc_tac_vu) or not nguon.is_file():
                            ma, than = 500, None
                        else:
                            try:
                                dich = ung_dung.luu_tep_sach(nguon.name, lambda d: nguon.replace(d))
                            except LoiNguoiDung as exc:
                                ma, than, thong_bao = 400, None, str(exc)
                            else:
                                ket_qua["tep_sach"] = str(dich)
                                than = json.dumps(ket_qua, ensure_ascii=False, allow_nan=False)
        except LoiNguoiDung as exc:
            ma, than, thong_bao = 400, None, str(exc)
        except subprocess.TimeoutExpired:
            ma, than, thong_bao = 504, None, "Yêu cầu xử lý quá thời gian cho phép."
        except (ValueError, KeyError, OSError):
            ma, than = 500, None
        finally:
            if thu_muc_tac_vu is not None:
                try:
                    _don_thu_muc_tam(thu_muc_tac_vu)
                except OSError:
                    pass
            if tao_phien and ung_dung.phien.exists():
                try:
                    if not any(ung_dung.phien.iterdir()):
                        ung_dung.phien.rmdir()
                except OSError:
                    pass
        if than is None:
            self.loi(ma, thong_bao)
        else:
            self.gui(ma, than.encode("utf-8"))

    def do_GET(self):
        self.dong_doc.cancel()
        host = self.host()
        if not host:
            return
        duong_dan_url, _, truy_van = self.path.partition("?")
        if self.path.startswith("/module/"):
            self.phuc_vu_module()
        elif self.path.startswith("/api/app-ngoai/"):
            if self.xac_thuc(host):
                self.api_app_ngoai()
        elif self.path.startswith("/api/module/"):
            if self.command != "GET":
                self.loi(405, "API module hỗ trợ GET và POST.")
            elif self.xac_thuc(host):
                thong_tin = self.tim_module("/api/module/")
                if thong_tin is not None:
                    query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                    self.api_module(thong_tin, {k[:40]: v[-1][:200] for k, v in list(query.items())[:20] if v})
        elif duong_dan_url in DOC and (not truy_van or duong_dan_url in DOC_CO_TRUY_VAN):
            if self.xac_thuc(host):
                if duong_dan_url in TAC_VU_NANG:
                    self.chay_tac_vu(duong_dan_url, truy_van=truy_van)
                elif duong_dan_url in DOC_CO_TRUY_VAN:
                    self.api(DOC[duong_dan_url], truy_van)
                else:
                    self.api(DOC[duong_dan_url])
        elif self.path in TINH:
            ten, content_type = TINH[self.path]
            try:
                noi_dung = (APP / ten).read_bytes()
            except OSError:
                self.loi(404, "Không tìm thấy tệp giao diện.")
                return
            self.gui(200, noi_dung, content_type, trang_chinh=ten == "index.html")
        elif self.path in TINH_AI_TAY:
            ten, content_type = TINH_AI_TAY[self.path]
            try:
                noi_dung = (GOC / "tools" / "ai_tay" / "web" / ten).read_bytes()
            except OSError:
                self.loi(404, "Không tìm thấy tệp giao diện.")
                return
            self.gui(200, noi_dung, content_type)
        else:
            self.loi(404, "Không tìm thấy địa chỉ yêu cầu.")

    do_HEAD = do_GET

    def do_POST(self):
        host = self.host()
        if not host:
            return
        if self.path.startswith("/module/"):
            self.phuc_vu_module()
            return
        thong_tin = None
        la_api_module = self.path.startswith("/api/module/")
        la_api_app_ngoai = self.path.startswith("/api/app-ngoai/")
        if la_api_module:
            if not self.xac_thuc(host):
                return
            thong_tin = self.tim_module("/api/module/")
            if thong_tin is None:
                return
        loai = self.headers.get_all("Content-Type", [])
        if len(loai) != 1 or self.headers.get_content_type() != "application/json":
            self.loi(415, "Yêu cầu cần Content-Type application/json.")
            return
        if not la_api_module and not self.xac_thuc(host):
            return
        ham = GHI.get(self.path)
        if ham is None and thong_tin is None and not la_api_app_ngoai:
            self.loi(404, "Không tìm thấy địa chỉ yêu cầu.")
            return
        kich_thuoc = self.headers.get_all("Content-Length", [])
        if (self.headers.get("Transfer-Encoding") or len(kich_thuoc) != 1
                or not kich_thuoc[0].isascii() or not kich_thuoc[0].isdecimal()):
            self.loi(400, "Yêu cầu thiếu độ dài nội dung hợp lệ.")
            return
        if len(kich_thuoc[0]) > 8 or int(kich_thuoc[0]) > TOI_DA_JSON:
            # Đọc bỏ phần nhỏ đã gửi rồi mới trả 413: nếu đóng ngay, Windows huỷ kết nối (WinError 10053)
            # trước khi phía gửi nhận được 413. Nội dung lớn hơn 64 KB thì từ chối ngay, không chờ.
            if len(kich_thuoc[0]) <= 5 and int(kich_thuoc[0]) <= 65536:
                try:
                    self.rfile.read(int(kich_thuoc[0]))
                except (TimeoutError, OSError):
                    pass
            self.loi(413, "Nội dung gửi vượt giới hạn tải lên.")
            return
        so_byte = int(kich_thuoc[0])
        try:
            noi_dung = self.rfile.read(so_byte)
        except TimeoutError:
            self.dong_doc.cancel()
            self.loi(408, "Đã hết thời gian nhận nội dung yêu cầu.")
            return
        except OSError:
            noi_dung = b""
        self.dong_doc.cancel()
        if time.monotonic() >= self.han_doc:
            self.loi(408, "Đã hết thời gian nhận nội dung yêu cầu.")
            return
        if len(noi_dung) != so_byte:
            self.loi(400, "Độ dài nội dung không khớp với yêu cầu.")
            return
        try:
            du_lieu = doc_json(noi_dung)
            if not isinstance(du_lieu, dict):
                raise ValueError
        except (ValueError, OSError, RecursionError):
            self.loi(400, "Nội dung JSON không hợp lệ.")
            return
        if thong_tin is not None:
            self.api_module(thong_tin, du_lieu)
        elif la_api_app_ngoai:
            self.api_app_ngoai(du_lieu=du_lieu)
        elif self.path in TAC_VU_NANG:
            self.chay_tac_vu(self.path, noi_dung)
        else:
            self.api(ham, du_lieu)


def tao_may_chu(cong=8765, *, cau_hinh=None, phien=None, thu_muc_module=None):
    ung_dung = UngDung(cau_hinh, phien)
    goc_module = GOC / "modules" if thu_muc_module is None else Path(thu_muc_module).absolute()
    server = MayChu(("127.0.0.1", cong), XuLy)
    server.ung_dung = ung_dung
    ung_dung.cong_may_chu = server.server_port
    try:
        try:
            cau_hinh = ung_dung.doc_cau_hinh()
        except (OSError, ValueError, RecursionError):
            # Vẫn phục vụ trang chính để người dùng thấy lỗi cấu hình.
            return server
        cac_goc = []
        thu_muc_them = cau_hinh["thu_muc_module_them"]
        if isinstance(thu_muc_them, list):
            for d in thu_muc_them:
                if quan_ly_module.chuoi_hop_le(d):
                    try:
                        cac_goc.append(ung_dung._kiem_thu_muc_module_them(d))
                    except LoiNguoiDung:
                        continue
        ung_dung.danh_sach_module = quan_ly_module.quet(
            goc_module, tuy_chon=cau_hinh["module_bat"], thu_muc_them=cac_goc,
            cong_may_chu=server.server_port,
        )
    except BaseException:
        server.server_close()
        raise
    return server


def _chay_tac_vu_cli(argv):
    import argparse
    global TOI_DA_TEP
    parser = argparse.ArgumentParser()
    parser.add_argument("--tac-vu", required=True)
    parser.add_argument("--cau-hinh", required=True)
    parser.add_argument("--phien", required=True)
    parser.add_argument("--thu-muc-tac-vu", required=True)
    parser.add_argument("--toi-da-tep", type=int, required=True)
    parser.add_argument("--truy-van", default="")
    parser.add_argument("--bo-data", default=None)
    args = parser.parse_args(argv)
    TOI_DA_TEP = args.toi_da_tep
    ung_dung = UngDung(args.cau_hinh, args.phien)
    if args.bo_data:
        ung_dung.bo_data = duong_dan_an_toan(duong_dan(args.bo_data))
        ung_dung.goc_tin_cay = tuple(
            goc for goc in (GOC / "out", ung_dung.phien, ung_dung.bo_data) if goc is not None
        )
    ung_dung.thu_muc_tac_vu = duong_dan_an_toan(Path(args.thu_muc_tac_vu))
    dia_chi = args.tac_vu
    try:
        if dia_chi in DOC:
            if dia_chi in DOC_CO_TRUY_VAN:
                ket_qua = {"ok": True, **DOC[dia_chi](ung_dung, args.truy_van)}
            else:
                ket_qua = {"ok": True, **DOC[dia_chi](ung_dung)}
        else:
            noi_dung = sys.stdin.buffer.read()
            du_lieu = doc_json(noi_dung)
            if not isinstance(du_lieu, dict):
                raise ValueError
            ket_qua = {"ok": True, **GHI[dia_chi](ung_dung, du_lieu)}
        ma = 200
        than = json.dumps(ket_qua, ensure_ascii=False, allow_nan=False, default=ma_hoa)
    except (LoiNguoiDung, kho_mau.LoiKhoMau) as exc:
        ma, than = 400, json.dumps({"ok": False, "loi": str(exc)}, ensure_ascii=False)
    except (UnicodeError, binascii.Error, BadZipFile):
        ma, than = 400, json.dumps({"ok": False, "loi": "Không đọc được tệp. Hãy kiểm tra định dạng và mã hóa."}, ensure_ascii=False)
    except (ValueError, TypeError, KeyError, AttributeError, DecimalException, ArithmeticError):
        ma, than = 400, json.dumps({"ok": False, "loi": "Dữ liệu thiếu trường bắt buộc hoặc sai định dạng."}, ensure_ascii=False)
    except OSError:
        ma, than = 400, json.dumps({"ok": False, "loi": "Không thể đọc hoặc ghi tệp. Hãy kiểm tra đường dẫn và quyền truy cập."}, ensure_ascii=False)
    except Exception:
        ma, than = 500, json.dumps({"ok": False, "loi": "Công cụ gặp lỗi khi xử lý tệp."}, ensure_ascii=False)
    sys.stdout.buffer.write(json.dumps({"ma": ma, "than": than}, ensure_ascii=False).encode("utf-8"))
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(_chay_tac_vu_cli(sys.argv[1:]))

