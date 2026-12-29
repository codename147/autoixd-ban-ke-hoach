"""Đọc và tổng hợp bản chụp yêu cầu Base Request."""

import json
import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = "base_request.v1"
SCHEMA_V2 = "base_request.v2"
BASE_HOST = "request.base.vn"
GIO_BASE = timezone(timedelta(hours=7))
CHUA_RO = "[?]"
NHOM = ("qua_han", "sap_han", "cho_lau", "con_lai")
_HANH_DONG = ("tao", "duyet", "tu_choi", "khac")
TRANG_THAI_CHO ={"chờ duyệt", "đang chờ duyệt", "quá hạn", "pending"}


def _doc_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError, RecursionError) as loi:
        raise ValueError("Không đọc được tệp JSON hợp lệ.") from loi


def _chuoi(value):
    return isinstance(value, str) and bool(value.strip())


def _link_hop_le(value, host=BASE_HOST):
    if value == CHUA_RO:
        return True
    if not _chuoi(value) or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme == "https" and url.netloc.lower() == host.lower() and url.path.startswith("/")
    except ValueError:
        return False


def _thoi_diem(value):
    result = datetime.fromisoformat(value)
    return result if result.tzinfo is not None else result.replace(tzinfo=GIO_BASE)


def _kiem_ngay(value, label, *, co_gio=False):
    if value == CHUA_RO:
        return
    try:
        if co_gio:
            _thoi_diem(value)
            if len(value) <= 10:
                raise ValueError
        else:
            date.fromisoformat(value)
    except (TypeError, ValueError) as loi:
        raise ValueError(f"{label} phải dùng ngày giờ ISO." if co_gio else
                         f"{label} phải dùng ngày ISO.") from loi


_THANG_EN = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _ngay_vn(value):
    """Đọc ngày giờ ở dạng ISO, 'HH:MM dd/mm/yyyy' hoặc 'HH:MM Dec 03, 2026'; không đọc được thì None."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.strip()).replace(tzinfo=None)
    except ValueError:
        pass
    gio = re.search(r"\b(\d{1,2}):(\d{2})\b", value)
    h, p = (int(gio[1]), int(gio[2])) if gio else (0, 0)
    ngay = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", value)
    if ngay:
        d, m, y = int(ngay[1]), int(ngay[2]), int(ngay[3])
    else:
        en = re.search(r"\b([A-Za-z]{3})[a-z]*\s+(\d{1,2}),?\s+(\d{4})\b", value)
        if not en or en[1].lower() not in _THANG_EN:
            return None
        d, m, y = int(en[2]), _THANG_EN[en[1].lower()], int(en[3])
    try:
        return datetime(y, m, d, h, p)
    except ValueError:
        return None


def _so_hoac_chua_ro(value):
    return value == CHUA_RO or (type(value) is int and value >= 0)


def _kiem_v2(data, mien_cho_phep):
    ids = set()
    for stt, row in enumerate(data["yeu_cau"], 1):
        nhan = f"Yêu cầu dòng {stt}"
        if not isinstance(row, dict):
            raise ValueError(f"{nhan} phải là một đối tượng.")
        for key in ("id", "tieu_de", "trang_thai", "nguoi_tao", "nhom",
                    "thoi_gian_tao", "cap_nhat", "han", "noi_dung"):
            if not _chuoi(row.get(key)):
                raise ValueError(f"{nhan} thiếu hoặc sai trường {key}.")
        if row["id"] != CHUA_RO and row["id"] in ids:
            raise ValueError(f"{nhan} có mã trùng.")
        ids.add(row["id"])
        if not _link_hop_le(row.get("link"), host=mien_cho_phep) or not _chuoi(row.get("link")):
            raise ValueError(f"{nhan} có liên kết không hợp lệ.")
        duyet = row.get("nguoi_xet_duyet")
        if not isinstance(duyet, list) or not all(map(_chuoi, duyet)):
            raise ValueError(f"{nhan} có danh sách nguoi_xet_duyet không hợp lệ.")
        for key in ("so_thao_luan", "so_dinh_kem_thao_luan"):
            if not _so_hoac_chua_ro(row.get(key)):
                raise ValueError(f"{nhan} có trường {key} không hợp lệ.")
        tep = row.get("tep")
        if not isinstance(tep, list) or any(
            not isinstance(t, dict) or not _chuoi(t.get("ten"))
            or not all(_chuoi(t.get(k)) for k in ("dung_luong", "thoi_gian"))
            for t in tep
        ):
            raise ValueError(f"{nhan} có danh sách tep không hợp lệ.")
        tl = row.get("thao_luan")
        if not isinstance(tl, list) or any(
            not isinstance(t, dict) or not all(_chuoi(t.get(k)) for k in ("nguoi", "gio", "noi_dung"))
            or not _so_hoac_chua_ro(t.get("so_dinh_kem"))
            for t in tl
        ):
            raise ValueError(f"{nhan} có danh sách thao_luan không hợp lệ.")
        moc = row.get("moc", [])  # tuỳ chọn: bản v2 cũ không có
        if not isinstance(moc, list) or any(
            not isinstance(m, dict) or not all(_chuoi(m.get(k)) for k in ("gio", "hanh_dong", "ai", "mo_ta"))
            or m["hanh_dong"] not in _HANH_DONG
            for m in moc
        ):
            raise ValueError(f"{nhan} có danh sách moc không hợp lệ.")
    canh_bao = data.get("canh_bao", [])
    if not isinstance(canh_bao, list) or not all(isinstance(c, str) for c in canh_bao):
        raise ValueError("Trường canh_bao phải là danh sách chuỗi.")
    return data


def _v2_sang_v1(row):
    """Quy một yêu cầu v2 về các trường v1 để dùng chung tong_hop/xuat_xlsx/xuat_html."""
    moc = _ngay_vn(row["han"])
    return {
        "id": row["id"], "tieu_de": row["tieu_de"], "trang_thai": row["trang_thai"],
        "nguoi_tao": row["nguoi_tao"], "nguoi_duyet": row["nguoi_xet_duyet"] or [CHUA_RO],
        "han_duyet": moc.date().isoformat() if moc else CHUA_RO,
        "tin_cuoi_gio": CHUA_RO, "link": row["link"], "so_thao_luan": row["so_thao_luan"],
        "tep": [{"ten": t["ten"], "link": CHUA_RO} for t in row["tep"]],
    }


def _kiem_data(data, mien_cho_phep=BASE_HOST):
    if isinstance(data, dict) and data.get("schema") == SCHEMA_V2:
        if not isinstance(data.get("yeu_cau"), list):
            raise ValueError("Trường yeu_cau phải là danh sách.")
        _kiem_ngay(data.get("ngay_lay"), "Trường ngay_lay",
                   co_gio=len(str(data.get("ngay_lay"))) > 10)
        return _kiem_v2(data, mien_cho_phep)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ValueError(f"Cần JSON có schema {SCHEMA} hoặc {SCHEMA_V2}.")
    if not isinstance(data.get("yeu_cau"), list):
        raise ValueError("Trường yeu_cau phải là danh sách.")
    _kiem_ngay(data.get("ngay_lay"), "Trường ngay_lay",
              co_gio=len(str(data.get("ngay_lay"))) > 10)
    ids = set()
    for stt, row in enumerate(data["yeu_cau"], 1):
        nhan = f"Yêu cầu dòng {stt}"
        if not isinstance(row, dict):
            raise ValueError(f"{nhan} phải là một đối tượng.")
        for key in ("id", "tieu_de", "trang_thai", "nguoi_tao"):
            if not _chuoi(row.get(key)):
                raise ValueError(f"{nhan} thiếu hoặc sai trường {key}.")
        if row["id"] != CHUA_RO and row["id"] in ids:
            raise ValueError(f"{nhan} có mã trùng.")
        ids.add(row["id"])
        duyet = row.get("nguoi_duyet")
        if not isinstance(duyet, list) or not all(map(_chuoi, duyet)):
            raise ValueError(f"{nhan} có danh sách nguoi_duyet không hợp lệ.")
        _kiem_ngay(row.get("han_duyet"), f"{nhan}, trường han_duyet")
        _kiem_ngay(row.get("tin_cuoi_gio"), f"{nhan}, trường tin_cuoi_gio", co_gio=True)
        so = row.get("so_thao_luan")
        if so != CHUA_RO and (type(so) is not int or so < 0):
            raise ValueError(f"{nhan} có số thảo luận không hợp lệ.")
        if not _link_hop_le(row.get("link"), host=mien_cho_phep):
            raise ValueError(f"{nhan} có liên kết không hợp lệ.")
        tep = row.get("tep")
        if tep == CHUA_RO:
            continue
        if not isinstance(tep, list) or any(
            not isinstance(t, dict) or not _chuoi(t.get("ten")) or not _link_hop_le(t.get("link"), host=mien_cho_phep)
            for t in tep
        ):
            raise ValueError(f"{nhan} có tệp đính kèm hoặc liên kết không hợp lệ.")
    return data


def doc(duong_dan, mien_cho_phep=BASE_HOST) -> dict:
    """Kiểm cấu trúc và trả về JSON base_request.v1 hoặc v2."""
    return _kiem_data(_doc_json(duong_dan), mien_cho_phep=mien_cho_phep)


def tong_hop(data, ngay_hom_nay=None, nguong_sap_han=2, nguong_cho_lau_gio=72, mien_cho_phep=BASE_HOST) -> dict:
    """Nhóm yêu cầu đang chờ, ưu tiên hạn, rồi đến thời gian chờ."""
    _kiem_data(data, mien_cho_phep=mien_cho_phep)
    if ngay_hom_nay is None:
        moc = datetime.now(GIO_BASE)
    elif isinstance(ngay_hom_nay, datetime):
        moc = _thoi_diem(ngay_hom_nay.isoformat())
    elif isinstance(ngay_hom_nay, date):
        moc = datetime.combine(ngay_hom_nay, time.min, GIO_BASE)
    else:
        moc = _thoi_diem(ngay_hom_nay)
    moc = moc.astimezone(GIO_BASE)
    rows = []
    nguon = data["yeu_cau"]
    if data["schema"] == SCHEMA_V2:
        nguon = [_v2_sang_v1(r) for r in nguon]
    for row in nguon:
        if row["trang_thai"].strip().casefold() not in TRANG_THAI_CHO:
            continue
        han = row["han_duyet"]
        con = None if han == CHUA_RO else (date.fromisoformat(han) - moc.date()).days
        tin = row["tin_cuoi_gio"]
        if row["trang_thai"].strip().casefold() == "quá hạn" and con is None or con is not None and con < 0:
            nhom = "qua_han"
        elif con is not None and con <= nguong_sap_han:
            nhom = "sap_han"
        elif tin != CHUA_RO and (moc - _thoi_diem(tin)) >= timedelta(hours=nguong_cho_lau_gio):
            nhom = "cho_lau"
        else:
            nhom = "con_lai"
        rows.append({**row, "nhom": nhom, "con_lai_ngay": con})
    rows.sort(key=lambda row: (row["con_lai_ngay"] is None, 0 if row["con_lai_ngay"] is None else row["con_lai_ngay"]))
    groups = {nhom: [row for row in rows if row["nhom"] == nhom] for nhom in NHOM}
    return {"ngay_lay": data["ngay_lay"], "yeu_cau": rows, "tong": len(rows), **groups}


def chuyen_tu_du_lieu_cu(duong_dan, mien_cho_phep=BASE_HOST) -> dict:
    """Đọc một bản chụp cũ, hoặc bản mới nhất trong thư mục data."""
    path = Path(duong_dan)
    if path.is_dir():
        files = sorted(path.glob("*_danh_sach.json"))
        if not files:
            raise ValueError("Không tìm thấy bản chụp *_danh_sach.json.")
        path = files[-1]
    raw = _doc_json(path)
    if isinstance(raw, dict) and raw.get("schema") in (SCHEMA, SCHEMA_V2):
        return _kiem_data(raw, mien_cho_phep=mien_cho_phep)
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        raise ValueError("Bản chụp cũ thiếu danh sách items.")
    rows = []
    for item in raw["items"]:
        if not isinstance(item, dict):
            raise ValueError("Yêu cầu trong bản chụp cũ phải là một đối tượng.")
        ma = item.get("id")
        ma_str = str(ma).strip() if _chuoi(ma) or type(ma) is int else CHUA_RO
        so = item.get("cmt")
        link = item.get("link", item.get("url"))
        if not link and ma_str != CHUA_RO and re.fullmatch(r"[A-Za-z0-9_-]+", ma_str):
            link = f"https://{mien_cho_phep}/home?request={ma_str}"
        full = item.get("full")
        title = re.split(r"\s{2,}Nhóm:\s*", full, maxsplit=1)[0].strip() if _chuoi(full) else ""
        rows.append({
            "id": ma_str,
            "tieu_de": title or CHUA_RO,
            "trang_thai": item.get("status") or CHUA_RO,
            "nguoi_tao": item.get("creator") or CHUA_RO,
            "nguoi_duyet": [CHUA_RO],
            "han_duyet": CHUA_RO,
            "tin_cuoi_gio": CHUA_RO,
            "so_thao_luan": int(so) if re.fullmatch(r"[0-9]{1,15}", str(so).strip()) else CHUA_RO,
            "link": link if _link_hop_le(link, host=mien_cho_phep) else CHUA_RO,
            "tep": CHUA_RO,
        })
    return _kiem_data({"schema": SCHEMA, "ngay_lay": raw.get("lay_luc") or CHUA_RO, "yeu_cau": rows}, mien_cho_phep=mien_cho_phep)



_COT_BAO_CAO = (
    "STT", "Tiêu đề", "Trạng thái", "Người tạo", "Người duyệt", "Hạn duyệt",
    "Còn lại (ngày)", "Tin cuối (giờ)", "Số thảo luận", "Liên kết",
)
_COT_TEP = ("Mã yêu cầu", "Tiêu đề", "Tên tệp", "Liên kết")
_MAU_HANG = {"qua_han": "FDE8E7", "sap_han": "FFF0DD"}
_NHAN_NHOM = {
    "qua_han": "Quá hạn", "sap_han": "Sắp hạn", "cho_lau": "Chờ lâu", "con_lai": "Còn lại",
}


def _gia_tri_hang(stt, yeu_cau):
    return (
        stt, yeu_cau["tieu_de"], yeu_cau["trang_thai"], yeu_cau["nguoi_tao"],
        ", ".join(yeu_cau["nguoi_duyet"]), yeu_cau["han_duyet"],
        yeu_cau["con_lai_ngay"], yeu_cau["tin_cuoi_gio"],
        yeu_cau["so_thao_luan"], yeu_cau["link"],
    )


def _hang_tep(cac_yeu_cau):
    for yeu_cau in cac_yeu_cau:
        for tep in yeu_cau["tep"] if yeu_cau["tep"] != CHUA_RO else ():
            yield yeu_cau["id"], yeu_cau["tieu_de"], tep["ten"], tep["link"]


def _ngay_excel(gia_tri, co_gio=False):
    if not gia_tri or gia_tri == "[?]":
        return gia_tri
    if not co_gio:
        return date.fromisoformat(gia_tri[:10])
    moc = datetime.fromisoformat(gia_tri.replace("Z", "+00:00"))
    if moc.tzinfo is not None:
        moc = moc.astimezone(GIO_BASE)
    return moc.replace(tzinfo=None)


def xuat_xlsx(data, ra, ngay_hom_nay=None, mien_cho_phep=BASE_HOST) -> Path:
    """Xuất danh sách chờ duyệt và các tệp đi kèm."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    def ghi_hang(sheet, gia_tri):
        sheet.append(gia_tri)
        hang = sheet[sheet.max_row]
        for o in hang:
            if isinstance(o.value, str):
                o.data_type = "s"
            o.alignment = Alignment(vertical="top", wrap_text=True)
        return hang

    def dinh_dang(sheet, hang_cot, do_rong):
        sheet.freeze_panes = f"A{hang_cot + 1}"
        cot_cuoi = get_column_letter(len(do_rong))
        sheet.auto_filter.ref = f"A{hang_cot}:{cot_cuoi}{sheet.max_row}"
        for o, rong in zip(sheet[hang_cot], do_rong):
            o.font = Font(bold=True, color="FFFFFF")
            o.fill = PatternFill("solid", fgColor="23405B")
            sheet.column_dimensions[o.column_letter].width = rong

    def gan_link(o, link):
        if link and link != "[?]":
            o.hyperlink = link
            o.font = Font(color="075985", underline="single")

    cac_yeu_cau = tong_hop(data, ngay_hom_nay=ngay_hom_nay, mien_cho_phep=mien_cho_phep)["yeu_cau"]
    sach = Workbook()
    # Ghi trường rỗng để trình đọc không gán tác giả mặc định.
    sach.properties.creator = ""
    sach.properties.lastModifiedBy = None
    sach.properties.title = ""
    tong = sach.active
    tong.title = "Tổng hợp"
    ngay_lay = data["ngay_lay"]
    co_gio_lay = isinstance(ngay_lay, str) and ngay_lay != CHUA_RO and len(ngay_lay) > 10
    tong.append(("Ngày lấy dữ liệu", _ngay_excel(ngay_lay, co_gio=co_gio_lay)))
    tong["B1"].number_format = "dd/mm/yyyy hh:mm" if co_gio_lay else "dd/mm/yyyy"
    tong["A1"].font = Font(bold=True)
    tong.append(_COT_BAO_CAO)
    for stt, yeu_cau in enumerate(cac_yeu_cau, 1):
        gia_tri = list(_gia_tri_hang(stt, yeu_cau))
        gia_tri[5] = _ngay_excel(gia_tri[5])
        gia_tri[7] = _ngay_excel(gia_tri[7], co_gio=True)
        hang = ghi_hang(tong, gia_tri)
        for cot in (0, 6, 8):
            hang[cot].number_format = "0"
        hang[5].number_format = "dd/mm/yyyy"
        hang[7].number_format = "dd/mm/yyyy hh:mm"
        mau = _MAU_HANG.get(yeu_cau["nhom"])
        if mau:
            for o in hang:
                o.fill = PatternFill("solid", fgColor=mau)
        gan_link(hang[1], yeu_cau["link"])
        gan_link(hang[9], yeu_cau["link"])
    dinh_dang(tong, 2, (19, 46, 22, 25, 32, 16, 18, 23, 17, 43))

    kem = sach.create_sheet("Tệp đính kèm")
    kem.append(_COT_TEP)
    for gia_tri in _hang_tep(cac_yeu_cau):
        hang = ghi_hang(kem, gia_tri)
        gan_link(hang[3], gia_tri[3])
    dinh_dang(kem, 1, (17, 46, 40, 43))
    dich = Path(ra)
    dich.parent.mkdir(parents=True, exist_ok=True)
    sach.save(dich)
    return dich


def _chuan_ten(ten):
    return " ".join(unicodedata.normalize("NFC", str(ten)).split()).casefold()


def _han_ngay(value):
    """Hạn chỉ có ngày thì tính đến hết ngày đó."""
    ket = _ngay_vn(value)
    if ket and not re.search(r"\d{1,2}:\d{2}", str(value)):
        ket = ket.replace(hour=23, minute=59)
    return ket


def _gio_giua(a, b):
    return round((b - a).total_seconds() / 3600, 1) if a and b else None


def _tb_max(gio):
    gio = [g for g in gio if g is not None]
    return {"so_luong": 0, "gio_xu_ly_tb": round(sum(gio) / len(gio), 1) if gio else None,
            "gio_xu_ly_max": max(gio) if gio else None}


def tong_hop_tien_do(data, bay_gio=None, nguong_cho_lau_gio=72, *, mien_cho_phep=BASE_HOST) -> dict:
    """Mỗi đề xuất một dòng: tiến độ duyệt và thời gian xử lý/chờ; giờ là giờ địa phương, không múi giờ."""
    _kiem_data(data, mien_cho_phep=mien_cho_phep)
    if isinstance(bay_gio, str):
        bay_gio = _ngay_vn(bay_gio)
    bay_gio = bay_gio.replace(tzinfo=None) if bay_gio else datetime.now()
    dong = []
    for r in data["yeu_cau"]:
        ds = [t for t in r.get("nguoi_xet_duyet", r.get("nguoi_duyet")) or [] if t != CHUA_RO]
        da = {}  # tên chuẩn hoá -> (tên, kết quả, giờ), mốc sau đè mốc trước
        for m in (r.get("moc") or []) if data.get("schema") == SCHEMA_V2 else []:  # v1: "moc" là trường ngoài schema, bỏ qua
            if m["hanh_dong"] in ("duyet", "tu_choi") and m["ai"] != CHUA_RO:
                da[_chuan_ten(m["ai"])] = (m["ai"], m["hanh_dong"], _ngay_vn(m["gio"]))
        tt = _chuan_ten(r["trang_thai"])
        chap_thuan, tu_choi = tt == "đã chấp thuận", "từ chối" in tt
        ds_chuan = {_chuan_ten(t) for t in ds}
        chi_tiet = [(t, *(da[_chuan_ten(t)][1:] if _chuan_ten(t) in da else ("chua", None))) for t in ds]
        chi_tiet += [v for k, v in da.items() if k not in ds_chuan]
        so_da = sum(1 for c in chi_tiet if c[1] == "duyet")
        gio_duyet = [c[2] for c in chi_tiet if c[1] == "duyet" and c[2]]
        ngay_tao, han = _ngay_vn(r.get("thoi_gian_tao")), _han_ngay(r.get("han", r.get("han_duyet")))
        xong = max(gio_duyet) if chap_thuan and gio_duyet else None
        chua_xong = not chap_thuan and not tu_choi
        da_cho = _gio_giua(ngay_tao, bay_gio) if chua_xong else None
        if chua_xong:
            qua_han = bay_gio > han if han else None
        else:
            qua_han = xong > han if xong and han else None
        tl = r.get("so_thao_luan")
        dong.append({
            "ma": r["id"], "tieu_de": r["tieu_de"], "nhom": r.get("nhom", CHUA_RO), "nguoi_tao": r["nguoi_tao"],
            "ngay_tao": ngay_tao, "han": han, "trang_thai": r["trang_thai"],
            "so_da_duyet": so_da, "tong_nguoi_duyet": len(ds),
            "ti_le": 100 if chap_thuan else (round(min(so_da / len(ds), 1) * 100, 1) if ds else None),
            "dang_cho": [] if chap_thuan or tu_choi else [c[0] for c in chi_tiet if c[1] == "chua"],
            "gio_duyet_xong": xong, "gio_xu_ly": _gio_giua(ngay_tao, xong), "gio_da_cho": da_cho,
            "cho_lau": da_cho is not None and da_cho > nguong_cho_lau_gio, "qua_han": qua_han,
            "so_thao_luan": tl, "so_tep": len(r["tep"]) if isinstance(r.get("tep"), list) else 0,
            "chi_tiet_duyet": chi_tiet, "tu_choi": tu_choi,
        })

    def theo(khoa):
        ket = {}
        for d in dong:
            ket.setdefault(d[khoa], []).append(d["gio_xu_ly"])
        return {k: {**_tb_max(v), "so_luong": len(v)} for k, v in ket.items()}

    xu_ly = [d["gio_xu_ly"] for d in dong if d["gio_xu_ly"] is not None]
    cho = [d["gio_da_cho"] for d in dong if d["gio_da_cho"] is not None]
    thong_ke = {
        "tong": len(dong),
        "cho_duyet": sum(1 for d in dong if not d["tu_choi"] and _chuan_ten(d["trang_thai"]) != "đã chấp thuận"),
        "da_chap_thuan": sum(1 for d in dong if _chuan_ten(d["trang_thai"]) == "đã chấp thuận"),
        "da_tu_choi": sum(1 for d in dong if d["tu_choi"]),
        "qua_han": sum(1 for d in dong if d["qua_han"] is True),
        "gio_xu_ly_tb": round(sum(xu_ly) / len(xu_ly), 1) if xu_ly else None,
        "cho_lau_nhat": max(cho) if cho else None,
        "theo_nhom": theo("nhom"), "theo_nguoi_tao": theo("nguoi_tao"),
    }
    return {"dong": dong, "thong_ke": thong_ke}


_COT_TIEN_DO = (
    "Mã", "Tiêu đề", "Nhóm", "Người tạo", "Ngày tạo", "Hạn", "Trạng thái", "Tiến độ duyệt",
    "Đang chờ ai", "Giờ duyệt xong", "Thời gian xử lý (giờ)", "Đã chờ (giờ)", "Quá hạn",
    "Thảo luận", "Tệp",
)
_KQ_DUYET = {"duyet": "Đã duyệt", "tu_choi": "Từ chối", "chua": "Chưa duyệt"}


def xuat_xlsx_tien_do(data, ra, bay_gio=None, *, mien_cho_phep=BASE_HOST) -> Path:
    """Xuất bảng tổng hợp tiến độ duyệt: một đề xuất một dòng (+ sheet người duyệt, thống kê)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    kq = tong_hop_tien_do(data, bay_gio=bay_gio, mien_cho_phep=mien_cho_phep)
    co_ngay = sorted((d for d in kq["dong"] if d["ngay_tao"]), key=lambda d: d["ngay_tao"], reverse=True)
    dong = co_ngay + [d for d in kq["dong"] if not d["ngay_tao"]]
    sach = Workbook()
    sach.properties.creator = ""
    sach.properties.lastModifiedBy = None
    sach.properties.title = ""

    def ghi(sheet, gia_tri):
        sheet.append(gia_tri)
        hang = sheet[sheet.max_row]
        for o in hang:
            if isinstance(o.value, str):
                o.data_type = "s"  # không để chuỗi bắt đầu bằng "=" thành công thức
            o.alignment = Alignment(vertical="top", wrap_text=True)
        return hang

    def dau_bang(sheet, hang_cot, do_rong):
        sheet.freeze_panes = f"A{hang_cot + 1}"
        sheet.auto_filter.ref = f"A{hang_cot}:{get_column_letter(len(do_rong))}{max(sheet.max_row, hang_cot)}"
        for o, rong in zip(sheet[hang_cot], do_rong):
            o.font = Font(bold=True, color="FFFFFF")
            o.fill = PatternFill("solid", fgColor="23405B")
            sheet.column_dimensions[o.column_letter].width = rong

    def chu_ti_le(d):
        if d["tu_choi"]:
            return "Từ chối"
        if d["ti_le"] is None:
            return ""
        if _chuan_ten(d["trang_thai"]) == "đã chấp thuận":
            return "100%"
        return f"{d['so_da_duyet']}/{d['tong_nguoi_duyet']} ({d['ti_le']:g}%)"

    tong = sach.active
    tong.title = "Tổng hợp"
    tong.append(_COT_TIEN_DO)
    for d in dong:
        qh = {True: "Có", False: "Không"}.get(d["qua_han"], "")
        hang = ghi(tong, [
            d["ma"], d["tieu_de"], d["nhom"], d["nguoi_tao"], d["ngay_tao"], d["han"], d["trang_thai"],
            chu_ti_le(d), ", ".join(d["dang_cho"]), d["gio_duyet_xong"], d["gio_xu_ly"], d["gio_da_cho"],
            qh, d["so_thao_luan"], d["so_tep"],
        ])
        for cot in (4, 5, 9):
            hang[cot].number_format = "dd/mm/yyyy hh:mm"
        if qh == "Có":
            hang[12].fill = PatternFill("solid", fgColor="FDE8E7")
        if d["cho_lau"]:
            hang[11].fill = PatternFill("solid", fgColor="FFF0DD")
    dau_bang(tong, 1, (14, 46, 22, 24, 17, 17, 20, 16, 30, 17, 14, 12, 10, 10, 8))

    nd = sach.create_sheet("Người duyệt")
    nd.append(("Mã", "Tiêu đề", "Người duyệt", "Kết quả", "Giờ duyệt"))
    for d in dong:
        for ten, ket, gio in d["chi_tiet_duyet"]:
            hang = ghi(nd, [d["ma"], d["tieu_de"], ten, _KQ_DUYET.get(ket, "Chưa duyệt"), gio])
            hang[4].number_format = "dd/mm/yyyy hh:mm"
    dau_bang(nd, 1, (14, 46, 28, 14, 17))

    tk = sach.create_sheet("Thống kê")
    s = kq["thong_ke"]
    for nhan, khoa in (("Tổng số đề xuất", "tong"), ("Đang chờ duyệt", "cho_duyet"),
                       ("Đã chấp thuận", "da_chap_thuan"), ("Đã từ chối", "da_tu_choi"),
                       ("Quá hạn", "qua_han"), ("Thời gian xử lý trung bình (giờ)", "gio_xu_ly_tb"),
                       ("Chờ lâu nhất (giờ)", "cho_lau_nhat")):
        ghi(tk, [nhan, s[khoa]])
        tk.cell(tk.max_row, 1).font = Font(bold=True)
    for ten_bang, khoa in (("Theo nhóm", "theo_nhom"), ("Theo người tạo", "theo_nguoi_tao")):
        tk.append(())
        hang = ghi(tk, [ten_bang, "Số lượng", "Xử lý TB (giờ)", "Xử lý lâu nhất (giờ)"])
        for o in hang:
            o.font = Font(bold=True, color="FFFFFF")
            o.fill = PatternFill("solid", fgColor="23405B")
        for ten, v in s[khoa].items():
            ghi(tk, [ten, v["so_luong"], v["gio_xu_ly_tb"], v["gio_xu_ly_max"]])
    for cot, rong in zip("ABCD", (36, 12, 16, 20)):
        tk.column_dimensions[cot].width = rong
    tong.column_dimensions["B"].width = 46

    dich = Path(ra)
    dich.parent.mkdir(parents=True, exist_ok=True)
    sach.save(dich)
    return dich


def xuat_html(data, ra, ngay_hom_nay=None, mien_cho_phep=BASE_HOST) -> Path:
    """Xuất một trang báo cáo tự chứa, sắp xếp cột, lọc và in khổ ngang."""
    from html import escape

    def noi_dung(gia_tri):
        return "[?]" if gia_tri is None else escape(str(gia_tri), quote=True)

    def lien_ket(nhan, url):
        if not url or url == "[?]":
            return noi_dung(nhan)
        return f'<a href="{noi_dung(url)}" target="_blank" rel="noopener">{noi_dung(nhan)}</a>'

    def khoa_sap(gia_tri, kieu):
        if gia_tri is None or gia_tri == CHUA_RO:
            return ""
        if kieu == "so":
            return str(gia_tri)
        return str(gia_tri).casefold()

    ket_qua = tong_hop(data, ngay_hom_nay=ngay_hom_nay, mien_cho_phep=mien_cho_phep)
    cac_yeu_cau = ket_qua["yeu_cau"]
    kieu_cot = ("so", "chu", "chu", "chu", "chu", "chu", "so", "chu", "so", "chu")
    cac_hang = []
    for stt, yeu_cau in enumerate(cac_yeu_cau, 1):
        gia_tri = _gia_tri_hang(stt, yeu_cau)
        cac_o = [noi_dung(gi) for gi in gia_tri]
        cac_o[1] = lien_ket(gia_tri[1], yeu_cau["link"])
        cac_o[2] += f'<br><span class="nhan nhan-{yeu_cau["nhom"]}">{_NHAN_NHOM[yeu_cau["nhom"]]}</span>'
        cac_o[9] = lien_ket(gia_tri[9], yeu_cau["link"])
        o_html = "".join(
            f'<td data-sort="{noi_dung(khoa_sap(gi, kieu))}">{o}</td>'
            for o, gi, kieu in zip(cac_o, gia_tri, kieu_cot)
        )
        duyet_txt = noi_dung(", ".join(yeu_cau["nguoi_duyet"]).casefold())
        cac_hang.append(
            f'<tr class="{yeu_cau["nhom"]}" data-nhom="{yeu_cau["nhom"]}" data-duyet="{duyet_txt}">{o_html}</tr>'
        )

    hang_tep = []
    for ma, tieu_de, ten, url in _hang_tep(cac_yeu_cau):
        cac_o = [noi_dung(ma), noi_dung(tieu_de), noi_dung(ten), lien_ket(url, url)]
        hang_tep.append("<tr>" + "".join(f"<td>{o}</td>" for o in cac_o) + "</tr>")

    dau_chinh = "".join(
        f'<th scope="col" data-col="{i}" data-kieu="{kieu}" role="button" tabindex="0">{noi_dung(nhan)} <span class="mui-ten" aria-hidden="true">⇅</span></th>'
        for i, (nhan, kieu) in enumerate(zip(_COT_BAO_CAO, kieu_cot))
    )
    dau_tep = "".join(f'<th scope="col">{noi_dung(nhan)}</th>' for nhan in _COT_TEP)

    html = f"""<!doctype html>
<html lang="vi">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Yêu cầu Base chờ duyệt</title>
<style>
@page {{size: A4 landscape; margin: 12mm}}
body {{font: 14px/1.5 system-ui, -apple-system, sans-serif; margin: 1.5rem; color: #172b41; background: #f4f7fb}}
h1 {{margin: 0 0 .25rem; font-size: 1.4rem}}
.tom-tat {{display: flex; flex-wrap: wrap; gap: .75rem; margin: 1rem 0}}
.the {{background: #fff; border: 1px solid #d5dce6; border-radius: 8px; padding: .6rem .9rem; min-width: 110px}}
.the strong {{display: block; font-size: 1.35rem}}
.the-qua-han strong {{color: #b42318}}
.the-sap-han strong {{color: #b54708}}
.thanh-loc {{display: flex; flex-wrap: wrap; gap: .6rem; align-items: center; margin: .75rem 0 1rem}}
.thanh-loc input, .thanh-loc select {{font: inherit; padding: .45rem .65rem; border: 1px solid #b9c5d4; border-radius: 6px; background: #fff}}
.thanh-loc input {{min-width: 240px; flex: 1; max-width: 420px}}
.cuon {{overflow-x: auto; border: 1px solid #d5dce6; border-radius: 8px; background: #fff}}
table {{width: 100%; border-collapse: collapse; background: #fff}}
th, td {{padding: .55rem .65rem; border-bottom: 1px solid #d5dce6; text-align: left; vertical-align: top}}
th {{background: #23405b; color: #fff; white-space: nowrap; user-select: none}}
#bang-chinh th {{cursor: pointer}}
#bang-chinh th:hover {{background: #1a3147}}
.mui-ten {{opacity: .7; font-size: .85em}}
a {{color: #075985; overflow-wrap: anywhere}}
.qua_han {{background: #{_MAU_HANG["qua_han"]}}}
.sap_han {{background: #{_MAU_HANG["sap_han"]}}}
.nhan {{display: inline-block; margin-top: .2rem; padding: .1rem .45rem; border-radius: 999px; font-size: .78rem; font-weight: 600}}
.nhan-qua_han {{background: #f8b4b4; color: #7f1d1d}}
.nhan-sap_han {{background: #fed7aa; color: #7c2d12}}
.nhan-cho_lau {{background: #e2e8f0; color: #334155}}
.nhan-con_lai {{background: #dbeafe; color: #1e3a8a}}
@media print {{
  body {{margin: 0; background: #fff; font-size: 11px}}
  .thanh-loc {{display: none}}
  .cuon {{overflow: visible; border: none}}
  .mui-ten {{display: none}}
  tr {{page-break-inside: avoid}}
}}
</style>
<main>
<h1>Yêu cầu Base chờ duyệt</h1>
<p>Ngày lấy dữ liệu: {noi_dung(data["ngay_lay"])} · <span id="dem-hien-thi">{len(cac_yeu_cau)}</span>/{len(cac_yeu_cau)} yêu cầu</p>
<div class="tom-tat">
  <div class="the the-qua-han"><span>Quá hạn</span><strong>{len(ket_qua["qua_han"])}</strong></div>
  <div class="the the-sap-han"><span>Sắp hạn</span><strong>{len(ket_qua["sap_han"])}</strong></div>
  <div class="the"><span>Chờ lâu</span><strong>{len(ket_qua["cho_lau"])}</strong></div>
  <div class="the"><span>Tổng chờ duyệt</span><strong>{ket_qua["tong"]}</strong></div>
</div>
<div class="thanh-loc">
  <input id="loc-tu-khoa" type="search" placeholder="Lọc theo tiêu đề, người tạo, người duyệt..." aria-label="Lọc yêu cầu">
  <select id="loc-nhom" aria-label="Lọc theo nhóm">
    <option value="">Tất cả nhóm</option>
    <option value="qua_han">Quá hạn</option>
    <option value="sap_han">Sắp hạn</option>
    <option value="cho_lau">Chờ lâu</option>
    <option value="con_lai">Còn lại</option>
  </select>
</div>
<div class="cuon"><table id="bang-chinh"><thead><tr>{dau_chinh}</tr></thead><tbody>{"".join(cac_hang)}</tbody></table></div>
<h2>Tệp đính kèm</h2>
<div class="cuon"><table id="bang-tep"><thead><tr>{dau_tep}</tr></thead><tbody>{"".join(hang_tep)}</tbody></table></div>
</main>
<script>
(() => {{
  const bang = document.getElementById("bang-chinh");
  if (!bang) return;
  const tbody = bang.tBodies[0];
  const oLoc = document.getElementById("loc-tu-khoa");
  const oNhom = document.getElementById("loc-nhom");
  const oDem = document.getElementById("dem-hien-thi");
  const capNhatLoc = () => {{
    const tu = (oLoc ? oLoc.value : "").trim().toLowerCase();
    const nhom = oNhom ? oNhom.value : "";
    let hien = 0;
    for (const tr of tbody.rows) {{
      const khopNhom = !nhom || tr.dataset.nhom === nhom;
      const khopTu = !tu || tr.textContent.toLowerCase().includes(tu);
      const ok = khopNhom && khopTu;
      tr.style.display = ok ? "" : "none";
      if (ok) hien++;
    }}
    if (oDem) oDem.textContent = String(hien);
  }};
  if (oLoc) oLoc.addEventListener("input", capNhatLoc);
  if (oNhom) oNhom.addEventListener("change", capNhatLoc);
  let cotDangSap = -1, chieu = 1;
  const sapXep = (th) => {{
    const cot = Number(th.dataset.col);
    const kieu = th.dataset.kieu;
    chieu = cotDangSap === cot ? -chieu : 1;
    cotDangSap = cot;
    const rows = Array.from(tbody.rows);
    rows.sort((a, b) => {{
      const va = (a.cells[cot] && a.cells[cot].dataset.sort) || "";
      const vb = (b.cells[cot] && b.cells[cot].dataset.sort) || "";
      if (!va && !vb) return 0;
      if (!va) return 1;
      if (!vb) return -1;
      if (kieu === "so") return (Number(va) - Number(vb)) * chieu;
      return va.localeCompare(vb, "vi") * chieu;
    }});
    for (const r of rows) tbody.appendChild(r);
  }};
  for (const th of bang.querySelectorAll("thead th")) {{
    th.addEventListener("click", () => sapXep(th));
    th.addEventListener("keydown", (e) => {{
      if (e.key === "Enter" || e.key === " ") {{ e.preventDefault(); sapXep(th); }}
    }});
  }}
}})();
</script>
</html>
"""
    dich = Path(ra)
    dich.parent.mkdir(parents=True, exist_ok=True)
    dich.write_text(html, encoding="utf-8")
    return dich


def _md(value):
    """Chuỗi an toàn cho Markdown: không để HTML thô lọt vào."""
    if value is None:
        return CHUA_RO
    return str(value).replace("<", "\\<").replace(">", "\\>")


def _md_khoi(value):
    """Nhiều dòng thành khối trích dẫn, giữ nguyên xuống dòng."""
    dong = _md(value).splitlines() or [CHUA_RO]
    return "\n".join(f"> {d}" if d.strip() else ">" for d in dong)


def xuat_md(data, ra, ngay_hom_nay=None, mien_cho_phep=BASE_HOST) -> Path:
    """Xuất một tệp Markdown, các đề xuất theo thời gian tạo tăng dần (v2 đầy đủ, v1 các trường có sẵn)."""
    _kiem_data(data, mien_cho_phep=mien_cho_phep)
    if ngay_hom_nay is None:
        ngay = datetime.now(GIO_BASE).date().isoformat()
    else:
        ngay = ngay_hom_nay.isoformat()[:10] if isinstance(ngay_hom_nay, date) else str(ngay_hom_nay)[:10]
    rows = sorted(data["yeu_cau"], key=lambda r: (
        (m := _ngay_vn(r.get("thoi_gian_tao"))) is None, m or datetime.min))
    out = [f"# Base Request - tổng hợp {_md(ngay)}", ""]
    for stt, r in enumerate(rows, 1):
        duyet = r.get("nguoi_xet_duyet", r.get("nguoi_duyet")) or [CHUA_RO]
        out += [
            f"## {stt}. {_md(' '.join(str(r['tieu_de']).split()))}", "",
            f"- Mã: {_md(r['id'])}",
            f"- Liên kết: {_md(r['link'])}",
            f"- Trạng thái: {_md(r['trang_thai'])}",
            f"- Người tạo: {_md(r['nguoi_tao'])}",
            f"- Nhóm: {_md(r.get('nhom'))}",
            f"- Thời gian tạo: {_md(r.get('thoi_gian_tao'))}",
            f"- Hạn: {_md(r.get('han', r.get('han_duyet')))}",
            f"- Người xét duyệt: {_md(', '.join(duyet))}",
            f"- Số thảo luận: {_md(r.get('so_thao_luan'))}", "",
        ]
        if "noi_dung" in r:
            out += ["Nội dung:", "", _md_khoi(r["noi_dung"]), ""]
        tep = r.get("tep")
        if isinstance(tep, list) and tep:
            out += ["Tệp đính kèm:", ""]
            out += [f"- {_md(t['ten'])} ({_md(t.get('dung_luong'))})" for t in tep]
            out.append("")
        if r.get("thao_luan"):
            out += ["Thảo luận:", ""]
            for t in r["thao_luan"]:
                out += [f"### {_md(t['nguoi'])} - {_md(t['gio'])} (đính kèm: {_md(t.get('so_dinh_kem'))})",
                        "", _md_khoi(t["noi_dung"]), ""]
    dich = Path(ra)
    dich.parent.mkdir(parents=True, exist_ok=True)
    dich.write_text("\n".join(out), encoding="utf-8")
    return dich
