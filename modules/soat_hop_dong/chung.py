"""Chuẩn hoá chữ, số, ngày dùng chung."""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation


def nfc(s) -> str:
    return unicodedata.normalize("NFC", str(s or ""))


def bo_dau(s) -> str:
    """Chữ thường, không dấu, gộp khoảng trắng: dùng để so khớp."""
    d = unicodedata.normalize("NFD", str(s or "").lower().replace("đ", "d"))
    return " ".join("".join(c for c in d if unicodedata.category(c) != "Mn").split())


def doc_so(v) -> Decimal | None:
    """Số kiểu Việt: '15.400' = 15400, '1.500,5' = 1500.5. Ô Excel dạng số giữ nguyên."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float, Decimal)):
        d = Decimal(str(v))
        return d if d.is_finite() else None
    s = re.sub(r"(?i)\s|đồng|vnđ|vnd|đ$", "", str(v))
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"-?\d+([.,]\d+)?", s):
        s = s.replace(",", ".")
    else:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


_NGAY = re.compile(r"(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(20\d\d)|ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(20\d\d)", re.I)


def doc_ngay(s) -> date | None:
    """Ngày đầu tiên trong chuỗi (dd/mm/yyyy, 'ngày .. tháng .. năm ..' hoặc ISO)."""
    s = nfc(s).strip()
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        pass
    for m in _NGAY.finditer(s):
        g = [x for x in m.groups() if x]
        try:
            return date(int(g[2]), int(g[1]), int(g[0]))
        except ValueError:
            continue
    return None
