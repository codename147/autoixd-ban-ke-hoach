"""Đề xuất đường dẫn AutoIXD từ tên thư mục và các vị trí đã biết."""
import os
import stat
from collections import deque
from itertools import islice
from pathlib import Path
from time import monotonic

GIOI_HAN = 10
DO_SAU_TOI_DA = 4
SO_MUC_TOI_DA = 2000
TEN_THU_MUC = {
    "du_lieu": ("du_lieu", "bockhoiluong"),
    "tra_cuu": ("tra_cuu", "tra-cuu", "tracuuhoso-git", "tracuuhoso", "tracuuhoso_work"),
    "cad": ("cad", "cad-bim", "21_cad-bim"),
    "nhat_ky_zalo": ("nhat_ky_zalo", "zalosync/baocao"),
    "dung_de": ("dung_de", "bo-cong-cu-dung-de"),
}
GOC_TREN_O = ("Tools", "ZaloSync")


def _o_co_dinh():
    if os.name != "nt":
        return
    import ctypes

    win = ctypes.windll.kernel32
    mat_na = win.GetLogicalDrives()
    for i, chu in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        if mat_na & (1 << i):
            goc = f"{chu}:\\"
            if win.GetDriveTypeW(ctypes.c_wchar_p(goc)) == 3:  # DRIVE_FIXED
                yield Path(goc)


def _la_lien_ket(thong_tin):
    return (stat.S_ISLNK(thong_tin.st_mode)
            or getattr(thong_tin, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _loai_muc(tep):
    """Kiểm tra trước khi đi qua các thành phần của một gốc dò hoặc đường dẫn đã biết."""
    try:
        for phan in (*reversed(tep.parents), tep):
            thong_tin = phan.lstat()
            if _la_lien_ket(thong_tin):
                return None
        return thong_tin.st_mode
    except OSError:
        return None


def tim(*, cac_goc=(), cac_o=None, vi_tri_da_biet=None, chap_nhan=None,
        gioi_han=GIOI_HAN, do_sau=DO_SAU_TOI_DA, so_muc=SO_MUC_TOI_DA):
    """Dò theo chiều rộng, trả đề xuất cho từng khóa hoặc ném TimeoutError khi hết giờ.

    ``cac_o`` thay nguồn ổ đĩa khi kiểm thử. ``chap_nhan`` áp dụng quy tắc của app.
    """
    het_gio = monotonic() + min(gioi_han, GIOI_HAN)
    do_sau = min(do_sau, DO_SAU_TOI_DA)
    so_muc = min(so_muc, SO_MUC_TOI_DA)
    de_xuat = {k: {"duong_dan": None, "ly_do": "Không tìm thấy vị trí phù hợp."}
               for k in TEN_THU_MUC}
    con_thieu = set(de_xuat)

    def kiem_gio():
        if monotonic() >= het_gio:
            raise TimeoutError("Đã hết thời gian tự tìm đường dẫn.")

    def de_nghi(khoa, tep, ly_do):
        de_xuat[khoa] = {"duong_dan": str(tep), "ly_do": ly_do}
        con_thieu.remove(khoa)

    for khoa, gia_tri in (vi_tri_da_biet or {}).items():
        kiem_gio()
        if khoa not in con_thieu or not gia_tri:
            continue
        tep = Path(gia_tri)
        if not tep.is_absolute() or ".." in tep.parts:
            continue
        # Kiểm tra chính sách trước khi thăm dò một đường dẫn cấu hình sẵn.
        if chap_nhan is not None and not chap_nhan(khoa, str(tep)):
            continue
        loai = _loai_muc(tep)
        if loai is not None and (stat.S_ISDIR(loai) or
                khoa == "dung_de" and stat.S_ISREG(loai) and tep.suffix.lower() == ".exe"):
            de_nghi(khoa, tep, "Vị trí tin cậy của AutoIXD.")

    hang = deque()
    da_gap = set()

    def them_goc(goc):
        kiem_gio()
        goc = Path(goc).absolute()
        if goc == Path(goc.anchor) or ".." in goc.parts or goc in da_gap:
            return
        da_gap.add(goc)
        loai = _loai_muc(goc)
        if loai is not None and stat.S_ISDIR(loai):
            hang.append((goc, 0))

    for goc in cac_goc:
        them_goc(goc)
    ten_tren_o = tuple(dict.fromkeys((*GOC_TREN_O, *(
        ten.split("/")[0] for ds in TEN_THU_MUC.values() for ten in ds
    ))))
    for o in _o_co_dinh() if cac_o is None else cac_o:
        for ten in ten_tren_o:
            them_goc(Path(o) / ten)

    while hang and con_thieu:
        kiem_gio()
        muc, sau = hang.popleft()
        ten = muc.name.casefold()
        ten_day_du = f"{muc.parent.name.casefold()}/{ten}"
        for khoa, mau in TEN_THU_MUC.items():
            if khoa in con_thieu and (ten in mau or ten_day_du in mau):
                kiem_gio()
                if chap_nhan is None or chap_nhan(khoa, str(muc)):
                    de_nghi(khoa, muc, f"Khớp tên thư mục {muc.name}.")
        if sau >= do_sau or so_muc <= 0 or not con_thieu:
            continue
        try:
            with os.scandir(muc) as ds:
                for con in islice(ds, so_muc):
                    kiem_gio()
                    so_muc -= 1
                    if con.name.startswith("."):
                        continue
                    try:
                        thong_tin = con.stat(follow_symlinks=False)
                    except OSError:
                        thong_tin = None
                    if (thong_tin is not None and stat.S_ISDIR(thong_tin.st_mode)
                            and not _la_lien_ket(thong_tin)):
                        tep = muc / con.name
                        if tep not in da_gap:
                            da_gap.add(tep)
                            hang.append((tep, sau + 1))
        except TimeoutError:
            raise
        except OSError:
            continue
    kiem_gio()
    return de_xuat
