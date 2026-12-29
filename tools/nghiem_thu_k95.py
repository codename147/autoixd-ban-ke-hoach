"""Đọc khối lượng nghiệm thu đắp nền K95 từ sheet Khoi luong.

Từ dòng 16, một dòng cọc có tên ở A, lý trình ở B, diện tích NT ở F.
Hai dòng cọc kẹp một dòng đoạn có khoảng cách lẻ ở C, khối lượng TC và NT
ở H và I. Dùng tên cọc đầu đặt ID, lấy lý trình từ cả hai cọc. Diện tích
NT của đoạn là trung bình cộng hai ô F ở hai đầu, nhân với C ra thể tích.
Cọc cuối chỉ làm mốc kết thúc. Dòng Tổng lấy khối lượng NT từ cột I.

Dùng: python -I -u tools/nghiem_thu_k95.py <file.xlsx> <ra.json>
"""
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import chain
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.contract import validate
from modules.lap_bao_cao.chuyen_dinh_dang import mo_de_doc
from tools.money import lam_tron, so_thap_phan
from tools.ooxml import kiem_tra_tep_zip_xml

_DONG_DAU = 16
_DONG_CUOI_TOI_DA = 100_000
_NGUONG_TC = Decimal("0.5")
_NGUONG_TK = Decimal("5")

QUY_TAC = (
    "Hai dòng cọc kẹp một dòng đoạn. Dùng tên cọc đầu đặt ID và hai ô B"
    " làm lý trình đầu–cuối. Lấy trung bình hai diện tích NT ở F, nhân với"
    " khoảng cách ở C của dòng giữa. Khối lượng TC và NT lấy từ H và I"
    " trên dòng giữa. Cọc cuối chỉ làm mốc kết thúc."
)


@dataclass
class Doan:
    hang_muc: dict
    dong: int
    nghiem_thu: Decimal
    thi_cong: Decimal | None
    tinh_lai: Decimal | None
    thiet_ke: Decimal | None = None
    dien_tich: tuple[Decimal | None, ...] = (None, None, None)
    coc_cuoi: str = ""

    def lech(self, moc):
        if moc is None:
            return None
        if not self.nghiem_thu:
            return Decimal(0) if not moc else None
        return (moc - self.nghiem_thu) / abs(self.nghiem_thu) * 100

    def doi_chieu(self):
        tc, tk = self.lech(self.thi_cong), self.lech(self.thiet_ke)
        dat = _khop(tc, _NGUONG_TC) and _khop(tk, _NGUONG_TK)
        coc = self.hang_muc["cau_kien"]
        dt_tk, dt_tc, dt_nt = self.dien_tich
        return {
            "coc": coc["so_hieu"], "coc_cuoi": self.coc_cuoi,
            "ly_trinh": coc["ly_trinh"], "dong": self.dong,
            "dien_tich_tk": dt_tk, "dien_tich_tc": dt_tc, "dien_tich_nt": dt_nt,
            "khoi_luong": self.nghiem_thu, "lech_tc_nt": tc, "lech_tk_nt": tk,
            "ket_qua": "ĐẠT" if dat else "LỆCH",
        }


@dataclass
class KetQua:
    doan: list[Doan] = field(default_factory=list)
    can_kiem: list[str] = field(default_factory=list)
    tong_sheet: Decimal | None = None
    dong_tong: int | None = None

    @property
    def tong(self):
        return sum((d.nghiem_thu for d in self.doan), Decimal(0))

    @property
    def khop_tong(self):
        return self.tong_sheet is not None and lam_tron(self.tong, 2) == lam_tron(self.tong_sheet, 2)

    def du_lieu(self):
        return {"schema_version": "1.0", "du_an": "DU-AN-THAT",
                "hang_muc": [d.hang_muc for d in self.doan]}


def _so(x):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        so = Decimal(str(x))
        if so.is_finite():
            return so_thap_phan(so)
    return None


def _van_ban(x):
    if isinstance(x, str):
        return x.strip()
    so = _so(x)
    return _so_thap_phan(so) if so is not None else ""


def _so_thap_phan(x):
    s = format(x, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _ly_trinh(x):
    so = _so(x)
    if so is None:
        return _van_ban(x)
    km, met = divmod(lam_tron(abs(so), 2), 1000)
    dau = "-" if so < 0 else ""
    return f"Km{dau}{km:02.0f}+{met:06.2f}"


def _id(ten, da_dung):
    ten = unicodedata.normalize("NFKD", ten.replace("Đ", "D").replace("đ", "d"))
    ten = "".join(c for c in ten if not unicodedata.combining(c))
    goc = "K95-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", ten).strip("-") or "coc")
    ma = goc
    hau_to = 2
    while ma in da_dung:
        ma = f"{goc}-{hau_to}"
        hau_to += 1
    da_dung.add(ma)
    return ma


def _la_coc(dong):
    return bool(_van_ban(dong[0]) and _van_ban(dong[1]))


def _la_doan(dong):
    return all(x is None for x in dong[:2]) and any(dong[i] is not None for i in (2, 6, 7, 8))


def _khop(lech, nguong):
    return lech is not None and abs(lech) <= nguong


def _doc_doan(ket_qua, so_dong, truoc, dong, sau, ten_file, da_dung):
    if not (_la_coc(truoc) and _la_coc(sau)):
        ket_qua.can_kiem.append(f"Dòng {so_dong} thiếu dòng cọc kề ở một hoặc hai đầu.")
        return
    nghiem_thu = _so(dong[8])
    if nghiem_thu is None:
        ket_qua.can_kiem.append(f"Ô I{so_dong} thiếu khối lượng NT dạng số.")
        return
    ten = _van_ban(truoc[0])
    ma = _id(ten, da_dung)
    kc, dau, cuoi = _so(dong[2]), _so(truoc[5]), _so(sau[5])
    thi_cong = _so(dong[7])
    thieu = [o for o, so in ((f"C{so_dong}", kc), (f"F{so_dong - 1}", dau),
                            (f"F{so_dong + 1}", cuoi), (f"H{so_dong}", thi_cong)) if so is None]
    if thieu:
        ket_qua.can_kiem.append(f"{ma} thiếu số ở ô {', '.join(thieu)}.")
    cong_thuc = None
    tinh_lai = None
    if kc is not None and dau is not None and cuoi is not None:
        dien_tich = (dau + cuoi) / 2
        tinh_lai = dien_tich * kc
        bieu_thuc = f"{_so_thap_phan(dien_tich)}*{_so_thap_phan(kc)}"
        try:
            v = validate.tinh_thap_phan(bieu_thuc)
        except ValueError:
            v = None
        if v is not None and validate.khoi_luong_khop(v, nghiem_thu):
            cong_thuc = bieu_thuc
    hang_muc = {
        "id": ma,
        "ten": f"Đắp nền đường K95, đoạn cọc {ten}",
        "cau_kien": {"loai": "nen_duong", "so_hieu": ten,
                     "ly_trinh": f"{_ly_trinh(truoc[1])} - {_ly_trinh(sau[1])}"},
        "don_vi": "m3",
        "khoi_luong": nghiem_thu,
        "cong_thuc": cong_thuc,
        "nguon": [{"loai": "bang_tinh", "mo_ta": "Phụ lục khối lượng nghiệm thu",
                   "file": ten_file, "trang": 1, "vung": f"'Khoi luong'!A{so_dong - 1}:I{so_dong + 1}"}],
        "do_tin_cay": "thap",
        "lan": "codex",
        "trang_thai": "nghiem_thu",
    }
    dien_tich = []
    for cot in (3, 4, 5):
        trai, phai = _so(truoc[cot]), _so(sau[cot])
        dien_tich.append((trai + phai) / 2 if trai is not None and phai is not None else None)
    ket_qua.doan.append(Doan(hang_muc, so_dong, nghiem_thu, thi_cong, tinh_lai,
                            _so(dong[6]), tuple(dien_tich), _van_ban(sau[0])))


def phan_tich(tep):
    tep = Path(tep)
    with mo_de_doc(tep) as ban_doc:
        return _phan_tich(ban_doc, tep.name)


def _phan_tich(tep, ten_tep):
    kiem_tra_tep_zip_xml(tep)
    wb = load_workbook(tep, read_only=True, data_only=True)
    try:
        if "Khoi luong" not in wb:
            raise ValueError("Thiếu sheet Khoi luong")
        sheet = wb["Khoi luong"]
        if sheet.max_row is not None and sheet.max_row > _DONG_CUOI_TOI_DA:
            raise ValueError(f"Sheet Khoi luong vượt giới hạn {_DONG_CUOI_TOI_DA} dòng")
        # Đọc cả dòng thực khi siêu dữ liệu khai báo vùng nhỏ hơn nội dung.
        sheet.reset_dimensions()
        cac_dong = sheet.iter_rows(min_row=_DONG_DAU, max_col=9, values_only=True)
        try:
            ket_qua = _phan_tich_dong(cac_dong, ten_tep)
        finally:
            cac_dong.close()
    finally:
        wb.close()

    khop_tong = ket_qua.khop_tong
    for doan in ket_qua.doan:
        if doan.hang_muc["cong_thuc"] is not None and doan.thi_cong is not None:
            dat = khop_tong and _khop(doan.lech(doan.thi_cong), _NGUONG_TC)
            doan.hang_muc["do_tin_cay"] = "cao" if dat else "vua"
    return ket_qua


def _phan_tich_dong(cac_dong, ten_tep):
    ket_qua = KetQua()
    rong = (None,) * 9
    da_dung = set()
    truoc, dong = rong, next(cac_dong, None)
    if dong is None:
        return ket_qua
    for so_dong, sau in enumerate(chain(cac_dong, (rong,)), _DONG_DAU):
        if so_dong > _DONG_CUOI_TOI_DA:
            raise ValueError(f"Sheet Khoi luong vượt giới hạn {_DONG_CUOI_TOI_DA} dòng")
        nhan = " ".join(_van_ban(dong[0]).casefold().split())
        if nhan in {"tổng", "tổng cộng", "cộng"}:
            if ket_qua.dong_tong is not None:
                ket_qua.tong_sheet = None
                ket_qua.can_kiem.append(f"Nhiều dòng tổng, thêm dòng {so_dong}.")
            else:
                ket_qua.dong_tong = so_dong
                ket_qua.tong_sheet = _so(dong[8])
                if ket_qua.tong_sheet is None:
                    ket_qua.can_kiem.append(f"Ô I{so_dong} thiếu tổng NT dạng số.")
        elif _la_doan(dong):
            _doc_doan(ket_qua, so_dong, truoc, dong, sau, ten_tep, da_dung)
        elif _la_coc(dong):
            if any(dong[i] is not None for i in (2, 6, 7, 8)) or _la_coc(sau):
                ket_qua.can_kiem.append(f"Dòng {so_dong} có cột hoặc cách ghép đoạn chưa rõ.")
        elif any(x is not None for x in dong):
            cot = ", ".join(chr(65 + i) for i, x in enumerate(dong) if x is not None)
            ket_qua.can_kiem.append(f"Dòng {so_dong}, cột {cot}, ngoài mẫu dòng cọc hoặc khối lượng.")
        truoc, dong = dong, sau
    return ket_qua


def bao_cao(ket_qua):
    def hien(so):
        if so is None:
            return "[?] thiếu số"
        return _so_thap_phan(so).replace(".", ",")

    lech_dt = [d for d in ket_qua.doan if d.hang_muc["cong_thuc"] is None]
    lech_tc = [d for d in ket_qua.doan if not _khop(d.lech(d.thi_cong), _NGUONG_TC)]
    lech_tk = [d for d in ket_qua.doan if not _khop(d.lech(d.thiet_ke), _NGUONG_TK)]
    n = len(ket_qua.doan)
    lines = ["# Báo cáo nghiệm thu K95", "", QUY_TAC, "",
             f"Đọc được {n} đoạn, tổng NT **{hien(lam_tron(ket_qua.tong, 2))} m³**.", "",
             f"1. Diện tích × khoảng cách khớp NT trong 0,1% ở {n - len(lech_dt)}/{n} đoạn."]
    for d in lech_dt:
        lines.append(f"   - `{d.hang_muc['id']}` (dòng {d.dong}) có NT {hien(d.nghiem_thu)} m³,"
                     f" tính lại {hien(d.tinh_lai)} m³.")
    lines.append(f"2. TC lệch NT tối đa {hien(_NGUONG_TC)}% ở {n - len(lech_tc)}/{n} đoạn (mốc so là NT).")
    for d in lech_tc:
        lines.append(f"   - `{d.hang_muc['id']}` (dòng {d.dong}) có TC {hien(d.thi_cong)} m³,"
                     f" NT {hien(d.nghiem_thu)} m³.")
    lines.append(f"3. TK lệch NT tối đa {hien(_NGUONG_TK)}% ở {n - len(lech_tk)}/{n} đoạn (mốc so là NT).")
    for d in lech_tk:
        lines.append(f"   - `{d.hang_muc['id']}` (dòng {d.dong}) có TK {hien(d.thiet_ke)} m³,"
                     f" NT {hien(d.nghiem_thu)} m³.")
    if ket_qua.tong_sheet is None:
        lines.append("4. [?] Chưa xác định được tổng NT của sheet để đối chiếu.")
    else:
        kq = "khớp" if ket_qua.khop_tong else "lệch"
        lines.append(f"4. Tổng các đoạn {kq} ô I{ket_qua.dong_tong}"
                     f" ({hien(lam_tron(ket_qua.tong_sheet, 2))} m³) ở hai chữ số thập phân."
                     f" Chênh lệch theo giá trị lưu là {hien(ket_qua.tong - ket_qua.tong_sheet)} m³.")
    lines.extend([""] + [f"- [?] {muc}" for muc in ket_qua.can_kiem])
    return "\n".join(lines)


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 2:
        print(__doc__)
        return 1
    tep, dich = (Path(p) for p in argv)
    try:
        if tep.resolve() == dich.resolve() or (dich.exists() and tep.samefile(dich)):
            raise ValueError("Đường dẫn xuất trùng tệp nguồn")
        ket_qua = phan_tich(tep)
        if not ket_qua.doan:
            raise ValueError("Không đọc được đoạn K95 nào")
        noi_dung = validate.xuat_json(ket_qua.du_lieu(), indent=2)
        with dich.open("x", encoding="utf-8") as tep_ra:
            tep_ra.write(noi_dung + "\n")
        return validate.main([str(dich)])
    except (OSError, ValueError, BadZipFile, InvalidFileException) as ex:
        print(f"Lỗi đọc hoặc xuất khối lượng K95: {ex}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
