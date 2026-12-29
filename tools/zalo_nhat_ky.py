"""Bộ đọc báo cáo Zalo hằng ngày (Markdown) -> JSON Sổ công trường.

Hợp đồng đầu ra JSON (app đọc cho tab Sổ công trường):
{
  "ngay": "YYYY-MM-DD",
  "so_tin": 0,
  "so_loi_dong": 0,
  "tin": [
    {
      "gio": "HH:MM",
      "nguon": "zalo",
      "nguoi": "NGUOI_A hoặc mã ẩn danh",
      "noi_dung": "Nội dung tin nhắn đã làm sạch",
      "nhan": "do_bt | nghiem_thu | vat_tu | an_toan | khac",
      "co_dinh_kem": false
    }
  ]
}

CLI:
  python -I -u tools/zalo_nhat_ky.py --thu-muc <dir> --ngay YYYY-MM-DD --ra <json> [--an-danh]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

# ---------------------------------------------------------------------------
# Danh sách từ khoá gán nhãn (không phân biệt hoa/thường và dấu tiếng Việt).
# Thứ tự ưu tiên khi cùng số từ khoá khớp: an_toan > nghiem_thu > do_bt > vat_tu.
# ---------------------------------------------------------------------------
THU_TU_NHAN: tuple[str, ...] = ("an_toan", "nghiem_thu", "do_bt", "vat_tu")

TU_KHOA_NHAN: dict[str, tuple[str, ...]] = {
    "an_toan": (
        "an toan",
        "atld",
        "bao ho",
        "su co",
        "tai nan",
        "nguy hiem",
        "rao chan",
        "canh bao",
        "pccc",
        "chay no",
        "mu bao hiem",
        "day an toan",
        "ppe",
        "hse",
        "vi pham an toan",
        "mat an toan",
    ),
    "nghiem_thu": (
        "nghiem thu",
        "tvgs",
        "tu van giam sat",
        "ky bien ban",
        "bien ban",
        "bbnt",
        "kiem tra chat luong",
        "kcs",
        "qlcl",
        "thu tai",
        "thi nghiem",
        "ep mau",
        "nen mau",
        "do sut",
        "k95",
        "k98",
        "dat yeu cau",
        "cho phep do",
    ),
    "do_bt": (
        "do be tong",
        "do bt",
        "be tong",
        "bom be tong",
        "bom bt",
        "tram tron",
        "xe bon",
        "xe tron",
        "mac be tong",
        "mac bt",
        "m300",
        "m350",
        "m400",
        "c30",
        "c35",
        "c40",
        "dam dui",
        "bao duong be tong",
        "do san",
        "do cot",
        "do dam",
        "do coc",
        "do be",
        "do than",
    ),
    "vat_tu": (
        "vat tu",
        "nhap thep",
        "thep thanh",
        "thep hinh",
        "cot thep",
        "xi mang",
        "cat vang",
        "cat da",
        "da 1x2",
        "da 4x6",
        "cap phoi",
        "cop pha",
        "coppha",
        "van khuon",
        "gian giao",
        "nhap hang",
        "xuat kho",
        "ton kho",
        "phieu giao hang",
        "giao hang",
        "ve cong truong",
        "ve bai",
        "ong thep",
        "cap du ung luc",
        "nhua duong",
    ),
}

NGUOI_HE_THONG: frozenset[str] = frozenset(
    {"he thong", "system", "zalo", "bot", "thong bao"}
)

MAU_TIN_HE_THONG: tuple[str, ...] = (
    "da tham gia nhom",
    "da roi nhom",
    "da them ",
    "da moi ",
    "da xoa khoi nhom",
    "da doi ten nhom",
    "da doi anh nhom",
    "da thu hoi tin nhan",
    "tin nhan da bi thu hoi",
    "cuoc goi nho",
    "bat dau cuoc goi",
    "ket thuc cuoc goi",
    "[sticker]",
)

_RE_DINH_KEM = re.compile(
    r"(\[(?:anh|hinh anh|image|photo|tep|file|video|dinh kem|pdf|excel|doc|docx|xlsx)\b[^\]]*\]"
    r"|!\[[^\]]*\]\([^)]+\)"
    r"|\b\S+\.(?:jpg|jpeg|png|gif|webp|pdf|xlsx|xls|xlsm|xlsb|docx|doc|dwg|dxf|mp4|zip|rar)\b"
    r"|[\U0001F4CE\U0001F4F7\U0001F5BC])",
    re.IGNORECASE,
)

_RE_NGAY_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_RE_NGAY_DMY = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_RE_NGAY_COMPACT = re.compile(r"(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)")

_RE_GIO_NGAY_TRONG_O = re.compile(
    r"^(?:(?P<ngay>\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})\s+)?"
    r"(?P<gio>\d{1,2}:\d{2})(?::\d{2})?$"
)

_RE_NGOAC_VUONG = re.compile(
    r"^(?:[-*+]\s+)?"
    r"\[(?:(?P<ngay>\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})\s+)?"
    r"(?P<gio>\d{1,2}:\d{2})(?::\d{2})?\]\s*"
    r"(?P<nguoi>[^:|\r\n]{1,120}?)\s*:\s*(?P<noi_dung>.*)$"
)

_RE_TIED_BANG_GACH = re.compile(r"^\|?[\s:|-]+\|?$")
_RE_SIEU_DU_LIEU = re.compile(
    r"^(?:ngay|nhom|tong so tin|tong tin|bao cao|nguon|thoi gian|cap nhat)\s*:",
    re.IGNORECASE,
)

# Giới hạn độ dài dòng khi đọc định dạng báo cáo Zalo Sync thật (chống dòng quá dài / ReDoS)
GIOI_HAN_DONG = 20_000
_DAU_NHOM_THAT = "#### 📌 ["
_RE_NHOM_THAT = re.compile(r"^####\s+📌\s+\[(?P<ma>[^\]\r\n]{1,200})\]\s*(?P<ten>.*)$")
_RE_TIEU_DE_MUC = re.compile(r"^#{1,3}\s+")
_RE_GACH_NGANG = re.compile(r"^[-*_=\s]{3,}$")
_RE_TIN_THAT = re.compile(
    r"^-\s+`(?P<gio>\d{1,2}:\d{2})(?::\d{2})?\s+(?P<ngay>\d{1,2}/\d{1,2}/\d{4})`\s+"
    r"\*\*(?P<nguoi>[^*\r\n]{1,200})\*\*:\s*(?P<noi_dung>.*)$"
)


def bo_dau(chuoi: str) -> str:
    """Chuyển chuỗi tiếng Việt về chữ thường không dấu."""
    if not chuoi:
        return ""
    chuan = chuoi.replace("đ", "d").replace("Đ", "D")
    chuan = unicodedata.normalize("NFD", chuan)
    khong_dau = "".join(c for c in chuan if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", khong_dau).strip().lower()


def _bien_dich_tu_khoa() -> dict[str, tuple[tuple[str, re.Pattern[str]], ...]]:
    ket_qua = {}
    for nhan in THU_TU_NHAN:
        ds = []
        for tk in TU_KHOA_NHAN.get(nhan, ()):
            chuan = bo_dau(tk)
            if chuan:
                ds.append((chuan, re.compile(r"(?<!\w)" + re.escape(chuan) + r"(?!\w)")))
        ket_qua[nhan] = tuple(ds)
    return ket_qua


_MAU_NHAN = _bien_dich_tu_khoa()


def gan_nhan(noi_dung: str) -> str:
    """Gán nhãn công việc theo bảng từ khoá không phân biệt hoa/thường và dấu."""
    chuan = bo_dau(noi_dung)
    if not chuan:
        return "khac"
    nhan_tot_nhat = "khac"
    diem_cao_nhat = 0
    for nhan in THU_TU_NHAN:
        # Chỉ kiểm ranh giới từ khi nội dung có chứa cụm từ khoá.
        diem = sum(1 for tu, mau in _MAU_NHAN[nhan] if tu in chuan and mau.search(chuan))
        if diem > diem_cao_nhat:
            diem_cao_nhat = diem
            nhan_tot_nhat = nhan
    return nhan_tot_nhat


def an_danh_nguoi(ten: str) -> str:
    """Băm tên người gửi thành mã ẩn danh cố định."""
    chuan = ten.strip().lower().encode("utf-8")
    ma = hashlib.sha256(chuan).hexdigest()[:8].upper()
    return f"NGUOI_{ma}"


def _chuan_hoa_ngay(van_ban: str) -> str | None:
    """Tìm và chuẩn hoá ngày về YYYY-MM-DD; trả None nếu không hợp lệ."""
    m = _RE_NGAY_ISO.search(van_ban)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    m = _RE_NGAY_DMY.search(van_ban)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    m = _RE_NGAY_COMPACT.search(van_ban)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    return None


def _chuan_hoa_gio(gio_tho: str) -> str | None:
    """Kiểm tra HH:MM hợp lệ (00:00..23:59) và chuẩn hoá 2 chữ số."""
    try:
        h_str, m_str = gio_tho.split(":", 1)
        h, m = int(h_str), int(m_str)
    except ValueError:
        return None
    if 0 <= h <= 23 and 0 <= m <= 59:
        return f"{h:02d}:{m:02d}"
    return None


def _lam_sach_markdown(chuoi: str) -> str:
    """Bỏ đánh dấu in đậm/in nghiêng ở hai đầu chuỗi."""
    s = chuoi.strip()
    while len(s) >= 2 and (
        (s.startswith("**") and s.endswith("**") and len(s) >= 4)
        or (s.startswith("__") and s.endswith("__") and len(s) >= 4)
        or (s.startswith("`") and s.endswith("`"))
    ):
        if s.startswith(("**", "__")):
            s = s[2:-2].strip()
        else:
            s = s[1:-1].strip()
    return s


def _la_tin_he_thong(nguoi: str, noi_dung: str) -> bool:
    nguoi_kd = bo_dau(nguoi)
    if nguoi_kd in NGUOI_HE_THONG:
        return True
    nd_kd = bo_dau(noi_dung)
    if not nd_kd:
        return True
    for mau in MAU_TIN_HE_THONG:
        if mau in nd_kd:
            return True
    return False


def _co_dinh_kem(noi_dung: str, phu: str = "") -> bool:
    gop = f"{noi_dung} {phu}".strip()
    if not gop:
        return False
    return bool(_RE_DINH_KEM.search(bo_dau(gop)) or _RE_DINH_KEM.search(gop))


def _phan_tich_dong_pipe(dong: str) -> tuple[str, str | None, str, str, str] | None:
    """Phân tích dòng dạng gạch đứng: `gio | nguoi | noi_dung [| dinh_kem]`.

    Trả về (loai, ngay_dong, gio, nguoi, noi_dung_va_phu):
      - loai == "ok": dòng tin hợp lệ
      - loai == "bo_qua": dòng tiêu đề bảng / gạch ngăn bảng
      - loai == "loi": dòng có gạch đứng nhưng sai cấu trúc hoặc sai giờ
    """
    s = dong.strip()
    if _RE_TIED_BANG_GACH.match(s):
        return ("bo_qua", None, "", "", "")

    la_bang = s.startswith("|") and s.endswith("|")
    if la_bang:
        s = s[1:-1]
    elif s.startswith(("- ", "* ", "+ ")):
        s = s[2:].strip()

    phan = [p.strip() for p in s.split("|")]
    if len(phan) < 3:
        return ("loi", None, "", "", "")

    o_gio = _lam_sach_markdown(phan[0])
    o_nguoi = _lam_sach_markdown(phan[1])
    # Kiểm tra dòng tiêu đề bảng Markdown (vd: | Giờ | Người gửi | Nội dung |)
    if bo_dau(o_gio) in ("gio", "thoi gian", "time") and bo_dau(o_nguoi) in (
        "nguoi",
        "nguoi gui",
        "thanh vien",
        "sender",
    ):
        return ("bo_qua", None, "", "", "")

    m = _RE_GIO_NGAY_TRONG_O.match(o_gio)
    if not m:
        return ("loi", None, "", "", "")

    gio = _chuan_hoa_gio(m.group("gio"))
    if gio is None:
        return ("loi", None, "", "", "")

    ngay_dong = _chuan_hoa_ngay(m.group("ngay")) if m.group("ngay") else None
    if m.group("ngay") and ngay_dong is None:
        return ("loi", None, "", "", "")

    if not o_nguoi:
        return ("loi", None, "", "", "")

    noi_dung = " | ".join(phan[2:]).strip()
    return ("ok", ngay_dong, gio, o_nguoi, noi_dung)


def _phan_tich_dong(dong: str) -> tuple[str, str | None, str, str, str]:
    """Phân tích một dòng văn bản.

    Trả về (trang_thai, ngay_dong, gio, nguoi, noi_dung):
      - "bo_qua": dòng trống, tiêu đề, siêu dữ liệu, đường kẻ
      - "ngay": dòng tiêu đề có chứa ngày mới (ngay_dong != None)
      - "ok": dòng tin hợp lệ
      - "loi": dòng lỗi định dạng
    """
    s = dong.strip()
    if not s:
        return ("bo_qua", None, "", "", "")

    # Đường kẻ ngang Markdown
    if re.fullmatch(r"[-*_=\s]{3,}", s):
        return ("bo_qua", None, "", "", "")

    # Tiêu đề Markdown: cập nhật ngày hiện hành nếu có
    if s.startswith("#"):
        ngay_moi = _chuan_hoa_ngay(s)
        if ngay_moi:
            return ("ngay", ngay_moi, "", "", "")
        return ("bo_qua", None, "", "", "")

    # Trích dẫn / siêu dữ liệu đầu tệp
    if s.startswith(">"):
        ngay_moi = _chuan_hoa_ngay(s)
        if ngay_moi:
            return ("ngay", ngay_moi, "", "", "")
        return ("bo_qua", None, "", "", "")

    if _RE_SIEU_DU_LIEU.match(bo_dau(s)):
        ngay_moi = _chuan_hoa_ngay(s)
        if ngay_moi:
            return ("ngay", ngay_moi, "", "", "")
        return ("bo_qua", None, "", "", "")

    # Dạng ngoặc vuông: [HH:MM] Nguoi: Noi dung
    m_nv = _RE_NGOAC_VUONG.match(s)
    if m_nv:
        gio = _chuan_hoa_gio(m_nv.group("gio"))
        if gio is None:
            return ("loi", None, "", "", "")
        ngay_dong = _chuan_hoa_ngay(m_nv.group("ngay")) if m_nv.group("ngay") else None
        if m_nv.group("ngay") and ngay_dong is None:
            return ("loi", None, "", "", "")
        nguoi = _lam_sach_markdown(m_nv.group("nguoi"))
        if not nguoi:
            return ("loi", None, "", "", "")
        return ("ok", ngay_dong, gio, nguoi, m_nv.group("noi_dung").strip())

    # Dạng gạch đứng: HH:MM | Nguoi | Noi dung
    if "|" in s:
        kq = _phan_tich_dong_pipe(s)
        if kq is not None:
            return kq

    # Không khớp định dạng tin hợp lệ nào -> tính là dòng lỗi định dạng
    return ("loi", None, "", "", "")


def _la_dinh_dang_that_luong(cac_dong) -> bool:
    """Kiểm tra nhanh theo luồng xem văn bản có dùng định dạng Zalo Sync thật không."""
    for dong in cac_dong:
        if dong.lstrip().startswith(_DAU_NHOM_THAT):
            return True
    return False


def _la_dinh_dang_that(tep: Path) -> bool:
    """Kiểm tra nhanh theo luồng xem tệp có dùng định dạng Zalo Sync thật không."""
    with tep.open("r", encoding="utf-8", errors="replace") as f:
        return _la_dinh_dang_that_luong(f)


def _cat_ngoac_kep(chuoi: str) -> str:
    """Bỏ cặp ngoặc kép bao ngoài nội dung tin nhắn nếu có."""
    s = chuoi.strip()
    if s.startswith('"'):
        s = s[1:]
    if s.endswith('"'):
        s = s[:-1]
    return s.strip()


def _doc_bao_cao_that_luong(
    cac_dong,
    ten_tep: str,
    ngay_loc: str | None,
    an_danh: bool,
) -> tuple[dict, list[dict]]:
    """Đọc luồng theo dòng báo cáo Zalo Sync thật, trả về (ket_qua, ds_nhom)."""
    ngay_tu_ten = _chuan_hoa_ngay(ten_tep)
    ngay_ket_qua = ngay_loc or ngay_tu_ten or ""

    danh_sach_tin: list[dict] = []
    so_loi_dong = 0

    nhom_map: dict[str, dict] = {}
    dang_doc_nhom = False
    ma_nhom_hien_tai = ""
    nhom_hien_tai = ""
    tin_dang_gom: dict | None = None

    def chot_tin() -> None:
        nonlocal tin_dang_gom, ngay_ket_qua
        if tin_dang_gom is None:
            return
        tin = tin_dang_gom
        tin_dang_gom = None

        noi_dung = _cat_ngoac_kep(tin["noi_dung"])
        ngay_tin = tin["ngay_tin"]
        if not ngay_ket_qua and ngay_tin:
            ngay_ket_qua = ngay_tin

        if ngay_loc is not None and ngay_tin != ngay_loc:
            return

        if _la_tin_he_thong(tin["nguoi"], noi_dung):
            return

        nguoi_ra = an_danh_nguoi(tin["nguoi"]) if an_danh else tin["nguoi"]
        ma_nhom = tin["ma_nhom"]
        if ma_nhom in nhom_map:
            nhom_map[ma_nhom]["so_tin"] += 1

        danh_sach_tin.append(
            {
                "ngay": ngay_tin,
                "gio": tin["gio"],
                "nguon": "zalo",
                "nguoi": nguoi_ra,
                "noi_dung": noi_dung,
                "nhan": gan_nhan(noi_dung),
                "co_dinh_kem": _co_dinh_kem(noi_dung),
                "nhom_zalo": tin["nhom_zalo"],
                "ma_nhom": ma_nhom,
            }
        )

    for dong_tho in cac_dong:
            dong = dong_tho.rstrip("\r\n")
            if len(dong) > GIOI_HAN_DONG:
                dong = dong[:GIOI_HAN_DONG]
            s = dong.strip()

            if not dang_doc_nhom and not ngay_ket_qua and s.startswith("**"):
                m_iso = _RE_NGAY_ISO.search(s)
                if m_iso:
                    ngay_meta = _chuan_hoa_ngay(m_iso.group(0))
                    if ngay_meta:
                        ngay_ket_qua = ngay_meta

            if s.startswith(_DAU_NHOM_THAT):
                m_nhom = _RE_NHOM_THAT.match(s)
                if m_nhom:
                    chot_tin()
                    dang_doc_nhom = True
                    ma_nhom_hien_tai = m_nhom.group("ma").strip()
                    nhom_hien_tai = m_nhom.group("ten").strip() or ma_nhom_hien_tai
                    if ma_nhom_hien_tai not in nhom_map:
                        nhom_map[ma_nhom_hien_tai] = {
                            "ma_nhom": ma_nhom_hien_tai,
                            "ten": nhom_hien_tai,
                            "so_tin": 0,
                        }
                    continue

            if s.startswith("#") and _RE_TIEU_DE_MUC.match(s):
                chot_tin()
                dang_doc_nhom = False
                ma_nhom_hien_tai = ""
                nhom_hien_tai = ""
                continue

            if not dang_doc_nhom:
                continue

            if not s or _RE_GACH_NGANG.fullmatch(s):
                continue

            if s.startswith("- `"):
                m_tin = _RE_TIN_THAT.match(s)
                if m_tin:
                    chot_tin()
                    gio = _chuan_hoa_gio(m_tin.group("gio"))
                    ngay_tin = _chuan_hoa_ngay(m_tin.group("ngay"))
                    nguoi = m_tin.group("nguoi").strip()
                    if gio is None or ngay_tin is None or not nguoi:
                        so_loi_dong += 1
                        continue
                    tin_dang_gom = {
                        "ngay_tin": ngay_tin,
                        "gio": gio,
                        "nguoi": nguoi,
                        "noi_dung": m_tin.group("noi_dung").strip(),
                        "nhom_zalo": nhom_hien_tai,
                        "ma_nhom": ma_nhom_hien_tai,
                    }
                    continue

            # Dòng nối tiếp của tin nhắn hiện tại
            if tin_dang_gom is not None:
                nd_cu = tin_dang_gom["noi_dung"]
                if len(nd_cu) < GIOI_HAN_DONG:
                    con_lai = GIOI_HAN_DONG - len(nd_cu) - (1 if nd_cu else 0)
                    if con_lai > 0:
                        tin_dang_gom["noi_dung"] = (
                            f"{nd_cu} {s[:con_lai]}" if nd_cu else s[:con_lai]
                        )

    chot_tin()

    ket_qua = {
        "ngay": ngay_ket_qua,
        "so_tin": len(danh_sach_tin),
        "so_loi_dong": so_loi_dong,
        "tin": danh_sach_tin,
    }
    return ket_qua, list(nhom_map.values())


def _doc_bao_cao_that_noi_bo(
    tep: Path,
    ngay_loc: str | None,
    an_danh: bool,
) -> tuple[dict, list[dict]]:
    """Đọc luồng theo dòng tệp báo cáo Zalo Sync thật, trả về (ket_qua, ds_nhom)."""
    with tep.open("r", encoding="utf-8", errors="replace") as f:
        return _doc_bao_cao_that_luong(f, tep.name, ngay_loc, an_danh)


def doc_bao_cao_that(
    duong_dan: str | Path,
    ngay: str | None = None,
    an_danh: bool = True,
) -> dict:
    """Đọc 1 tệp báo cáo Zalo Sync định dạng thật và trả về dict Sổ công trường."""
    tep = Path(duong_dan)
    ngay_loc = _chuan_hoa_ngay(ngay) if ngay else None
    if ngay and ngay_loc is None:
        raise ValueError(f"Ngày không hợp lệ (cần YYYY-MM-DD): {ngay}")
    ket_qua, _ = _doc_bao_cao_that_noi_bo(tep, ngay_loc=ngay_loc, an_danh=an_danh)
    return ket_qua


def liet_ke_nhom(duong_dan: str | Path) -> list[dict]:
    """Liệt kê các nhóm Zalo và số tin trong ngày của 1 tệp báo cáo thật."""
    tep = Path(duong_dan)
    if not _la_dinh_dang_that(tep):
        return []
    # Báo cáo Zalo Sync là bản lũy kế nhiều ngày: đếm toàn bộ tin trong tệp, không lọc theo ngày tên tệp.
    _, ds_nhom = _doc_bao_cao_that_noi_bo(tep, ngay_loc=None, an_danh=True)
    return ds_nhom


def _doc_bao_cao_cu_luong(
    cac_dong,
    ten_tep: str,
    ngay_loc: str | None,
    an_danh: bool,
) -> dict:
    ngay_tu_ten = _chuan_hoa_ngay(ten_tep)
    ngay_hien_hanh = ngay_tu_ten
    ngay_ket_qua = ngay_loc or ngay_tu_ten or ""

    danh_sach_tin: list[dict] = []
    so_loi_dong = 0

    for dong in cac_dong:
        trang_thai, ngay_dong, gio, nguoi, noi_dung = _phan_tich_dong(dong)
        if trang_thai == "bo_qua":
            continue
        if trang_thai == "ngay":
            ngay_hien_hanh = ngay_dong
            if not ngay_ket_qua and ngay_dong:
                ngay_ket_qua = ngay_dong
            continue
        if trang_thai == "loi":
            so_loi_dong += 1
            continue

        # trang_thai == "ok"
        ngay_tin = ngay_dong or ngay_hien_hanh
        if not ngay_ket_qua and ngay_tin:
            ngay_ket_qua = ngay_tin

        if ngay_loc is not None and ngay_tin != ngay_loc:
            continue

        if _la_tin_he_thong(nguoi, noi_dung):
            continue

        nguoi_ra = an_danh_nguoi(nguoi) if an_danh else nguoi
        danh_sach_tin.append(
            {
                "gio": gio,
                "nguon": "zalo",
                "nguoi": nguoi_ra,
                "noi_dung": noi_dung,
                "nhan": gan_nhan(noi_dung),
                "co_dinh_kem": _co_dinh_kem(noi_dung),
            }
        )

    return {
        "ngay": ngay_ket_qua,
        "so_tin": len(danh_sach_tin),
        "so_loi_dong": so_loi_dong,
        "tin": danh_sach_tin,
    }


def doc_bao_cao_van_ban(
    van_ban: str,
    *,
    ten_tep: str = "",
    ngay: str | None = None,
    an_danh: bool = False,
) -> tuple[dict, bool]:
    """Đọc báo cáo Zalo Markdown từ chuỗi trong RAM, trả về (ket_qua, la_dinh_dang_that)."""
    ngay_loc = _chuan_hoa_ngay(ngay) if ngay else None
    if ngay and ngay_loc is None:
        raise ValueError(f"Ngày không hợp lệ (cần YYYY-MM-DD): {ngay}")

    cac_dong = van_ban.splitlines()
    if _la_dinh_dang_that_luong(cac_dong):
        ket_qua, _ = _doc_bao_cao_that_luong(cac_dong, ten_tep, ngay_loc=ngay_loc, an_danh=an_danh)
        return ket_qua, True
    return _doc_bao_cao_cu_luong(cac_dong, ten_tep, ngay_loc=ngay_loc, an_danh=an_danh), False


def doc_bao_cao(
    duong_dan: str | Path,
    ngay: str | None = None,
    an_danh: bool = False,
) -> dict:
    """Đọc 1 tệp báo cáo Zalo Markdown và trả về dict theo hợp đồng Sổ công trường."""
    tep = Path(duong_dan)
    ngay_loc = _chuan_hoa_ngay(ngay) if ngay else None
    if ngay and ngay_loc is None:
        raise ValueError(f"Ngày không hợp lệ (cần YYYY-MM-DD): {ngay}")

    if _la_dinh_dang_that(tep):
        return doc_bao_cao_that(tep, ngay=ngay_loc, an_danh=an_danh)

    with tep.open("r", encoding="utf-8", errors="replace") as f:
        return _doc_bao_cao_cu_luong(f, tep.name, ngay_loc=ngay_loc, an_danh=an_danh)


def doc_thu_muc(
    thu_muc: str | Path,
    ngay: str,
    an_danh: bool = False,
) -> dict:
    """Đọc báo cáo cho một ngày cụ thể từ thư mục chứa các tệp DAILY_REPORT_*.md."""
    ngay_chuan = _chuan_hoa_ngay(ngay)
    if ngay_chuan is None:
        raise ValueError(f"Ngày không hợp lệ (cần YYYY-MM-DD): {ngay}")

    goc = Path(thu_muc)
    if not goc.is_dir():
        raise FileNotFoundError(f"Không tìm thấy thư mục: {goc}")

    ten_uu_tien = f"DAILY_REPORT_{ngay_chuan.replace('-', '')}.md"
    tep_uu_tien = goc / ten_uu_tien
    if tep_uu_tien.is_file():
        return doc_bao_cao(tep_uu_tien, ngay=ngay_chuan, an_danh=an_danh)

    # Nếu không có tệp trùng đúng tên ngày, quét các tệp .md trong thư mục
    tat_ca_tin: list[dict] = []
    tong_loi = 0
    for tep in sorted(goc.glob("*.md")):
        kq = doc_bao_cao(tep, ngay=ngay_chuan, an_danh=an_danh)
        tat_ca_tin.extend(kq["tin"])
        tong_loi += kq["so_loi_dong"]

    return {
        "ngay": ngay_chuan,
        "so_tin": len(tat_ca_tin),
        "so_loi_dong": tong_loi,
        "tin": tat_ca_tin,
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Đọc báo cáo Zalo hằng ngày (Markdown) sang JSON Sổ công trường."
    )
    parser.add_argument(
        "--thu-muc",
        required=True,
        help="Thư mục chứa các tệp DAILY_REPORT_YYYYMMDD.md",
    )
    parser.add_argument(
        "--ngay",
        required=True,
        help="Ngày cần lọc theo định dạng YYYY-MM-DD",
    )
    parser.add_argument(
        "--ra",
        required=True,
        help="Đường dẫn tệp JSON đầu ra",
    )
    parser.add_argument(
        "--an-danh",
        action="store_true",
        help="Băm/ẩn danh tên người gửi",
    )
    args = parser.parse_args(argv)

    try:
        ket_qua = doc_thu_muc(args.thu_muc, ngay=args.ngay, an_danh=args.an_danh)
    except (FileNotFoundError, PermissionError, ValueError) as exc:
        print(f"LỖI: {exc}", file=sys.stderr)
        return 1

    dich = Path(args.ra)
    dich.parent.mkdir(parents=True, exist_ok=True)
    dich.write_text(
        json.dumps(ket_qua, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Đã ghi {dich} (ngày {ket_qua['ngay']}: {ket_qua['so_tin']} tin, "
        f"{ket_qua['so_loi_dong']} lỗi dòng)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
