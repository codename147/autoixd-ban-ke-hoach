"""Soát đơn giá: đơn giá hiệu lực tại ngày chốt, VAT, đổi đơn vị, giá khác đợt trước, tài khoản."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .chung import bo_dau, doc_ngay, doc_so, nfc
from .doc_tep import toan_van

_DVT = ("kg|tấn|cái|bộ|cây|md|m2|m3|m²|m³|mét|m|tấm|lít|viên|bao|cuộn|chiếc|thanh|hộp|thùng|đôi|cặp|tờ|gối|đoạn|ống")
_SO = r"\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
# dòng bảng trong PDF/OCR: [stt] tên đvt số [số ...]
_DONG = re.compile(rf"^\s*[|\[]?\s*(?:\d{{1,3}}\s*[|.\])]?\s+)?(?P<ten>.*?[^\W\d].*?)[\s|]+(?P<dvt>{_DVT})[\s|]+"
                   rf"(?P<so>(?:(?:{_SO})[\s|đ]*){{1,6}})$", re.I)
# OCR mất cột đơn vị: chỉ nhận khi có đủ 3 số cuối (SL, đơn giá, thành tiền)
_KHONG_DVT = re.compile(rf"^\s*(?:\d{{1,3}}\s+)?(?P<ten>.*?[^\W\d].*?)\s+(?P<so>(?:(?:{_SO})[\sđ]*){{3,6}})$")
_COT = {
    "ma": ("ma", "ma hang", "ma vat tu", "ma hieu", "ma vt"),
    "ten": ("ten hang", "ten vat tu", "ten hang hoa", "ten san pham", "hang hoa", "noi dung", "chung loai",
            "ten vat lieu", "mo ta", "ten", "quy cach"),
    "dvt": ("dvt", "don vi", "don vi tinh"),
    "sl": ("so luong", "khoi luong", "sl", "kl"),
    "gia": ("don gia",),
    "tt": ("thanh tien",),
}


def chuan_dvt(s) -> str:
    s = bo_dau(s).replace("²", "2").replace("³", "3").strip(" .")
    return {"met": "m", "md": "m", "chiec": "cai", "tan": "tan"}.get(s, s)


def _cot(o) -> str | None:
    s = re.sub(r"\(.*?\)", "", bo_dau(o)).strip(" .:*")
    for ten, ds in _COT.items():
        if s in ds or (ten in ("gia", "tt", "sl") and any(s.startswith(d + " ") for d in ds)):
            return ten
    return None


def _dong_bang(bang: dict) -> list[dict]:
    cot, ra = {}, []
    for hang in bang["hang"]:
        tim = {}
        for i, o in enumerate(hang):
            ten = _cot(o) if isinstance(o, str) else None
            if ten:
                tim.setdefault(ten, i)
        if "gia" in tim and ("ten" in tim or "ma" in tim):
            cot = tim
            continue
        if not cot:
            continue
        lay = lambda k: hang[cot[k]] if k in cot and cot[k] < len(hang) else None
        gia = doc_so(lay("gia"))
        ten = nfc(lay("ten") or "").strip()
        ma = nfc(lay("ma") or "").strip()
        if gia is None or gia <= 0 or not (ten or ma):
            continue
        ra.append({"ma": ma, "ten": ten, "dvt": nfc(lay("dvt") or "").strip(), "gia": gia,
                   "sl": doc_so(lay("sl")), "tt": doc_so(lay("tt")), "trang": bang["trang"], "chac": True})
    return ra


def _dong_chu(dong: str, trang, ocr: bool) -> dict | None:
    dong = " ".join(re.sub(r"[|\[\]]+", " ", nfc(dong)).split())  # bỏ nét kẻ bảng OCR đọc nhầm
    m = _DONG.match(dong) or _KHONG_DVT.match(dong)
    if not m:
        return None
    so = [doc_so(x) for x in re.findall(_SO, m.group("so"))]
    sl = gia = tt = None
    khop = False
    for i in reversed(range(len(so) - 2)):  # SL x đơn giá = thành tiền nằm ở cuối dòng
        a, b, c = so[i:i + 3]
        if None not in (a, b, c) and a > 0 and b > 0 and abs(a * b - c) <= max(Decimal(5), c / 1000):
            sl, gia, tt, khop = a, b, c, True
            break
    if not khop:
        if not m.groupdict().get("dvt"):  # không có đơn vị thì chỉ nhận dòng nhân khớp
            return None
        if len(so) >= 3:
            sl, gia, tt = so[0], so[1], so[2]
        elif len(so) == 2:
            sl, gia = so
        else:
            gia = so[0]
    if gia is None or gia < 100:
        return None
    ten = m.group("ten").strip(" |-:")
    ma = ""
    mm = re.match(r"([A-Z]{1,5}[-_.]\d[\w.\-]*)[\s|]+(.*)", ten)
    if mm:
        ma, ten = mm.groups()
    # chữ OCR chỉ tin khi phép nhân khớp
    return {"ma": ma, "ten": ten, "dvt": m.groupdict().get("dvt") or "", "gia": gia, "sl": sl, "tt": tt, "trang": trang,
            "chac": khop or not ocr}


def doc_dong_gia(tep: dict) -> list[dict]:
    if tep["bang"]:
        ra = [r for b in tep["bang"] for r in _dong_bang(b)]
        if ra:
            return ra
    return [r for t in tep["trang"] for d in t["dong"] if (r := _dong_chu(d, t["so"], t["ocr"]))]


def thong_tin(tep: dict) -> dict:
    """Ngày, thời hạn, VAT đọc từ tệp; người dùng sửa được trên giao diện."""
    van = toan_van(tep)
    thap = van.lower()
    hl = re.search(r"hiệu lực\s+(?:kể\s+)?từ\s+(?:ngày\s+)?[^\n]{0,30}", thap)
    rieng = "\n".join(d for d in van.splitlines() if not re.search(r"(?i)căn cứ|luật|nghị định|cấp ngày|ủy quyền|uỷ quyền|giấy", d))
    hn = re.search(r"hôm nay[^\n]{0,40}", thap)
    ngay = (doc_ngay(hl.group(0)) if hl else None) or (doc_ngay(hn.group(0)) if hn else None) or doc_ngay(rieng)
    het = None
    m = re.search(r"(?:hiệu lực|có giá trị)[^\n]{0,40}?đến\s+(?:hết\s+)?([^\n]{0,40})", thap)
    if m:
        het = doc_ngay(m.group(1))
    else:
        m = re.search(r"(?:hiệu lực|có giá trị)[^\n]{0,30}?(?:trong\s+(?:vòng\s+)?)(\d{1,3})\s*(?:\([^)]*\)\s*)?ngày", thap)
        if m and ngay:
            het = ngay + timedelta(days=int(m.group(1)))
    if ngay and ngay == het:  # ngày duy nhất là ngày hết hạn: để người dùng nhập ngày hiệu lực
        ngay = None
    gom = any(not re.search(r"(?:chưa|không)\s+(?:được\s+)?$", thap[:x.start()])
              for x in re.finditer(r"(?:đã\s+)?(?:bao\s+)gồm\s+(?:cả\s+)?(?:thuế\s+)?(?:vat|gtgt|giá trị gia tăng)|"
                                   r"đã\s+gồm\s+(?:thuế\s+)?(?:vat|gtgt|giá trị gia tăng)", thap))
    m = re.search(r"(?:vat|gtgt|giá trị gia tăng)[^\n%\d]{0,20}(\d{1,2})\s*%", thap)
    cong_them = False
    if gom:
        for d in thap.splitlines():
            if re.search(r"^\W*(?:cộng\s+)?(?:tiền\s+)?thuế\s+(?:suất\s+)?(?:vat|gtgt)", d):
                if any((v := doc_so(x)) and v >= 1000 for x in re.findall(_SO, d)):
                    cong_them = True
    return {"ngay_hieu_luc": ngay.isoformat() if ngay else "", "ngay_het": het.isoformat() if het else "",
            "vat_gom": gom, "vat_suat": m.group(1) if m else "", "vat_cong_them": cong_them}


def _truoc_vat(gia: Decimal, meta: dict) -> Decimal:
    suat = doc_so(meta.get("vat_suat"))
    if meta.get("vat_gom") and suat and not meta.get("vat_cong_them"):
        gia = gia / (1 + suat / 100)
    return gia.quantize(Decimal(1), ROUND_HALF_UP)


def _khoa(r: dict) -> list[str]:
    # shortcut: bỏ số thứ tự đọc nhầm ở đầu và hãng sau dấu "-" (không có số); khi cần soát theo hãng thì thêm cột hãng
    ten = re.sub(r"^(?:[\divxl]{1,3}[.:)]?\s+|[^a-z0-9]+)+(?=[a-z]{2})", "", bo_dau(r["ten"]))
    ten = re.sub(r"\s*-\s*[^\d-]*$", "", ten)
    return [k for k in (("m:" + bo_dau(r["ma"])) if r["ma"] else "", "t:" + ten if ten else "") if k]


def _tk(chuoi: str) -> set[str]:
    ra = set()
    for m in re.finditer(r"(?:tài khoản|stk)[^\n\d]{0,40}(\d[\d .]{5,22}\d)", chuoi, re.I):
        ra.add(re.sub(r"\D", "", m.group(1)))
    return ra


def kiem_tai_khoan(hop_dong: list[dict], chung_tu: list[dict]) -> list[dict]:
    hd = set()
    for t in hop_dong:
        van = toan_van(t)
        m = re.search(r"bên\s+(?:b\b|bán)", van, re.I)
        hd |= (_tk(van[m.start():]) if m else set()) or _tk(van)
    if not hd:
        ly_do = "không đọc được số tài khoản trong hợp đồng" if hop_dong else "chưa nạp hợp đồng ở tab Soát điều khoản"
        return [{"muc": "Vừa", "tep": "", "noi_dung": f"Chưa kiểm tài khoản thụ hưởng: {ly_do}."}]
    ra = []
    for t in chung_tu:
        van = toan_van(t)
        if "đề nghị" not in van.lower() and "thụ hưởng" not in van.lower():
            continue
        for tk in sorted(_tk(van) - hd):
            ra.append({"muc": "Nặng", "tep": t["ten"],
                       "noi_dung": f"Tài khoản thụ hưởng {tk} khác tài khoản trong hợp đồng ({', '.join(sorted(hd))})."})
    return ra


def _kiem_vat(meta: dict, ten: str) -> list[dict]:
    ra = []
    if meta.get("vat_gom") and not doc_so(meta.get("vat_suat")):
        ra.append({"muc": "Vừa", "tep": ten, "noi_dung": "Ghi đã gồm VAT nhưng không rõ thuế suất: chưa quy về trước VAT."})
    if meta.get("vat_gom") and meta.get("vat_cong_them"):
        ra.append({"muc": "Vừa", "tep": ten, "noi_dung": "Ghi đã bao gồm VAT nhưng vẫn cộng thêm thuế VAT (đơn giá giữ nguyên, coi là trước VAT)."})
    return ra


def soat(goc: list[dict], chung_tu: list[dict], ngay_chot: str, nguong="0", nguon: str = "hop_dong",
         hop_dong: list[dict] = ()) -> dict:
    """goc/chung_tu: [{"tep": <doc_tep>, "meta": <thong_tin, đã sửa>}]."""
    chot = doc_ngay(ngay_chot)
    if chot is None:
        raise ValueError("Cần chọn ngày chốt đơn giá.")
    nguong = doc_so(nguong) if str(nguong).strip() else Decimal(0)
    if nguong is None or nguong < 0:
        raise ValueError("Ngưỡng lệch phải là số không âm.")
    tai_lieu: list[dict] = []
    canh_bao = []
    gia_goc: dict[str, tuple] = {}
    chua_hieu_luc: dict[str, str] = {}
    xep = []
    for g in goc:
        ngay = doc_ngay(g["meta"].get("ngay_hieu_luc") or "")
        if ngay is None:
            raise ValueError(f"Thiếu ngày hiệu lực của {g['tep']['ten']}: hãy nhập.")
        xep.append((ngay, g))
    for ngay, g in sorted(xep, key=lambda x: x[0]):
        ten = g["tep"]["ten"]
        dong = doc_dong_gia(g["tep"])
        if not dong:
            tai_lieu.append({"muc": "Vừa", "tep": ten, "noi_dung": "Không đọc được dòng đơn giá nào."})
        tai_lieu += _kiem_vat(g["meta"], ten)
        if any(g["tep"] == c["tep"] for c in chung_tu):
            tai_lieu.append({"muc": "Vừa", "tep": ten, "noi_dung": "Cùng một tệp ở cả hai bên: đang so với chính nó."})
        bo = sum(not r["chac"] for r in dong)
        if bo:
            tai_lieu.append({"muc": "Vừa", "tep": ten, "noi_dung": f"{bo} dòng chưa đọc chắc, không dùng để so."})
        for r in dong:
            if not r["chac"]:
                continue
            for k in _khoa(r):
                if ngay <= chot:
                    gia_goc[k] = (r, g, ngay)
                else:
                    chua_hieu_luc[k] = ten
    dong_ra = []
    truoc: dict[str, tuple] = {}
    ct_xep = sorted(chung_tu, key=lambda c: c["meta"].get("ngay_hieu_luc") or "")
    for c in ct_xep:
        meta, ten_ct = c["meta"], c["tep"]["ten"]
        ngay_ct = doc_ngay(meta.get("ngay_hieu_luc") or "")
        tai_lieu += _kiem_vat(meta, ten_ct)
        dong = doc_dong_gia(c["tep"])
        if not dong:
            tai_lieu.append({"muc": "Vừa", "tep": ten_ct, "noi_dung": "Không đọc được dòng đơn giá nào."})
        het_han = set()
        for r in dong:
            khoa = _khoa(r)
            k = next((k for k in khoa if k in gia_goc), None)
            gia_ct = _truoc_vat(r["gia"], meta)
            co, lech, g_goc, theo, dvt_goc = [], None, None, "", ""
            if not r["chac"]:
                co.append("Chưa đọc chắc")
            elif r["sl"] and r["tt"] and abs(r["sl"] * r["gia"] - r["tt"]) > max(Decimal(5), r["tt"] / 1000):
                co.append("Thành tiền sai")
            if k is None:
                co.append("Mã không có trong HĐ")
                cho = next((chua_hieu_luc[x] for x in khoa if x in chua_hieu_luc), "")
                theo = f"{cho} chưa hiệu lực" if cho else ""
            else:
                rg, g, ngay = gia_goc[k]
                g_goc, dvt_goc = _truoc_vat(rg["gia"], g["meta"]), rg["dvt"]
                theo = g["tep"]["ten"] + (f", tr. {rg['trang']}" if rg["trang"] else "")
                cho = next((chua_hieu_luc[x] for x in khoa if x in chua_hieu_luc), "")
                if cho:
                    theo += f" · {cho} chưa hiệu lực"
                het = doc_ngay(g["meta"].get("ngay_het") or "")
                if nguon == "bao_gia" and het and het < (ngay_ct or chot):
                    het_han.add(g["tep"]["ten"])
                    co.append("Báo giá hết hạn")
                if chuan_dvt(r["dvt"]) and chuan_dvt(dvt_goc) and chuan_dvt(r["dvt"]) != chuan_dvt(dvt_goc):
                    co.append("Đổi đơn vị")
                elif r["chac"]:
                    lech = (gia_ct - g_goc) * 100 / g_goc
                    co.append("Lệch giá" if abs(lech) > nguong else "Khớp")
            cu = next((truoc[x] for x in khoa if x in truoc), None)
            if cu and r["chac"] and cu[2] == chuan_dvt(r["dvt"]) and cu[1] != ten_ct and cu[0] != gia_ct:
                co.append("Giá khác đợt trước")
                theo = (theo + " · " if theo else "") + f"đợt trước {cu[1]}: {int(cu[0]):,}".replace(",", ".")
            if r["chac"]:
                for x in khoa:
                    truoc[x] = (gia_ct, ten_ct, chuan_dvt(r["dvt"]))
            dong_ra.append({
                "ma": r["ma"], "ten": r["ten"], "dvt": r["dvt"],
                "dvt_goc": dvt_goc if "Đổi đơn vị" in co else "",
                "gia_goc": None if g_goc is None else int(g_goc), "theo": theo, "gia_ct": int(gia_ct),
                "lech": None if lech is None else float(round(lech, 2)), "co": co,
                "tep": ten_ct, "trang": r["trang"],
            })
        for t in sorted(het_han):
            tai_lieu.append({"muc": "Vừa", "tep": ten_ct, "noi_dung": f"Báo giá {t} đã hết hạn khi đặt hàng."})
    tai_lieu += kiem_tai_khoan(list(hop_dong), [c["tep"] for c in chung_tu])
    for t in [x["tep"] for x in goc + chung_tu]:
        canh_bao += [f"{t['ten']}: {c}" for c in t.get("canh_bao", [])]
    dem: dict[str, int] = {}
    for d in dong_ra:
        for c in d["co"]:
            dem[c] = dem.get(c, 0) + 1
    return {"ngay_chot": chot.isoformat(), "dong": dong_ra, "dem": dem, "tai_lieu": tai_lieu, "canh_bao": canh_bao}
