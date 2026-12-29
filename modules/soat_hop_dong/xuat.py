"""Xuất bảng rủi ro / bảng đơn giá ra Excel và HTML."""

from __future__ import annotations

import html
import io

_DK = ["Mức", "Điều khoản", "Số điều", "Tệp", "Trang", "Mẫu gốc", "Trong hợp đồng", "Đề xuất sửa"]
_DG = ["Mã", "Tên hàng", "ĐVT", "Đơn giá hiệu lực (đ)", "Theo", "Đơn giá chứng từ (đ)", "Lệch %", "Cờ", "Chứng từ"]


def _chu(doan) -> str:
    return " ".join(str(x[0]) for x in doan or [])


def bang(loai: str, ket_qua: dict) -> tuple[str, list[str], list[list]]:
    try:  # ket_qua do trình duyệt gửi lên
        return _bang(loai, ket_qua)
    except (TypeError, AttributeError, LookupError) as exc:
        raise ValueError("Dữ liệu xuất sai dạng.") from exc


def _bang(loai: str, ket_qua: dict) -> tuple[str, list[str], list[list]]:
    if loai == "dk":
        return "Bảng rủi ro", _DK, [
            [r.get("muc"), r.get("dieu_khoan"), r.get("so_dieu"), r.get("tep"), r.get("trang"),
             _chu(r.get("mau")), _chu(r.get("trong_hd")), r.get("de_xuat")]
            for r in ket_qua.get("rui_ro", [])]
    hang = [[d.get("ma"), d.get("ten"),
             d.get("dvt") if not d.get("dvt_goc") else f"HĐ: {d['dvt_goc']} / chứng từ: {d.get('dvt')}",
             d.get("gia_goc"), d.get("theo"), d.get("gia_ct"), d.get("lech"), ", ".join(d.get("co", [])), d.get("tep")]
            for d in ket_qua.get("dong", [])]
    hang += [["", t.get("noi_dung"), "", None, "", None, None, t.get("muc"), t.get("tep")]
             for t in ket_qua.get("tai_lieu", [])]
    return f"Đối chiếu đơn giá {ket_qua.get('ngay_chot', '')}".strip(), _DG, hang


def xuat_html(loai: str, ket_qua: dict) -> bytes:
    ten, dau, hang = bang(loai, ket_qua)
    e = lambda v: html.escape("" if v is None else str(v))
    than = "".join("<tr>" + "".join(f"<td>{e(v)}</td>" for v in h) + "</tr>" for h in hang)
    return (f'<!doctype html><html lang="vi"><meta charset="utf-8"><title>{e(ten)}</title>'
            "<style>body{font:14px Segoe UI,Arial}table{border-collapse:collapse;width:100%}"
            "td,th{border:1px solid #999;padding:6px;vertical-align:top;text-align:left}</style>"
            f"<h1>{e(ten)}</h1><table><tr>" + "".join(f"<th>{e(c)}</th>" for c in dau) + f"</tr>{than}</table>").encode("utf-8")


def xuat_xlsx(loai: str, ket_qua: dict) -> bytes:
    import openpyxl
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font

    ten, dau, hang = bang(loai, ket_qua)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Rủi ro" if loai == "dk" else "Đơn giá"
    for h in [dau, *hang]:
        ws.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in h])
        for o in ws[ws.max_row]:
            if o.data_type == "f":  # chữ từ tài liệu không được thành công thức
                o.data_type = "s"
            o.alignment = Alignment(wrap_text=True, vertical="top")
    for o in ws[1]:
        o.font = Font(bold=True)
    rong = [8, 26, 9, 24, 7, 45, 45, 40] if loai == "dk" else [12, 34, 14, 18, 34, 18, 9, 28, 26]
    for i, r in enumerate(rong):
        ws.column_dimensions[chr(65 + i)].width = r
    if loai == "dg":
        for cot in ("D", "F"):
            for o in ws[cot][1:]:
                o.number_format = "#,##0.00" if isinstance(o.value, float) else "#,##0"
    ws.freeze_panes = "A2"
    ra = io.BytesIO()
    wb.save(ra)
    return ra.getvalue()
