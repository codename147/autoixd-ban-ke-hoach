"""Đọc nguồn dữ liệu đa định dạng (.xlsx, .csv, .md, .txt, .docx, Sổ tin công trường, ghi chú)."""

from __future__ import annotations

import csv
import io
import math
import re
import unicodedata
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from ._an_toan import (
    TOI_DA_GIAI_NEN_ZIP,
    doc_phan_zip_an_toan,
    kiem_tra_goi_zip_an_toan,
    kiem_tra_xml_an_toan,
)
from .chuyen_dinh_dang import DUOI_BANG_TINH, DUOI_VAN_BAN, mo_de_doc

DUOI_NGUON_HO_TRO: tuple[str, ...] = DUOI_BANG_TINH + DUOI_VAN_BAN + (".csv", ".md", ".txt")

_RE_CAP_HAI_CHAM = re.compile(
    r"^(?:[-*+]\s+)?(?:\*\*|__)?([^:\r\n|]{1,100}?)(?:\*\*|__)?\s*:\s*(.+)$"
)
_RE_GACH_BANG_MD = re.compile(r"^\|?[\s:|-]+\|?$")
_RE_NGAY = re.compile(r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})$")
_RE_STT = re.compile(r"^\d+\.?$")
_TIEU_DE_KHOA_BO_QUA = {
    "khoa", "key", "truong", "field", "muc", "hang_muc", "chi_tieu", "thong_tin", "ten",
}
_TIEU_DE_GIA_TRI_BO_QUA = {
    "gia_tri", "value", "noi_dung", "ket_qua", "du_lieu", "chi_tiet",
}
_TEN_COT_STT = {"stt", "tt", "no", "so_tt"}
_TEN_COT_KHOA_BANG = {"hang_muc", "chi_tieu", "muc", "ten", "cong_viec", "noi_dung", "khoa", "truong"}
_TEN_COT_GIA_TRI_BANG = {"gia_tri", "khoi_luong", "ket_qua", "so_luong", "gia_tri_thuc_hien", "thuc_hien"}
_TEN_COT_DON_VI = {"dvt", "don_vi", "don_vi_tinh"}
_NHAN_COT = _TEN_COT_STT | _TEN_COT_DON_VI | _TEN_COT_KHOA_BANG | _TEN_COT_GIA_TRI_BANG
_DON_VI = re.compile(r"(?:%|m[²³23]?|[ckm]m[²³23]?|kg|g|tấn|tạ|lít|l|đ|đồng|vnđ|vnd|usd)", re.I)
# Ô "giá trị" mở đầu như một nhãn (không có chữ số) thì có thể là hàng tiêu đề, không phải giá trị.
_RE_GIONG_NHAN = re.compile(
    r"(?:ten|ngay|ma|chu_dau_tu|dia_diem|khoi_luong|don_vi|nha_thau|hang_muc|goi_thau)(?:_|$)"
)
_LOI_CONG_THUC_EXCEL = frozenset({
    "#DIV/0!", "#N/A", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#NULL!", "#SPILL!", "#CALC!",
})
_PLACEHOLDER_SDT = {
    "click or tap here to enter text.",
    "click here to enter text.",
    "nhập văn bản vào đây.",
}

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_TAG_P = f"{{{_W_NS}}}p"
_TAG_T = f"{{{_W_NS}}}t"
_TAG_TBL = f"{{{_W_NS}}}tbl"
_TAG_TR = f"{{{_W_NS}}}tr"
_TAG_TC = f"{{{_W_NS}}}tc"
_TAG_SDT = f"{{{_W_NS}}}sdt"
_TAG_SDT_PR = f"{{{_W_NS}}}sdtPr"
_TAG_SDT_CONTENT = f"{{{_W_NS}}}sdtContent"
_TAG_ALIAS = f"{{{_W_NS}}}alias"
_TAG_TAG = f"{{{_W_NS}}}tag"
_TAG_TXBX_CONTENT = f"{{{_W_NS}}}txbxContent"
_ATTR_VAL = f"{{{_W_NS}}}val"


class _BangBoMn(dict):
    """Bảng str.translate bỏ ký tự dấu (Mn); tra mỗi ký tự một lần rồi nhớ, nhanh hơn duyệt từng ký tự."""

    def __missing__(self, ma: int):
        self[ma] = gt = None if unicodedata.category(chr(ma)) == "Mn" else ma
        return gt


_BO_MN = _BangBoMn()


def bo_dau(chuoi: str) -> str:
    """Chuyển chuỗi tiếng Việt về chữ thường không dấu, gom khoảng trắng."""
    if not chuoi:
        return ""
    chuan = chuoi.replace("đ", "d").replace("Đ", "D")
    khong_dau = unicodedata.normalize("NFD", chuan).translate(_BO_MN)
    return re.sub(r"\s+", " ", khong_dau).strip().lower()


def chuan_hoa_khoa(chuoi: str) -> str:
    """Chuẩn hóa tên khóa về dạng chữ thường không dấu nối bằng gạch dưới."""
    kd = bo_dau(chuoi)
    return re.sub(r"[^a-z0-9]+", "_", kd).strip("_")


def _dinh_dang_gia_tri(val: object) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        if val.hour == 0 and val.minute == 0 and val.second == 0:
            return val.strftime("%Y-%m-%d")
        return val.strftime("%Y-%m-%d %H:%M")
    if isinstance(val, date):
        return val.isoformat()
    if isinstance(val, bool):
        return "Có" if val else "Không"
    if isinstance(val, float):
        if not math.isfinite(val):
            return ""
        if val.is_integer():
            return str(int(val))
        chuoi_so = format(Decimal(str(val)), "f")
        if "." in chuoi_so:
            chuoi_so = chuoi_so.rstrip("0").rstrip(".")
        return chuoi_so
    chuoi = str(val).strip()
    if chuoi.upper() in _LOI_CONG_THUC_EXCEL:
        return ""
    return chuoi


def _la_tieu_de_bang_hai_cot(khoa: str, gia_tri: str) -> bool:
    return (
        chuan_hoa_khoa(khoa) in _TIEU_DE_KHOA_BO_QUA
        and chuan_hoa_khoa(gia_tri) in _TIEU_DE_GIA_TRI_BO_QUA
    )


def _la_khoa_hop_le(khoa: str) -> bool:
    s = khoa.strip()
    if not s or len(s) > 120:
        return False
    # Không nhận chuỗi toàn số làm tên khóa
    if re.fullmatch(r"[\d.,+\-\s/%]+", s):
        return False
    return bool(chuan_hoa_khoa(s))


class _CapNguon(dict[str, str]):
    def __init__(self):
        super().__init__()
        self.vi_tri_theo_gia_tri: dict[str, dict[str, str]] = {}


def _them_cap(cac_cap: dict[str, str], khoa_tho: str, gia_tri_tho: str, *, vi_tri: str = "",
              chac_chan: bool = True) -> str | None:
    khoa = re.sub(r"\s+", " ", khoa_tho).strip(" :-\t")
    gia_tri = gia_tri_tho.strip()
    if not _la_khoa_hop_le(khoa) or not gia_tri:
        return None
    if _la_tieu_de_bang_hai_cot(khoa, gia_tri):
        return None
    if isinstance(cac_cap, _CapNguon) and chac_chan:
        cac_cap.vi_tri_theo_gia_tri.setdefault(khoa, {}).setdefault(gia_tri, vi_tri)
    if khoa not in cac_cap:
        cac_cap[khoa] = gia_tri
        return khoa
    return None


def _trich_cap_tu_dong_van_ban(dong: str, cac_cap: dict[str, str], *, vi_tri: str = "") -> None:
    s = dong.strip()
    if not s or s.startswith("#") or _RE_GACH_BANG_MD.match(s):
        return

    # Bảng Markdown 2 cột: | Khóa | Giá trị |
    if s.startswith("|") and s.endswith("|"):
        cac_o = [o.strip().strip("*`_ ") for o in s[1:-1].split("|")]
        if len(cac_o) == 2 and cac_o[0] and cac_o[1]:
            _them_cap(cac_cap, cac_o[0], cac_o[1], vi_tri=vi_tri)
            return

    m = _RE_CAP_HAI_CHAM.match(s)
    if m:
        khoa, gia_tri = m.group(1), m.group(2)
        # Tránh bắt nhầm đường dẫn http:// hoặc giờ 08:30
        if not khoa.lower().endswith(("http", "https")) and not re.fullmatch(r"\d{1,2}", khoa.strip()):
            _them_cap(cac_cap, khoa, gia_tri, vi_tri=vi_tri)


def _la_hang_tieu_de_ngang(hang: list[str]) -> bool:
    khong_rong = [x.strip() for x in hang if x and x.strip()]
    if len(khong_rong) < 2:
        return False
    if len(khong_rong) == 2 and _la_tieu_de_bang_hai_cot(khong_rong[0], khong_rong[1]):
        return False
    return all(_la_khoa_hop_le(o) and not _RE_NGAY.match(o) for o in khong_rong)


def _giong_nhan(o: str) -> bool:
    return not any(c.isdigit() for c in o) and bool(_RE_GIONG_NHAN.match(chuan_hoa_khoa(o)))


def _trich_cap_tu_bang(
    cac_hang: list[list[str]], cac_cap: dict[str, str],
    vi_tri: Callable[[int, int], str] | None = None,
    so_hang: list[int] | None = None,
) -> None:
    """Trích cặp khóa-giá trị từ bảng 2 cột, bảng có cột STT, và bảng ngang (> 2 dòng)."""
    def them(khoa, hang, cot, *, chac_chan=True):
        gia_tri = cac_hang[hang][cot]
        khoa_chuan, gt_chuan = chuan_hoa_khoa(khoa), chuan_hoa_khoa(gia_tri)
        if khoa_chuan in _TEN_COT_STT or gt_chuan in _NHAN_COT:
            chac_chan = False
        if _DON_VI.fullmatch(gia_tri) and khoa_chuan not in _TEN_COT_DON_VI:
            chac_chan = False
        _them_cap(cac_cap, khoa, gia_tri, vi_tri=vi_tri(hang, cot) if vi_tri else "", chac_chan=chac_chan)

    hang_nhieu = [i for i, h in enumerate(cac_hang) if sum(1 for x in h if x) >= 2]
    idx_hd = (
        next(
            (
                i for i, h in enumerate(hang_nhieu[:-1])
                if sum(1 for x in cac_hang[h] if x) >= 3 and _la_hang_tieu_de_ngang(cac_hang[h])
            ),
            None,
        )
        if len(hang_nhieu) >= 2
        else None
    )

    da_co_cot_gt_theo_header = False
    if idx_hd is not None:
        header = cac_hang[hang_nhieu[idx_hd]]
        du_lieu = hang_nhieu[idx_hd + 1 :]
        if du_lieu:
            chuan_header = [chuan_hoa_khoa(x) if x else "" for x in header]
            col_khoa = next((i for i, h in enumerate(chuan_header) if h in _TEN_COT_KHOA_BANG), None)
            cot_gia_tri = [i for i, h in enumerate(chuan_header) if i != col_khoa and h in _TEN_COT_GIA_TRI_BANG]
            if col_khoa is not None and cot_gia_tri:
                col_gt = cot_gia_tri[0]
                da_co_cot_gt_theo_header = True
                truoc = hang_nhieu[idx_hd]
                for i in du_lieu:
                    r = cac_hang[i]
                    # Hết bảng: cách dòng trống, hoặc gặp hàng toàn chữ như một tiêu đề mới.
                    if (so_hang and so_hang[i] - so_hang[truoc] > i - truoc) or (
                        sum(1 for x in r if x) >= 3 and _la_hang_tieu_de_ngang(r)
                    ):
                        break
                    truoc = i
                    if col_khoa < len(r) and col_gt < len(r) and r[col_khoa] and r[col_gt]:
                        them(r[col_khoa], i, col_gt, chac_chan=len(cot_gia_tri) == 1)

    dau = [x for x in cac_hang[hang_nhieu[0]] if x] if hang_nhieu else []
    co_the_la_bang_ngang = len(dau) == 2 and (
        _giong_nhan(dau[1])
        or (len(hang_nhieu) == 2 and _la_hang_tieu_de_ngang(cac_hang[hang_nhieu[0]]))
    )
    for i, o_sach in enumerate(cac_hang):
        khong_rong = [cot for cot, x in enumerate(o_sach) if x]
        if len(khong_rong) == 2:
            la_hang_bang = idx_hd is not None and i >= hang_nhieu[idx_hd]
            chac = not (la_hang_bang or co_the_la_bang_ngang or _giong_nhan(o_sach[khong_rong[1]]))
            them(o_sach[khong_rong[0]], i, khong_rong[1], chac_chan=chac)
        elif not da_co_cot_gt_theo_header and len(khong_rong) >= 3 and _RE_STT.match(o_sach[khong_rong[0]]):
            them(o_sach[khong_rong[1]], i, khong_rong[2], chac_chan=False)

    if len(hang_nhieu) < 2 or da_co_cot_gt_theo_header:
        return

    if len(hang_nhieu) == 2 and _la_hang_tieu_de_ngang(cac_hang[hang_nhieu[0]]):
        header, hang_gt = hang_nhieu
        co_nhieu_cot = sum(bool(o) for o in cac_hang[header]) >= 3
        for cot, (k, v) in enumerate(zip(cac_hang[header], cac_hang[hang_gt])):
            if k and v:
                them(k, hang_gt, cot, chac_chan=co_nhieu_cot and header + 2 == len(cac_hang))
        return

    if idx_hd is None:
        return

    header = cac_hang[hang_nhieu[idx_hd]]
    du_lieu = hang_nhieu[idx_hd + 1 :]
    if len(du_lieu) == 1:
        chac = hang_nhieu[idx_hd] + 2 == len(cac_hang)
        for cot, (k, v) in enumerate(zip(header, cac_hang[du_lieu[0]])):
            if k and v:
                them(k, du_lieu[0], cot, chac_chan=chac)
        return

    # Bảng ngang có nhiều dòng dữ liệu: lấy các cột mang giá trị đồng nhất duy nhất
    for col_idx, k in enumerate(header):
        if not k or not _la_khoa_hop_le(k):
            continue
        hang_co_gia_tri = [i for i in du_lieu if col_idx < len(cac_hang[i]) and cac_hang[i][col_idx]]
        if hang_co_gia_tri and len({cac_hang[i][col_idx] for i in hang_co_gia_tri}) == 1:
            them(k, hang_co_gia_tri[0], col_idx, chac_chan=False)


def _doc_xlsx(tep: Path) -> tuple[dict[str, str], str, list[str]]:
    cac_cap = _CapNguon()
    dong_vb: list[str] = []
    canh_bao: list[str] = []

    import openpyxl  # nạp trễ: openpyxl ~1 s, chỉ cần khi đọc bảng tính
    from openpyxl.utils import get_column_letter

    kiem_tra_goi_zip_an_toan(tep, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
    wb = openpyxl.load_workbook(tep, data_only=True, read_only=True)
    try:
        for ws in wb.worksheets:
            ten_sheet = ws.title
            if hasattr(ws, "reset_dimensions"):
                ws.reset_dimensions()
            cac_hang: list[list[str]] = []
            so_hang: list[int] = []
            for so, hang in enumerate(ws.iter_rows(values_only=True), 1):
                o_sach = [_dinh_dang_gia_tri(v) for v in hang]
                if any(o_sach):
                    cac_hang.append(o_sach)
                    so_hang.append(so)

            if not cac_hang:
                continue
            dong_vb.append(f"[{ten_sheet}]")
            for o_sach in cac_hang:
                khong_rong = [x for x in o_sach if x]
                dong_vb.append(" | ".join(khong_rong))

            def vi_tri(hang, cot):
                return f"sheet {ten_sheet}, ô {get_column_letter(cot + 1)}{so_hang[hang]}"

            _trich_cap_tu_bang(cac_hang, cac_cap, vi_tri, so_hang)
    finally:
        wb.close()

    return cac_cap, "\n".join(dong_vb), canh_bao


def _doc_van_ban_tho(tep: Path) -> str:
    du_lieu = tep.read_bytes()
    for ma_hoa in ("utf-8-sig", "utf-8", "utf-16"):
        try:
            return du_lieu.decode(ma_hoa)
        except UnicodeDecodeError:
            continue
    return du_lieu.decode("utf-8", errors="replace")


def _chon_dau_phan_cach_csv(noi_dung: str) -> str:
    cac_dong = [d for d in noi_dung.splitlines() if d.strip()][:5]
    if not cac_dong:
        return ","
    mau = "\n".join(cac_dong)
    try:
        dialect = csv.Sniffer().sniff(mau, delimiters=";,\t")
        if dialect.delimiter in (";", ",", "\t"):
            return dialect.delimiter
    except csv.Error:
        pass

    # Dự phòng: đếm dấu ';' và ',' nằm ngoài ngoặc kép
    dem_cham_phay = 0
    dem_phay = 0
    trong_ngoac = False
    for ch in mau:
        if ch == '"':
            trong_ngoac = not trong_ngoac
        elif not trong_ngoac:
            if ch == ";":
                dem_cham_phay += 1
            elif ch == ",":
                dem_phay += 1
    return ";" if dem_cham_phay > dem_phay else ","


def _doc_csv(tep: Path) -> tuple[dict[str, str], str, list[str]]:
    cac_cap = _CapNguon()
    dong_vb: list[str] = []
    canh_bao: list[str] = []

    noi_dung = _doc_van_ban_tho(tep)
    dau_phan_cach = _chon_dau_phan_cach_csv(noi_dung)

    cac_hang: list[list[str]] = []
    cac_dong: list[int] = []
    reader = csv.reader(io.StringIO(noi_dung), delimiter=dau_phan_cach)
    dong_bat_dau = 1
    for hang in reader:
        o_sach = [o.strip() for o in hang]
        if any(o_sach):
            cac_hang.append(o_sach)
            cac_dong.append(dong_bat_dau)
        dong_bat_dau = reader.line_num + 1

    for o_sach in cac_hang:
        khong_rong = [x for x in o_sach if x]
        dong_vb.append(" | ".join(khong_rong))

    _trich_cap_tu_bang(cac_hang, cac_cap, lambda hang, cot: f"dòng {cac_dong[hang]}, cột {cot + 1}",
                       cac_dong)

    return cac_cap, "\n".join(dong_vb), canh_bao


def _doc_md_txt(tep: Path) -> tuple[dict[str, str], str, list[str]]:
    cac_cap = _CapNguon()
    noi_dung = _doc_van_ban_tho(tep)
    bang_md: list[list[str]] = []
    dong_bang: list[int] = []

    def _xa_bang_md() -> None:
        if bang_md:
            _trich_cap_tu_bang(bang_md, cac_cap, lambda hang, cot: f"dòng {dong_bang[hang]}, cột {cot + 1}")
            bang_md.clear()
            dong_bang.clear()

    for so, dong in enumerate(noi_dung.splitlines(), 1):
        s = dong.strip()
        if s.startswith("|") and s.endswith("|"):
            if _RE_GACH_BANG_MD.match(s):
                continue
            cac_o = [o.strip().strip("*`_ ") for o in s[1:-1].split("|")]
            if any(cac_o):
                bang_md.append(cac_o)
                dong_bang.append(so)
            continue
        _xa_bang_md()
        _trich_cap_tu_dong_van_ban(dong, cac_cap, vi_tri=f"dòng {so}")
    _xa_bang_md()
    return cac_cap, noi_dung.strip(), []


def _thu_thap_text_doan(node: ET.Element, out: list[str]) -> None:
    for child in node:
        if child.tag in (_TAG_TXBX_CONTENT, _TAG_P):
            continue
        if child.tag == _TAG_T:
            if child.text:
                out.append(child.text)
        else:
            _thu_thap_text_doan(child, out)


def _text_doan_docx(doan: ET.Element) -> str:
    out: list[str] = []
    _thu_thap_text_doan(doan, out)
    return "".join(out).strip()


def _ten_sdt(sdt_elem: ET.Element) -> str:
    sdt_pr = sdt_elem.find(_TAG_SDT_PR)
    if sdt_pr is None:
        return ""
    for tag_ten in (_TAG_ALIAS, _TAG_TAG):
        el = sdt_pr.find(tag_ten)
        if el is not None:
            val = (el.get(_ATTR_VAL) or el.get("val") or "").strip()
            if val:
                return val
    return ""


def _doc_bang_docx(tbl: ET.Element, dong_vb: list[str], cac_cap: dict[str, str], vi_tri: str) -> None:
    cac_hang_bang: list[list[str]] = []
    so_hang: list[int] = []
    for so, hang in enumerate(tbl.findall(_TAG_TR), 1):
        cac_o: list[str] = []
        for o in hang.findall(_TAG_TC):
            doan_o: list[str] = []
            for p in o.iter(_TAG_P):
                vb_p = _text_doan_docx(p)
                if vb_p:
                    doan_o.append(vb_p)
            if not doan_o:
                vb_tho = "".join(t.text or "" for t in o.iter(_TAG_T)).strip()
                if vb_tho:
                    doan_o.append(vb_tho)
            vb_o = " ".join(doan_o).strip()
            cac_o.append(vb_o)
        khong_rong = [x for x in cac_o if x]
        if not khong_rong:
            continue
        dong_vb.append(" | ".join(khong_rong))
        cac_hang_bang.append(cac_o)
        so_hang.append(so)
    _trich_cap_tu_bang(cac_hang_bang, cac_cap, lambda hang, cot: f"{vi_tri}, hàng {so_hang[hang]}, cột {cot + 1}",
                       so_hang)


def _duyet_khoi_docx(node: ET.Element, dong_vb: list[str], cac_cap: dict[str, str], vi_tri: str = "") -> None:
    for so, con in enumerate(node, 1):
        vi_tri_con = f"{vi_tri} mục {so}".strip()
        if con.tag == _TAG_P:
            vb = _text_doan_docx(con)
            if vb:
                dong_vb.append(vb)
                _trich_cap_tu_dong_van_ban(vb, cac_cap, vi_tri=vi_tri_con)
            for i, txbx in enumerate(con.iter(_TAG_TXBX_CONTENT), 1):
                _duyet_khoi_docx(txbx, dong_vb, cac_cap, f"{vi_tri_con}, hộp văn bản {i},")
        elif con.tag == _TAG_TBL:
            _doc_bang_docx(con, dong_vb, cac_cap, f"bảng ở {vi_tri_con}")
        elif con.tag == _TAG_SDT:
            noi_dung_sdt = con.find(_TAG_SDT_CONTENT)
            muc_duyet = noi_dung_sdt if noi_dung_sdt is not None else con
            truoc = len(dong_vb)
            _duyet_khoi_docx(muc_duyet, dong_vb, cac_cap, f"{vi_tri_con},")
            if len(dong_vb) == truoc:
                # Trường hợp sdtContent chứa trực tiếp <w:r><w:t> không bọc trong <w:p>
                vb_sdt = "".join(t.text or "" for t in muc_duyet.iter(_TAG_T)).strip()
                if vb_sdt:
                    dong_vb.append(vb_sdt)
                    _trich_cap_tu_dong_van_ban(vb_sdt, cac_cap, vi_tri=vi_tri_con)
            nhan = _ten_sdt(con)
            if nhan and len(dong_vb) > truoc:
                gt_sdt = "\n".join(dong_vb[truoc:]).strip()
                if gt_sdt and gt_sdt.casefold() not in _PLACEHOLDER_SDT and ":" not in nhan:
                    _them_cap(cac_cap, nhan, gt_sdt, vi_tri=vi_tri_con)
        elif con.tag == _TAG_SDT_CONTENT:
            _duyet_khoi_docx(con, dong_vb, cac_cap, f"{vi_tri_con},")


def _doc_docx(tep: Path) -> tuple[dict[str, str], str, list[str]]:
    cac_cap = _CapNguon()
    dong_vb: list[str] = []
    canh_bao: list[str] = []

    kiem_tra_goi_zip_an_toan(tep, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
    with ZipFile(tep) as goi:
        if "word/document.xml" not in goi.namelist():
            raise ValueError("Tệp .docx thiếu word/document.xml")
        xml_bytes = kiem_tra_xml_an_toan(
            doc_phan_zip_an_toan(goi, "word/document.xml", toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
        )
        goc = ET.fromstring(xml_bytes)

    body = next((e for e in goc if e.tag.endswith("}body")), goc)
    _duyet_khoi_docx(body, dong_vb, cac_cap)

    return cac_cap, "\n".join(dong_vb), canh_bao


def _loi_doc_tep() -> tuple[type[BaseException], ...]:
    # Chỉ tính khi đã có ngoại lệ, nên openpyxl không bị nạp lúc import module.
    from openpyxl.utils.exceptions import InvalidFileException
    return (BadZipFile, SyntaxError, OSError, ValueError, csv.Error, InvalidFileException, KeyError, IndexError)


def doc_tep_nguon(duong_dan: str | Path, *, ten_hien_thi: str | None = None) -> dict:
    """Đọc 1 tệp nguồn (.xlsx, .csv, .md, .txt, .docx) về cấu trúc chuẩn."""
    tep = Path(duong_dan)
    cac_cap: dict[str, str] = {}
    van_ban_nguon: list[dict] = []
    canh_bao: list[str] = []

    if not tep.is_file():
        canh_bao.append(f"Không tìm thấy tệp nguồn: {tep.name}")
        return {
            "cac_cap_gia_tri": cac_cap,
            "van_ban_nguon": van_ban_nguon,
            "canh_bao": canh_bao,
        }

    duoi = tep.suffix.lower()
    if duoi not in DUOI_NGUON_HO_TRO:
        canh_bao.append(f"Định dạng chưa hỗ trợ ({duoi}): {tep.name}")
        return {
            "cac_cap_gia_tri": cac_cap,
            "van_ban_nguon": van_ban_nguon,
            "canh_bao": canh_bao,
        }

    try:
        if duoi == ".csv":
            cap, vb, cb = _doc_csv(tep)
        elif duoi in (".md", ".txt"):
            cap, vb, cb = _doc_md_txt(tep)
        else:
            doc = _doc_xlsx if duoi in DUOI_BANG_TINH else _doc_docx
            with mo_de_doc(tep) as ban_doc:
                cap, vb, cb = doc(ban_doc)
    except _loi_doc_tep() as exc:
        canh_bao.append(f"Lỗi đọc tệp {tep.name}: {exc}")
        return {
            "cac_cap_gia_tri": cac_cap,
            "van_ban_nguon": van_ban_nguon,
            "canh_bao": canh_bao,
        }

    cac_cap.update(cap)
    canh_bao.extend(cb)
    if vb:
        van_ban_nguon.append(
            {
                "nguon": tep.name,
                "loai": duoi.lstrip("."),
                "noi_dung": vb,
            }
        )

    ung_vien_theo_khoa: dict[str, dict[str, str]] = {}
    ten_tep = ten_hien_thi or tep.name
    for k, cac_gia_tri in cap.vi_tri_theo_gia_tri.items():
        theo_khoa = ung_vien_theo_khoa.setdefault(chuan_hoa_khoa(k), {})
        for v, vi_tri in cac_gia_tri.items():
            theo_khoa.setdefault(v, f"{ten_tep}, {vi_tri}" if vi_tri else ten_tep)

    return {
        "cac_cap_gia_tri": cac_cap,
        "ung_vien_theo_khoa": ung_vien_theo_khoa,
        "van_ban_nguon": van_ban_nguon,
        "canh_bao": canh_bao,
    }


def _xu_ly_so_cong_truong(ban_ghi_so: dict | list[dict]) -> tuple[dict[str, str], list[dict], list[str]]:
    cac_cap: dict[str, str] = {}
    van_ban_nguon: list[dict] = []
    canh_bao: list[str] = []

    ngay_so = ""
    if isinstance(ban_ghi_so, dict):
        ngay_so = str(ban_ghi_so.get("ngay", "") or "").strip()
        ds_tin = ban_ghi_so.get("tin", [])
        if not isinstance(ds_tin, list):
            canh_bao.append("Dữ liệu Sổ tin công trường có trường 'tin' không hợp lệ.")
            return cac_cap, van_ban_nguon, canh_bao
    elif isinstance(ban_ghi_so, list):
        ds_tin = ban_ghi_so
    else:
        canh_bao.append("Dữ liệu Sổ tin công trường không đúng định dạng.")
        return cac_cap, van_ban_nguon, canh_bao

    dong_tom_tat: list[str] = []
    theo_nhan: dict[str, list[str]] = {}
    for muc in ds_tin:
        if not isinstance(muc, dict):
            continue
        gio = str(muc.get("gio", "") or "").strip()
        nhan = str(muc.get("nhan", "") or "").strip()
        noi_dung = str(muc.get("noi_dung", "") or "").strip()
        if not noi_dung:
            continue
        tien_to = f"[{gio}] " if gio else ""
        nhan_hien = f"({nhan}) " if nhan else ""
        dong = f"- {tien_to}{nhan_hien}{noi_dung}"
        dong_tom_tat.append(dong)
        if nhan:
            theo_nhan.setdefault(nhan, []).append(f"- {tien_to}{noi_dung}")

    if ngay_so:
        _them_cap(cac_cap, "ngay_bao_cao", ngay_so)
    if dong_tom_tat:
        tom_tat = "\n".join(dong_tom_tat)
        cac_cap["tom_tat_nhat_ky"] = tom_tat
        cac_cap["so_tin_nhat_ky"] = str(len(dong_tom_tat))
        for nhan, ds in theo_nhan.items():
            cac_cap[f"nhat_ky_{chuan_hoa_khoa(nhan)}"] = "\n".join(ds)
        van_ban_nguon.append(
            {
                "nguon": f"so_cong_truong{('_' + ngay_so) if ngay_so else ''}",
                "loai": "so_cong_truong",
                "noi_dung": tom_tat,
            }
        )

    return cac_cap, van_ban_nguon, canh_bao


def doc_nhieu_nguon(
    danh_sach_tep: list[str | Path] | None = None,
    ban_ghi_so: dict | list[dict] | None = None,
    ghi_chu: str | None = None,
    *,
    ten_hien_thi: dict[Path, str] | None = None,
) -> dict:
    """Gộp dữ liệu từ nhiều tệp nguồn, bản ghi Sổ tin công trường và ghi chú người dùng."""
    cac_cap: dict[str, str] = {}
    tep_theo_khoa: dict[str, str] = {}
    ung_vien_theo_khoa: dict[str, dict[str, str]] = {}
    van_ban_nguon: list[dict] = []
    canh_bao: list[str] = []
    co_tep_khong_doc = False

    def nap_ung_vien(khoa, gia_tri, nguon):
        ung_vien_theo_khoa.setdefault(khoa, {}).setdefault(gia_tri, nguon)

    for tep in danh_sach_tep or ():
        duong_dan = Path(tep)
        ten_tep = (ten_hien_thi or {}).get(duong_dan, duong_dan.name)
        kq = doc_tep_nguon(duong_dan, ten_hien_thi=ten_tep)
        for k, v in kq["cac_cap_gia_tri"].items():
            khoa = _them_cap(cac_cap, k, v)
            if khoa is not None:
                tep_theo_khoa[khoa] = ten_tep
        for k, cac_gia_tri in kq.get("ung_vien_theo_khoa", {}).items():
            for v, vi_tri in cac_gia_tri.items():
                nap_ung_vien(k, v, vi_tri)
        if kq["van_ban_nguon"]:
            van_ban_nguon.extend(dict(vb, ten_hien_thi=ten_tep) for vb in kq["van_ban_nguon"])
            canh_bao.extend(kq["canh_bao"])
        else:
            co_tep_khong_doc = True
            ly_do = " ".join(cb.replace(duong_dan.name, ten_tep) for cb in kq["canh_bao"])
            canh_bao.append(f"{ten_tep}: không đọc được chữ nào, dùng 0%. {ly_do}".strip())

    if ban_ghi_so is not None:
        cap_so, vb_so, cb_so = _xu_ly_so_cong_truong(ban_ghi_so)
        for k, v in cap_so.items():
            _them_cap(cac_cap, k, v)
            nap_ung_vien(chuan_hoa_khoa(k), v, "Sổ tin công trường")
        van_ban_nguon.extend(vb_so)
        canh_bao.extend(cb_so)

    if isinstance(ghi_chu, str) and ghi_chu.strip():
        gc_sach = ghi_chu.strip()
        cac_cap["ghi_chu"] = gc_sach
        tep_theo_khoa.pop("ghi_chu", None)
        cap_gc = _CapNguon()
        for so, dong in enumerate(gc_sach.splitlines(), 1):
            _trich_cap_tu_dong_van_ban(dong, cap_gc, vi_tri=f"dòng {so}")
        for k, v in cap_gc.items():
            _them_cap(cac_cap, k, v)
        co_cap_ghi_chu = False
        for k, cac_gia_tri in cap_gc.vi_tri_theo_gia_tri.items():
            khoa_chuan = chuan_hoa_khoa(k)
            if khoa_chuan == "ghi_chu":
                co_cap_ghi_chu = True
            for v, vi_tri in cac_gia_tri.items():
                nap_ung_vien(khoa_chuan, v, f"Ghi chú của bạn, {vi_tri}")
        if not co_cap_ghi_chu:
            nap_ung_vien("ghi_chu", gc_sach, "Ghi chú của bạn")
        van_ban_nguon.append(
            {
                "nguon": "ghi_chu_nguoi_dung",
                "loai": "ghi_chu",
                "noi_dung": gc_sach,
            }
        )

    return {
        "cac_cap_gia_tri": cac_cap,
        "tep_theo_khoa": tep_theo_khoa,
        "ung_vien_theo_khoa": ung_vien_theo_khoa,
        "co_tep_khong_doc": co_tep_khong_doc,
        "van_ban_nguon": van_ban_nguon,
        "canh_bao": canh_bao,
    }
