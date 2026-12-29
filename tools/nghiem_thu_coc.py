"""Đọc bảng cấu kiện và xuất biên bản cọc khoan nhồi bằng bộ điền mẫu có sẵn."""

import re
import unicodedata
from datetime import date
from xml.parsers.expat import ExpatError
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from openpyxl import load_workbook

from modules.lap_bao_cao._an_toan import doc_phan_zip_an_toan, kiem_tra_goi_zip_an_toan
from modules.lap_bao_cao.dien_mau import GIA_TRI_THIEU, xuat_bao_cao
from modules.lap_bao_cao.chuyen_dinh_dang import mo_de_doc
from modules.lap_bao_cao.doc_nguon import _dinh_dang_gia_tri, chuan_hoa_khoa
from modules.lap_bao_cao.kho_mau import (
    CANH_BAO_MAU_KHONG_THE, MIME_MAU, LoiKhoMau, lay_duong_dan_mau, liet_ke_mau, quet_the_mau,
)

THONG_TIN_CHUNG = ("du_an", "goi_thau", "nha_thau", "tu_van_giam_sat", "nguoi_ky")
TEN_BIEN_BAN = "BBNT_Coc-khoan-nhoi"
_KY_TU_XML_SAI = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_KY_TU_TEN_TEP_SAI = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')


def _khoa(ten):
    return chuan_hoa_khoa(ten) or " ".join(ten.split())


def thong_tin_chung(du_lieu):
    if (not isinstance(du_lieu, dict) or du_lieu.keys() - set(THONG_TIN_CHUNG)
            or any(not isinstance(v, str) or _KY_TU_XML_SAI.search(v) for v in du_lieu.values())):
        raise LoiKhoMau("Thông tin chung phải gồm các trường văn bản hợp lệ.")
    return {k: du_lieu.get(k, "").strip() for k in THONG_TIN_CHUNG}


def ban_ghi_mau(mau):
    return {"ma": mau["ma"], "ten": mau["ten"], "loai": mau["loai"],
            "the": [{"ten": ten, "khoa": _khoa(ten)} for ten in mau["danh_sach_the"]],
            "canh_bao": "" if mau["danh_sach_the"] else CANH_BAO_MAU_KHONG_THE}


def kiem_khong_macro(tep):
    """Tệp mang đuôi không macro thì không được chứa macro; đuôi khác được nhận, macro không bao giờ chạy."""
    if tep.suffix.lower() not in (".docx", ".xlsx", ".dotx", ".xltx"):
        return
    with ZipFile(tep) as goi:
        cac_phan = goi.namelist()
        co_macro = any(ten.lower().endswith("/vbaproject.bin") for ten in cac_phan)
        if not co_macro and "[Content_Types].xml" in cac_phan:
            kieu_noi_dung = doc_phan_zip_an_toan(goi, "[Content_Types].xml")
            co_macro = b"macroenabled" in kieu_noi_dung.lower().replace(b"\0", b"")
        if co_macro:
            raise LoiKhoMau("Tệp Office chứa macro. Hãy lưu đúng đuôi có macro (.docm / .xlsm) hoặc lưu lại không kèm macro.")


def doc_bang(tep):
    try:
        with mo_de_doc(tep) as ban_doc:
            kiem_tra_goi_zip_an_toan(ban_doc)
            kiem_khong_macro(ban_doc)
            with ban_doc.open("rb") as stream:
                wb = load_workbook(stream, data_only=True, read_only=True, keep_links=False)
                try:
                    return _doc_sheet(wb[wb.sheetnames[0]])
                finally:
                    wb.close()
    except LoiKhoMau:
        raise
    except Exception as exc:
        raise LoiKhoMau("Không đọc được tệp số liệu Excel. Hãy kiểm tra định dạng và nội dung.") from exc


def _doc_sheet(sheet):
    sheet.reset_dimensions()
    cac_dong = sheet.iter_rows(values_only=True)
    tieu_de = [_dinh_dang_gia_tri(v) for v in next(cac_dong, ())]
    while tieu_de and not tieu_de[-1]:
        tieu_de.pop()
    if not tieu_de or not all(tieu_de):
        raise LoiKhoMau("Dòng 1 của sheet đầu phải có đủ tên cột, bắt đầu bằng cột tên cấu kiện.")
    cac_khoa = [_khoa(ten) for ten in tieu_de]
    if len(set(cac_khoa)) != len(cac_khoa):
        raise LoiKhoMau("Dòng tiêu đề có tên cột trùng sau khi chuẩn hóa.")
    cot = [{"ten": ten, "khoa": khoa} for ten, khoa in zip(tieu_de, cac_khoa)]
    hang = []
    for so_dong, dong in enumerate(cac_dong, 2):
        gia_tri = [_dinh_dang_gia_tri(v) for v in dong]
        if not any(gia_tri):
            continue
        if not gia_tri[0]:
            raise LoiKhoMau(f"Dòng {so_dong} thiếu tên cấu kiện ở cột đầu.")
        if any(gia_tri[len(cot):]):
            raise LoiKhoMau(f"Dòng {so_dong} có số liệu ở cột chưa đặt tên.")
        gia_tri.extend([""] * (len(cot) - len(gia_tri)))
        hang.append(dict(zip(cac_khoa, gia_tri)))
    if not hang:
        raise LoiKhoMau("Sheet đầu chưa có dòng cấu kiện.")
    return {"cot": cot, "hang": hang}


def _ten_cau_kien(ten):
    ten = unicodedata.normalize("NFC", ten)
    return _KY_TU_TEN_TEP_SAI.sub("_", ten).strip(" .")[:80].rstrip(" .") or "cau_kien"


def xuat(thu_muc_mau, thu_muc_xuat, du_lieu, thong_tin):
    ma_mau = du_lieu.get("ma_mau")
    tep_mau = lay_duong_dan_mau(thu_muc_mau, ma_mau)
    mau = next((m for m in liet_ke_mau(thu_muc_mau) if m["ma"] == ma_mau), None)
    if mau is None:
        raise LoiKhoMau("Không tìm thấy mẫu biên bản đã chọn.")
    if not mau["danh_sach_the"] or not quet_the_mau(tep_mau):
        raise LoiKhoMau(CANH_BAO_MAU_KHONG_THE)
    cot_ten = du_lieu.get("cot_ten")
    hang = du_lieu.get("hang")
    if not isinstance(cot_ten, str) or not cot_ten or not isinstance(hang, list) or not hang:
        raise LoiKhoMau("Hãy chọn cấu kiện cần xuất biên bản.")
    if any(not isinstance(dong, dict) or not isinstance(dong.get(cot_ten), str)
           or not dong[cot_ten].strip() or any(not isinstance(v, str) or _KY_TU_XML_SAI.search(v)
                                               for v in dong.values()) for dong in hang):
        raise LoiKhoMau("Tên cấu kiện và các giá trị xuất biên bản phải là văn bản hợp lệ.")
    the = ban_ghi_mau(mau)["the"]
    ngay = date.today()
    ngay_ten_tep = ngay.strftime("%Y%m%d")
    tham_so = {k: v for k, v in thong_tin.items() if v and v != GIA_TRI_THIEU}
    tham_so["ngay"] = ngay.strftime("%d/%m/%Y")
    da_dung = set()
    tep_xuat = []
    can_xem = 0
    for dong in hang:
        cau_kien = _ten_cau_kien(dong[cot_ten])
        gia_tri = dong | tham_so
        bang = {t["ten"]: gia_tri.get(t["khoa"], "").strip() or GIA_TRI_THIEU for t in the}
        can_xem += GIA_TRI_THIEU in bang.values()
        ten = f"{TEN_BIEN_BAN}_{cau_kien}_{ngay_ten_tep}{tep_mau.suffix}"
        thu_tu = 2
        while ten.casefold() in da_dung:
            ten = f"{TEN_BIEN_BAN}_{cau_kien}_{thu_tu}_{ngay_ten_tep}{tep_mau.suffix}"
            thu_tu += 1
        da_dung.add(ten.casefold())
        dich = thu_muc_xuat / ten
        try:
            tep_xuat.append(xuat_bao_cao(tep_mau, bang, dich, dau_phay_thap_phan=True))
        except (ExpatError, BadZipFile, KeyError, ValueError) as exc:
            raise LoiKhoMau("Không điền được mẫu biên bản. Hãy kiểm tra cấu trúc tệp mẫu.") from exc
    if len(tep_xuat) == 1:
        return tep_xuat[0], MIME_MAU[mau["loai"]], can_xem

    dich = thu_muc_xuat / f"{TEN_BIEN_BAN}_{ngay_ten_tep}.zip"
    with ZipFile(dich, "x", compression=ZIP_DEFLATED) as goi:
        for tep in tep_xuat:
            goi.write(tep, arcname=tep.name)
    return dich, "application/zip", can_xem
