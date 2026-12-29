"""Đọc, lọc, tổng hợp, gộp và xuất bảng dữ liệu giá (CSV ';' hoặc Excel cùng cột)."""

from __future__ import annotations

import csv
import datetime as dt
import io
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote

DUOI = (".csv", ".xlsx", ".xlsm")
# chỉ mở tài liệu; đường dẫn lấy từ nội dung tệp dữ liệu nên không cho chạy chương trình hay gọi máy khác
DUOI_MO = (*DUOI, ".pdf", ".doc", ".docx", ".xls", ".xlsb", ".txt", ".png", ".jpg", ".jpeg", ".msg", ".eml")
BAT_BUOC = ("Ngày", "Nhà cung cấp", "Mặt hàng", "ĐVT", "Đơn giá trước VAT")
TOI_DA_DONG = 100_000
HIEN = 300


def khoa(s) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFC", str(s or "")).lower())


def bo_dau(s) -> str:
    s = unicodedata.normalize("NFD", str(s or "").casefold().replace("đ", "d"))
    return "".join(c for c in s if not unicodedata.combining(c))


def so(x) -> float | None:
    """'15.140' là mười lăm nghìn một trăm bốn mươi; '15050.0' và '198.4' giữ nguyên."""
    s = str(x or "").strip().replace(" ", "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?|\d{1,3}(,\d{3}){2,}", s):
        s = s.replace(".", "") if "." in s else s.replace(",", "")
    s = s.replace(",", ".")
    return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s) else None


def ngay_iso(x) -> str:
    s = str(x or "").strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        s = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    try:
        return dt.date.fromisoformat(s[:10]).isoformat()
    except ValueError:
        return ""


def _chu_o(o) -> str:
    v = o.value
    if o.hyperlink is not None and o.hyperlink.target:
        return unquote(re.sub(r"^file:/*", "", o.hyperlink.target))
    if isinstance(v, (dt.datetime, dt.date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None else str(v)


def doc(tep: Path) -> tuple[list[str], list[dict]]:
    """(tên cột, dòng) của tệp; mọi giá trị là chữ."""
    if tep.suffix.lower() not in DUOI:
        raise ValueError("Chỉ đọc tệp .csv, .xlsx, .xlsm.")
    try:
        if tep.suffix.lower() == ".csv":
            with tep.open(encoding="utf-8-sig", newline="") as f:
                # bỏ dấu nháy do _an_toan_csv thêm khi gộp
                bang = [[v[1:] if v[:1] == "'" and v[1:2] in ("=", "@", "+", "-") else v for v in h]
                        for h in csv.reader(f, delimiter=";")]
        else:
            import openpyxl

            wb = openpyxl.load_workbook(tep, data_only=True, keep_links=False)
            try:
                ws = wb["DuLieu"] if "DuLieu" in wb.sheetnames else wb.worksheets[0]
                bang = [[_chu_o(o) for o in h] for h in ws.iter_rows()]
            finally:
                wb.close()
    except ValueError:
        raise ValueError(f"{tep.name}: không đọc được, cần CSV UTF-8 hoặc Excel.") from None
    except Exception as exc:
        raise ValueError(f"{tep.name}: không đọc được tệp ({type(exc).__name__}).") from exc
    cot = [c.strip() for c in bang[0]] if bang else []
    thieu = [c for c in BAT_BUOC if c not in cot]
    if thieu:
        raise ValueError(f"{tep.name}: thiếu cột {', '.join(thieu)}.")
    if len(bang) > TOI_DA_DONG:
        raise ValueError(f"{tep.name}: quá {TOI_DA_DONG} dòng.")
    return cot, [dict(zip(cot, h + [""] * (len(cot) - len(h)))) for h in bang[1:] if any(h)]


def _khoa_trung(r: dict) -> tuple:
    # làm tròn: CSV ghi 16339.999999999998, Excel đọc ra 16340
    gia = lambda c: round(so(r.get(c)), 4) if so(r.get(c)) is not None else khoa(r.get(c))
    return (ngay_iso(r.get("Ngày")) or r.get("Ngày", ""), *(khoa(r.get(c)) for c in ("Nhà cung cấp", "Mặt hàng", "Quy cách", "ĐVT")),
            gia("Số lượng"), gia("Đơn giá"), khoa(r.get("Loại giá")))


def _an_toan_csv(v: str) -> str:
    return "'" + v if v[:1] in ("=", "@", "+", "-", "\t") and so(v.lstrip("+")) is None else v


def gop(tep_dang_dung: Path, tep_them: Path, luc: dt.datetime | None = None) -> tuple[Path, int, int]:
    """Ghi tệp mới (hậu tố ngày giờ) cạnh tệp đang dùng; hai tệp cũ giữ nguyên. Trả về (tệp mới, số thêm, số trùng)."""
    cot, dong = doc(tep_dang_dung)
    cot_them, them = doc(tep_them)
    da = {_khoa_trung(r) for r in dong}
    moi = []
    for r in them:
        k = _khoa_trung(r)
        if k not in da:
            da.add(k)
            moi.append(r)
    if not moi:
        return tep_dang_dung, 0, len(them)
    cot += [c for c in cot_them if c not in cot]
    goc = re.sub(r"(_\d{8}_\d{6})+$", "", tep_dang_dung.stem)
    ra = tep_dang_dung.with_name(f"{goc}_{luc or dt.datetime.now():%Y%m%d_%H%M%S}.csv")
    try:
        with ra.open("x", encoding="utf-8-sig", newline="") as f:  # "x": không bao giờ ghi đè
            w = csv.writer(f, delimiter=";")
            w.writerow(cot)
            w.writerows([_an_toan_csv(r.get(c, "")) for c in cot] for r in dong + moi)
    except OSError as exc:
        raise ValueError(f"Không ghi được tệp mới {ra.name}: {exc.strerror}.") from exc
    return ra, len(moi), len(them) - len(moi)


def doc_chac(r: dict) -> bool:
    can = r.get("Cần xem", "")
    return (not any("[?]" in v for v in r.values()) and (so(r.get("Đơn giá")) or so(r.get("Đơn giá trước VAT"))) is not None
            and not any(x in can for x in ("đơn giá không", "OCR mờ", "gán nhầm")))


def loc(dong: list[dict], tim="", loai="", tu="", den="", chac=False) -> list[tuple[int, dict]]:
    """(vị trí, dòng) khớp bộ lọc, mới nhất trước."""
    tu_khoa = bo_dau(tim).split()
    ra = []
    for i, r in enumerate(dong):
        if loai and r.get("Loại giá") != loai or chac and not doc_chac(r):
            continue
        ngay = ngay_iso(r.get("Ngày"))
        if (tu or den) and (not ngay or tu and ngay < tu or den and ngay > den):
            continue
        if tu_khoa:
            chu = bo_dau(" ".join(r.get(c, "") for c in ("Mặt hàng", "Quy cách", "Nhà cung cấp", "Nhà cung cấp (tên gọn)")))
            if not all(t in chu for t in tu_khoa):
                continue
        ra.append((i, r))
    ra.sort(key=lambda x: ngay_iso(x[1].get("Ngày")), reverse=True)
    return ra


def nhom_hang(mat: str, qc: str) -> tuple[str, str]:
    """Như sheet TongHop của bộ dữ liệu: chỉ gộp tên cho thép thanh Dxx."""
    t = f"{mat} {qc}".lower()
    m = re.search(r"\bd\s?(\d{1,2})\b", t)
    if m and "thép" in t and not re.search(r"ống|cóc|cút|nối|tấm|bu ?lông|lưới|cáp|công|gia công|lắp", t):
        return "Thép thanh/cuộn", f"D{m[1]}"
    return mat.strip(), qc.strip()


def _tinh_duoc(r: dict) -> bool:
    can = r.get("Cần xem", "")  # "bên bán": bên bán ghi nhầm là công ty mình hoặc là tổng thầu
    return not (r.get("Nhân công/máy") or r.get("Trùng với") or r.get("Loại giá") == "Dự toán"
                or any(x in can for x in ("đơn giá không", "tệp nguồn không", "gán nhầm", "bên bán")))


def tong_hop(dong: list[dict]) -> list[dict]:
    nhom: dict = {}
    for r in dong:
        gia = so(r.get("Đơn giá trước VAT"))  # trống nghĩa là không rõ VAT
        if not gia or gia <= 0 or not _tinh_duoc(r):
            continue
        mat, qc = nhom_hang(r.get("Mặt hàng", ""), r.get("Quy cách", ""))
        nhom.setdefault((khoa(mat), khoa(qc), khoa(r.get("ĐVT"))), (mat, qc, r.get("ĐVT", ""), []))[3].append((gia, r))
    ten_ncc = lambda r: r.get("Nhà cung cấp (tên gọn)") or r.get("Nhà cung cấp", "")
    nay = dt.date.today().isoformat()
    ra = []
    for mat, qc, dvt, ds in nhom.values():
        thap, cao = min(g for g, _ in ds), max(g for g, _ in ds)
        co_ngay = [(ngay_iso(r.get("Ngày")), g, r) for g, r in ds if "" < ngay_iso(r.get("Ngày")) <= nay]
        moi = max(co_ngay, key=lambda x: x[0]) if co_ngay else None
        ra.append({"mat_hang": mat, "quy_cach": qc, "dvt": dvt, "so_lan": len(ds), "thap": thap, "cao": cao,
                   "moi": moi and moi[1], "ngay_moi": moi[0] if moi else "", "ncc_moi": ten_ncc(moi[2]) if moi else "",
                   "ncc": ", ".join(sorted({ten_ncc(r) for _, r in ds} - {""})), "chenh": round((cao / thap - 1) * 100, 1)})
    ra.sort(key=lambda x: (-x["so_lan"], x["mat_hang"].lower(), x["quy_cach"]))
    return ra


def tep_mo_duoc(duong: str) -> Path | None:
    """Tài liệu có thật trên ổ đĩa của máy này, hoặc None."""
    duong = str(duong or "").strip()
    if duong.startswith(("\\\\", "//")) or not re.match(r"[A-Za-z]:[\\/]|/", duong):
        return None
    p = Path(duong)
    try:
        return p if p.suffix.lower() in DUOI_MO and p.is_file() else None
    except (OSError, ValueError):
        return None


def mo(p: Path) -> None:
    if not hasattr(os, "startfile"):
        raise ValueError("Mở tệp từ ứng dụng cần Windows.")
    os.startfile(str(p))


def xuat_xlsx(tong: list[dict], dong: list[dict]) -> bytes:
    import openpyxl
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font, PatternFill

    def ghi(ws, dau, hang, rong):
        for h in [dau, *hang]:
            ws.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in h])
            for o in ws[ws.max_row]:
                if o.data_type == "f":  # chữ từ tệp ngoài không được thành công thức
                    o.data_type = "s"
                elif isinstance(o.value, float):
                    o.number_format = "#,##0" if o.value.is_integer() else "#,##0.00"
        for o in ws[1]:
            o.font, o.alignment = Font(bold=True), Alignment(wrap_text=True, vertical="top")
        for i, w in enumerate(rong, 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
        ws.freeze_panes = "A2"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tổng hợp"
    ghi(ws, ["Mặt hàng", "Quy cách", "ĐVT", "Số lần", "Giá thấp trước VAT", "Giá cao trước VAT", "Mới nhất trước VAT",
             "Ngày mới nhất", "NCC mới nhất", "Các nhà cung cấp", "Chênh (%)"],
        [[x[k] for k in ("mat_hang", "quy_cach", "dvt", "so_lan", "thap", "cao", "moi", "ngay_moi", "ncc_moi", "ncc", "chenh")]
         for x in tong], [40, 20, 8, 8, 16, 16, 16, 13, 26, 40, 10])
    for i, x in enumerate(tong, 2):
        if x["chenh"] > 10:
            ws.cell(i, 11).fill = PatternFill("solid", fgColor="FFC000")
    ct = wb.create_sheet("Chi tiết")
    cot = ["Ngày", "Nhà cung cấp", "Mặt hàng", "Quy cách", "ĐVT", "Đơn giá trước VAT", "Loại giá", "Đọc từ",
           "Nguồn tệp", "Trang/dòng", "Công trình - hạng mục", "Ghi chú", "Cần xem"]
    ghi(ct, cot, [[so(r.get(c)) if c == "Đơn giá trước VAT" else r.get(c, "") for c in cot] for r in dong],
        [12, 28, 40, 22, 8, 16, 18, 16, 50, 16, 30, 40, 30])
    for i, r in enumerate(dong, 2):
        p = tep_mo_duoc(r.get("Nguồn tệp"))
        if p:
            ct.cell(i, 9).hyperlink, ct.cell(i, 9).style = str(p), "Hyperlink"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
