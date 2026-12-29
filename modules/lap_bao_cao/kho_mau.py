"""Thư viện mẫu báo cáo cục bộ (.docx / .xlsx) và bộ quét thẻ giữ chỗ {{ten_the}}."""

from __future__ import annotations

import ntpath
import io
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from ._an_toan import (
    TOI_DA_GIAI_NEN_ZIP,
    LoiKhoMau,
    doc_phan_zip_an_toan,
    kiem_tra_goi_zip_an_toan,
    kiem_tra_xml_an_toan,
)
from .chuyen_dinh_dang import DUOI_BANG_TINH, DUOI_VAN_BAN, chuan_hoa_mau

DUOI_CHO_PHEP: tuple[str, ...] = DUOI_VAN_BAN + DUOI_BANG_TINH
GIOI_HAN_BYTE: int = 20 * 1024 * 1024
TOI_DA_TONG_NGUON: int = 25 * 1024 * 1024
CANH_BAO_MAU_KHONG_THE = (
    "Mẫu này chưa có chỗ đánh dấu, app sẽ không điền gì. "
    "Hãy gõ thẻ như {{ten_cong_truong}} vào ô Excel hoặc đoạn Word cần điền, rồi tải lại mẫu."
)
MIME_MAU = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "docm": "application/vnd.ms-word.document.macroEnabled.12",
    "xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
}
TEN_TEP_DANH_SACH: str = "danh_sach.json"

_RE_THE = re.compile(r"\{\{\s*([^{}\r\n]+?)\s*\}\}")
_RE_MA_MAU = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_RE_PHAN_XML_DOCX = re.compile(r"^word/(?:document|header\d*|footer\d*|footnotes|endnotes)\.xml$", re.IGNORECASE)
_TEN_CAM_WINDOWS = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_TAG_P = f"{{{_W_NS}}}p"
_TAG_T = f"{{{_W_NS}}}t"
_TAG_TXBX_CONTENT = f"{{{_W_NS}}}txbxContent"

_KHOA_DANH_SACH = threading.Lock()


def _bi_danh_rieng(ten):
    """Tên thiết bị Windows (CON, NUL...); Python 3.15 đã bỏ PureWindowsPath.is_reserved."""
    kiem = getattr(ntpath, "isreserved", None)
    return kiem(ten) if kiem else PureWindowsPath(ten).is_reserved()


def _chuan_hoa_ten_the(ten_tho: str) -> str:
    return re.sub(r"\s+", " ", ten_tho).strip()


def _gom_the_tu_chuoi(van_ban: str, da_thay: set[str], ket_qua: list[str]) -> None:
    if not van_ban or "{{" not in van_ban:
        return
    for ten_tho in _RE_THE.findall(van_ban):
        ten = _chuan_hoa_ten_the(ten_tho)
        if ten and ten not in da_thay:
            da_thay.add(ten)
            ket_qua.append(ten)


def _la_ten_cam_windows(ten: str) -> bool:
    if hasattr(os.path, "isreserved") and os.path.isreserved(ten):
        return True
    if _bi_danh_rieng(ten):
        return True
    goc = ten.split(".", 1)[0].rstrip(" ").upper()
    return goc in _TEN_CAM_WINDOWS


def _kiem_ten_tep(ten_tep_goc: str) -> tuple[str, str]:
    """Kiểm tra an toàn tên tệp tải lên và trả về (ten_sach, duoi_thuong)."""
    if not isinstance(ten_tep_goc, str):
        raise LoiKhoMau("Tên tệp mẫu không hợp lệ.")
    ten = ten_tep_goc.strip()
    if not ten or "\x00" in ten:
        raise LoiKhoMau("Tên tệp mẫu không hợp lệ.")
    if any(ord(c) < 32 for c in ten):
        raise LoiKhoMau("Tên tệp mẫu chứa ký tự điều khiển không hợp lệ.")
    cac_phan = re.split(r"[/\\]", ten)
    if len(cac_phan) > 1 or any(p in ("", ".", "..") for p in cac_phan):
        raise LoiKhoMau("Tên tệp mẫu không được chứa đường dẫn hoặc ký tự điều hướng.")
    if any(c in ten for c in '<>:"/\\|?*') or ten.endswith((" ", ".")):
        raise LoiKhoMau("Tên tệp mẫu chứa ký tự không hợp lệ.")
    if _la_ten_cam_windows(ten):
        raise LoiKhoMau("Tên tệp mẫu trùng tên thiết bị hệ thống không được phép.")
    duoi = Path(ten).suffix.lower()
    if duoi not in DUOI_CHO_PHEP:
        raise LoiKhoMau("Chỉ hỗ trợ tệp mẫu Word (.doc .docx .docm .dotx .dotm .rtf .odt) "
                        "hoặc Excel (.xls .xlsx .xlsm .xlsb .xltx .xltm).")
    return ten, duoi


def _kiem_ma_mau(ma_mau: str) -> str:
    if not isinstance(ma_mau, str) or not _RE_MA_MAU.fullmatch(ma_mau):
        raise LoiKhoMau("Mã mẫu không hợp lệ.")
    return ma_mau


def _kiem_nam_trong(thu_muc_goc: Path, duong_dan: Path) -> Path:
    goc = thu_muc_goc.resolve()
    dich = duong_dan.resolve()
    if not dich.is_relative_to(goc):
        raise LoiKhoMau("Đường dẫn vượt ra ngoài thư mục mẫu.")
    return dich


def _kiem_dung_luong(noi_dung_bytes: bytes) -> bytes:
    if not isinstance(noi_dung_bytes, (bytes, bytearray)):
        raise LoiKhoMau("Nội dung tệp mẫu phải là dữ liệu nhị phân.")
    du_lieu = bytes(noi_dung_bytes)
    if not du_lieu:
        raise LoiKhoMau("Tệp mẫu rỗng.")
    if len(du_lieu) > GIOI_HAN_BYTE:
        raise LoiKhoMau("Tệp mẫu vượt quá giới hạn dung lượng 20 MB.")
    return du_lieu


def _kiem_noi_dung(noi_dung_bytes: bytes, duoi: str) -> bytes:
    du_lieu = _kiem_dung_luong(noi_dung_bytes)

    try:
        ds_phan = kiem_tra_goi_zip_an_toan(io.BytesIO(du_lieu), toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
    except BadZipFile as exc:
        raise LoiKhoMau("Tệp mẫu không phải gói Office hợp lệ.") from exc
    except ValueError as exc:
        raise LoiKhoMau(f"Tệp mẫu không an toàn hoặc bị hỏng: {exc}") from exc

    if duoi in (".docx", ".docm") and "word/document.xml" not in ds_phan:
        raise LoiKhoMau(f"Tệp {duoi} thiếu phần nội dung word/document.xml.")
    if duoi in (".xlsx", ".xlsm") and "xl/workbook.xml" not in ds_phan:
        raise LoiKhoMau(f"Tệp {duoi} thiếu phần nội dung xl/workbook.xml.")
    return du_lieu


def _thu_thap_t_trong_doan(node: ET.Element, out: list[ET.Element]) -> None:
    """Thu thập <w:t> thuộc đoạn hiện tại, bỏ qua textbox (<w:txbxContent>) và đoạn lồng."""
    for child in node:
        if child.tag in (_TAG_TXBX_CONTENT, _TAG_P):
            continue
        if child.tag == _TAG_T:
            out.append(child)
        else:
            _thu_thap_t_trong_doan(child, out)


def quet_the_docx(nguon: str | Path | bytes) -> list[str]:
    """Quét danh sách thẻ {{ten_the}} trong body, bảng, header và footer của tệp .docx."""
    ket_qua: list[str] = []
    da_thay: set[str] = set()
    luong = io.BytesIO(nguon) if isinstance(nguon, (bytes, bytearray)) else nguon

    try:
        kiem_tra_goi_zip_an_toan(luong, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
        with ZipFile(luong) as goi:
            cac_phan = [p for p in goi.namelist() if _RE_PHAN_XML_DOCX.match(p)]
            cac_phan.sort(key=lambda p: (0 if p.lower() == "word/document.xml" else 1, p.lower()))
            for phan in cac_phan:
                du_lieu_xml = kiem_tra_xml_an_toan(
                    doc_phan_zip_an_toan(goi, phan, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
                )
                goc = ET.fromstring(du_lieu_xml)
                for doan in goc.iter(_TAG_P):
                    ds_t: list[ET.Element] = []
                    _thu_thap_t_trong_doan(doan, ds_t)
                    van_ban = "".join(t.text or "" for t in ds_t)
                    _gom_the_tu_chuoi(van_ban, da_thay, ket_qua)
    except (BadZipFile, ET.ParseError, KeyError, OSError, ValueError) as exc:
        raise LoiKhoMau(f"Không đọc được cấu trúc .docx: {exc}") from exc

    return ket_qua


def quet_the_xlsx(nguon: str | Path | bytes) -> list[str]:
    """Quét danh sách thẻ {{ten_the}} trên mọi sheet .xlsx, bỏ qua ô công thức bắt đầu bằng '='."""
    ket_qua: list[str] = []
    da_thay: set[str] = set()
    luong = io.BytesIO(nguon) if isinstance(nguon, (bytes, bytearray)) else nguon

    try:
        kiem_tra_goi_zip_an_toan(luong, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
        import openpyxl  # nạp trễ: tránh kéo openpyxl lúc khởi động app

        wb = openpyxl.load_workbook(luong, data_only=False, read_only=True)
    except Exception as exc:
        raise LoiKhoMau(f"Không đọc được tệp .xlsx: {exc}") from exc

    try:
        for ws in wb.worksheets:
            if hasattr(ws, "reset_dimensions"):
                ws.reset_dimensions()
            for hang in ws.iter_rows(values_only=True):
                for gia_tri in hang:
                    if isinstance(gia_tri, str) and not gia_tri.lstrip().startswith("="):
                        _gom_the_tu_chuoi(gia_tri, da_thay, ket_qua)
    finally:
        wb.close()

    return ket_qua


def quet_the_mau(nguon: str | Path | bytes, duoi: str | None = None) -> list[str]:
    """Quét thẻ {{ten_the}} tự động theo định dạng .docx hoặc .xlsx."""
    loai = (duoi or (Path(nguon).suffix if isinstance(nguon, (str, Path)) else "")).lower()
    if loai in (".docx", ".docm"):
        return quet_the_docx(nguon)
    if loai in (".xlsx", ".xlsm"):
        return quet_the_xlsx(nguon)
    raise LoiKhoMau("Định dạng mẫu không được hỗ trợ để quét thẻ.")


def quet_the_ngoai_vung(nguon: str | Path | bytes, duoi: str | None = None) -> list[str]:
    """Thẻ nằm ở chỗ bộ xuất không điền được, dạng "{{ten}} (vị trí)"."""
    loai = (duoi or (Path(nguon).suffix if isinstance(nguon, (str, Path)) else "")).lower()
    luong = io.BytesIO(nguon) if isinstance(nguon, (bytes, bytearray)) else nguon
    ket_qua: dict[str, None] = {}

    def gom(van_ban: str, vi_tri: str) -> None:
        for ten in _RE_THE.findall(van_ban):
            ket_qua.setdefault(f"{{{{{_chuan_hoa_ten_the(ten)}}}}} ({vi_tri})")

    def chu(node: ET.Element) -> str:
        return "".join(e.text or "" for e in node.iter() if e.tag.rsplit("}", 1)[-1] == "t")

    try:
        kiem_tra_goi_zip_an_toan(luong, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
        with ZipFile(luong) as goi:
            for phan in goi.namelist():
                ten = phan.lower()
                if loai in (".docx", ".docm"):
                    m = re.match(r"word/(comments|charts/|diagrams/)[^/]*\.xml$", ten)
                    than = _RE_PHAN_XML_DOCX.match(phan)
                else:
                    m = re.match(r"xl/(worksheets/|workbook|comments/?|threadedcomments/|drawings/|charts/|diagrams/)"
                                 r"[^/]*\.xml$", ten)
                    than = None
                if not (m or than):
                    continue
                goc = ET.fromstring(kiem_tra_xml_an_toan(
                    doc_phan_zip_an_toan(goi, phan, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)))
                if than:
                    trong_doan = {t for p in goc.iter(_TAG_P) for t in p.iter(_TAG_T)}
                    gom("".join(t.text or "" for t in goc.iter(_TAG_T) if t not in trong_doan),
                        "chữ không nằm trong đoạn văn")
                    continue
                nhom = m.group(1).rstrip("/")
                for e in goc.iter():
                    nhan = e.tag.rsplit("}", 1)[-1]
                    if nhom == "worksheets":
                        if nhan.endswith(("Header", "Footer")):
                            gom(e.text or "", "đầu/chân trang")
                    elif nhom == "workbook":
                        if nhan == "sheet":
                            gom(e.get("name", ""), "tên sheet")
                    elif nhom in ("comments", "threadedcomments") and than is None and loai not in (".docx", ".docm"):
                        if nhan in ("comment", "threadedComment"):
                            gom(chu(e) or "".join(e.itertext()),
                                "ghi chú ô")
                    elif nhan == "p":
                        gom(chu(e), "bình luận" if nhom == "comments" else "hộp văn bản/biểu đồ")
    except (BadZipFile, ET.ParseError, KeyError, OSError, ValueError) as exc:
        raise LoiKhoMau(f"Không đọc được cấu trúc tệp mẫu: {exc}") from exc
    return list(ket_qua)


def canh_bao_the_ngoai_vung(cac_the: list[str]) -> str:
    if not cac_the:
        return ""
    return (f"App không điền được thẻ ở các vị trí này: {', '.join(cac_the)}. "
            "Hãy chuyển vào ô Excel hoặc đoạn Word, hoặc tự sửa trong tệp.")


def _tep_danh_sach(thu_muc: Path) -> Path:
    return thu_muc / TEN_TEP_DANH_SACH


def _doc_danh_sach(thu_muc: Path) -> list[dict]:
    tep = _tep_danh_sach(thu_muc)
    if not tep.is_file():
        return []
    try:
        du_lieu = json.loads(tep.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(du_lieu, list):
        return []
    return [muc for muc in du_lieu if isinstance(muc, dict)]


def _ghi_danh_sach(thu_muc: Path, danh_sach: list[dict]) -> None:
    thu_muc.mkdir(parents=True, exist_ok=True)
    tep = _tep_danh_sach(thu_muc)
    tep_tam = thu_muc / f".{TEN_TEP_DANH_SACH}.{uuid.uuid4().hex[:8]}.tmp"
    noi_dung = json.dumps(danh_sach, ensure_ascii=False, indent=2) + "\n"
    tep_tam.write_text(noi_dung, encoding="utf-8")
    os.replace(tep_tam, tep)


def liet_ke_mau(thu_muc_mau: str | Path) -> list[dict]:
    """Trả về danh sách metadata các mẫu báo cáo hiện có trong thư mục."""
    thu_muc = Path(thu_muc_mau)
    ket_qua: list[dict] = []
    with _KHOA_DANH_SACH:
        ds = _doc_danh_sach(thu_muc)
    for muc in ds:
        tep_luu = muc.get("tep_luu")
        if not isinstance(tep_luu, str) or not tep_luu:
            continue
        duong_dan = thu_muc / tep_luu
        try:
            _kiem_nam_trong(thu_muc, duong_dan)
        except LoiKhoMau:
            continue
        if duong_dan.is_file():
            ket_qua.append(dict(muc))
    return ket_qua


def them_mau(
    thu_muc_mau: str | Path,
    ten_hien_thi: str,
    ten_tep_goc: str,
    noi_dung_bytes: bytes,
) -> dict:
    """Lưu tệp mẫu mới vào thư mục cục bộ, quét thẻ {{...}} và cập nhật danh_sach.json."""
    ten_sach, duoi = _kiem_ten_tep(ten_tep_goc)
    du_lieu, duoi = chuan_hoa_mau(_kiem_dung_luong(noi_dung_bytes), duoi)
    du_lieu = _kiem_noi_dung(du_lieu, duoi)

    ten_dep = ten_hien_thi.strip() if isinstance(ten_hien_thi, str) else ""
    if not ten_dep:
        ten_dep = Path(ten_sach).stem

    danh_sach_the = quet_the_mau(du_lieu, duoi=duoi)
    the_ngoai_vung = quet_the_ngoai_vung(du_lieu, duoi=duoi)

    thu_muc = Path(thu_muc_mau)
    thu_muc.mkdir(parents=True, exist_ok=True)

    ma_mau = f"mau_{uuid.uuid4().hex[:12]}"
    tep_luu = f"{ma_mau}{duoi}"
    dich = _kiem_nam_trong(thu_muc, thu_muc / tep_luu)
    with dich.open("xb") as stream:
        stream.write(du_lieu)

    ban_ghi = {
        "ma": ma_mau,
        "ten": ten_dep,
        "ten_tep_goc": ten_sach,
        "tep_luu": tep_luu,
        "loai": duoi.lstrip("."),
        "kich_thuoc": len(du_lieu),
        "danh_sach_the": danh_sach_the,
        "the_ngoai_vung": the_ngoai_vung,
        "ngay_tao": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    try:
        with _KHOA_DANH_SACH:
            danh_sach = _doc_danh_sach(thu_muc)
            danh_sach.append(ban_ghi)
            _ghi_danh_sach(thu_muc, danh_sach)
    except Exception:
        dich.unlink(missing_ok=True)
        raise
    return dict(ban_ghi)


def lay_duong_dan_mau(thu_muc_mau: str | Path, ma_mau: str) -> Path:
    """Trả về đường dẫn tệp mẫu an toàn theo mã mẫu; báo lỗi nếu không tồn tại."""
    ma = _kiem_ma_mau(ma_mau)
    thu_muc = Path(thu_muc_mau)
    with _KHOA_DANH_SACH:
        danh_sach = _doc_danh_sach(thu_muc)
    for muc in danh_sach:
        if muc.get("ma") == ma:
            tep_luu = muc.get("tep_luu")
            if not isinstance(tep_luu, str) or not tep_luu:
                break
            duong_dan = _kiem_nam_trong(thu_muc, thu_muc / tep_luu)
            if not duong_dan.is_file():
                raise FileNotFoundError(f"Không tìm thấy tệp mẫu: {ma}")
            return duong_dan
    raise FileNotFoundError(f"Không tìm thấy mã mẫu: {ma}")


def xoa_mau(thu_muc_mau: str | Path, ma_mau: str) -> bool:
    """Xóa mẫu theo mã khỏi danh_sach.json và xóa tệp lưu tương ứng trong thư mục mẫu."""
    ma = _kiem_ma_mau(ma_mau)
    thu_muc = Path(thu_muc_mau)
    with _KHOA_DANH_SACH:
        danh_sach = _doc_danh_sach(thu_muc)

        con_lai: list[dict] = []
        muc_xoa: dict | None = None
        for muc in danh_sach:
            if muc.get("ma") == ma and muc_xoa is None:
                muc_xoa = muc
            else:
                con_lai.append(muc)

        if muc_xoa is None:
            return False

        # Ghi danh_sach.json trước khi gỡ tệp mẫu để tránh danh sách trỏ vào tệp đã mất
        _ghi_danh_sach(thu_muc, con_lai)

    tep_luu = muc_xoa.get("tep_luu")
    if isinstance(tep_luu, str) and tep_luu:
        duong_dan = _kiem_nam_trong(thu_muc, thu_muc / tep_luu)
        if duong_dan.is_file():
            duong_dan.unlink(missing_ok=True)

    return True
