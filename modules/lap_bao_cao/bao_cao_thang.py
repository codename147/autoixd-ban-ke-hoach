"""Báo cáo tháng: số tháng = lũy kế cuối kỳ trừ lũy kế đầu kỳ, làm trên mẫu là báo cáo tháng trước.

Kỳ mặc định 26 tháng trước đến 25 tháng này (báo cáo năm: 01/01 đến 31/12), người dùng sửa được hai ngày.
Báo cáo năm (loai="nam") dùng chung mã: mẫu là báo cáo năm trước, số liệu gom theo tháng từ báo cáo ngày hoặc báo cáo tháng.
Dòng của mẫu tháng trùng số dòng của báo cáo ngày (cùng khung hạng mục).
"""
from __future__ import annotations

import base64
import binascii
import calendar
import difflib
import hashlib
import io
import re
from datetime import date, timedelta
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

import openpyxl
from xml.parsers.expat import ExpatError

from .bao_cao_ngay import (MIME, _KHOA, CanChonSheet, _cap_tieu_de, _NS, _REL, LoiBaoCaoNgay, _bat_tinh_lai, _bo_dau, _cache_cong_thuc, _chu,
                           _con, _cot, _dat_o, _doc_json, _doc_rel, _doc_xlsx, _duyet_tep, _e, _luu_json, _phien,
                           _rel_muc, _Sheet, _so, _Styles, _them, _txt, _xml, ngay_tu_ten)

TEN_SHEET = "bao cao san luong thang"
TEN_SHEET_NAM = "bao cao san luong nam"
_NGAY3 = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_DAU = r"\s*[/.\-]\s*|\s+n[ăa]m\s+"  # giữa tháng và năm
_THANG_NAM = re.compile(rf"(?i)(th[áa]ng)\s+(\d{{1,2}})({_DAU})(\d{{4}})")
_THANG = re.compile(rf"(?i)(th[áa]ng)\s+(\d{{1,2}})(?![\d/])(?!(?:{_DAU})\d{{4}})")  # có năm thì _THANG_NAM lo


def _cuoi_thang(n, t):
    return calendar.monthrange(n, t)[1]


def _sang_thang(s):
    """Dời mọi ngày và tháng trong tiêu đề sang kỳ kế tiếp (Tháng 11 -> Tháng 12, 31/12/2026 -> 31/01/2027)."""
    def ngay(m):
        d, t, n = map(int, m.groups())
        cuoi_cu = d == _cuoi_thang(n, t)
        t, n = (1, n + 1) if t == 12 else (t + 1, n)
        return f"{_cuoi_thang(n, t) if cuoi_cu else min(d, _cuoi_thang(n, t)):02d}/{t:02d}/{n}"

    def thang_nam(m):
        t, n = int(m[2]), int(m[4])
        t, n = (1, n + 1) if t == 12 else (t + 1, n)
        return f"{m[1]} {t}{m[3]}{n}"

    s = _NGAY3.sub(ngay, s)
    s = _THANG_NAM.sub(thang_nam, s)
    return _THANG.sub(lambda m: f"{m[1]} {int(m[2]) % 12 + 1}", s)


_MOC_NAM = re.compile(rf"(?i)(\d{{1,2}})/(\d{{1,2}})/(\d{{4}})|(th[áa]ng)\s+\d{{1,2}}(?:{_DAU})(\d{{4}})|(n[ăa]m)\s+(\d{{4}})")


def _sang_nam(s, k, nam_sau):
    """Tiêu đề báo cáo năm: dời năm k bước; "tháng m/yyyy" thành "năm yyyy", "tháng m" trơn thành "năm <nam_sau>"."""
    def chu_nam(chu):
        return "NĂM" if chu.isupper() else "Năm" if chu[0].isupper() else "năm"

    def doi(m):
        if m[3]:
            d, t, n = int(m[1]), int(m[2]), int(m[3]) + k
            return f"{min(d, _cuoi_thang(n, t)):02d}/{t:02d}/{n}"
        return f"{chu_nam(m[4])} {int(m[5]) + k}" if m[4] else f"{m[6]} {int(m[7]) + k}"

    s = _MOC_NAM.sub(doi, s)
    return _THANG.sub(lambda m: f"{chu_nam(m[1])} {nam_sau}", s)


def _ten_sheet_thang(wb):
    return next((n for n in wb.sheetnames if _bo_dau(n).startswith((TEN_SHEET, TEN_SHEET_NAM))), None)


def _la_mau_nam(sheet):
    return _bo_dau(sheet).startswith(TEN_SHEET_NAM)


def _doc_dau_ky(raw, ten):
    """(tên sheet, ngày lũy kế cuối kỳ trước ghi ở K6) của báo cáo tháng trước, hoặc None nếu tệp không phải mẫu tháng."""
    try:
        with io.BytesIO(raw) as b:
            wb = openpyxl.load_workbook(b, read_only=True, data_only=True, keep_links=False)
            try:
                sheet = _ten_sheet_thang(wb)
                if sheet is None:
                    return None
                hang = next(wb[sheet].iter_rows(min_row=6, max_row=6, max_col=11, values_only=True))
                m = _NGAY3.search(_chu(hang[10]))
                if not m:
                    raise LoiBaoCaoNgay(f"{ten}: ô K6 không ghi ngày “Lũy kế đến dd/mm/yyyy”.")
                d, t, n = map(int, m.groups())
                return sheet, date(n, t, d)
            finally:
                wb.close()
    except (BadZipFile, KeyError, ValueError, OSError, ExpatError) as exc:
        raise LoiBaoCaoNgay(f"Không đọc được workbook: {ten}.") from exc


def tinh_ky(cuoi_ky_truoc: date):
    dau = cuoi_ky_truoc + timedelta(days=1)
    t, n = (1, dau.year + 1) if cuoi_ky_truoc.month == 12 else (cuoi_ky_truoc.month + 1, cuoi_ky_truoc.year)
    return dau, date(n, t, 25)


def _khoa_ten(nhom, ten):
    """Khoá khớp tên, từ chặt đến lỏng: đủ đường mục cha, chỉ mục cha gần nhất, chỉ tên."""
    t = tuple(_chu(x).casefold() for x in nhom.split(" › ")) if nhom else ()
    ten = _chu(ten).casefold()
    return [(t, ten), (t[-1:], ten), ((), ten)]


def _duyet_hang(ws):
    """(dòng, mục cha, hàng A..K) của sheet tháng/năm; mục cha dựng như báo cáo ngày."""
    tieu_de = []
    for r, h in enumerate(ws.iter_rows(max_col=11, values_only=True), 1):
        if len(h) < 11 or h[3] is None:
            continue
        nhom = None
        if r >= 8 and _chu(h[3]):
            if not _chu(h[5]):
                cap = _cap_tieu_de(h[1])
                tieu_de = [(i, t) for i, t in tieu_de if i < cap] + [(cap, _chu(h[3]))]
            else:
                nhom = " › ".join(t for _, t in tieu_de)
        yield r, nhom, h


def _doc_mau(raw, sheet):
    """({dòng: (tên cột D, giá trị K)}, chỉ mục khớp tên) của sheet tháng trong mẫu."""
    with io.BytesIO(raw) as b:
        wb = openpyxl.load_workbook(b, read_only=True, data_only=True, keep_links=False)
        try:
            o, chi_muc, chuoi = {}, [{}, {}, {}], []
            for r, nhom, h in _duyet_hang(wb[sheet]):
                o[r] = (_chu(h[3]), h[10])
                if nhom is None:
                    continue
                for cap, k in zip(chi_muc, _khoa_ten(nhom, h[3])):
                    cap.setdefault(k, []).append(r)
                chuoi.append((r, _the(nhom, h[3], h[5])))
            return o, {"khoa": chi_muc, "chuoi": chuoi}
        finally:
            wb.close()


def _doc_thang(raw, sheet):
    """Báo cáo tháng làm nguồn cho báo cáo năm: cùng dạng "muc" như báo cáo ngày (đầu kỳ = K - J)."""
    so = lambda v: float(v) if isinstance(v, (int, float)) else 0.0
    with io.BytesIO(raw) as b:
        wb = openpyxl.load_workbook(b, read_only=True, data_only=True, keep_links=False)
        try:
            return {r: {"dong": r, "ten": _chu(h[3]), "dvt": _chu(h[5]), "nhom": nhom,
                        "i": so(h[10]) - so(h[9]), "j": so(h[9]), "k": so(h[10])}
                    for r, nhom, h in _duyet_hang(wb[sheet]) if nhom is not None}
        finally:
            wb.close()


def _thang_truoc(d):
    t, n = (12, d.year - 1) if d.month == 1 else (d.month - 1, d.year)
    return date(n, t, min(d.day, _cuoi_thang(n, t)))


def _the(nhom, ten, dvt):
    """Thẻ để dóng hàng theo thứ tự: mục cha gần nhất + tên + đơn vị (bỏ dấu cách thừa, không phân biệt hoa thường)."""
    return (_chu(nhom.split(" › ")[-1] if nhom else "").casefold(), _chu(ten).casefold(), _chu(dvt).casefold())


def _khop_khung_lech(chi_muc, muc):
    """{khoá báo cáo ngày: dòng mẫu} khi khung lệch: dóng hàng theo thứ tự hạng mục (giữ đúng tên trùng ở nhiều mục),
    phần còn lại khớp theo tên + mục cha; không khớp thì không có trong kết quả."""
    ds = sorted(muc.items(), key=lambda x: x[1]["dong"])
    mau = chi_muc["chuoi"]
    sm = difflib.SequenceMatcher(None, [t for _, t in mau], [_the(m["nhom"], m["ten"], m["dvt"]) for _, m in ds],
                                 autojunk=False)
    kq = {}
    for a, b, n in sm.get_matching_blocks():
        for i in range(n):
            kq[ds[b + i][0]] = mau[a + i][0]
    da = set(kq.values())
    for k, m in ds:
        if k not in kq:
            r = _khop_ten(chi_muc["khoa"], m, da)
            if r is not None:
                kq[k] = r
    return kq


def _khop_ten(chi_muc, m, da):
    """Dòng mẫu cho hạng mục m: khoá đủ đường mục cha lấy dòng chưa dùng đầu tiên (tên trùng theo thứ tự);
    khoá lỏng hơn chỉ dùng khi trong mẫu là duy nhất."""
    for muc, k in enumerate(_khoa_ten(m["nhom"], m["ten"])):
        ds = chi_muc[muc].get(k, [])
        if muc and len(ds) != 1:
            continue
        r = next((r for r in ds if r not in da), None)
        if r is not None:
            da.add(r)
            return r
    return None


def _chon_mau(mau):
    """Bỏ bản trùng; nhiều mẫu thì lấy mẫu có ngày K6 mới nhất, hai mẫu cùng ngày thì bắt người dùng chọn."""
    duy_nhat = {hashlib.sha256(m[1]).digest(): m for m in mau}
    mau = sorted(duy_nhat.values(), key=lambda m: m[3])
    if not mau:
        raise LoiBaoCaoNgay("Cần đúng một báo cáo tháng trước (tệp .xlsx có sheet “Bao cao san luong thang”) để làm mẫu.")
    moi = [m for m in mau if m[3] == mau[-1][3]]
    if len(moi) > 1:
        raise LoiBaoCaoNgay(f"Có {len(moi)} báo cáo tháng cùng lũy kế đến {moi[0][3]:%d/%m/%Y}; chỉ chọn một tệp làm mẫu: "
                            + "; ".join(m[0] for m in moi))
    return mau[-1]


def phan_tich(tep, chon_sheet=None, *, tu=None, den=None, loai="thang"):
    nam = loai == "nam"
    if tu is not None and den is not None and tu > den:
        raise LoiBaoCaoNgay("Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.")
    co_ngay, mau, bo_qua = [], [], []
    for _, ten, raw in _duyet_tep(tep):
        ngay = ngay_tu_ten(ten)
        if ngay is None:
            thong_tin = _doc_dau_ky(raw, ten)
            if thong_tin:
                mau.append((ten, raw, *thong_tin))
            else:
                bo_qua.append(f"{ten}: tên không có ngày báo cáo và không phải báo cáo tháng")
        else:
            co_ngay.append((ngay, ten, raw))
    thang_trong_ky = []
    if nam:
        mau_nam = [m for m in mau if _la_mau_nam(m[2])]
        thang = [m for m in mau if not _la_mau_nam(m[2])]
        dau_tam = tu or (max(mau_nam, key=lambda m: m[3])[3] + timedelta(1) if mau_nam else None)
        if dau_tam is None:
            raise LoiBaoCaoNgay("Cần chọn khoảng ngày và một báo cáo năm trước (làm mẫu).")
        cuoi_tam = den or date(dau_tam.year, 12, 31)
        thang_trong_ky = [m for m in thang if dau_tam <= m[3] <= cuoi_tam]
        # chưa có báo cáo năm: khung là báo cáo tháng trước kỳ, không có nữa thì báo cáo tháng mới nhất trong kỳ
        ung_vien = ([m for m in mau_nam if m[3] < cuoi_tam] or [m for m in thang if m[3] < dau_tam]
                    or [m for m in thang if m[3] < cuoi_tam])
        if not ung_vien:
            raise LoiBaoCaoNgay("Cần một báo cáo năm trước (tệp .xlsx có sheet “Bao cao san luong nam”, "
                                "lần đầu dùng báo cáo tháng cuối năm trước) để làm mẫu.")
        ten_mau, raw_mau, sheet, cuoi_truoc = _chon_mau(ung_vien)
        trong_ky = {m[0] for m in thang_trong_ky}
        bo_qua += [f"{m[0]}: không làm mẫu, không nằm trong kỳ" for m in mau if m[0] != ten_mau and m[0] not in trong_ky]
    else:
        bo_qua += [f"{m[0]}: báo cáo năm, không dùng cho báo cáo tháng" for m in mau if _la_mau_nam(m[2])]
        ten_mau, raw_mau, sheet, cuoi_truoc = _chon_mau([m for m in mau if not _la_mau_nam(m[2])])
        bo_qua += [f"{m[0]}: báo cáo tháng cũ hơn mẫu đang dùng" for m in mau
                   if m[0] != ten_mau and not _la_mau_nam(m[2])]
    dau = tu or cuoi_truoc + timedelta(1)
    cuoi = den or (date(dau.year, 12, 31) if nam else tinh_ky(cuoi_truoc)[1])
    if cuoi <= cuoi_truoc or cuoi < dau:
        raise LoiBaoCaoNgay("Ngày báo cáo phải sau ngày lũy kế của mẫu tháng trước.")
    noi_tiep = dau == cuoi_truoc + timedelta(1)
    # Chỉ đọc tệp trong kỳ; tệp cũ ngoài kỳ (kể cả trùng ngày, thiếu sheet) chỉ được liệt kê.
    theo_ngay, tep_ngay, phu = {}, {}, []
    for ten, raw, sheet_thang, d in sorted(thang_trong_ky, key=lambda m: m[3]):
        ma = hashlib.sha256(raw).digest()
        if d in theo_ngay:
            if ma != theo_ngay[d][1]:
                raise LoiBaoCaoNgay(f"Có hai báo cáo tháng khác nhau cùng lũy kế đến {d:%d/%m/%Y}; chỉ chọn một bản.")
            continue
        theo_ngay[d] = (_doc_thang(raw, sheet_thang), ma)
        phu.append((_thang_truoc(d), d))
    trung = []
    for ngay, ten, raw in co_ngay:
        if not dau <= ngay <= cuoi:
            bo_qua.append(f"{ten}: ngoài kỳ {dau:%d/%m/%Y}–{cuoi:%d/%m/%Y}")
            continue
        if ngay.isoformat() in tep_ngay:
            if hashlib.sha256(raw).digest() == hashlib.sha256(tep_ngay[ngay.isoformat()][1]).digest():
                continue
            raise LoiBaoCaoNgay(f"Có hai bản khác nhau cho ngày {ngay:%d/%m/%Y}; chỉ chọn một bản.")
        ngay_doc = _doc_xlsx(ten, raw, ngay, (chon_sheet or {}).get(ten))
        tep_ngay[ngay.isoformat()] = (ten, raw, ngay_doc["sheet_sl"])
        if any(a < ngay <= b for a, b in phu):
            trung.append(ngay)  # khối lượng ngày này đã nằm trong báo cáo tháng
        else:
            theo_ngay[ngay] = (ngay_doc["muc"], None)
    if trung:
        bo_qua.append(f"{len(trung)} báo cáo ngày ({min(trung):%d/%m}–{max(trung):%d/%m}) đã nằm trong báo cáo tháng, "
                      "không cộng thêm khối lượng")
    ngay_ky = sorted(theo_ngay)
    if not ngay_ky:
        raise LoiBaoCaoNgay(f"Không có báo cáo ngày nào trong kỳ {dau:%d/%m/%Y} đến {cuoi:%d/%m/%Y}.")
    ngay_cuoi = ngay_ky[-1]
    if nam:  # báo cáo năm gom theo tháng: thiếu = tháng không có báo cáo nào
        co_thang = {d.isoformat()[:7] for d in theo_ngay}
        thieu = [c for c in _cac_cot(dau, ngay_cuoi, nam) if c not in co_thang]
    else:
        thieu = [c for c in _cac_cot(dau, ngay_cuoi, nam) if date.fromisoformat(c) not in theo_ngay]
    o_mau, chi_muc = _doc_mau(raw_mau, sheet)
    # Mỗi ngày: khung khớp mẫu (cùng tên ở cùng số dòng) thì theo số dòng; khung khác thì khớp theo tên + mục cha.
    theo_dong, khong_khop, canh_bao = {}, {}, []
    if nam and not _la_mau_nam(sheet):
        canh_bao.append("Chưa có báo cáo năm trước: dùng báo cáo tháng làm khung, cột năm trước để trống. "
                        "Kiểm lại số năm nếu thiếu báo cáo đầu năm.")
    if not noi_tiep and tu is not None:
        canh_bao.append(f"Ngày bắt đầu {dau:%d/%m/%Y} không liền sau lũy kế của mẫu ({cuoi_truoc:%d/%m/%Y}): "
                        "đầu kỳ lấy lũy kế trước báo cáo đầu tiên trong kỳ.")
    for d in ngay_ky:
        muc = theo_ngay[d][0]
        if all(o_mau.get(m["dong"], ("",))[0] == _chu(m["ten"]) for m in muc.values()):
            cap = [(m["dong"], m) for m in muc.values()]
        else:
            khop = _khop_khung_lech(chi_muc, muc)
            cap = [(khop[k], m) for k, m in muc.items() if k in khop]
            for k, m in muc.items():
                if k not in khop:
                    khong_khop.setdefault((m["nhom"], m["ten"]), []).append(d)
        for r, m in cap:
            theo_dong.setdefault(r, {})[d] = m
    for (nhom, ten), ds in khong_khop.items():
        canh_bao.append(f"Không tìm thấy trong báo cáo tháng trước: {nhom + ' › ' if nhom else ''}{ten} "
                        f"(báo cáo ngày {', '.join(f'{d:%d/%m}' for d in ds)}); không ghi vào sheet tháng")
    dong = []
    for r in sorted(theo_dong):
        co = sorted(theo_dong[r])
        m, cb = theo_dong[r][co[-1]], []
        if co[-1] != ngay_cuoi:
            cb.append(f"có trong báo cáo ngày {co[-1]:%d/%m} nhưng không có ở ngày {ngay_cuoi:%d/%m}; không ghi vào sheet tháng")
        i_ngay = theo_dong[r][co[0]]["i"]
        try:
            i_dau = (_so(o_mau[r][1], f"K{r}") or 0) if noi_tiep else i_ngay
        except LoiBaoCaoNgay:
            cb.append(f"ô K{r} báo cáo tháng trước không phải số, coi đầu kỳ bằng 0")
            i_dau = 0
        if abs(i_ngay - i_dau) > 1e-6:
            cb.append(f"lũy kế kỳ trước ở báo cáo {'' if nam else 'ngày '}{co[0]:%d/%m} là {i_ngay:g}, khác lũy kế đến "
                      f"{cuoi_truoc:%d/%m} của báo cáo {'mẫu' if nam else 'tháng trước'} là {i_dau:g}; đầu kỳ lấy {i_dau:g}")
        thang = m["k"] - i_dau
        if thang < -1e-9:
            cb.append(f"số {'năm' if nam else 'tháng'} âm ({thang:g}): lũy kế ngày {co[-1]:%d/%m} nhỏ hơn đầu kỳ")
        theo = {}
        for d in co:
            if theo_dong[r][d]["j"]:
                c = d.isoformat()[:7] if nam else d.isoformat()
                theo[c] = theo.get(c, 0) + theo_dong[r][d]["j"]
        tong = sum(theo.values())
        dong.append({"dong": r if co[-1] == ngay_cuoi else None, "ten": m["ten"], "dvt": m["dvt"], "nhom": m["nhom"],
                     "i_dau": i_dau, "k_cuoi": m["k"], "thang": thang, "theo_ngay": theo, "tong_ngay": tong,
                     "chenh": thang - tong, "hoat_dong": bool(theo) or abs(thang) > 1e-9 or bool(cb), "canh_bao": cb})
        canh_bao += [f"Dòng {r} – {m['ten']}: {c}" for c in cb]
    # số bước dời tiêu đề: tháng/năm của ngày kết thúc so với lũy kế của mẫu; không chọn ngày thì như cũ (1 tháng)
    buoc = cuoi.year - cuoi_truoc.year
    if not nam:
        buoc = 1 if tu is None else max(buoc * 12 + cuoi.month - cuoi_truoc.month, 0)
    dl = {"loai": loai, "buoc": buoc, "mau": ten_mau, "sheet": sheet, "dau": dau.isoformat(), "cuoi": cuoi.isoformat(),
            "cuoi_truoc": cuoi_truoc.isoformat(), "ngay_cuoi": ngay_cuoi.isoformat(),
            "co": [d.isoformat() for d in ngay_ky], "thieu": thieu, "dong": dong, "canh_bao": canh_bao,
            "bo_qua": bo_qua}
    return dl, raw_mau


def _co_f(c):
    return c is not None and _con(c, "f") is not None


def _sst(goi, wb_path, ds_r):
    p = next((_rel_muc(wb_path, e.getAttribute("Target")) for e in ds_r
              if e.getAttribute("Type").endswith("/sharedStrings")), None)
    if p is None:
        return []
    return ["".join(_txt(t) for t in si.getElementsByTagNameNS(_NS, "t"))
            for si in _e(_xml(goi.read(p)).documentElement, "si")]


def _chu_o(c, sst):
    t = c.getAttribute("t")
    if t == "s" and _con(c, "v") is not None:
        return sst[int(_txt(_con(c, "v")))]
    if t == "inlineStr" and _con(c, "is") is not None:
        return "".join(_txt(x) for x in _con(c, "is").getElementsByTagNameNS(_NS, "t"))
    return None


def _ghi(c, val):
    f = _con(c, "f")
    if f is not None and f.getAttribute("t") and f.hasAttribute("ref"):
        raise LoiBaoCaoNgay(f"Ô {c.getAttribute('r')} là công thức dùng chung của mẫu, không ghi đè được.")
    _dat_o(c, val)


def _so_o(c):
    v = _con(c, "v") if c is not None else None
    if v is None or c.getAttribute("t") not in ("", "n"):
        return None
    try:
        return float(_txt(v))
    except ValueError:
        return None


def _chep_j_sang_i(j, i):
    """Cột I mới = cột J cũ; công thức thường (vd =1.2/38*37) chép nguyên, công thức dùng chung chỉ lấy giá trị."""
    f = _con(j, "f") if j is not None else None
    if f is not None and not f.getAttribute("t"):
        _dat_o(i, _so_o(j), f=_txt(f))
    else:
        _dat_o(i, _so_o(j))


def _kieu(styles, *, dam=False, cam=False):
    khoa = ("thang", dam, cam)
    if khoa not in styles.bo_nho:
        xf = _e(styles.xfs, "xf")[0].cloneNode(True)
        if cam:
            fill = _them(styles.fills, "fill")
            pat = _them(fill, "patternFill")
            pat.setAttribute("patternType", "solid")
            _them(pat, "fgColor").setAttribute("rgb", "FFFFC000")
            _them(pat, "bgColor").setAttribute("indexed", "64")
            styles.fills.setAttribute("count", str(len(_e(styles.fills, "fill"))))
            xf.setAttribute("fillId", str(len(_e(styles.fills, "fill")) - 1))
            xf.setAttribute("applyFill", "1")
        if dam:
            fonts = _con(styles.goc, "fonts")
            font = _e(fonts, "font")[int(xf.getAttribute("fontId") or 0)].cloneNode(True)
            for b in _e(font, "b"):
                font.removeChild(b)
            font.insertBefore(font.ownerDocument.createElementNS(font.namespaceURI, (f"{font.prefix}:" if font.prefix else "") + "b"),
                              font.firstChild)
            fonts.appendChild(font)
            fonts.setAttribute("count", str(len(_e(fonts, "font"))))
            xf.setAttribute("fontId", str(len(_e(fonts, "font")) - 1))
            xf.setAttribute("applyFont", "1")
        styles.xfs.appendChild(xf)
        styles.xfs.setAttribute("count", str(len(_e(styles.xfs, "xf"))))
        styles.bo_nho[khoa] = len(_e(styles.xfs, "xf")) - 1
    return styles.bo_nho[khoa]


def _o_xml(ref, val=None, *, f=None, s=None):
    a = f' s="{s}"' if s is not None else ""
    if isinstance(val, str) and f is None:
        return f'<c r="{ref}" t="inlineStr"{a}><is><t xml:space="preserve">{escape(val)}</t></is></c>'
    noi = (f"<f>{escape(f)}</f>" if f is not None else "") + (f"<v>{val!r}</v>" if val is not None else "")
    return f'<c r="{ref}"{a}>{noi}</c>' if noi or s is not None else ""


def _cac_cot(dau, cuoi, nam):
    """Khoá cột từ dau đến cuoi: từng ngày "yyyy-mm-dd", báo cáo năm thì từng tháng "yyyy-mm"."""
    ds = [(dau + timedelta(i)).isoformat() for i in range((cuoi - dau).days + 1)]
    return list(dict.fromkeys(d[:7] for d in ds)) if nam else ds


def _sheet_theo_doi(dl, styles):
    nam = dl.get("loai") == "nam"
    dau, ngay_cuoi = date.fromisoformat(dl["dau"]), date.fromisoformat(dl["ngay_cuoi"])
    cuoi = date.fromisoformat(dl["cuoi"])
    cot = _cac_cot(dau, ngay_cuoi, nam)
    nhan = [f"{c[5:7]}/{c[:4]}" if nam else f"{c[8:10]}/{c[5:7]}" for c in cot]
    thieu, dam, cam = set(dl["thieu"]), _kieu(styles, dam=True), _kieu(styles, cam=True)
    n = len(cot)
    don_vi = "THÁNG" if nam else "NGÀY"
    c_tong, c_thang, c_chenh, c_ghi = (_cot(4 + n + i) for i in range(4))
    hang = [[_o_xml("A1", f"SẢN LƯỢNG TỪNG {don_vi}, KỲ {dau:%d/%m/%Y} ĐẾN {cuoi:%d/%m/%Y}", s=dam)],
            [_o_xml(f"{_cot(i + 1)}2", t, s=dam) for i, t in enumerate(["Nhóm", "Hạng mục", "ĐVT"])]
            + [_o_xml(f"{_cot(4 + i)}2", nhan[i], s=cam if c in thieu else dam) for i, c in enumerate(cot)]
            + [_o_xml(f"{c}2", t, s=dam) for c, t in ((c_tong, f"Cộng các {don_vi.lower()} (ΣJ)"),
                                                       (c_thang, f"Số {'năm' if nam else 'tháng'} (lũy kế)"),
                                                       (c_chenh, "Chênh lệch"), (c_ghi, "Ghi chú"))]]
    for x in dl["dong"]:
        if not x["hoat_dong"]:
            continue
        r = len(hang) + 1
        o = [_o_xml(f"A{r}", x["nhom"]), _o_xml(f"B{r}", x["ten"]), _o_xml(f"C{r}", x["dvt"])]
        o += [_o_xml(f"{_cot(4 + i)}{r}", x["theo_ngay"].get(c)) for i, c in enumerate(cot)]
        lech = abs(x["chenh"]) > 1e-9
        o += [_o_xml(f"{c_tong}{r}", round(x["tong_ngay"], 9), f=f"SUM(D{r}:{_cot(3 + n)}{r})"),
              _o_xml(f"{c_thang}{r}", round(x["thang"], 9)),
              _o_xml(f"{c_chenh}{r}", round(x["chenh"], 9), f=f"{c_thang}{r}-{c_tong}{r}", s=cam if lech else None),
              _o_xml(f"{c_ghi}{r}", "; ".join(x["canh_bao"]) or None)]
        hang.append(o)
    if dl.get("bo_qua"):
        hang.append([])
        hang.append([_o_xml(f"A{len(hang) + 1}", "Tệp không dùng khi lập báo cáo", s=dam)])
        for t in dl["bo_qua"]:
            hang.append([_o_xml(f"A{len(hang) + 1}", t)])
    du_lieu = "".join(f'<row r="{i}">{"".join(o)}</row>' for i, o in enumerate(hang, 1) if o)
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="{_NS}" xmlns:r="{_REL}">'
            '<sheetViews><sheetView workbookViewId="0"><pane xSplit="3" ySplit="2" topLeftCell="D3" activePane="bottomRight" '
            'state="frozen"/></sheetView></sheetViews><sheetFormatPr defaultRowHeight="15"/>'
            f'<cols><col min="1" max="1" width="36" customWidth="1"/><col min="2" max="2" width="44" customWidth="1"/>'
            f'<col min="{n + 7}" max="{n + 7}" width="60" customWidth="1"/></cols>'
            f"<sheetData>{du_lieu}</sheetData></worksheet>").encode("utf-8")


THEO_DOI = "Theo doi tung ngay"


def xuat(raw_mau, dl):
    """Sửa trực tiếp XML trong gói xlsx của mẫu; mọi phần không liên quan giữ nguyên byte."""
    cuoi = date.fromisoformat(dl["ngay_cuoi"])
    ket = date.fromisoformat(dl["cuoi"])
    nam, buoc = dl.get("loai") == "nam", dl.get("buoc", 1)

    def doi_ky(s):
        if nam:
            return _sang_nam(s, buoc, ket.year + 1)
        for _ in range(buoc):
            s = _sang_thang(s)
        return s

    out = io.BytesIO()
    with ZipFile(io.BytesIO(raw_mau)) as goi, ZipFile(out, "w", ZIP_DEFLATED) as moi:
        wb_path = "xl/workbook.xml"
        wb = _xml(goi.read(wb_path))
        rel_path, rel = _doc_rel(goi, wb_path)
        ds_r = _e(rel.documentElement, "Relationship")
        rr = {e.getAttribute("Id"): e for e in ds_r}
        the_sheets = _e(_con(wb.documentElement, "sheets"), "sheet")
        path_cua = {e.getAttribute("name"): _rel_muc(wb_path, rr[e.getAttributeNS(_REL, "id")].getAttribute("Target"))
                    for e in the_sheets}
        sst = _sst(goi, wb_path, ds_r)
        styles_path = _rel_muc(wb_path, next(e for e in ds_r if e.getAttribute("Type").endswith("/styles"))
                               .getAttribute("Target"))
        styles_dom = _xml(goi.read(styles_path))
        styles = _Styles(styles_dom)
        thay, bo = {}, set()

        path = path_cua[dl["sheet"]]
        dom = _xml(goi.read(path))
        ws = _Sheet(dom)
        khung_thang = nam and not _la_mau_nam(dl["sheet"])
        if khung_thang:  # cột J của mẫu là số một tháng, không phải số năm trước
            for r in [r for r in ws.ds if r >= 8]:
                c = ws.o.get(f"I{r}")
                if c is not None and not _co_f(c) and _so_o(c) is not None:
                    _dat_o(c, None)
        for x in dl["dong"]:
            r = x["dong"]
            if r is None:
                continue
            j = ws.o.get(f"J{r}")
            if not khung_thang:
                _chep_j_sang_i(j, ws.cell("I", r))
            _ghi(ws.cell("J", r), round(x["thang"], 9) if abs(x["thang"]) > 1e-9 else None)
            k = ws.o.get(f"K{r}")
            if _co_f(k):
                _cache_cong_thuc(k, x["k_cuoi"])
            elif x["k_cuoi"] or k is not None:
                _ghi(ws.cell("K", r), x["k_cuoi"] if x["k_cuoi"] or _so_o(k) is not None else None)
            # d3: kế hoạch, nghiệm thu: chỉ xoá số nhập tay, giữ ô công thức và ô chữ.
            for col in ("L", "N", "O"):
                c = ws.o.get(f"{col}{r}")
                if c is not None and not _co_f(c) and _so_o(c) is not None:
                    _dat_o(c, None)
        for r in range(1, 7):
            for c in _e(ws.ds[r], "c") if r in ws.ds else []:
                cu = None if _co_f(c) else _chu_o(c, sst)
                if cu and doi_ky(cu) != cu:
                    _dat_o(c, doi_ky(cu))
        for ma in ("K", "U"):
            _dat_o(ws.cell(ma, 6), f"Lũy kế đến {cuoi:%d/%m/%Y}")
        if nam:
            _dat_o(ws.cell("I", 6), f"Năm {ket.year - 1}")
            _dat_o(ws.cell("J", 6), f"Năm {ket.year}")
        if khung_thang:
            _dat_o(ws.cell("M", 6), f"Lũy kế đến 31/12/{ket.year + 1}")
        thay[path] = dom.toxml(encoding="utf-8")

        cu_ten = dl["sheet"]
        moi_ten = f"Bao cao san luong nam {ket.year}" if nam else doi_ky(cu_ten)
        if moi_ten != cu_ten and moi_ten in path_cua:
            raise LoiBaoCaoNgay(f"Mẫu đã có sheet “{moi_ten}”.")
        for e in the_sheets:
            if e.getAttribute("name") == cu_ten:
                e.setAttribute("name", moi_ten)

        td = _sheet_theo_doi(dl, styles)
        if THEO_DOI in path_cua:  # mẫu là báo cáo tháng app xuất kỳ trước
            thay[path_cua[THEO_DOI]] = td
        else:
            ten_part = {i.filename for i in goi.infolist()}
            so = next(i for i in range(1, 10000) if f"xl/worksheets/sheet{i}.xml" not in ten_part)
            p_moi = f"xl/worksheets/sheet{so}.xml"
            rid = next(f"rId{i}" for i in range(1, 10000) if f"rId{i}" not in rr)
            e = _them(rel.documentElement, "Relationship")
            e.setAttribute("Id", rid)
            e.setAttribute("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet")
            e.setAttribute("Target", f"worksheets/sheet{so}.xml")
            sh = _them(_con(wb.documentElement, "sheets"), "sheet")
            sh.setAttribute("name", THEO_DOI)
            sh.setAttribute("sheetId", str(max(int(x.getAttribute("sheetId")) for x in the_sheets) + 1))
            qn = next(a.name for a in the_sheets[0].attributes.values() if a.namespaceURI == _REL)
            if not wb.documentElement.hasAttribute("xmlns:" + qn.split(":")[0]):
                wb.documentElement.setAttribute("xmlns:" + qn.split(":")[0], _REL)
            sh.setAttributeNS(_REL, qn, rid)
            thay[p_moi] = td
            ct = _xml(goi.read("[Content_Types].xml"))
            o = _them(ct.documentElement, "Override")
            o.setAttribute("PartName", "/" + p_moi)
            o.setAttribute("ContentType", "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
            thay["[Content_Types].xml"] = ct.toxml(encoding="utf-8")

        _bat_tinh_lai(wb)
        for e in list(ds_r):
            if e.getAttribute("Type").endswith("/calcChain"):
                bo.add(_rel_muc(wb_path, e.getAttribute("Target")))
                rel.documentElement.removeChild(e)
        if bo:
            ct = _xml(thay.get("[Content_Types].xml") or goi.read("[Content_Types].xml"))
            for e in _e(ct.documentElement, "Override"):
                if e.getAttribute("PartName").lstrip("/") in bo:
                    ct.documentElement.removeChild(e)
            thay["[Content_Types].xml"] = ct.toxml(encoding="utf-8")
        thay[wb_path] = wb.toxml(encoding="utf-8")
        thay[rel_path] = rel.toxml(encoding="utf-8")
        thay[styles_path] = styles_dom.toxml(encoding="utf-8")
        _, goc_rel = _doc_rel(goi, "")
        for e in _e(goc_rel.documentElement, "Relationship") if goc_rel is not None else []:
            if e.getAttribute("Type").endswith("/core-properties"):
                p = _rel_muc("", e.getAttribute("Target"))
                d = _xml(goi.read(p))
                for n in _e(d.documentElement):
                    if n.localName in ("creator", "lastModifiedBy"):
                        d.documentElement.removeChild(n)
                thay[p] = d.toxml(encoding="utf-8")

        # Đổi tên sheet trong mọi tham chiếu dạng 'Tên'! (công thức, tên định nghĩa, biểu đồ); không đụng chuỗi ô.
        cu_b, moi_b = f"'{escape(cu_ten)}'!".encode(), f"'{escape(moi_ten)}'!".encode()
        tep_sst = {_rel_muc(wb_path, e.getAttribute("Target")) for e in ds_r
                   if e.getAttribute("Type").endswith("/sharedStrings")}
        cac_tep = [i.filename for i in goi.infolist() if i.filename not in bo] + [p for p in thay if p not in goi.namelist()]
        for ten in cac_tep:
            noi = thay[ten] if ten in thay else goi.read(ten)
            if ten.endswith((".xml", ".rels")) and ten not in tep_sst and cu_b in noi:
                noi = noi.replace(cu_b, moi_b)
            moi.writestr(goi.getinfo(ten) if ten in goi.namelist() else ten, noi,
                         compress_type=ZIP_DEFLATED)
    if nam:
        return f"BCSL Năm {ket.year} KH{ket.year + 1}.xlsx", out.getvalue()
    t, n = ket.month, ket.year
    t2, n2 = (1, n + 1) if t == 12 else (t + 1, n)
    return f"BCSL Tháng {t:02d}.{n} KHT{t2:02d}.{n2}.xlsx", out.getvalue()


def _gon(dl):
    """Phần gửi giao diện: chỉ hạng mục đang thi công."""
    return {k: dl.get(k, []) for k in ("loai", "mau", "dau", "cuoi", "ngay_cuoi", "co", "thieu", "canh_bao", "bo_qua")} | {
        "muc": [{k: x[k] for k in ("ten", "dvt", "nhom", "theo_ngay", "tong_ngay", "thang", "chenh")}
                for x in dl["dong"] if x["hoat_dong"]]}


def xu_ly_route(phien_dir: Path, route, payload):
    kho = phien_dir / "lap_bao_cao_ngay"
    try:
        with _KHOA:
            p = _phien(kho, payload)
            if route == "/bao-cao-thang/phan-tich":
                ds = _doc_json(p / "tep.json")
                paths = [p / f"{i}.bin" for i in range(len(ds))]
                if any(not f.is_file() or f.stat().st_size != t["kich_thuoc"] for f, t in zip(paths, ds)):
                    raise LoiBaoCaoNgay("Chưa tải đủ dữ liệu của các tệp báo cáo.")
                chon = payload.get("sheet")
                if chon is not None and (not isinstance(chon, dict) or
                                         not all(isinstance(v, str) for v in [*chon, *chon.values()])):
                    raise LoiBaoCaoNgay("Lựa chọn sheet không hợp lệ.")
                loai = payload.get("loai") or "thang"
                if loai not in ("thang", "nam"):
                    raise LoiBaoCaoNgay("Loại kỳ không hợp lệ.")
                try:
                    tu, den = (date.fromisoformat(payload[k]) if payload.get(k) else None for k in ("tu", "den"))
                except (TypeError, ValueError):
                    raise LoiBaoCaoNgay("Ngày bắt đầu, ngày kết thúc không hợp lệ.") from None
                try:
                    dl, raw_mau = phan_tich(((t["ten"], f.read_bytes()) for f, t in zip(paths, ds)), chon,
                                            tu=tu, den=den, loai=loai)
                except CanChonSheet as exc:
                    return 200, {"chon_sheet": {"tep": exc.tep, "ds": exc.ds}}
                (p / "mau.bin").write_bytes(raw_mau)
                _luu_json(p / "thang.json", dl)
                for f in paths:
                    f.unlink()
                return 200, _gon(dl)
            if route == "/bao-cao-thang/xuat":
                f = p / "thang.json"
                if not f.is_file():
                    raise LoiBaoCaoNgay("Hãy nạp xong báo cáo trước khi xuất.")
                ten, raw = xuat((p / "mau.bin").read_bytes(), _doc_json(f))
                return 200, {"ten_tep": ten, "mime": MIME, "noi_dung_b64": base64.b64encode(raw).decode("ascii")}
    except LoiBaoCaoNgay as exc:
        return 400, {"loi": str(exc)}
    except (binascii.Error, BadZipFile, ExpatError):
        return 400, {"loi": "Dữ liệu hoặc cấu trúc tệp báo cáo không hợp lệ."}
    return 404, {"loi": "Không tìm thấy địa chỉ yêu cầu Báo cáo tháng."}
