"""Đưa mọi đời tệp Excel/Word về gói OOXML mà các bộ đọc và bộ điền mẫu đang dùng.

Không bao giờ chạy macro: gói OOXML chỉ được đọc như tệp zip; định dạng cũ mở bằng Excel/Word
ở tiến trình riêng, tắt macro, chỉ đọc (xem _com_office.py).
"""

from __future__ import annotations

import datetime as dt
import io
import struct
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from ._an_toan import LoiKhoMau, kiem_tra_goi_zip_an_toan

DUOI_BANG_TINH = (".xlsx", ".xlsm", ".xls", ".xlsb", ".xltx", ".xltm")
DUOI_VAN_BAN = (".docx", ".docm", ".dotx", ".dotm", ".doc", ".rtf", ".odt")
# Định dạng là gói zip, phải qua kiểm giải nén trước khi mở.
DUOI_GOI_ZIP = (".xlsx", ".xlsm", ".xlsb", ".xltx", ".xltm", ".docx", ".docm", ".dotx", ".dotm", ".odt")

_HAN_COM = 45
_TOI_DA_DONG = 100_000
_TOI_DA_O = 2_000_000
_TOI_DA_COT = 16_384
_CHUA_TINH_XLS = object()

# Mẫu *template* được lưu thành tệp thường: đổi đuôi và kiểu phần chính.
_TU_TEMPLATE = {
    ".xltx": (".xlsx", b"spreadsheetml.template.main+xml", b"spreadsheetml.sheet.main+xml"),
    ".xltm": (".xlsm", b"ms-excel.template.macroEnabled.main+xml", b"ms-excel.sheet.macroEnabled.main+xml"),
    ".dotx": (".docx", b"wordprocessingml.template.main+xml", b"wordprocessingml.document.main+xml"),
    ".dotm": (".docm", b"ms-word.template.macroEnabledTemplate.main+xml",
              b"ms-word.document.macroEnabled.main+xml"),
}


def _loi_can_luu_lai(duoi: str) -> LoiKhoMau:
    ung_dung, dich = ("Excel", ".xlsx") if duoi in DUOI_BANG_TINH else ("Word", ".docx")
    return LoiKhoMau(f"Không đọc được tệp {duoi} trên máy này. Hãy mở bằng {ung_dung} và lưu thành {dich}.")


def _chuyen_bang_office(nguon: Path, dich: Path) -> bool:
    """Chuyển bằng Excel/Word. Trả False khi máy không có Office hoặc Office không mở được."""
    if sys.platform != "win32":
        return False
    loai = "excel" if nguon.suffix.lower() in DUOI_BANG_TINH else "word"
    lenh = [sys.executable, "-I", "-B", str(Path(__file__).with_name("_com_office.py")),
            loai, str(nguon.resolve()), str(dich)]
    try:
        kq = subprocess.run(lenh, stdin=subprocess.DEVNULL, capture_output=True, timeout=_HAN_COM,
                            creationflags=subprocess.CREATE_NO_WINDOW, check=False)
        return kq.returncode == 0 and dich.is_file()
    except subprocess.TimeoutExpired:
        return False


def _o_xls(o, datemode):
    import xlrd

    if o.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) or (o.ctype == xlrd.XL_CELL_TEXT and not o.value):
        return None
    if o.ctype == xlrd.XL_CELL_DATE:
        gia_tri = xlrd.xldate_as_datetime(o.value, datemode)
        return gia_tri.time() if o.value < 1 else gia_tri
    if o.ctype == xlrd.XL_CELL_BOOLEAN:
        return bool(o.value)
    if o.ctype == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(o.value, "#N/A")
    return o.value


def _o_chua_tinh_xls(book, chi_so, sheet):
    """xlrd chỉ giữ giá trị ô, nên đọc thêm dấu chờ tính trong bản ghi BIFF."""
    from xlrd.biffh import XL_EOF, XL_FORMULA_OPCODES, XL_UNCALCED

    if book.mem is None:  # xlrd đã giải phóng stream của BIFF đời cũ.
        return
    vi_tri = book._sh_abs_posn[chi_so]
    cho_tinh = False
    while vi_tri + 4 <= book.base + book.stream_len:
        ma, do_dai = struct.unpack_from("<HH", book.mem, vi_tri)
        vi_tri += 4
        if ma == XL_EOF:
            break
        if ma in XL_FORMULA_OPCODES and do_dai >= 14:
            dong, cot = struct.unpack_from("<HH", book.mem, vi_tri)
            gia_tri = sheet.cell_value(dong, cot)
            if gia_tri == "" or (cho_tinh and gia_tri == 0):
                yield dong, cot
        cho_tinh = ma == XL_UNCALCED
        vi_tri += do_dai


def _cac_sheet_xls(nguon: Path, kiem_cache_cong_thuc: bool):
    import xlrd

    with xlrd.open_workbook(str(nguon), on_demand=True, ragged_rows=True) as book:
        for chi_so, ten in enumerate(book.sheet_names()):
            sheet = book.sheet_by_index(chi_so)
            chua_tinh = set(_o_chua_tinh_xls(book, chi_so, sheet)) if kiem_cache_cong_thuc else ()
            yield ten, (
                [_CHUA_TINH_XLS if (i, j) in chua_tinh else _o_xls(o, book.datemode)
                 for j, o in enumerate(sheet.row(i))]
                for i in range(sheet.nrows)
            )


def _cac_sheet_xlsb(nguon: Path):
    """Chỉ dùng khi không có Excel: pyxlsb không phân biệt được ô ngày với ô số."""
    from pyxlsb import open_workbook

    with open_workbook(str(nguon)) as book:
        for ten in book.sheets:
            with book.get_sheet(ten) as sheet:
                yield ten, _dong_xlsb(sheet)


def _dong_xlsb(sheet):
    tiep = 0
    for dong in sheet.rows(sparse=True):
        if not dong:
            continue
        so = dong[0].r
        if so >= _TOI_DA_DONG:
            raise LoiKhoMau(f"Sheet vượt giới hạn {_TOI_DA_DONG} dòng.")
        for _ in range(tiep, so):
            yield []
        tiep = so + 1
        so_cot = max(o.c for o in dong) + 1
        if so_cot > _TOI_DA_COT:
            raise LoiKhoMau(f"Sheet vượt giới hạn {_TOI_DA_COT} cột.")
        gia_tri = [None] * so_cot
        for o in dong:
            if o.v != "":
                gia_tri[o.c] = o.v
        yield gia_tri


def _ghi_gia_tri(cac_sheet, dich: Path) -> None:
    """Ghi giá trị (đúng sheet, đúng ô) ra .xlsx để dùng chung bộ đọc openpyxl."""
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    wb = Workbook()
    wb.remove(wb.active)
    so_o = 0
    for ten, cac_dong in cac_sheet:
        ws = wb.create_sheet(ten)
        for i, dong in enumerate(cac_dong, 1):
            if i > _TOI_DA_DONG:
                raise LoiKhoMau(f"Sheet {ten} vượt giới hạn {_TOI_DA_DONG} dòng.")
            for j, gia_tri in enumerate(dong, 1):
                if gia_tri is None:
                    continue
                so_o += 1
                if so_o > _TOI_DA_O:
                    raise LoiKhoMau("Bảng tính có quá nhiều ô dữ liệu.")
                if gia_tri is _CHUA_TINH_XLS:
                    o = ws.cell(i, j, "#GETTING_DATA")
                    o.data_type = "e"
                elif isinstance(gia_tri, str):
                    o = ws.cell(i, j, ILLEGAL_CHARACTERS_RE.sub("", gia_tri))
                    if o.data_type == "f":
                        o.data_type = "s"
                else:
                    o = ws.cell(i, j, gia_tri)
                    if isinstance(gia_tri, dt.datetime):
                        o.number_format = "yyyy-mm-dd hh:mm:ss"
    wb.save(dich)


def _chuyen(nguon: Path, dich: Path, *, kiem_cache_cong_thuc: bool = False) -> None:
    duoi = nguon.suffix.lower()
    try:
        if duoi in DUOI_GOI_ZIP:
            kiem_tra_goi_zip_an_toan(nguon)
        if duoi == ".xls":
            _ghi_gia_tri(_cac_sheet_xls(nguon, kiem_cache_cong_thuc), dich)
            return
        if _chuyen_bang_office(nguon, dich):
            return
        if duoi == ".xlsb":
            _ghi_gia_tri(_cac_sheet_xlsb(nguon), dich)
            return
    except LoiKhoMau:
        raise
    except Exception as exc:
        raise _loi_can_luu_lai(duoi) from exc
    raise _loi_can_luu_lai(duoi)


@contextmanager
def mo_de_doc(tep: str | Path, *, kiem_cache_cong_thuc: bool = False):
    """Trả đường dẫn đọc được bằng bộ đọc OOXML: giữ nguyên hoặc là bản chuyển tạm (.xls/.doc...)."""
    tep = Path(tep)
    duoi = tep.suffix.lower()
    if duoi not in (".xls", ".xlsb", ".doc", ".rtf", ".odt"):
        yield tep
        return
    with tempfile.TemporaryDirectory(prefix="chuyen-", ignore_cleanup_errors=True) as tam:
        dich = Path(tam) / ("ban_doc" + (".xlsx" if duoi in DUOI_BANG_TINH else ".docx"))
        _chuyen(tep, dich, kiem_cache_cong_thuc=kiem_cache_cong_thuc)
        yield dich


def chuan_hoa_mau(du_lieu: bytes, duoi: str) -> tuple[bytes, str]:
    """Đưa tệp mẫu về .docx/.docm/.xlsx/.xlsm; mẫu cũ cần Excel/Word để giữ định dạng."""
    if duoi in (".docx", ".docm", ".xlsx", ".xlsm"):
        return du_lieu, duoi
    if duoi in _TU_TEMPLATE:
        moi_duoi, cu, moi = _TU_TEMPLATE[duoi]
        try:
            kiem_tra_goi_zip_an_toan(io.BytesIO(du_lieu))
            ra = io.BytesIO()
            with ZipFile(io.BytesIO(du_lieu)) as goi, ZipFile(ra, "w", ZIP_DEFLATED) as goi_moi:
                for info in goi.infolist():
                    phan = goi.read(info)
                    if info.filename == "[Content_Types].xml":
                        phan = phan.replace(cu, moi)
                    goi_moi.writestr(info, phan)
        except (BadZipFile, ValueError, OSError) as exc:
            raise LoiKhoMau("Tệp mẫu không phải gói Office hợp lệ.") from exc
        return ra.getvalue(), moi_duoi
    moi_duoi = ".xlsx" if duoi in DUOI_BANG_TINH else ".docx"
    with tempfile.TemporaryDirectory(prefix="chuyen-", ignore_cleanup_errors=True) as tam:
        nguon = Path(tam) / ("mau" + duoi)
        nguon.write_bytes(du_lieu)
        dich = Path(tam) / ("ban_chuyen" + moi_duoi)
        # Mẫu .xls/.xlsb phải giữ định dạng nên chỉ dùng Excel, không dựng lại từ giá trị.
        try:
            if duoi in DUOI_GOI_ZIP:
                kiem_tra_goi_zip_an_toan(nguon)
            thanh_cong = _chuyen_bang_office(nguon, dich)
        except Exception as exc:
            raise _loi_can_luu_lai(duoi) from exc
        if not thanh_cong:
            raise _loi_can_luu_lai(duoi)
        return dich.read_bytes(), moi_duoi
