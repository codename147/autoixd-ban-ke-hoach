"""Đọc báo cáo ngày và xuất bản sao XLSX bằng cách sửa các phần XML cần thiết."""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import math
import posixpath
import re
import shutil
import struct
import threading
import time
import unicodedata
import uuid
import zlib
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.dom import Node, minidom
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException

SAN_LUONG = "Bao cao san luong ngay"
DAT = (" đất đắp", "đổ thải")
NHAN_SU = "Nhan su"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIB = 1024 * 1024
GIOI_HAN_NAP = 512 * MIB  # mỗi folder Zalo 40-60 MiB, phần lớn là ảnh
GIOI_HAN_XLSX = 24 * MIB
GIOI_HAN_XML = 128 * MIB
GIOI_HAN_BUNG_ZIP = 192 * MIB
GIOI_HAN_TEP = 100
KHOI = MIB
_KHOA = threading.Lock()
_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
# "…ngày 18.11.2026", "…ngày (18.11.2026)", mẫu cũ "(PLK-QN)BC 04.11.2026"; không nhận "…tháng đến 25.11.2026".
_TEN = re.compile(r"(?:báo\s+cáo\s+sản\s+lượng\s+ngày\s*\(?\s*|\bBC\s+)(\d{1,2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{4})(?!\d)", re.I)
_CAP = [r"[IVXLCDM]+(?:\.\d+)*", r"C\d+", r"C\d+(?:\.\d+)+",
        r"\d+", r"\d+\.\d+", r"\d+\.\d+\.\d+"]


class LoiBaoCaoNgay(ValueError):
    """Lỗi dữ liệu hiển thị trực tiếp cho người dùng."""


class CanChonSheet(LoiBaoCaoNgay):
    """Tệp có nhiều sheet sản lượng ngày (vd "Bao cao san luong ngay" và "Bao cao san luong ngay."): người dùng chọn."""

    def __init__(self, tep, ds):
        self.tep, self.ds = tep, ds
        super().__init__(f"{tep} có {len(ds)} sheet sản lượng ngày: " + ", ".join(f"“{x['ten']}”" for x in ds)
                         + ". Chỉ giữ lại một sheet hoặc chọn sheet khi nạp ở mục Báo cáo ngày.")


def _chu(v):
    return " ".join(unicodedata.normalize("NFC", str(v if v is not None else "")).split())


def _bo_dau(v):
    return "".join(c for c in unicodedata.normalize("NFD", _chu(v).lower())
                   if not unicodedata.combining(c)).replace("đ", "d")


def _ten_goc(ten):
    return str(ten).replace("\\", "/").rsplit("/", 1)[-1]


def ngay_tu_ten(ten):
    m = _TEN.search(unicodedata.normalize("NFC", _ten_goc(ten)))
    if m:
        try:
            d, th, n = map(int, m.groups())
            return date(n, th, d)
        except ValueError:
            pass
    return None


def _ten_trong_zip(info):
    if info.flag_bits & 0x800:
        return info.filename
    raw = info.filename.encode("cp437")
    # Info-ZIP có thể đặt tên Unicode trong trường bổ sung 0x7075.
    extra = info.extra
    while len(extra) >= 4:
        tag, n = struct.unpack_from("<HH", extra)
        if len(extra) < 4 + n:
            break
        block, extra = extra[4:4 + n], extra[4 + n:]
        if tag == 0x7075 and n >= 5 and block[0] == 1 and int.from_bytes(block[1:5], "little") == zlib.crc32(raw):
            try:
                return block[5:].decode("utf-8")
            except UnicodeError:
                pass
    for codec in ("utf-8", "cp1258", "cp437"):
        try:
            ten = raw.decode(codec)
        except UnicodeError:
            continue
        if ngay_tu_ten(ten):
            return ten
    return info.filename


def _gioi_han_zip(goi, tong, so_muc):
    muc = goi.infolist()
    if len(muc) > so_muc or sum(i.file_size for i in muc) > tong:
        raise LoiBaoCaoNgay("Tệp nén vượt giới hạn dung lượng sau giải nén hoặc có quá nhiều mục.")
    if len({i.filename for i in muc}) != len(muc) or any(i.flag_bits & 1 for i in muc):
        raise LoiBaoCaoNgay("Tệp nén có mục trùng tên hoặc có mật khẩu.")
    return muc


def _gioi_han_xlsx(ten, co, tong, dem):
    if co > GIOI_HAN_XLSX:
        raise LoiBaoCaoNgay(f"{ten}: tệp XLSX lớn hơn {GIOI_HAN_XLSX // MIB} MiB.")
    if dem > GIOI_HAN_TEP:
        raise LoiBaoCaoNgay(f"Quá {GIOI_HAN_TEP} tệp XLSX trong một lượt nạp (đến tệp {ten}).")
    if tong > GIOI_HAN_BUNG_ZIP:
        raise LoiBaoCaoNgay(f"Tổng dung lượng các tệp XLSX (kể cả sau giải nén ZIP) vượt {GIOI_HAN_BUNG_ZIP // MIB} MiB "
                            f"(đến tệp {ten}). Chọn ít ngày hơn.")


def _duyet_tep(tep, *, chi_ten=None):
    """Tệp đầu vào là (tên gốc, bytes); không giải nén ZIP người dùng xuống đĩa."""
    tong, dem = 0, 0
    for vi_tri, (ten, raw) in enumerate(tep):
        ten = _ten_goc(ten)
        if ten.startswith("~$"):
            continue
        if ten.lower().endswith(".zip"):
            try:
                with ZipFile(io.BytesIO(raw)) as goi:
                    for i in _gioi_han_zip(goi, GIOI_HAN_BUNG_ZIP, 2000):
                        ten_con = _ten_goc(_ten_trong_zip(i))
                        if (not ten_con.startswith("~$") and ten_con.lower().endswith(".xlsx") and not i.is_dir()
                                and ngay_tu_ten(ten_con)):  # bỏ "Hinh anh kem theo.xlsx" và tệp phụ
                            tong += i.file_size
                            dem += 1
                            _gioi_han_xlsx(f"{ten}/{ten_con}", i.file_size, tong, dem)
                            if chi_ten is not None and chi_ten != ten_con:
                                continue
                            with goi.open(i) as f:
                                noidung = f.read(i.file_size + 1)
                            if len(noidung) != i.file_size:
                                raise LoiBaoCaoNgay("Kích thước mục trong ZIP không hợp lệ.")
                            yield vi_tri, ten_con, noidung
            except (BadZipFile, RuntimeError, NotImplementedError) as exc:
                raise LoiBaoCaoNgay(f"Không đọc được ZIP: {ten}.") from exc
        elif ten.lower().endswith(".xlsx"):
            tong += len(raw)
            dem += 1
            _gioi_han_xlsx(ten, len(raw), tong, dem)
            if chi_ten is None or chi_ten == ten:
                yield vi_tri, ten, raw


def _so(v, vi_tri, *, trong=False, nguyen=False):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None if trong else 0
    if isinstance(v, str):
        v = v.strip().replace(",", ".")
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", v, re.ASCII):
            raise LoiBaoCaoNgay(f"Số không hợp lệ ở {vi_tri}.")
        try:
            v = float(v)
        except (OverflowError, ValueError) as exc:
            raise LoiBaoCaoNgay(f"Số không hợp lệ ở {vi_tri}.") from exc
    if isinstance(v, bool) or not isinstance(v, (int, float)) or abs(v) > 1e15 or not math.isfinite(v):
        raise LoiBaoCaoNgay(f"Số không hợp lệ ở {vi_tri}.")
    if nguyen and (v < 0 or int(v) != v):
        raise LoiBaoCaoNgay(f"{vi_tri} phải là số nguyên không âm.")
    return int(v) if nguyen else v


def _cap_tieu_de(stt):
    stt = _chu(stt).upper().rstrip(".")
    return next((i for i, m in enumerate(_CAP) if re.fullmatch(m, stt)), len(_CAP))


def _ngay_o(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        for fmt in ("%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(v.strip(), fmt).date()
            except ValueError:
                pass
    return None


def _doc_dat(ws, wf, ngay_bao_cao, epoch):
    if ws.max_row and ws.max_row > 50000:
        raise LoiBaoCaoNgay(f"Sheet {ws.title.strip()} vượt giới hạn số dòng.")
    cuoi, san = None, {}
    bat_dau = False
    for idx, (v, f) in enumerate(zip(ws.iter_rows(min_col=2, max_col=8, values_only=True),
                                     wf.iter_rows(min_col=2, max_col=8, values_only=True)), 1):
        d = _ngay_o(v[1])
        if d is None and isinstance(v[1], (int, float)) and not isinstance(v[1], bool):
            # Một số mẫu cũ lưu ngày Excel dạng số với định dạng General.
            if 26000 <= v[1] <= 110000 and int(v[1]) == v[1]:
                thu = epoch + timedelta(days=int(v[1]))
                if abs((thu - ngay_bao_cao).days) <= 730:
                    d = thu
        if d is None:
            if bat_dau:
                # Mẫu có sẵn dòng trống đã đánh số (B là công thức): điền vào đó, không chèn thêm.
                if cuoi is not None and idx == cuoi["dong"] + 1:
                    cuoi["trong"] = v[1] is None and v[6] is None and isinstance(f[0], str) and f[0].startswith("=")
                break
            continue
        bat_dau = True
        if d > ngay_bao_cao or (v[3] is None and v[6] is None):
            # Dòng gõ sẵn ngày chưa có số (vd 20.12, 26.12 trong tệp 15.12): không phải dòng hôm trước.
            san.setdefault(d.isoformat(), idx)
            continue
        chuyen = _so(v[6], f"{ws.title.strip()}!H{idx}", nguyen=True)
        if isinstance(v[0], str) and not re.fullmatch(r"\d+(?:[.,]0+)?", v[0].strip()):
            if not v[0].startswith("="):
                raise LoiBaoCaoNgay(f"Không nhận diện được STT tại {ws.title.strip()}!B{idx}.")
        stt = _so(v[0], f"{ws.title.strip()}!B{idx}", nguyen=True) if v[0] is not None else (cuoi["stt"] + 1 if cuoi else 1)
        kl = _so(v[3], f"{ws.title.strip()}!E{idx}", trong=True)
        if kl is None and ws.title == "đổ thải":
            kl = chuyen * 15
        hs = _so(v[4], f"{ws.title.strip()}!F{idx}", trong=True)
        cuoi = {"dong": idx, "ngay": d.isoformat(), "stt": stt, "chuyen": chuyen,
                "kl": kl, "he_so": hs, "trong": False, "he_so_cong_thuc": isinstance(f[4], str) and f[4].startswith("=")}
    if cuoi is None:
        raise LoiBaoCaoNgay(f"Không tìm thấy dòng ngày có số liệu trong khối đầu của sheet {ws.title.strip()}.")
    cuoi["san"] = {k: i for k, i in san.items() if i > cuoi["dong"]}
    if cuoi["he_so"] is None and not cuoi["he_so_cong_thuc"]:
        raise LoiBaoCaoNgay(f"Thiếu hệ số ở sheet {ws.title.strip()}, cột F.")
    return cuoi


_NHOM = ("chi huy", "ky thuat hien truong", "ky thuat noi nghiep",
         "ke toan", "lai xe", "khac")


def _doc_nhan_su(ws, wf):
    v = list(ws.iter_rows(min_row=1, max_row=min(ws.max_row or 120, 120),
                         min_col=1, max_col=min(ws.max_column or 80, 80), values_only=True))
    f = list(wf.iter_rows(min_row=1, max_row=len(v), min_col=1, max_col=len(v[0]),
                          values_only=True)) if v and v[0] else []
    for h, row in enumerate(v):
        cot, can = [], 0
        for nhom in _NHOM:
            c = next((j for j in range(can, len(row)) if nhom in _bo_dau(row[j])), None)
            if c is None:
                break
            cot.append(c)
            can = c + 1
        if len(cot) != 6:
            continue
        for d in range(h + 1, min(h + 7, len(v))):
            kq = []
            for c in cot:
                x = v[d][c]
                m = re.fullmatch(r"(\d+)\s*(người)?", _chu(x), re.I) if isinstance(x, str) else None
                if m:
                    so, hau_to = int(m[1]), " người" if m[2] else ""
                elif isinstance(x, (float, int)) and not isinstance(x, bool) and 0 <= x <= 1e15 and int(x) == x:
                    so, hau_to = int(x), ""
                else:
                    break
                kq.append({"ten": _chu(row[c]), "so": so, "dong": d + 1, "cot": c + 1,
                            "hau_to": hau_to, "cong_thuc": isinstance(f[d][c], str) and f[d][c].startswith("=")})
            if len(kq) == 6:
                return kq
    raise LoiBaoCaoNgay("Không nhận diện được 6 nhóm và số người trong sheet Nhan su.")


def _doc_xlsx(ten, raw, ngay, sheet=None):
    try:
        with ZipFile(io.BytesIO(raw)) as goi:
            _gioi_han_zip(goi, GIOI_HAN_XML, 2500)
        with io.BytesIO(raw) as b1, io.BytesIO(raw) as b2:
            wb = openpyxl.load_workbook(b1, read_only=True, data_only=True, keep_links=False)
            try:
                wf = openpyxl.load_workbook(b2, read_only=True, data_only=False, keep_links=False)
                try:
                    return _doc_sheets(ten, ngay, wb, wf, sheet)
                finally:
                    wf.close()
            finally:
                wb.close()
    except (BadZipFile, InvalidFileException, KeyError, TypeError, IndexError, OSError, ExpatError) as exc:
        raise LoiBaoCaoNgay(f"Không đọc được workbook: {ten}.") from exc


def _goi_y_sheet(wb, ten_sheet):
    """Gợi ý để chọn sheet: ngày ở D3 và số hạng mục có khối lượng ngày (J ≠ 0)."""
    ws = wb[ten_sheet]
    d3 = next(ws.iter_rows(min_row=3, max_row=3, min_col=4, max_col=4, values_only=True), (None,))[0]
    d = _ngay_o(d3)
    if d is None and isinstance(d3, (int, float)) and not isinstance(d3, bool) and 0 < d3 < 110000:
        d = wb.epoch.date() + timedelta(days=int(d3))
    so_j = sum(1 for h in ws.iter_rows(min_row=8, min_col=10, max_col=10, values_only=True)
               if isinstance(h[0], (int, float)) and not isinstance(h[0], bool) and h[0])
    return {"ten": ten_sheet, "d3": d.isoformat() if d else None, "so_j": so_j}


def _doc_sheets(ten, ngay, wb, wf, sheet=None):
    ung = [n for n in wb.sheetnames if re.sub(r"[\s.]", "", _bo_dau(n)) == re.sub(r"\s", "", _bo_dau(SAN_LUONG))]
    if sheet is None:
        if len(ung) > 1:
            raise CanChonSheet(ten, [_goi_y_sheet(wb, n) for n in ung])
        sheet = ung[0] if ung else SAN_LUONG
    elif sheet not in ung:
        raise LoiBaoCaoNgay(f"{ten}: không có sheet “{sheet}”.")
    if any(s not in wb.sheetnames for s in (sheet, *DAT, NHAN_SU)):
        raise LoiBaoCaoNgay(f"{ten}: thiếu một trong các sheet sản lượng, đất đắp, đổ thải hoặc nhân sự.")
    ws, fs = wb[sheet], wf[sheet]
    if ws.max_row and ws.max_row > 30000:
        raise LoiBaoCaoNgay(f"{ten}: sheet sản lượng vượt giới hạn số dòng.")
    tieu_de, muc, lan = [], {}, Counter()
    for dong, (v, f) in enumerate(zip(ws.iter_rows(min_row=8, max_col=13, values_only=True),
                                     fs.iter_rows(min_row=8, max_col=13, values_only=True)), 8):
        stt, ten_muc, dvt = _chu(v[1]), _chu(v[3]), _chu(v[5])
        if not ten_muc:
            continue
        if not dvt:
            cap = _cap_tieu_de(stt)
            tieu_de = [(i, s, t) for i, s, t in tieu_de if i < cap]
            tieu_de.append((cap, stt, ten_muc))
            continue
        thanh_phan = [[s.casefold(), t.casefold()] for _, s, t in tieu_de]
        can_cu = json.dumps([thanh_phan, ten_muc.casefold(), dvt.casefold()], ensure_ascii=False, separators=(",", ":"))
        lan[can_cu] += 1
        khoa = f"{can_cu}#{lan[can_cu]}"
        def so_o(index, cot, trong=False):
            if v[index] is None and isinstance(f[index], str) and f[index].startswith("="):
                raise LoiBaoCaoNgay(f"{ten}: {cot}{dong} thiếu kết quả công thức. Mở, tính lại và lưu tệp bằng Excel.")
            return _so(v[index], f"{ten}: {cot}{dong}", trong=trong)
        lkc, lam, kh = so_o(8, "I"), so_o(9, "J"), so_o(11, "L", True)
        # Dùng giá trị K đã lưu nếu có; công thức K theo đề luôn bằng I + J.
        lk = lkc + lam if v[10] is None else _so(v[10], f"{ten}: K{dong}")
        muc[khoa] = {"dong": dong, "ten": ten_muc, "dvt": dvt,
                     "nhom": " › ".join(t for _, _, t in tieu_de), "i": lkc, "j": lam, "k": lk, "l": kh}
    if not muc:
        raise LoiBaoCaoNgay(f"{ten}: không tìm thấy dòng hạng mục sản lượng từ dòng 8.")
    return {"ten": ten, "ngay": ngay.isoformat(), "epoch": wb.epoch.date().isoformat(), "muc": muc, "sheet_sl": sheet,
            "dat": {s: _doc_dat(wb[s], wf[s], ngay, wb.epoch.date()) for s in DAT},
            "nhan_su": _doc_nhan_su(wb[NHAN_SU], wf[NHAN_SU])}


def phan_tich(tep, *, vi_tri=False, chon_sheet=None):
    theo_ngay, moi_nhat, raw_moi, chi_so, ghi_chu = {}, None, None, None, []
    for idx, ten, raw in _duyet_tep(tep):
        ngay = ngay_tu_ten(ten)
        if ngay is None:
            ghi_chu.append(f"Bỏ qua tệp không có ngày hợp lệ trong tên: {ten}")
            continue
        if ngay in theo_ngay:
            # Thường là cùng một bản được chọn dưới dạng XLSX rời và trong ZIP.
            if hashlib.sha256(raw).digest() == theo_ngay[ngay][1]:
                continue
            raise LoiBaoCaoNgay(f"Có hai bản khác nhau cho ngày {ngay:%d/%m/%Y}; chỉ chọn một bản.")
        kq = _doc_xlsx(ten, raw, ngay, (chon_sheet or {}).get(ten))
        theo_ngay[ngay] = (kq["muc"], hashlib.sha256(raw).digest())
        if moi_nhat is None or ngay.isoformat() > moi_nhat["ngay"]:
            moi_nhat, raw_moi, chi_so = kq, raw, idx
    if moi_nhat is None:
        raise LoiBaoCaoNgay("Không tìm thấy tệp “Báo cáo sản lượng ngày d.m.yyyy.xlsx”.")
    ngay_sap = sorted(theo_ngay)
    hoat_dong = {k for muc, _ in theo_ngay.values() for k, m in muc.items() if m["j"] != 0}
    lech, thieu = [], []
    for a, b in zip(ngay_sap, ngay_sap[1:]):
        if (b - a).days > 1:
            thieu.append([(a + timedelta(days=1)).isoformat(), (b - timedelta(days=1)).isoformat()])
            continue
        muc_a, muc_b = theo_ngay[a][0], theo_ngay[b][0]
        for k, m in muc_b.items():
            if k in muc_a and not math.isclose(muc_a[k]["k"], m["i"], rel_tol=0, abs_tol=1e-8):
                lech.append({"ngay": b.isoformat(), "ten": m["ten"], "nhom": m["nhom"],
                             "hom_truoc": muc_a[k]["k"], "ghi": m["i"]})
    moi_nhat.update(ngay_xuat=(ngay_sap[-1] + timedelta(days=1)).isoformat(), lech=lech, thieu=thieu, ghi_chu=ghi_chu)
    for k, m in moi_nhat["muc"].items():
        m["hoat_dong"] = k in hoat_dong or m["l"] is not None
    return (moi_nhat, chi_so) if vi_tri else (moi_nhat, raw_moi)


def _xml(raw):
    # OOXML không cần DTD hoặc thực thể tự định nghĩa.
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)", raw.replace(b"\0", b""), re.I):
        raise LoiBaoCaoNgay("XML trong tệp có khai báo không được hỗ trợ.")
    return minidom.parseString(raw)


def _e(n, tag=None):
    return [c for c in n.childNodes if c.nodeType == Node.ELEMENT_NODE and
            (tag is None or c.localName == tag)]


def _con(n, tag):
    return next(iter(_e(n, tag)), None)


def _them(n, tag):
    qname = f"{n.prefix}:{tag}" if n.prefix else tag
    c = n.ownerDocument.createElementNS(n.namespaceURI, qname)
    n.appendChild(c)
    return c


def _txt(n):
    return "".join(c.data for c in n.childNodes if c.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE))


def _dat_txt(n, x):
    for c in list(n.childNodes):
        n.removeChild(c)
    n.appendChild(n.ownerDocument.createTextNode(str(x)))


def _cot(i):
    s = ""
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _vi_tri(s):
    m = re.fullmatch(r"([A-Z]+)(\d+)", s or "")
    if not m:
        return "", 0
    return m[1], int(m[2])


def _thu_tu(cot):
    i = 0
    for c in cot:
        i = i * 26 + ord(c) - 64
    return i


class _Sheet:
    def __init__(self, dom):
        self.goc = dom.documentElement
        self.data = _con(self.goc, "sheetData")
        self.ds = {int(r.getAttribute("r")): r for r in _e(self.data, "row")}
        self.o = {}
        for r in self.ds.values():
            self.o.update((c.getAttribute("r"), c) for c in _e(r, "c"))

    def dong(self, i):
        if i not in self.ds:
            r = _them(self.data, "row")
            r.setAttribute("r", str(i))
            sau = [k for k in self.ds if k > i]
            if sau:
                self.data.insertBefore(r, self.ds[min(sau)])
            self.ds[i] = r
        return self.ds[i]

    def cell(self, col, i):
        key = f"{col}{i}"
        if key not in self.o:
            r = self.dong(i)
            truoc = next((c for c in _e(r) if c.localName != "c" or
                          _thu_tu(_vi_tri(c.getAttribute("r"))[0]) > _thu_tu(col)), None)
            c = _them(r, "c")
            c.setAttribute("r", key)
            if truoc is not None:
                r.insertBefore(c, truoc)
            self.o[key] = c
        return self.o[key]


def _dat_o(c, val=None, *, f=None):
    for n in _e(c):
        if n.localName in ("v", "is", "f"):
            c.removeChild(n)
    if c.hasAttribute("t"):
        c.removeAttribute("t")
    truoc = next(iter(_e(c)), None)
    if f is not None:
        n = _them(c, "f")
        _dat_txt(n, f)
        if truoc is not None:
            c.insertBefore(n, truoc)
    if isinstance(val, str):
        c.setAttribute("t", "inlineStr")
        n = _them(c, "is")
        _dat_txt(_them(n, "t"), val)
    elif val is not None:
        n = _them(c, "v")
        _dat_txt(n, val)
    else:
        n = None
    if n is not None and truoc is not None:
        c.insertBefore(n, truoc)


class _Styles:
    def __init__(self, dom):
        self.goc = dom.documentElement
        self.xfs = _con(self.goc, "cellXfs")
        self.fills = _con(self.goc, "fills")
        self.bo_nho = {}
        self.vang = None
        nf = _con(self.goc, "numFmts")
        self.num_fmts = {int(n.getAttribute("numFmtId")): n.getAttribute("formatCode")
                         for n in _e(nf, "numFmt")} if nf is not None else {}
        self.dinh_dang_ngay = None

    def la_o_ngay(self, cell):
        idx = int(cell.getAttribute("s") or 0)
        fid = int(_e(self.xfs, "xf")[idx].getAttribute("numFmtId") or 0)
        return openpyxl.styles.numbers.is_date_format(
            self.num_fmts.get(fid, openpyxl.styles.numbers.BUILTIN_FORMATS.get(fid, "General")))

    def fmt_ngay(self):
        if self.dinh_dang_ngay is None:
            fid = next((i for i, f in self.num_fmts.items() if f == "dd/mm/yyyy"), None)
            if fid is None:
                fid = max([163, *self.num_fmts]) + 1
                nf = _con(self.goc, "numFmts")
                if nf is None:
                    nf = _them(self.goc, "numFmts")
                    dau = next((n for n in _e(self.goc) if n is not nf), None)
                    if dau is not None:
                        self.goc.insertBefore(nf, dau)
                n = _them(nf, "numFmt")
                n.setAttribute("numFmtId", str(fid))
                n.setAttribute("formatCode", "dd/mm/yyyy")
                nf.setAttribute("count", str(len(_e(nf, "numFmt"))))
                self.num_fmts[fid] = "dd/mm/yyyy"
            self.dinh_dang_ngay = fid
        return self.dinh_dang_ngay

    def dung(self, cell, *, vang=False, ngay=False):
        goc = int(cell.getAttribute("s") or 0)
        khoa = (goc, vang, ngay)
        if khoa not in self.bo_nho:
            if vang and self.vang is None:
                self.vang = len(_e(self.fills, "fill"))
                pat = _them(_them(self.fills, "fill"), "patternFill")
                pat.setAttribute("patternType", "solid")
                _them(pat, "fgColor").setAttribute("rgb", "FFFFFF00")
                _them(pat, "bgColor").setAttribute("indexed", "64")
                self.fills.setAttribute("count", str(self.vang + 1))
            xfs = _e(self.xfs, "xf")
            xf = xfs[goc].cloneNode(True)
            if vang:
                xf.setAttribute("fillId", str(self.vang))
                xf.setAttribute("applyFill", "1")
            if ngay:
                xf.setAttribute("numFmtId", str(self.fmt_ngay()))
                xf.setAttribute("applyNumberFormat", "1")
            self.xfs.appendChild(xf)
            self.xfs.setAttribute("count", str(len(xfs) + 1))
            self.bo_nho[khoa] = len(xfs)
        cell.setAttribute("s", str(self.bo_nho[khoa]))


# A1, A1:B2, A$1, tham chiếu có tên sheet, không sửa chuỗi ký tự trong công thức.
_REF = re.compile(
    r'("[^"]*(?:""[^"]*)*"|\[[^\]]*\])|'
    r"(?<![\w.\[\]])(?:(?P<sheet>'(?:[^']|'')+'|[\w.]+)!)?"
    r"(?P<ref>\$?[A-Z]{1,3}\$?[1-9]\d{0,6})(?::(?P<end>\$?[A-Z]{1,3}\$?[1-9]\d{0,6}))?(?![\w.(])",
    re.I,
)


def _doi_ref(s, sheet, chen):
    def chuyen(ref, moc):
        if not ref:
            return ref
        m = re.fullmatch(r"(\$?[A-Z]{1,3}\$?)([1-9]\d*)", ref, re.I)
        if m is None:
            return ref
        so = int(m[2])
        return m[1] + str(so + (so >= moc))
    def mot(m):
        if m[1]:
            return m[0]
        # Không thay tham chiếu workbook ngoài hoặc sheet 3D.
        if m.start() and s[m.start() - 1] in "]:!":
            return m[0]
        t = m["sheet"]
        dich = t[1:-1].replace("''", "'") if t and t.startswith("'") else t or sheet
        moc = chen.get(dich.casefold()) if dich else None
        if moc is None:
            return m[0]
        return ((t + "!") if t else "") + chuyen(m["ref"], moc) + ((":" + chuyen(m["end"], moc)) if m["end"] else "")
    return _REF.sub(mot, s)


def _dich_sheet(dom, sheet, chen):
    g = dom.documentElement
    moc = chen.get(sheet.casefold())
    thay = False
    for n in g.getElementsByTagNameNS(_NS, "*"):
        if moc and n.localName in ("row", "brk") and n.parentNode.localName in ("sheetData", "rowBreaks"):
            atr = "r" if n.localName == "row" else "id"
            v = n.getAttribute(atr)
            if v.isdigit() and int(v) >= moc:
                n.setAttribute(atr, str(int(v) + 1))
                thay = True
        if moc:
            for atr in ("ref", "sqref", "activeCell", "topLeftCell", "r"):
                if not n.hasAttribute(atr) or (atr == "r" and n.localName != "c"):
                    continue
                v = n.getAttribute(atr)
                x = _doi_ref(v, sheet, chen)
                if x != v:
                    n.setAttribute(atr, x)
                    thay = True
        if n.localName in ("f", "formula", "formula1", "formula2"):
            v = _txt(n)
            x = _doi_ref(v, sheet, chen)
            if x != v:
                _dat_txt(n, x)
                thay = True
    return thay


def _dich_ten(wb, sheets, chen):
    for n in wb.getElementsByTagNameNS(_NS, "definedName"):
        idx = n.getAttribute("localSheetId")
        sheet = sheets[int(idx)] if idx.isdigit() and int(idx) < len(sheets) else None
        v = _txt(n)
        x = _doi_ref(v, sheet, chen)
        # Vùng in dạng hàng nguyên, ví dụ 'đổ thải'!$1:$50.
        def hang(m):
            t = m[1]
            target = t[1:-1].replace("''", "'") if t and t.startswith("'") else t or sheet
            moc = chen.get(target.casefold()) if target else None
            if not moc:
                return m[0]
            return ((t + "!") if t else "") + m[2] + str(int(m[3]) + (int(m[3]) >= moc)) + ":" + m[4] + str(int(m[5]) + (int(m[5]) >= moc))
        x = re.sub(r"(?:(\'[^\']+\'|[\w.]+)!)?(\$?)(\d+):(\$?)(\d+)", hang, x)
        if x != v:
            _dat_txt(n, x)


def _dinh_dang_ngay(c, styles):
    # Giữ định dạng ngày gốc nếu có, kể cả khi ngày trước được lưu dưới dạng chuỗi.
    if not styles.la_o_ngay(c):
        styles.dung(c, ngay=True)


def _so_excel(ngay, epoch):
    n = (ngay - epoch).days
    return n - int(epoch == date(1899, 12, 30) and 0 < n <= 60)


def _cache_cong_thuc(c, val=None):
    if c is None or _con(c, "f") is None:
        return
    v = _con(c, "v")
    if val is None:
        if v is not None:
            c.removeChild(v)
        return
    if c.hasAttribute("t"):
        c.removeAttribute("t")
    if v is None:
        v = _them(c, "v")
    _dat_txt(v, val)


def _dien_dong_san(ws, ten, i, dl, cho, kl, styles):
    """Mẫu đã gõ sẵn dòng ngày báo cáo: điền vào dòng đó, giữ công thức có sẵn (C, E, F, G), không chèn dòng."""
    def co_f(c):
        return _con(c, "f") is not None
    _dat_o(ws.cell("H", i), cho)
    if cho is not None:
        styles.dung(ws.cell("H", i), vang=True)
    e = ws.cell("E", i)
    if ten == "đổ thải":
        if co_f(e):
            _cache_cong_thuc(e, (cho or 0) * 15)
        else:
            _dat_o(e, (cho or 0) * 15, f=f"H{i}*15")
    elif co_f(e):
        _cache_cong_thuc(e)
    else:
        _dat_o(e, kl)
        if kl is not None:
            styles.dung(e, vang=True)
    f = ws.cell("F", i)
    if not co_f(f) and _con(f, "v") is None:
        _dat_o(f, dl["he_so"], f=f"F{i - 1}" if dl["he_so_cong_thuc"] else None)
    g = ws.cell("G", i)
    if co_f(g):
        _cache_cong_thuc(g)
    else:
        _dat_o(g, f=f"F{i}*E{i}")


def _tinh_j(cong_thuc, lam_moi):
    """Tính công thức chỉ gồm số, + - * / ( ) và ô cột J cùng sheet đã biết giá trị mới; khác thì None."""
    def thay(m):
        v = lam_moi.get(int(m[1]))
        if v is None:
            raise KeyError
        return f"({v!r})"
    try:
        bt = re.sub(r"\$?J\$?(\d+)", thay, cong_thuc.strip().lstrip("="), flags=re.I)
    except KeyError:
        return None
    if not re.fullmatch(r"[\d.+\-*/() eE]+", bt) or "**" in bt or re.search(r"[eE](?![+-]?\d)", bt):
        return None
    try:
        v = float(eval(bt, {"__builtins__": {}}, {}))  # chỉ còn số và + - * / sau khi lọc ở trên
    except (SyntaxError, ZeroDivisionError, TypeError, ValueError, OverflowError):
        return None
    return v if math.isfinite(v) else None


def _xuat_dat(dom, ten, dl, nhap, serial, styles, ngay_iso=None):
    ws = _Sheet(dom)
    cho = _so(nhap.get("chuyen"), ten.strip() + " · số chuyến", trong=True, nguyen=True)
    kl = _so(nhap.get("kl"), ten.strip() + " · khối lượng", trong=True) if ten == DAT[0] else None
    if kl is not None and kl < 0:
        raise LoiBaoCaoNgay("Khối lượng đất đắp không được âm.")
    if ngay_iso in dl.get("san", {}):
        return _dien_dong_san(ws, ten, dl["san"][ngay_iso], dl, cho, kl, styles)
    i = dl["dong"] + 1
    r = ws.dong(i)
    truoc = ws.ds[i - 1]
    for a in ("s", "customFormat", "ht", "customHeight", "thickTop", "thickBot", "outlineLevel"):
        if truoc.hasAttribute(a):
            r.setAttribute(a, truoc.getAttribute(a))
    for old in _e(truoc, "c"):
        col, _ = _vi_tri(old.getAttribute("r"))
        if col and old.hasAttribute("s"):
            ws.cell(col, i).setAttribute("s", old.getAttribute("s"))
    if dl["trong"]:
        _cache_cong_thuc(ws.cell("B", i), dl["stt"] + 1)
    else:
        _dat_o(ws.cell("B", i), dl["stt"] + 1)
    c = ws.cell("C", i)
    _dinh_dang_ngay(c, styles)
    _dat_o(c, serial)
    _dat_o(ws.cell("F", i), dl["he_so"], f=f"F{i - 1}" if dl["he_so_cong_thuc"] else None)
    if ten == "đổ thải":
        _dat_o(ws.cell("E", i), (cho or 0) * 15, f=f"H{i}*15")
    else:
        _dat_o(ws.cell("E", i), kl)
        if kl is not None:
            styles.dung(ws.cell("E", i), vang=True)
    _dat_o(ws.cell("G", i), f=f"F{i}*E{i}")
    _dat_o(ws.cell("H", i), cho)
    if cho is not None:
        styles.dung(ws.cell("H", i), vang=True)


def _bat_tinh_lai(wb):
    goc = wb.documentElement
    calc = _con(goc, "calcPr")
    if calc is None:
        calc = _them(goc, "calcPr")
        sau = next((n for n in _e(goc) if n.localName in ("oleSize", "customWorkbookViews", "pivotCaches",
                   "smartTagPr", "smartTagTypes", "webPublishing", "fileRecoveryPr", "webPublishObjects", "extLst")), None)
        if sau is not None:
            goc.insertBefore(calc, sau)
    calc.setAttribute("calcMode", "auto")
    calc.setAttribute("fullCalcOnLoad", "1")
    calc.setAttribute("forceFullCalc", "1")


def _rel_muc(base, dich):
    return posixpath.normpath(dich.lstrip("/") if dich.startswith("/") else
                              posixpath.join(posixpath.dirname(base), dich))


def _doc_rel(goi, base):
    thu_muc, ten = posixpath.split(base)
    duong_dan = posixpath.join(thu_muc, "_rels", ten + ".rels")
    if duong_dan not in goi.namelist():
        return None, None
    return duong_dan, _xml(goi.read(duong_dan))


def _dich_phan_gan_sheet(goi, path, ten, chen, thay):
    """Dịch vị trí gắn của bảng/ảnh/chú thích mà không thay dữ liệu ảnh hay biểu đồ."""
    _, rel = _doc_rel(goi, path)
    if rel is None:
        return
    moc = chen[ten.casefold()]
    for r in _e(rel.documentElement, "Relationship"):
        if r.getAttribute("TargetMode") == "External":
            continue
        loai = r.getAttribute("Type").rsplit("/", 1)[-1]
        if loai not in {"drawing", "table", "comments", "vmlDrawing"}:
            continue
        p = _rel_muc(path, r.getAttribute("Target"))
        dom = _xml(thay[p] if p in thay else goi.read(p))
        for n in dom.getElementsByTagName("*"):
            if loai == "drawing" and n.localName == "row" and n.parentNode.localName in ("from", "to"):
                v = _txt(n)
                if v.isdigit() and int(v) >= moc - 1:
                    _dat_txt(n, int(v) + 1)
            elif loai == "vmlDrawing" and n.localName in ("Row", "Anchor"):
                v = _txt(n).strip()
                if n.localName == "Row" and v.isdigit() and int(v) >= moc - 1:
                    _dat_txt(n, int(v) + 1)
                elif n.localName == "Anchor":
                    a = [i.strip() for i in v.split(",")]
                    if len(a) == 8:
                        for i in (2, 6):
                            if a[i].isdigit() and int(a[i]) >= moc - 1:
                                a[i] = str(int(a[i]) + 1)
                        _dat_txt(n, ", ".join(a))
            elif loai in ("table", "comments") and n.hasAttribute("ref"):
                n.setAttribute("ref", _doi_ref(n.getAttribute("ref"), ten, chen))
        thay[p] = dom.toxml(encoding="utf-8")


def xuat(raw, dl, nhap):
    try:
        ngay_txt = nhap.get("ngay")
        if not isinstance(ngay_txt, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ngay_txt):
            raise ValueError
        ngay = date.fromisoformat(ngay_txt)
    except (ValueError, TypeError) as exc:
        raise LoiBaoCaoNgay("Ngày báo cáo không hợp lệ.") from exc
    if ngay <= date.fromisoformat(dl["ngay"]):
        raise LoiBaoCaoNgay("Ngày xuất phải sau ngày của tệp dùng làm bản hôm trước.")
    muc_nhap, dat_nhap, ns_nhap = [nhap.get(k, {}) for k in ("muc", "dat", "nhan_su")]
    if (not all(isinstance(v, dict) for v in (muc_nhap, dat_nhap, ns_nhap)) or
        not all(isinstance(v, dict) for v in [*muc_nhap.values(), *dat_nhap.values()]) or
        not muc_nhap.keys() <= dl["muc"].keys() or not dat_nhap.keys() <= dl["dat"].keys() or
        not ns_nhap.keys() <= {str(i) for i in range(6)}):
        raise LoiBaoCaoNgay("Dữ liệu nhập không khớp với báo cáo đã nạp.")

    serial = _so_excel(ngay, date.fromisoformat(dl["epoch"]))
    chen = {t.casefold(): dl["dat"][t]["dong"] + 1 for t in DAT
            if not dl["dat"][t]["trong"] and ngay.isoformat() not in dl["dat"][t].get("san", {})}
    out = io.BytesIO()
    with ZipFile(io.BytesIO(raw)) as goi, ZipFile(out, "w") as moi:
        wb_path = "xl/workbook.xml"
        wb = _xml(goi.read(wb_path))
        rel_path, rel = _doc_rel(goi, wb_path)
        ds_r = _e(rel.documentElement, "Relationship")
        rr = {e.getAttribute("Id"): e for e in ds_r}
        sheets = {}
        thu_tu_sheet = []
        for e in _e(_con(wb.documentElement, "sheets"), "sheet"):
            r = rr[e.getAttributeNS(_REL, "id")]
            thu_tu_sheet.append(e.getAttribute("name"))
            if not r.getAttribute("Type").endswith("/worksheet"):
                continue
            sheets[e.getAttribute("name")] = _rel_muc(wb_path, r.getAttribute("Target"))
        sg = next(e for e in ds_r if e.getAttribute("Type").endswith("/styles"))
        styles_path = _rel_muc(wb_path, sg.getAttribute("Target"))
        styles_dom = _xml(goi.read(styles_path))
        styles = _Styles(styles_dom)
        thay, bo = {}, set()
        for ten, path in sheets.items():
            dom = _xml(goi.read(path))
            sua = _dich_sheet(dom, ten, chen)
            if ten == dl.get("sheet_sl", SAN_LUONG):
                ws = _Sheet(dom)
                c = ws.cell("D", 3)
                _dinh_dang_ngay(c, styles)
                _dat_o(c, serial)
                styles.dung(c, vang=True)
                _cache_cong_thuc(ws.o.get("L5"), serial + 1)
                lam_moi, cho_tinh = {}, []
                for k, m in dl["muc"].items():
                    i = m["dong"]
                    _dat_o(ws.cell("I", i), m["k"])
                    lam = 0
                    for col, key in (("J", "lam"), ("L", "kh")):
                        c = ws.o.get(f"{col}{i}")
                        so = _so(muc_nhap.get(k, {}).get(key), f"{col}{i} · {m['ten']}", trong=True)
                        if so is not None:
                            c = c if c is not None else ws.cell(col, i)
                            styles.dung(c, vang=True)
                        giu_ct = so is None and c is not None and _con(c, "f") is not None  # vd J = J27*1.13
                        if giu_ct:
                            _cache_cong_thuc(c)
                        elif c is not None:
                            _dat_o(c, so)
                        if col == "J":
                            lam = None if giu_ct else so or 0
                    # Tệp mới có thể được nạp làm đầu vào trước khi người dùng mở Excel.
                    _cache_cong_thuc(ws.o.get(f"K{i}"), None if lam is None else m["k"] + lam)
                    _cache_cong_thuc(ws.o.get(f"M{i}"))
                    if lam is None:
                        cho_tinh.append((i, m))
                    else:
                        lam_moi[i] = lam
                for i, m in cho_tinh:  # vd J42 = +J27*1.13: tự tính để tệp xuất nạp lại được ngay
                    lam = _tinh_j(_txt(_con(ws.o[f"J{i}"], "f")), lam_moi)
                    if lam is not None:
                        _cache_cong_thuc(ws.o[f"J{i}"], lam)
                        _cache_cong_thuc(ws.o.get(f"K{i}"), m["k"] + lam)
                sua = True
            elif ten in DAT:
                _xuat_dat(dom, ten, dl["dat"][ten], dat_nhap.get(ten, {}), serial, styles, ngay.isoformat())
                if ten.casefold() in chen:
                    _dich_phan_gan_sheet(goi, path, ten, chen, thay)
                sua = True
            elif ten == NHAN_SU and ns_nhap:
                ws = _Sheet(dom)
                for j, ns in enumerate(dl["nhan_su"]):
                    so = _so(ns_nhap.get(str(j)), ns["ten"], trong=True, nguyen=True)
                    if so is not None and so != ns["so"]:
                        c = ws.cell(_cot(ns["cot"]), ns["dong"])
                        _dat_o(c, f"{so}{ns['hau_to']}" if ns["hau_to"] else so)
                        styles.dung(c, vang=True)
                        sua = True
            if sua:
                thay[path] = dom.toxml(encoding="utf-8")
        _dich_ten(wb, thu_tu_sheet, chen)
        _bat_tinh_lai(wb)
        thay[wb_path] = wb.toxml(encoding="utf-8")
        thay[styles_path] = styles_dom.toxml(encoding="utf-8")
        for e in ds_r:
            if e.getAttribute("Type").endswith("/calcChain"):
                bo.add(_rel_muc(wb_path, e.getAttribute("Target")))
                rel.documentElement.removeChild(e)
        if bo:
            thay[rel_path] = rel.toxml(encoding="utf-8")
            ct = _xml(goi.read("[Content_Types].xml"))
            for e in _e(ct.documentElement, "Override"):
                if e.getAttribute("PartName").lstrip("/") in bo:
                    ct.documentElement.removeChild(e)
            thay["[Content_Types].xml"] = ct.toxml(encoding="utf-8")
        _, goc_rel = _doc_rel(goi, "")
        if goc_rel is not None:
            for e in _e(goc_rel.documentElement, "Relationship"):
                if e.getAttribute("Type").endswith("/core-properties"):
                    p = _rel_muc("", e.getAttribute("Target"))
                    dom = _xml(goi.read(p))
                    for n in _e(dom.documentElement):
                        if n.localName in ("creator", "lastModifiedBy"):
                            dom.documentElement.removeChild(n)
                    thay[p] = dom.toxml(encoding="utf-8")
        for info in goi.infolist():
            if info.filename not in bo:
                moi.writestr(info, thay[info.filename] if info.filename in thay else goi.read(info))
    return f"Báo cáo sản lượng ngày {ngay:%d.%m.%Y}.xlsx", out.getvalue()


def _doc_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _luu_json(path, data):
    tam = path.with_suffix(".tam")
    tam.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tam.replace(path)


def _khoi_tao(kho, payload):
    tep = payload.get("tep")
    if not isinstance(tep, list) or not 1 <= len(tep) <= GIOI_HAN_TEP:
        raise LoiBaoCaoNgay("Chọn từ 1 đến 100 tệp báo cáo XLSX/ZIP.")
    ds = []
    for t in tep:
        if not isinstance(t, dict):
            raise LoiBaoCaoNgay("Tệp tải lên không hợp lệ.")
        ten, dai = t.get("ten"), t.get("kich_thuoc")
        if not isinstance(ten, str) or not ten or type(dai) is not int:
            raise LoiBaoCaoNgay("Tên hoặc kích thước tệp tải lên không hợp lệ.")
        if len(ten) > 255:
            raise LoiBaoCaoNgay(f"Tên tệp dài quá 255 ký tự: {ten[:60]}…")
        if not _ten_goc(ten).lower().endswith((".xlsx", ".zip")):
            raise LoiBaoCaoNgay(f"{_ten_goc(ten)}: chỉ nhận tệp .xlsx hoặc .zip (tệp .xls cũ: mở bằng Excel, lưu lại dạng .xlsx).")
        if dai <= 0:
            raise LoiBaoCaoNgay(f"{_ten_goc(ten)}: tệp rỗng (0 byte).")
        if dai > GIOI_HAN_NAP:
            raise LoiBaoCaoNgay(f"{_ten_goc(ten)}: lớn hơn {GIOI_HAN_NAP // MIB} MiB.")
        if ten.lower().endswith(".xlsx") and dai > GIOI_HAN_XLSX:
            raise LoiBaoCaoNgay(f"{_ten_goc(ten)}: tệp XLSX lớn hơn {GIOI_HAN_XLSX // MIB} MiB.")
        ds.append({"ten": _ten_goc(ten), "kich_thuoc": dai})
    if sum(t["kich_thuoc"] for t in ds) > GIOI_HAN_NAP:
        raise LoiBaoCaoNgay("Tổng dung lượng nạp không được quá 512 MiB.")
    kho.mkdir(parents=True, exist_ok=True)
    phien = sorted((p for p in kho.iterdir() if p.is_dir() and not p.is_symlink() and
                   re.fullmatch("[0-9a-f]{32}", p.name)), key=lambda p: p.stat().st_mtime, reverse=True)
    for i, p in enumerate(phien):
        if i >= 3 or time.time() - p.stat().st_mtime > 2 * 3600:
            shutil.rmtree(p)
    ma = uuid.uuid4().hex
    p = kho / ma
    p.mkdir(mode=0o700)
    _luu_json(p / "tep.json", ds)
    return {"ma": ma, "khoi": KHOI}


def _phien(kho, payload):
    ma = payload.get("ma")
    if not isinstance(ma, str) or not re.fullmatch("[0-9a-f]{32}", ma):
        raise LoiBaoCaoNgay("Mã lượt nạp không hợp lệ.")
    p = kho / ma
    if not p.is_dir() or p.is_symlink() or time.time() - p.stat().st_mtime > 2 * 3600:
        raise LoiBaoCaoNgay("Lượt nạp đã hết hạn. Hãy chọn tệp lại.")
    p.touch()
    return p


def _nhan_khoi(p, payload, ds):
    i, offset, b64 = (payload.get(k) for k in ("i", "offset", "noi_dung_b64"))
    if (not ds or type(i) is not int or not 0 <= i < len(ds) or type(offset) is not int or
        not isinstance(b64, str) or len(b64) > ((KHOI + 2) // 3) * 4):
        raise LoiBaoCaoNgay("Khối dữ liệu tải lên không hợp lệ.")
    raw = base64.b64decode(b64, validate=True)
    f = p / f"{i}.bin"
    da_nhan = f.stat().st_size if f.exists() else 0
    if offset != da_nhan or not raw or len(raw) > KHOI or offset + len(raw) > ds[i]["kich_thuoc"]:
        raise LoiBaoCaoNgay("Khối tải lên sai thứ tự hoặc vượt kích thước tệp.")
    with f.open("ab") as out:
        out.write(raw)
    return {"da_nhan": da_nhan + len(raw)}


def _hoan_tat(p, ds, chon_sheet=None):
    ket_qua = p / "bao_cao.json"
    if ket_qua.is_file():
        return _doc_json(ket_qua)
    paths = [p / f"{i}.bin" for i in range(len(ds))]
    if any(not f.is_file() or f.stat().st_size != t["kich_thuoc"] for f, t in zip(paths, ds)):
        raise LoiBaoCaoNgay("Chưa tải đủ dữ liệu của các tệp báo cáo.")
    if chon_sheet is not None and (not isinstance(chon_sheet, dict) or
                                   not all(isinstance(v, str) for v in [*chon_sheet, *chon_sheet.values()])):
        raise LoiBaoCaoNgay("Lựa chọn sheet không hợp lệ.")
    dl, idx = phan_tich(((t["ten"], f.read_bytes()) for f, t in zip(paths, ds)), vi_tri=True, chon_sheet=chon_sheet)
    # Giữ nguyên gói đã tải lên; không bao giờ ghi thành viên trích từ ZIP xuống đĩa.
    paths[idx].replace(p / "nguon.bin")
    _luu_json(p / "nguon.json", {"ten": ds[idx]["ten"]})
    _luu_json(ket_qua, dl)
    for i, f in enumerate(paths):
        if i != idx:
            f.unlink()
    return dl


def xu_ly_route(phien_dir: Path, route, payload):
    kho = phien_dir / "lap_bao_cao_ngay"
    try:
        with _KHOA:
            if route == "/bao-cao-ngay/khoi-tao":
                return 200, _khoi_tao(kho, payload)
            p = _phien(kho, payload)
            if route == "/bao-cao-ngay/huy":
                shutil.rmtree(p)
                return 200, {"ok": True}
            if route == "/bao-cao-ngay/xuat":
                f = p / "bao_cao.json"
                if not f.is_file():
                    raise LoiBaoCaoNgay("Hãy nạp xong báo cáo hôm trước trước khi xuất.")
                dl = _doc_json(f)
                nguon = _doc_json(p / "nguon.json")["ten"]
                mau = next(_duyet_tep([(nguon, (p / "nguon.bin").read_bytes())], chi_ten=dl["ten"]), None)
                if mau is None:
                    raise LoiBaoCaoNgay("Không tìm thấy bản hôm trước trong gói đã nạp.")
                ten, raw = xuat(mau[2], dl, payload)
                return 200, {"ten_tep": ten, "mime": MIME, "noi_dung_b64": base64.b64encode(raw).decode("ascii")}
            ds = _doc_json(p / "tep.json")
            if route == "/bao-cao-ngay/khoi":
                if (p / "bao_cao.json").is_file():
                    raise LoiBaoCaoNgay("Lượt này đã nạp xong.")
                return 200, _nhan_khoi(p, payload, ds)
            if route == "/bao-cao-ngay/phan-tich":
                try:
                    return 200, _hoan_tat(p, ds, payload.get("sheet"))
                except CanChonSheet as exc:
                    return 200, {"chon_sheet": {"tep": exc.tep, "ds": exc.ds}}
    except LoiBaoCaoNgay as exc:
        return 400, {"loi": str(exc)}
    except (binascii.Error, BadZipFile, ExpatError):
        return 400, {"loi": "Dữ liệu hoặc cấu trúc tệp báo cáo không hợp lệ."}
    return 404, {"loi": "Không tìm thấy địa chỉ yêu cầu Báo cáo ngày."}
