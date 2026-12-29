"""Đọc giá trị lưu sẵn, công thức và liên kết ngoài trong XLSX/XLSM."""
import argparse
import json
import re
import sys
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from itertools import zip_longest
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string
from openpyxl.utils.exceptions import CellCoordinatesException, InvalidFileException
from openpyxl.worksheet.filters import CustomFilter


LOI_EXCEL = {
    "#REF!": "REF", "#DIV/0!": "DIV0", "#N/A": "NA", "#VALUE!": "VALUE",
    "#NAME?": "NAME", "#NULL!": "NULL", "#NUM!": "NUM",
}
_CHUOI_EXCEL = re.compile(r'"(?:[^"]|"")*"')
_LOI_CONG_THUC = re.compile(
    r"(?<![A-Za-z0-9_])(?:" + "|".join(
        re.escape(loi) + (r"(?![A-Za-z0-9_])" if loi == "#N/A" else "") for loi in LOI_EXCEL
    ) + r")", re.I
)
_TEN_SHEET_CO_NHAY = re.compile(r"'(?:[^']|'')+'(?=!)")
_BOOK = re.compile(r"(?<![\w.\]])\[(?:\d+|[^\[\]\r\n]+\.(?:xlsx?|xlsm|xlsb|xlam|csv|ods))\]", re.I)
_BOOK_TEN = re.compile(r"(?<![\w.\]])\[[^\[\]\r\n]+\][^!+*/^&=<>(),;\r\n\[\]]*!")
_DDE = re.compile(r"\|\s*(?:'(?:[^']|'')+'|[^'\s!+*/^&=<>(),;]+)\s*!")
_DUONG_DAN = re.compile(
    r"(?:\b[a-z]:[\\/]|\\\\|\b(?:https?|file|ftp|smb)://|"
    r"%[a-z_][a-z0-9_]*%[\\/]|^\s*(?:\.{1,2}[\\/]|~/|/[^/]))", re.I
)
_HAM_DUONG_DAN = re.compile(r"\b(?:HYPERLINK|INDIRECT)\s*\(", re.I)
_KHOA_DOC = RLock()
_O_RONG = SimpleNamespace(data_type="n", value=None)


def co_duong_dan(text):
    return bool(_DUONG_DAN.search(text))


def lien_ket_ngoai(cong_thuc):
    """Nhận dạng chỉ mục workbook, workbook theo tên và đường dẫn trong công thức."""
    if not isinstance(cong_thuc, str):
        return False
    khong_chuoi = _CHUOI_EXCEL.sub('""', cong_thuc)
    if (_BOOK.search(khong_chuoi) or _BOOK_TEN.search(khong_chuoi)
            or _DDE.search(khong_chuoi) or co_duong_dan(khong_chuoi.lstrip("= '"))):
        return True
    return bool(_HAM_DUONG_DAN.search(khong_chuoi) and any(
        _BOOK.search(t[1:-1]) or _BOOK_TEN.search(t[1:-1]) or co_duong_dan(t[1:-1])
        for t in _CHUOI_EXCEL.findall(cong_thuc)
    ))


@contextmanager
def mo_workbook(file, *, data_only):
    """Đọc workbook, dung nạp sentinel bộ lọc rỗng của một số tệp xuất Excel."""
    # Sentinel chỉ liên quan dữ liệu bộ lọc. Không ghi lại workbook từ hàm này.
    with _KHOA_DOC:
        bo_loc = CustomFilter.operator
        gia_tri_cu = bo_loc.values
        bo_loc.values = gia_tri_cu | {"**none**"}
        try:
            wb = load_workbook(file, read_only=True, data_only=data_only, keep_links=False)
            try:
                yield wb
            finally:
                wb.close()
        finally:
            bo_loc.values = gia_tri_cu


@dataclass(frozen=True)
class OExcel:
    sheet: str
    o: str
    gia_tri: object
    cong_thuc: str | None
    loi: tuple[str, ...]
    lien_ket_ngoai: bool

    @property
    def id(self):
        return f"{self.sheet}!{self.o}"


def _phan_tich(sheet, o_cache, o_cong_thuc, dia_chi=None):
    gia_tri = o_cache.value
    ct = None
    if o_cong_thuc.data_type == "f":
        raw = o_cong_thuc.value
        ct = raw if isinstance(raw, str) else getattr(raw, "text", None)
        if ct is None:
            ct = f"<{type(raw).__name__}>"
    loi = []
    if o_cache.data_type == "e" and gia_tri in LOI_EXCEL:
        loi.append(LOI_EXCEL[gia_tri])
    if ct:
        cu_phap = _TEN_SHEET_CO_NHAY.sub("", _CHUOI_EXCEL.sub("", ct))
        loi.extend(LOI_EXCEL[m.upper()] for m in _LOI_CONG_THUC.findall(cu_phap))
    dia_chi = getattr(o_cong_thuc, "coordinate", dia_chi)
    return OExcel(sheet, dia_chi, gia_tri, ct, tuple(dict.fromkeys(loi)), lien_ket_ngoai(ct))


def doc_o(file, sheet, o):
    """Trả giá trị cache, công thức gốc nếu có, mã lỗi và cờ liên kết ngoài."""
    cot, hang = coordinate_from_string(o.strip().upper())
    o = f"{cot}{hang}"
    with mo_workbook(file, data_only=True) as gia_tri, mo_workbook(file, data_only=False) as cong_thuc:
        return _phan_tich(sheet, gia_tri[sheet][o], cong_thuc[sheet][o], o)


def quet(file, sheet=None):
    """Thống kê và liệt kê ô lỗi, công thức ngoài cho từng sheet."""
    ket_qua = {}
    with mo_workbook(file, data_only=True) as gia_tri, mo_workbook(file, data_only=False) as cong_thuc:
        for ten in cong_thuc.sheetnames if sheet is None else (sheet,):
            ct_ws, v_ws = cong_thuc[ten], gia_tri[ten]
            if not hasattr(ct_ws, "iter_rows"):
                ket_qua[ten] = {"so_cong_thuc": 0, "loi": [], "lien_ket_ngoai": []}
                continue
            # Một số tệp khai báo dimension nhỏ hơn vùng thực tế.
            ct_ws.reset_dimensions()
            v_ws.reset_dimensions()
            ket_qua[ten] = ds = {"so_cong_thuc": 0, "loi": [], "lien_ket_ngoai": []}
            for ct_hang, v_hang in zip_longest(ct_ws.iter_rows(), v_ws.iter_rows(), fillvalue=()):
                for f, v in zip_longest(ct_hang, v_hang, fillvalue=_O_RONG):
                    if f.data_type != "f" and v.data_type != "e":
                        continue
                    dia_chi = getattr(f, "coordinate", None) or getattr(v, "coordinate", None)
                    kq = _phan_tich(ten, v, f, dia_chi)
                    if f.data_type == "f":
                        ds["so_cong_thuc"] += 1
                    if kq.loi:
                        ds["loi"].append({"id": kq.id, **asdict(kq)})
                    if kq.lien_ket_ngoai:
                        ds["lien_ket_ngoai"].append({"id": kq.id, "cong_thuc": kq.cong_thuc})
    return ket_qua


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tep", type=Path)
    parser.add_argument("--sheet")
    parser.add_argument("--o", help="Đọc riêng một ô, cần --sheet")
    parser.add_argument("--ra", type=Path, help="Ghi JSON vào tệp mới")
    args = parser.parse_args(argv)
    if args.o and args.sheet is None:
        parser.error("--o cần --sheet")
    try:
        if args.o:
            o = doc_o(args.tep, args.sheet, args.o)
            ket_qua = {"id": o.id, **asdict(o)}
        else:
            ket_qua = quet(args.tep, args.sheet)
        text = json.dumps(ket_qua, indent=2, ensure_ascii=False, default=str)
        if args.ra:
            with args.ra.open("x", encoding="utf-8") as stream:
                stream.write(text + "\n")
            if not args.o:
                for ten, ds in ket_qua.items():
                    print(f"{ten} | {ds['so_cong_thuc']} công thức | {len(ds['loi'])} ô lỗi | {len(ds['lien_ket_ngoai'])} liên kết")
        else:
            print(text)
    except (BadZipFile, CellCoordinatesException, InvalidFileException, KeyError, OSError, ValueError) as exc:
        print(f"Lỗi đọc Excel | {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
