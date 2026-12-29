"""Tách điều khoản và so với bộ quy tắc mẫu gốc (quy tắc cố định, không dùng AI)."""

from __future__ import annotations

import difflib
import re
from decimal import Decimal

from .chung import bo_dau, nfc

_DIEU = re.compile(r"^\s*(?:điều|đIều|ĐIỀU)\s+(\d{1,2})\b\s*[.:\-–]?\s*(.*)$", re.I)
_KHOAN = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){1,2})\s*[.):\-–]?\s+(\D.*)$")
_SO_DV = re.compile(r"(\d+(?:[.,]\d+)?)\)?\s*(?:\([^)\d]{0,30}\))?\s*(%|ngày\s+làm\s+việc|ngày|tháng|giờ|năm(?!\s*\d))", re.I)
_CHU_SO = re.compile(r"\b(?:một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|mươi|trăm|lăm|nhăm|mốt|tư|rưỡi)\s+(?:ngày|tháng|năm|giờ|phần trăm)\b", re.I)
_THOI_GIAN = {"ngày", "ngày làm việc", "tháng", "giờ"}
_GAN = {"ngày": "ngày làm việc", "ngày làm việc": "ngày"}  # cùng số nhưng khác nghĩa
# "ngày 05 tháng 03 năm 2026" là mốc ngày, không phải thời hạn
_MOC_NGAY = re.compile(r"ngày\s+\d{1,2}\s+tháng\s+\d{1,2}(\s+năm\s+\d{4})?|\d{1,2}/\d{1,2}/\d{2,4}", re.I)
MUC = {"nang": "Nặng", "vua": "Vừa", "nhe": "Nhẹ"}
BAT_BUOC = "Bắt buộc"


def tach_dieu_khoan(tep: dict) -> list[dict]:
    """Mỗi khoản x.y (hoặc Điều x không có khoản) là một đoạn, kèm trang bắt đầu."""
    doan: list[dict] = []
    hien = {"so": "", "tieu_de": "", "trang": None, "dong": [], "tep": tep["ten"]}
    dieu, tieu_de = "", ""

    def dong_lai():
        if hien["dong"]:
            doan.append({**hien, "noi_dung": " ".join(hien["dong"])})

    for trang in tep["trang"]:
        for d in trang["dong"]:
            d = nfc(d).strip()
            if not d:
                continue
            m, k = _DIEU.match(d), _KHOAN.match(d)
            if m or (k and (not dieu or k.group(1).split(".")[0] == dieu)):
                dong_lai()
                if m:
                    dieu, tieu_de = m.group(1), m.group(2).strip()
                so = m.group(1) if m else k.group(1)
                hien = {"so": so, "tieu_de": tieu_de, "trang": trang["so"], "dong": [d], "tep": tep["ten"]}
            else:
                if not hien["dong"]:
                    hien["trang"] = trang["so"]
                hien["dong"].append(d)
    dong_lai()
    return doan


def con_so(chuoi: str) -> dict[str, list[str]]:
    ra: dict[str, list[str]] = {}
    for so, dv in _SO_DV.findall(_MOC_NGAY.sub(" ", nfc(chuoi))):
        v, dv = so.replace(",", "."), " ".join(dv.lower().split())
        if dv == "năm":
            v, dv = format(Decimal(v) * 12, "f"), "tháng"
        if "." in v:
            v = v.rstrip("0").rstrip(".")
        v = v.lstrip("0") or "0"
        v = "0" + v if v.startswith(".") else v
        ds = ra.setdefault(dv, [])
        if v not in ds:
            ds.append(v)
    return ra


def _co_tu(tu: str, van: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(bo_dau(tu))}(?![a-z0-9])", van) is not None


def _diem(quy_tac: dict, doan: dict) -> float:
    van, td = bo_dau(doan["noi_dung"]), bo_dau(doan["tieu_de"])
    trung = sum(_co_tu(t, van) for t in quy_tac["tu_khoa"])
    if not trung:
        return 0
    diem = trung + sum(_co_tu(t, td) for t in quy_tac["tu_khoa"]) * 0.5
    if quy_tac.get("so_hieu") and doan["so"] == str(quy_tac["so_hieu"]):
        diem += 1
    # đoạn có con số cùng đơn vị với chuẩn đáng tin hơn đoạn chỉ nhắc từ khoá
    don_vi = lambda s: {d.replace(" làm việc", "") for d in con_so(s)}
    if don_vi(quy_tac.get("gia_tri_chuan", "")) & don_vi(doan["noi_dung"]):
        diem += 1.5
    return diem


def danh_dau(mau: str, hd: str) -> tuple[list, list]:
    """Hai danh sách [chữ, khác?] cho câu mẫu và câu trong hợp đồng."""
    a, b = mau.split(), hd.split()
    ra_a, ra_b = [], []
    so = difflib.SequenceMatcher(a=[bo_dau(x).strip(".,;:") for x in a], b=[bo_dau(x).strip(".,;:") for x in b],
                                 autojunk=False)
    for loai, i1, i2, j1, j2 in so.get_opcodes():
        if i2 > i1:
            ra_a.append([" ".join(a[i1:i2]), loai != "equal"])
        if j2 > j1:
            ra_b.append([" ".join(b[j1:j2]), loai != "equal"])
    return ra_a, ra_b


def _danh_dau_so(chuoi: str, lech: set[tuple[str, str]]) -> list:
    ra, cuoi = [], 0
    for m in _SO_DV.finditer(chuoi):
        if any((dv, v) in lech for dv, ds in con_so(m.group(0)).items() for v in ds):
            ra += [[chuoi[cuoi:m.start()], False], [m.group(0), True]]
            cuoi = m.end()
    ra.append([chuoi[cuoi:], False])
    return [x for x in ra if x[0]]


def _trich(doan: dict, quy_tac: dict, dai: int = 420) -> str:
    s = doan["noi_dung"]
    if len(s) <= dai:
        return s
    cau = re.split(r"(?<=[.;])\s+", s)
    i = max(range(len(cau)), key=lambda i: (bool(con_so(cau[i])), sum(_co_tu(t, bo_dau(cau[i])) for t in quy_tac["tu_khoa"])))
    return "… " + " ".join(cau[i:i + 2])[:dai] + " …"


def soat(cac_tep: list[dict], quy_tac: dict) -> list[dict]:
    """cac_tep: hợp đồng trước, phụ lục sau (phụ lục ghi đè điều khoản hợp đồng)."""
    cac_doan = [(i, d) for i, t in enumerate(cac_tep) for d in tach_dieu_khoan(t)]
    ds_tep_loi = [t["ten"] for t in cac_tep if t.get("canh_bao")]
    so_hd = quy_tac.get("so_hop_dong_mau")
    ra = []
    for qt in quy_tac["dieu_khoan"]:
        cham = [(_diem(qt, d), i, d) for i, d in cac_doan]
        cham = [x for x in cham if x[0] > 0]
        muc = MUC.get(qt.get("muc_do"), "Vừa")
        tan_suat = str(qt.get("tan_suat", ""))
        if "/" not in tan_suat and tan_suat and so_hd:
            tan_suat = f"{tan_suat}/{so_hd}"
        cau_mau = nfc(qt.get("cau_mau") or "")
        loai = "Phương án" if qt.get("loai") == "Anh quyết" else qt.get("loai", "")
        chuan = cau_mau or nfc(qt.get("gia_tri_chuan", ""))
        chung = {
            "ma": qt.get("ma", ""), "dieu_khoan": nfc(qt["ten"]), "muc": muc,
            "tan_suat": f"{loai} · có ở {tan_suat} hợp đồng" if tan_suat else loai,
            "mau": [[chuan, False]],
            "de_xuat": nfc(qt.get("de_xuat") or ""),
        }
        if not cham:
            # "Anh quyết" được duyệt theo đề xuất, trừ mục đề xuất là tuỳ chọn
            bat_buoc = qt.get("loai") == BAT_BUOC
            if bat_buoc or qt.get("loai") == "Anh quyết" and not nfc(qt.get("gia_tri_chuan", "")).startswith("Tuỳ chọn"):
                ghi = "Thiếu trong hợp đồng"
                if any(t.get("ocr") for tep in cac_tep for t in tep["trang"]):
                    ghi += " (bản scan, kiểm lại)"
                if ds_tep_loi:
                    ghi += " (có trang chưa đọc được: kiểm lại tệp)"
                ra.append({**chung, "muc": "Nặng" if bat_buoc else muc, "so_dieu": "", "trang": None, "tep": "", "trong_hd": [[ghi, True]],
                           "de_xuat": chung["de_xuat"] or f"Bổ sung điều khoản: {chuan}."})
            continue
        # điểm cao nhất; bằng điểm thì tệp sau (phụ lục) thắng
        cao = max(x[0] for x in cham)
        _, _, doan = max((x for x in cham if x[0] >= cao - 1), key=lambda x: (x[1], x[0]))
        trich = _trich(doan, qt)
        # chỉ lấy con số trong câu có từ khoá, tránh số của ý khác cùng điều khoản
        lien_quan = [c for c in re.split(r"(?<=[.;])\s+", doan["noi_dung"]) if any(_co_tu(t, bo_dau(c)) for t in qt["tu_khoa"])]
        so_chuan, so_hd_ = con_so(chuan), con_so(" ".join(lien_quan))
        lech_hd, lech_mau, cau = set(), set(), []
        kiem_tay = False
        don = lambda dv: dv if dv == "%" else " " + dv
        for dv, ds in so_chuan.items():
            dv_hd, co = dv, so_hd_.get(dv)
            if not co and _GAN.get(dv) in so_hd_:
                dv_hd = _GAN[dv]
                co, thieu, khac = so_hd_[dv_hd], ds, so_hd_[dv_hd]
            elif not co:
                # thời hạn ghi bằng chữ hoặc đơn vị khác: không tự so, nhắc kiểm tay
                van = " ".join(lien_quan)
                kiem_tay |= bool(_CHU_SO.search(van) or dv in _THOI_GIAN and _THOI_GIAN & set(so_hd_))
                continue
            else:
                thieu = [v for v in ds if v not in co]
                khac = [v for v in co if v not in ds] or co
            if thieu:
                lech_mau |= {(dv, v) for v in thieu}
                lech_hd |= {(dv_hd, v) for v in khac}
                cau.append(f"Đổi {', '.join(v + don(dv_hd) for v in khac)} thành {', '.join(v + don(dv) for v in thieu)}.")
        if lech_hd:
            mau, hd = _danh_dau_so(chuan, lech_mau), _danh_dau_so(trich, lech_hd)
        elif kiem_tay:
            mau, hd = [[chuan, False]], [[trich, True]]
            chung = {**chung, "muc": "Vừa",
                     "de_xuat": "Kiểm tay: thời hạn hoặc tỷ lệ ghi bằng chữ hay đơn vị khác chuẩn."}
        elif cau_mau and difflib.SequenceMatcher(a=bo_dau(cau_mau), b=bo_dau(trich), autojunk=False).ratio() < 0.97:
            mau, hd = danh_dau(cau_mau, trich)
            cau = ["Sửa theo câu mẫu."]
        else:
            continue
        ra.append({**chung, "so_dieu": doan["so"], "trang": doan["trang"], "tep": doan["tep"],
                   "mau": mau, "trong_hd": hd, "de_xuat": chung["de_xuat"] or " ".join(cau)})
    thu_tu = {"Nặng": 0, "Vừa": 1, "Nhẹ": 2}
    return sorted(ra, key=lambda r: thu_tu[r["muc"]])
