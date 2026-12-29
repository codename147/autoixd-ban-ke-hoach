"""Soát đơn giá: đơn giá hiệu lực tại ngày chốt, VAT, đổi đơn vị, giá khác đợt trước, tài khoản."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .chung import bo_dau, doc_ngay, doc_so, nfc
from .doc_tep import toan_van

_DVT = ("kg|tấn|cái|bộ|cây|md|m2|m3|m²|m³|mét|m|tấm|lít|viên|bao|cuộn|chiếc|thanh|hộp|thùng|đôi|cặp|tờ|gối|đoạn|ống")
# không được cắt giữa một dãy chữ số ("15000" không phải "150" + "00")
_SO = r"(?<!\d)(?:\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?!\d)"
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


def _nhan_khop(sl: Decimal, gia: Decimal, tt: Decimal) -> bool:
    return abs(sl * gia - tt) <= max(Decimal(5), tt / 1000)


def _sl_thap_phan(chu, sl, gia, tt):
    """Khối lượng "1,250" là 1,25 nếu chỉ cách đọc đó mới khớp thành tiền."""
    if (isinstance(chu, str) and re.fullmatch(r"\s*\d{1,3},\d{3}\s*", chu) and None not in (sl, gia, tt)
            and not _nhan_khop(sl, gia, tt) and _nhan_khop(sl / 1000, gia, tt)):
        return Decimal(chu.strip().replace(",", "."))
    return sl


def _dong_bang(bang: dict, loi: list) -> list[dict]:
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
        if gia is None and (ten or ma) and str(lay("gia") or "").strip():
            loi.append(ten or ma)
        if gia is None or gia <= 0 or not (ten or ma):
            continue
        ra.append({"ma": ma, "ten": ten, "dvt": nfc(lay("dvt") or "").strip(), "gia": gia,
                   "sl": _sl_thap_phan(lay("sl"), doc_so(lay("sl")), gia, doc_so(lay("tt"))), "tt": doc_so(lay("tt")), "trang": bang["trang"], "chac": True})
    return ra


def _dong_chu(dong: str, trang, ocr: bool) -> dict | None:
    dong = " ".join(re.sub(r"[|\[\]]+", " ", nfc(dong)).split())  # bỏ nét kẻ bảng OCR đọc nhầm
    m = _DONG.match(dong) or _KHONG_DVT.match(dong)
    if not m:
        return None
    chu_so = re.findall(_SO, m.group("so"))
    so = [doc_so(x) for x in chu_so]
    sl = gia = tt = None
    khop = False
    for i in reversed(range(len(so) - 2)):  # SL x đơn giá = thành tiền nằm ở cuối dòng
        a, b, c = so[i:i + 3]
        a = _sl_thap_phan(chu_so[i], a, b, c)
        if None not in (a, b, c) and a > 0 and b > 0 and _nhan_khop(a, b, c):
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
    # đủ 3 số mà không nhân khớp thì không chắc; chữ OCR chỉ tin khi phép nhân khớp
    return {"ma": ma, "ten": ten, "dvt": m.groupdict().get("dvt") or "", "gia": gia, "sl": sl, "tt": tt, "trang": trang,
            "chac": khop or (not ocr and len(so) < 3)}


def doc_dong_gia(tep: dict, loi: list | None = None) -> list[dict]:
    """loi: nhận tên các dòng bảng có ô giá mà không đọc được."""
    loi = [] if loi is None else loi
    if tep["bang"]:
        ra = [r for b in tep["bang"] for r in _dong_bang(b, loi)]
        if ra:
            return ra
    return [r for t in tep["trang"] for d in t["dong"] if (r := _dong_chu(d, t["so"], t["ocr"]))]


def thong_tin(tep: dict) -> dict:
    """Ngày, thời hạn, VAT đọc từ tệp; người dùng sửa được trên giao diện."""
    van = toan_van(tep)
    thap = van.lower()
    # câu "Căn cứ ... hiệu lực từ" nói về văn bản khác
    cua_tep = "\n".join(d for d in thap.splitlines() if not re.match(r"\W*căn cứ", d))
    hl = {d for m in re.finditer(r"hiệu lực\s+(?:kể\s+)?từ\s+(?:ngày\s+)?[^\n]{0,30}", cua_tep) if (d := doc_ngay(m.group(0)))}
    rieng = "\n".join(d for d in van.splitlines() if not re.search(r"(?i)căn cứ|luật|nghị định|cấp ngày|ủy quyền|uỷ quyền|giấy", d))
    hn = re.search(r"hôm nay[^\n]{0,40}", thap)
    if len(hl) > 1:  # nhiều ngày hiệu lực khác nhau: để người dùng nhập
        ngay = None
    else:
        ngay = next(iter(hl), None) or (doc_ngay(hn.group(0)) if hn else None) or doc_ngay(rieng)
    het = None
    m = re.search(r"(?:hiệu lực|có giá trị)[^\n]{0,40}?đến\s+(?:hết\s+)?([^\n]{0,40})", cua_tep)
    if m:
        het = doc_ngay(m.group(1))
    else:
        m = re.search(r"(?:hiệu lực|có giá trị)[^\n]{0,30}?(?:trong\s+(?:vòng\s+)?)(\d{1,3})\s*(?:\([^)]*\)\s*)?ngày", cua_tep)
        if m and ngay:
            het = ngay + timedelta(days=int(m.group(1)))
    if ngay and ngay == het:  # ngày duy nhất là ngày hết hạn: để người dùng nhập ngày hiệu lực
        ngay = None
    thue = r"(?:thuế\s+)?(?:vat|gtgt|giá trị gia tăng)"
    chua = re.search(r"(?:chưa|không)\s+(?:được\s+)?(?:(?:bao\s+)?gồm\s+|có\s+)?(?:cả\s+)?" + thue, thap)
    da = [thap[:x.start()].rsplit("\n", 1)[-1]  # phần dòng đứng trước ý "đã gồm"
          for x in re.finditer(r"(?:đã\s+)?(?:bao\s+)gồm\s+(?:cả\s+)?(?:thuế\s+)?(?:vat|gtgt|giá trị gia tăng)|"
                                   r"đã\s+gồm\s+(?:thuế\s+)?(?:vat|gtgt|giá trị gia tăng)", thap)
          if not re.search(r"(?:chưa|không)\s+(?:được\s+)?$", thap[:x.start()])]
    # nhãn gần "đã gồm" nhất quyết định: dòng tổng, cột thành tiền không nói gì về đơn giá
    nhan = [re.findall(r"đơn giá|thành tiền|\btổng\b|\bcộng\b|giá trị", d) for d in da]
    cua_don_gia = any(not n or n[-1] == "đơn giá" for n in nhan)
    gom = cua_don_gia and not chua
    mo_ho = bool(da) and not gom
    m = re.search(r"(?:vat|gtgt|giá trị gia tăng)[^\n%\d]{0,20}(\d{1,2})\s*%", thap)
    cong_them = False
    if gom:
        for d in thap.splitlines():
            if re.search(r"^\W*(?:cộng\s+)?(?:tiền\s+)?thuế\s+(?:suất\s+)?(?:vat|gtgt)", d):
                d = re.sub(r"\d{1,2}/\d{1,2}/\d{2,4}|\d+/(?:19|20)\d\d|(?:năm|tháng)\s+\d+", " ", d)  # ngày, số văn bản
                if any((v := doc_so(x)) and v >= 1000 for x in re.findall(_SO, d)):
                    cong_them = True
    return {"ngay_hieu_luc": ngay.isoformat() if ngay else "", "ngay_het": het.isoformat() if het else "",
            "vat_gom": gom, "vat_suat": m.group(1) if m else "", "vat_cong_them": cong_them,
            "vat_mo_ho": mo_ho}


def _truoc_vat(gia: Decimal, meta: dict) -> Decimal:
    suat = doc_so(meta.get("vat_suat"))
    goc = gia
    if meta.get("vat_gom") and str(meta.get("vat_suat") or "").strip():
        if suat is None or not 0 <= suat < 100:
            raise ValueError("Thuế suất VAT phải từ 0 đến dưới 100%.")
        if not meta.get("vat_cong_them"):
            gia = gia / (1 + suat / 100)
    # làm tròn đồng; giá ghi theo nghìn, triệu đồng (nhỏ hoặc có số lẻ) giữ 2 chữ số lẻ
    tron = gia >= 1000 or goc == goc.to_integral_value() and gia >= 100
    return gia.quantize(Decimal(1) if tron else Decimal("0.01"), ROUND_HALF_UP)


def _ra_so(v: Decimal):
    return int(v) if v == v.to_integral_value() else float(v)


def _khoa(r: dict) -> list[str]:
    # shortcut: bỏ số thứ tự đọc nhầm ở đầu và hãng sau dấu "-" (không có số); khi cần soát theo hãng thì thêm cột hãng
    ten = re.sub(r"^(?:[\divxl]{1,3}[.:)]?\s+|[^a-z0-9]+)+(?=[a-z]{2})", "", bo_dau(r["ten"]))
    ten = re.sub(r"\s*-\s*[^\d-]*$", "", ten)
    return [k for k in (("m:" + bo_dau(r["ma"])) if r["ma"] else "", "t:" + ten if ten else "") if k]


def _tim_gia(bang: dict[str, list], r: dict):
    """Bản ghi hiệu lực mới nhất trong mọi khoá của dòng; cùng ngày thì ưu tiên khoá mã."""
    ma = bo_dau(r["ma"])
    ung = [(x[2], k.startswith("m:"), i, x) for k in _khoa(r) for i, x in enumerate(bang.get(k, []))]
    if any(u[1] for u in ung):  # đã khớp mã thì bỏ dòng mã khác chỉ trùng tên
        ung = [u for u in ung if not u[3][0]["ma"] or bo_dau(u[3][0]["ma"]) == ma]
    return max(ung, key=lambda u: u[:3])[3] if ung else None


def _tk(chuoi: str) -> set[str]:
    ra = set()
    for m in re.finditer(r"(?:tài khoản|stk|\btk\b)[^\n\d]{0,40}(\d[\d .]{5,22}\d)", chuoi, re.I):
        ra.add(re.sub(r"\D", "", m.group(1)))
    return ra


def _bo_khoi_ben_mua(van: str) -> tuple[str, bool]:
    # bỏ khối thông tin bên mua (trước Điều đầu tiên); trả thêm cờ đã nhận ra tiêu đề bên mua
    ra, mua, thay, trong_dieu = [], False, False, False
    for d in van.splitlines():
        thap = d.lower()
        if re.match(r"\s*điều\s+\d", thap):
            mua, trong_dieu = False, True
        m = None if trong_dieu else re.match(
            r"\W*(?:(?:[ivx]+|[a-z]|\d+)\s*[.)]\s*)?(?:đại diện\s+)?bên\s+(a|b|mua|bán)\b"
            r"(?:([^:]{0,40}?):|((?:\s+hàng)?\s*(?:\([^)]*\))?(?:\s*[-–]\s*bên\s+(?:mua|bán))?)\s*$)", thap)
        if m:
            vai = m.group(2) or m.group(3) or ""
            mua = "bán" not in vai and ("mua" in vai or m.group(1) in ("a", "mua"))
            thay |= mua
        if not mua:
            ra.append(d)
    return "\n".join(ra), thay


def kiem_tai_khoan(hop_dong: list[dict], chung_tu: list[dict]) -> list[dict]:
    hd, ra = set(), []
    for t in hop_dong:
        con_lai, thay = _bo_khoi_ben_mua(toan_van(t))
        hd |= _tk(con_lai)
        if not thay and len(_tk(con_lai)) >= 2:
            ra.append({"muc": "Vừa", "tep": t["ten"],
                       "noi_dung": "Hợp đồng có nhiều tài khoản nhưng chưa tách được tài khoản bên mua: kiểm tay."})
    if not hd:
        ly_do = "không đọc được số tài khoản trong hợp đồng" if hop_dong else "chưa nạp hợp đồng ở tab Soát điều khoản"
        return [{"muc": "Vừa", "tep": "", "noi_dung": f"Chưa kiểm tài khoản thụ hưởng: {ly_do}."}]
    for t in chung_tu:
        van = toan_van(t)
        if "đề nghị" not in van.lower() and "thụ hưởng" not in van.lower():
            continue
        if not _tk(van) and ("đề nghị thanh toán" in van.lower() or "thụ hưởng" in van.lower()):
            ra.append({"muc": "Vừa", "tep": t["ten"],
                       "noi_dung": "Chưa kiểm được tài khoản thụ hưởng: không đọc được số tài khoản trong đề nghị."})
        for tk in sorted(_tk(van) - hd):
            ra.append({"muc": "Nặng", "tep": t["ten"],
                       "noi_dung": f"Tài khoản thụ hưởng {tk} khác tài khoản trong hợp đồng ({', '.join(sorted(hd))})."})
    return ra


def _kiem_vat(meta: dict, ten: str) -> list[dict]:
    ra = []
    if meta.get("vat_mo_ho") and not meta.get("vat_gom"):
        ra.append({"muc": "Vừa", "tep": ten, "noi_dung": "Vừa ghi chưa gồm vừa ghi đã gồm VAT (hoặc chỉ dòng tổng ghi đã "
                   "gồm): đang coi đơn giá chưa gồm VAT, kiểm lại và tick nếu đơn giá đã gồm."})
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
    gia_goc: dict[str, list] = {}
    chua_hieu_luc: dict[str, str] = {}
    xep = []
    for g in goc:
        ngay = doc_ngay(g["meta"].get("ngay_hieu_luc") or "")
        if ngay is None:
            raise ValueError(f"Thiếu ngày hiệu lực của {g['tep']['ten']}: hãy nhập.")
        xep.append((ngay, g))
    for ngay, g in sorted(xep, key=lambda x: x[0]):
        ten = g["tep"]["ten"]
        loi = []
        dong = doc_dong_gia(g["tep"], loi)
        if loi:
            tai_lieu.append({"muc": "Vừa", "tep": ten, "noi_dung": f"{len(loi)} dòng không đọc được giá."})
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
                    gia_goc.setdefault(k, []).append((r, g, ngay))
                else:
                    chua_hieu_luc[k] = ten
    dong_ra = []
    truoc: dict[str, tuple] = {}
    ct_xep = sorted(chung_tu, key=lambda c: c["meta"].get("ngay_hieu_luc") or "")
    for c in ct_xep:
        meta, ten_ct = c["meta"], c["tep"]["ten"]
        ngay_ct = doc_ngay(meta.get("ngay_hieu_luc") or "")
        tai_lieu += _kiem_vat(meta, ten_ct)
        loi = []
        dong = doc_dong_gia(c["tep"], loi)
        if loi:
            tai_lieu.append({"muc": "Vừa", "tep": ten_ct, "noi_dung": f"{len(loi)} dòng không đọc được giá."})
        if not dong:
            tai_lieu.append({"muc": "Vừa", "tep": ten_ct, "noi_dung": "Không đọc được dòng đơn giá nào."})
        het_han = set()
        for r in dong:
            khoa = _khoa(r)
            chon, ma = _tim_gia(gia_goc, r), bo_dau(r["ma"])
            gia_ct = _truoc_vat(r["gia"], meta)
            co, lech, g_goc, theo, dvt_goc = [], None, None, "", ""
            if not r["chac"]:
                co.append("Chưa đọc chắc")
            elif r["sl"] and r["tt"] and not _nhan_khop(r["sl"], r["gia"], r["tt"]):
                co.append("Thành tiền sai")
            if chon is None:
                co.append("Mã không có trong HĐ")
                cho = next((chua_hieu_luc[x] for x in khoa if x in chua_hieu_luc), "")
                theo = f"{cho} chưa hiệu lực" if cho else ""
            else:
                rg, g, ngay = chon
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
                elif r["chac"] and not g_goc:
                    co.append("Không so được")
                elif r["chac"]:
                    lech = (gia_ct - g_goc) * 100 / g_goc
                    co.append("Lệch giá" if abs(lech) > nguong else "Khớp")
            cu = max((v for x in khoa if (v := truoc.get(x)) and not (ma and v[3] and v[3] != ma)),
                     key=lambda v: v[4], default=None)
            if cu and r["chac"] and cu[2] == chuan_dvt(r["dvt"]) and cu[1] != ten_ct and cu[0] != gia_ct:
                co.append("Giá khác đợt trước")
                theo = (theo + " · " if theo else "") + f"đợt trước {cu[1]}: " + f"{_ra_so(cu[0]):,}".translate(str.maketrans(",.", ".,"))
            if r["chac"]:
                for x in khoa:
                    truoc[x] = (gia_ct, ten_ct, chuan_dvt(r["dvt"]), ma, len(dong_ra))
            dong_ra.append({
                "ma": r["ma"], "ten": r["ten"], "dvt": r["dvt"],
                "dvt_goc": dvt_goc if "Đổi đơn vị" in co else "",
                "gia_goc": None if g_goc is None else _ra_so(g_goc), "theo": theo, "gia_ct": _ra_so(gia_ct),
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
