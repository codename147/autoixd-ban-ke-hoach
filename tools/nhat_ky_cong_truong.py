"""Lõi xử lý nhật ký theo công trường cho AutoIXD.

Chứa logic thuần (không phụ thuộc HTTP server):
- Chuẩn hoá cấu hình công trường và ánh xạ nhóm Zalo -> công trường.
- Đọc, gộp, loại trùng báo cáo Zalo lũy kế và tin ghi tay, lọc theo công trường.
- Tải lên và giải nén an toàn tệp DAILY_REPORT_YYYYMMDD.md / .zip (chống zip-slip, zip-bomb).
- Lưu/sửa/xoá mềm/liệt kê tin ghi tay theo ngày (ghi nguyên tử).
- Tổng hợp trạng thái Zalo Sync.
"""

from __future__ import annotations

import io
import json
import os
import re
import secrets
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath, PureWindowsPath
from zipfile import BadZipFile, ZipFile
import zlib

from tools import zalo_nhat_ky

MIB = 1024 * 1024
ID_CHUA_PHAN = "chua_phan"
TEN_CHUA_PHAN = "Chưa phân công trường"

TOI_DA_CONG_TRUONG = 20
TOI_DA_NHOM = 200
TOI_DA_TEN_CT = 60
TOI_DA_MA_NHOM = 200
TOI_DA_NOI_DUNG_TAY = 2000

TOI_DA_TEP_BAO_CAO = 30 * MIB
TOI_DA_THANH_VIEN_ZIP = 400
TOI_DA_GIAI_NEN_THANH_VIEN = 30 * MIB
TOI_DA_GIAI_NEN_TONG = 60 * MIB
KICH_THUOC_DOAN = 64 * 1024

MAU_BAO_CAO = re.compile(r"DAILY_REPORT_([0-9]{8})\.md\Z")
MAU_ID_CT = re.compile(r"[a-z0-9_]{1,40}\Z")
MAU_MA_NHOM = re.compile(r"[^\x00-\x1f\x7f/\\]{1,200}\Z")  # mã lấy từ tên nhóm Zalo, có dấu tiếng Việt
MAU_NGAY_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
MAU_GIO = re.compile(r"[0-9]{1,2}:[0-9]{2}\Z")
MAU_TEP_GHI_TAY = re.compile(r"ghi_tay_([0-9]{8})\.json\Z")

NHOM_ZALO: dict[str, str] = {
    "do_bt": "concrete",
    "nghiem_thu": "accept",
    "vat_tu": "material",
    "an_toan": "safety",
    "khac": "other",
}


class LoiNhatKy(ValueError):
    """Lỗi dữ liệu đầu vào hợp lệ để trả thông báo tiếng Việt cho người dùng."""


def _co_ky_tu_dieu_khien(chuoi: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in chuoi)


def _bo_ky_tu_dieu_khien(chuoi: str) -> str:
    # Thay xuống dòng/tab bằng khoảng trắng, loại bỏ các ký tự điều khiển khác.
    ket_qua = []
    for c in chuoi:
        ma = ord(c)
        if c in ("\r", "\n", "\t"):
            ket_qua.append(" ")
        elif ma < 32 or ma == 127:
            continue
        else:
            ket_qua.append(c)
    return re.sub(r" +", " ", "".join(ket_qua)).strip()


def _sinh_id(tien_to: str, da_co: set[str]) -> str:
    while True:
        ung_vien = f"{tien_to}_{secrets.token_hex(4)}"
        if ung_vien != ID_CHUA_PHAN and ung_vien not in da_co:
            return ung_vien


def chuan_hoa_cong_truong(ds_moi, ds_cu=None) -> list[dict]:
    """Kiểm tra và chuẩn hoá danh sách công trường trong cấu hình."""
    if not isinstance(ds_moi, list):
        raise LoiNhatKy("Danh sách công trường phải là một mảng.")
    if len(ds_moi) > TOI_DA_CONG_TRUONG:
        raise LoiNhatKy(f"Chỉ hỗ trợ tối đa {TOI_DA_CONG_TRUONG} công trường.")

    id_cu = set()
    if isinstance(ds_cu, list):
        for muc in ds_cu:
            if isinstance(muc, dict) and isinstance(muc.get("id"), str):
                id_cu.add(muc["id"])

    ket_qua: list[dict] = []
    da_co_id: set[str] = set()
    da_co_ten: set[str] = set()

    for muc in ds_moi:
        if not isinstance(muc, dict):
            raise LoiNhatKy("Mỗi mục công trường phải là một đối tượng JSON.")
        if set(muc.keys()) - {"id", "ten", "bat"}:
            raise LoiNhatKy("Mục công trường chứa trường không hợp lệ.")

        ten_tho = muc.get("ten")
        if not isinstance(ten_tho, str):
            raise LoiNhatKy("Tên công trường phải là chuỗi ký tự.")
        if _co_ky_tu_dieu_khien(ten_tho):
            raise LoiNhatKy("Tên công trường không được chứa ký tự điều khiển.")
        ten = ten_tho.strip()
        if not 1 <= len(ten) <= TOI_DA_TEN_CT:
            raise LoiNhatKy(f"Tên công trường phải từ 1 đến {TOI_DA_TEN_CT} ký tự.")
        ten_chuan = zalo_nhat_ky.bo_dau(ten)
        if not ten_chuan:
            raise LoiNhatKy("Tên công trường không hợp lệ.")
        if ten_chuan in da_co_ten:
            raise LoiNhatKy("Tên công trường bị trùng (không phân biệt hoa thường và dấu).")
        da_co_ten.add(ten_chuan)

        bat = muc.get("bat", True)
        if type(bat) is not bool:
            raise LoiNhatKy("Trạng thái bật/tắt công trường phải là đúng hoặc sai.")

        ma_tho = muc.get("id")
        if ma_tho is None or ma_tho == "":
            ma = _sinh_id("ct", da_co_id | id_cu)
        else:
            if not isinstance(ma_tho, str) or not MAU_ID_CT.fullmatch(ma_tho):
                raise LoiNhatKy("Mã công trường chỉ gồm chữ thường, số và gạch dưới.")
            if ma_tho == ID_CHUA_PHAN:
                raise LoiNhatKy("Không được dùng mã 'chua_phan' cho công trường.")
            if ma_tho in da_co_id:
                raise LoiNhatKy("Mã công trường bị trùng.")
            ma = ma_tho
        da_co_id.add(ma)
        ket_qua.append({"id": ma, "ten": ten, "bat": bat})

    return ket_qua


def chuan_hoa_nhom_cong_truong(anh_xa, hop_le_ids: set[str]) -> dict[str, str]:
    """Kiểm tra và chuẩn hoá bảng ánh xạ ma_nhom -> id công trường."""
    if not isinstance(anh_xa, dict):
        raise LoiNhatKy("Ánh xạ nhóm công trường phải là một đối tượng JSON.")
    if len(anh_xa) > TOI_DA_NHOM:
        raise LoiNhatKy(f"Chỉ hỗ trợ tối đa {TOI_DA_NHOM} nhóm Zalo.")

    ket_qua: dict[str, str] = {}
    for ma_nhom, ma_ct in anh_xa.items():
        if not isinstance(ma_nhom, str) or not MAU_MA_NHOM.fullmatch(ma_nhom):
            raise LoiNhatKy("Mã nhóm Zalo không hợp lệ.")
        if ma_ct is None or ma_ct == "" or ma_ct == ID_CHUA_PHAN:
            continue
        if not isinstance(ma_ct, str) or ma_ct not in hop_le_ids:
            raise LoiNhatKy("Công trường được gắn cho nhóm không tồn tại.")
        ket_qua[ma_nhom] = ma_ct
    return ket_qua


def don_nhom_theo_cong_truong(anh_xa, hop_le_ids: set[str]) -> dict[str, str]:
    """Trả các nhóm gắn với công trường đã bị xoá về trạng thái chưa phân."""
    if not isinstance(anh_xa, dict):
        return {}
    return {
        ma_nhom: ma_ct
        for ma_nhom, ma_ct in anh_xa.items()
        if isinstance(ma_nhom, str)
        and isinstance(ma_ct, str)
        and ma_ct in hop_le_ids
    }


def tach_tham_so_ct(gia_tri_list: list[str] | None) -> list[str] | None:
    """Tách danh sách tham số truy vấn ct (lặp hoặc cách nhau bởi dấu phẩy)."""
    if gia_tri_list is None:
        return None
    ket_qua: list[str] = []
    for gia_tri in gia_tri_list:
        if not isinstance(gia_tri, str):
            continue
        for phan in gia_tri.split(","):
            s = phan.strip()
            if s:
                ket_qua.append(s)
    return ket_qua or None


def _chuan_duong_dan(tep: Path, kiem_duong_dan=None) -> Path:
    return kiem_duong_dan(tep) if kiem_duong_dan is not None else tep


def _ghi_json_nguyen_tu(tep: Path, du_lieu: dict, kiem_duong_dan=None) -> None:
    dich = _chuan_duong_dan(tep, kiem_duong_dan)
    dich.parent.mkdir(parents=True, exist_ok=True)
    tam = dich.with_name(f"{dich.name}.{secrets.token_hex(8)}.tmp")
    try:
        with tam.open("x", encoding="utf-8") as stream:
            json.dump(du_lieu, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        tam.replace(_chuan_duong_dan(dich, kiem_duong_dan))
    finally:
        tam.unlink(missing_ok=True)


def _doc_cac_tep_zalo(
    thu_muc_nguon: list[Path],
    *,
    toi_da_byte: int = TOI_DA_TEP_BAO_CAO,
    kiem_duong_dan=None,
) -> tuple[list[dict], dict[str, dict], set[tuple], int, int]:
    """Đọc và gộp tất cả DAILY_REPORT_YYYYMMDD.md từ nhiều thư mục, loại trùng."""
    tin_gop: list[dict] = []
    nhom_map: dict[str, dict] = {}
    da_co: set[tuple] = set()
    so_tep = 0
    so_loi = 0

    for goc in thu_muc_nguon:
        if goc is None:
            continue
        try:
            goc_an_toan = _chuan_duong_dan(Path(goc), kiem_duong_dan)
        except Exception:
            continue
        if not goc_an_toan.is_dir():
            continue
        for tep in sorted(goc_an_toan.glob("DAILY_REPORT_*.md")):
            mau = MAU_BAO_CAO.fullmatch(tep.name)
            if not mau:
                continue
            try:
                tep_an_toan = _chuan_duong_dan(tep, kiem_duong_dan)
            except Exception:
                continue
            if not tep_an_toan.is_file():
                continue
            try:
                ngay = date.fromisoformat(mau[1]).isoformat()
            except ValueError:
                continue
            if tep_an_toan.stat().st_size > toi_da_byte:
                raise LoiNhatKy(f"Tệp báo cáo Zalo {tep_an_toan.name} vượt quá 30 MB.")
            that = zalo_nhat_ky._la_dinh_dang_that(tep_an_toan)
            kq = zalo_nhat_ky.doc_bao_cao(
                tep_an_toan, ngay=None if that else ngay, an_danh=True
            )
            so_tep += 1
            so_loi += kq["so_loi_dong"]
            for tin in kq["tin"]:
                ngay_tin = tin.get("ngay") or ngay
                khoa = (ngay_tin, tin["gio"], tin["nguoi"], tin["noi_dung"][:300])
                if khoa in da_co:
                    continue
                da_co.add(khoa)
                muc = {
                    "ngay": ngay_tin,
                    "gio": tin["gio"],
                    "nhom_viec": tin["nhan"],
                    "nhom": NHOM_ZALO[tin["nhan"]],
                    "noi_dung": tin["noi_dung"],
                    "nguon": "zalo",
                }
                if "nhom_zalo" in tin:
                    muc["nhom_zalo"] = tin["nhom_zalo"]
                    ma = tin.get("ma_nhom") or tin["nhom_zalo"]
                    muc["_ma_nhom"] = ma
                    nh = nhom_map.setdefault(
                        ma, {"ma_nhom": ma, "ten": tin["nhom_zalo"], "so_tin": 0}
                    )
                    nh["so_tin"] += 1
                tin_gop.append(muc)

    return tin_gop, nhom_map, da_co, so_tep, so_loi


def _doc_tat_ca_ghi_tay(thu_muc_ghi_tay: Path | None, kiem_duong_dan=None) -> list[dict]:
    """Đọc tất cả mục ghi tay chưa bị xoá từ thư mục ghi_tay."""
    if thu_muc_ghi_tay is None:
        return []
    try:
        goc = _chuan_duong_dan(Path(thu_muc_ghi_tay), kiem_duong_dan)
    except Exception:
        return []
    if not goc.is_dir():
        return []

    ket_qua: list[dict] = []
    for tep in sorted(goc.glob("ghi_tay_*.json")):
        if not MAU_TEP_GHI_TAY.fullmatch(tep.name):
            continue
        try:
            tep_an_toan = _chuan_duong_dan(tep, kiem_duong_dan)
            if not tep_an_toan.is_file():
                continue
            du_lieu = json.loads(tep_an_toan.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        muc_ds = du_lieu.get("muc") if isinstance(du_lieu, dict) else None
        if not isinstance(muc_ds, list):
            continue
        for muc in muc_ds:
            if not isinstance(muc, dict) or muc.get("da_xoa"):
                continue
            nhom_viec = muc.get("nhom_viec", "khac")
            if nhom_viec not in NHOM_ZALO:
                nhom_viec = "khac"
            ket_qua.append(
                {
                    "id": str(muc.get("id", "")),
                    "ngay": str(muc.get("ngay", "")),
                    "gio": str(muc.get("gio", "")),
                    "cong_truong": str(muc.get("cong_truong") or ID_CHUA_PHAN),
                    "nhom_viec": nhom_viec,
                    "nhom": NHOM_ZALO[nhom_viec],
                    "noi_dung": str(muc.get("noi_dung", "")),
                    "nguon": "tay",
                }
            )
    return ket_qua


def doc_va_gop_nhat_ky(
    thu_muc_nguon: list[Path],
    *,
    thu_muc_ghi_tay: Path | None = None,
    cong_truong: list[dict] | None = None,
    nhom_cong_truong: dict[str, str] | None = None,
    ct_loc: list[str] | None = None,
    ngay_loc: str | None = None,
    toi_da_byte: int = TOI_DA_TEP_BAO_CAO,
    kiem_duong_dan=None,
    da_cau_hinh_zalo: bool = True,
    thu_muc_zalo_ton_tai: bool = True,
) -> dict:
    """Đọc, gộp, loại trùng báo cáo Zalo và tin ghi tay; lọc theo công trường."""
    ds_ct = list(cong_truong) if isinstance(cong_truong, list) else []
    anh_xa = dict(nhom_cong_truong) if isinstance(nhom_cong_truong, dict) else {}
    ct_hop_le = {c["id"]: c for c in ds_ct if isinstance(c, dict) and "id" in c}

    if ngay_loc is not None:
        if not isinstance(ngay_loc, str) or not MAU_NGAY_ISO.fullmatch(ngay_loc):
            raise LoiNhatKy("Ngày lọc không hợp lệ (cần YYYY-MM-DD).")
        try:
            date.fromisoformat(ngay_loc)
        except ValueError as exc:
            raise LoiNhatKy("Ngày lọc không hợp lệ (cần YYYY-MM-DD).") from exc

    tin_zalo, nhom_map, _, so_tep, so_loi = _doc_cac_tep_zalo(
        thu_muc_nguon, toi_da_byte=toi_da_byte, kiem_duong_dan=kiem_duong_dan
    )
    tin_tay = _doc_tat_ca_ghi_tay(thu_muc_ghi_tay, kiem_duong_dan=kiem_duong_dan)

    # Nếu chưa cấu hình thư mục Zalo và cũng không có dữ liệu tải lên/ghi tay nào
    if not da_cau_hinh_zalo and so_tep == 0 and not tin_tay:
        return {
            "nhat_ky": [],
            "nhom": [],
            "cong_truong": _tom_tat_cong_truong(ds_ct, {}),
            "goi_y": "Hãy cấu hình thư mục nhật ký Zalo công trường.",
        }
    if da_cau_hinh_zalo and not thu_muc_zalo_ton_tai and so_tep == 0 and not tin_tay:
        return {
            "nhat_ky": [],
            "nhom": [],
            "cong_truong": _tom_tat_cong_truong(ds_ct, {}),
            "goi_y": "Không tìm thấy thư mục nhật ký đã cấu hình.",
        }

    co_che_do_moi = bool(ds_ct) or bool(tin_tay) or (ct_loc is not None)

    tat_ca: list[dict] = []
    for muc in tin_zalo:
        if ngay_loc is not None and muc["ngay"] != ngay_loc:
            continue
        ma_nhom = muc.pop("_ma_nhom", None)
        ct_id = anh_xa.get(ma_nhom, ID_CHUA_PHAN) if ma_nhom else ID_CHUA_PHAN
        if ct_id not in ct_hop_le:
            ct_id = ID_CHUA_PHAN
        muc["_ct"] = ct_id
        tat_ca.append(muc)

    for muc in tin_tay:
        if ngay_loc is not None and muc["ngay"] != ngay_loc:
            continue
        ct_id = muc["cong_truong"]
        if ct_id not in ct_hop_le:
            ct_id = ID_CHUA_PHAN
        muc["cong_truong"] = ct_id
        muc["_ct"] = ct_id
        tat_ca.append(muc)

    # Đếm số tin theo từng công trường trên khoảng/ngày đang hỏi (sau loại trùng, trước lọc ct)
    dem_ct: dict[str, int] = {}
    for muc in tat_ca:
        ct_id = muc["_ct"]
        dem_ct[ct_id] = dem_ct.get(ct_id, 0) + 1

    # Xác định tập công trường được phép hiển thị
    if ct_loc is not None:
        id_hop_le_loc = set(ct_hop_le.keys()) | {ID_CHUA_PHAN}
        tap_loc = {ma for ma in ct_loc if ma in id_hop_le_loc}
    else:
        tap_loc = {ma for ma, info in ct_hop_le.items() if info.get("bat", True)} | {
            ID_CHUA_PHAN
        }

    dong_ra: list[dict] = []
    for muc in tat_ca:
        ct_id = muc.pop("_ct")
        if ct_id not in tap_loc:
            continue
        if co_che_do_moi:
            muc["cong_truong"] = ct_id
        else:
            # Giữ tương thích ngược 100% khi chưa khai báo công trường và chưa có ghi tay
            muc.pop("nguon", None)
            muc.pop("nhom_viec", None)
        dong_ra.append(muc)

    dong_ra.sort(key=lambda m: (m["ngay"], m["gio"]), reverse=True)

    ds_nhom_ra: list[dict] = []
    for nh in nhom_map.values():
        muc_nhom = dict(nh)
        if co_che_do_moi:
            ct_nhom = anh_xa.get(nh["ma_nhom"], ID_CHUA_PHAN)
            if ct_nhom not in ct_hop_le:
                ct_nhom = ID_CHUA_PHAN
            muc_nhom["cong_truong"] = ct_nhom
        ds_nhom_ra.append(muc_nhom)

    goi_y = (
        "Cần báo cáo DAILY_REPORT_YYYYMMDD.md trong thư mục đã chọn."
        if (so_tep == 0 and not tin_tay)
        else f"[?] Có {so_loi} dòng báo cáo Zalo không đọc được."
        if so_loi
        else ""
    )
    return {
        "nhat_ky": dong_ra,
        "nhom": ds_nhom_ra,
        "cong_truong": _tom_tat_cong_truong(ds_ct, dem_ct),
        "goi_y": goi_y,
    }


def _tom_tat_cong_truong(ds_ct: list[dict], dem_ct: dict[str, int]) -> list[dict]:
    if not ds_ct:
        return []
    ket_qua = [
        {
            "id": c["id"],
            "ten": c["ten"],
            "bat": bool(c.get("bat", True)),
            "so_tin": dem_ct.get(c["id"], 0),
        }
        for c in ds_ct
    ]
    ket_qua.append(
        {
            "id": ID_CHUA_PHAN,
            "ten": TEN_CHUA_PHAN,
            "bat": True,
            "so_tin": dem_ct.get(ID_CHUA_PHAN, 0),
        }
    )
    return ket_qua


def _kiem_dinh_dang_bao_cao(ten_tep: str, noi_dung: bytes) -> tuple[bool, str, list[tuple]]:
    """Kiểm tra định dạng tệp DAILY_REPORT_YYYYMMDD.md và trích khoá loại trùng."""
    mau = MAU_BAO_CAO.fullmatch(ten_tep)
    if not mau:
        return False, "Tên tệp không khớp DAILY_REPORT_YYYYMMDD.md.", []
    try:
        ngay = date.fromisoformat(mau[1]).isoformat()
    except ValueError:
        return False, "Ngày trong tên tệp không hợp lệ.", []

    if b"\x00" in noi_dung:
        return False, "Tệp chứa dữ liệu nhị phân, không phải báo cáo văn bản.", []
    try:
        van_ban = noi_dung.decode("utf-8")
    except UnicodeDecodeError:
        return False, "Tệp không đúng mã hoá UTF-8.", []
    if not van_ban.strip():
        return False, "Tệp báo cáo rỗng.", []

    try:
        that = zalo_nhat_ky._la_dinh_dang_that_luong(io.StringIO(van_ban))
        kq, that = zalo_nhat_ky.doc_bao_cao_van_ban(
            van_ban, ten_tep=ten_tep, ngay=None if that else ngay, an_danh=True
        )
    except Exception:
        return False, "Không đọc được nội dung tệp báo cáo.", []

    if not that and kq["so_tin"] == 0:
        return False, "Không đọc được tin nhắn hợp lệ theo định dạng báo cáo Zalo.", []
    if that and kq["so_tin"] == 0 and kq["so_loi_dong"] > 0:
        return False, "Báo cáo có dòng lỗi và không có tin nhắn hợp lệ.", []

    khoa_tin = [
        (tin.get("ngay") or ngay, tin["gio"], tin["nguoi"], tin["noi_dung"][:300])
        for tin in kq["tin"]
    ]
    return True, "", khoa_tin


def _kiem_zip_an_toan_va_lay_ten(ten_thanh_vien: str) -> tuple[str | None, str]:
    """Kiểm chống zip-slip và lấy tên cơ sở hợp lệ của thành viên trong ZIP."""
    if not ten_thanh_vien or _co_ky_tu_dieu_khien(ten_thanh_vien):
        return None, "Tên thành viên ZIP không hợp lệ."
    chuan = ten_thanh_vien.replace("\\", "/")
    if chuan.startswith("/") or re.match(r"^[A-Za-z]:", chuan):
        return None, "Đường dẫn thành viên không an toàn (zip-slip)."
    phan = [p for p in chuan.split("/") if p]
    if any(p == ".." for p in phan):
        return None, "Đường dẫn thành viên không an toàn (zip-slip)."
    if not phan:
        return None, "Thành viên không hợp lệ."
    ten_co_so = PurePosixPath(chuan).name
    if not MAU_BAO_CAO.fullmatch(ten_co_so):
        return None, "Không khớp tên DAILY_REPORT_YYYYMMDD.md."
    try:
        date.fromisoformat(MAU_BAO_CAO.fullmatch(ten_co_so)[1])
    except ValueError:
        return None, "Ngày trong tên tệp không hợp lệ."
    return ten_co_so, ""


def _chuyen_ban_cu(dich: Path, thu_muc_cu: Path, kiem_duong_dan=None) -> Path:
    thu_muc_cu_at = _chuan_duong_dan(thu_muc_cu, kiem_duong_dan)
    thu_muc_cu_at.mkdir(parents=True, exist_ok=True)
    dau_gio = datetime.now().strftime("%Y%m%d_%H%M%S")
    thu_tu = 0
    while True:
        hau_to = "" if thu_tu == 0 else f"_{thu_tu}"
        ten_luu = f"{dich.name}.{dau_gio}{hau_to}"
        ban_cu = _chuan_duong_dan(thu_muc_cu_at / ten_luu, kiem_duong_dan)
        if not ban_cu.exists():
            dich.replace(ban_cu)
            return ban_cu
        thu_tu += 1


def tai_len_bao_cao(
    ten_tep: str,
    noi_dung_byte: bytes,
    thu_muc_luu: Path,
    *,
    thu_muc_hien_co: list[Path] | None = None,
    toi_da_byte: int = TOI_DA_TEP_BAO_CAO,
    toi_da_tv_zip: int = TOI_DA_THANH_VIEN_ZIP,
    toi_da_giai_nen_tv: int = TOI_DA_GIAI_NEN_THANH_VIEN,
    toi_da_giai_nen_tong: int = TOI_DA_GIAI_NEN_TONG,
    kiem_duong_dan=None,
) -> dict:
    """Nhận tệp .md hoặc .zip, kiểm định dạng, chống zip-slip/zip-bomb và lưu an toàn."""
    if not isinstance(ten_tep, str) or not ten_tep.strip():
        raise LoiNhatKy("Tên tệp tải lên không hợp lệ.")
    if ten_tep != PureWindowsPath(ten_tep).name or _co_ky_tu_dieu_khien(ten_tep):
        raise LoiNhatKy("Tên tệp tải lên không hợp lệ.")
    if not isinstance(noi_dung_byte, (bytes, bytearray)):
        raise LoiNhatKy("Dữ liệu tệp tải lên không hợp lệ.")
    if len(noi_dung_byte) > toi_da_byte:
        raise LoiNhatKy("Tệp tải lên vượt quá 30 MB.")

    duoi = Path(ten_tep).suffix.lower()
    if duoi not in (".md", ".zip"):
        raise LoiNhatKy("Chỉ hỗ trợ tải lên tệp DAILY_REPORT_YYYYMMDD.md hoặc .zip.")

    ung_vien: list[tuple[str, bytes]] = []
    bo_qua: list[dict] = []

    if duoi == ".md":
        if not MAU_BAO_CAO.fullmatch(ten_tep):
            raise LoiNhatKy("Tên tệp báo cáo phải theo mẫu DAILY_REPORT_YYYYMMDD.md.")
        ung_vien.append((ten_tep, bytes(noi_dung_byte)))
    else:
        try:
            with ZipFile(io.BytesIO(noi_dung_byte)) as goi:
                ds_info = goi.infolist()
                if len(ds_info) > toi_da_tv_zip:
                    raise LoiNhatKy(
                        f"Tệp ZIP vượt quá {toi_da_tv_zip} thành viên cho phép."
                    )
                tong_giai_nen = 0
                for info in ds_info:
                    if info.is_dir():
                        continue
                    ten_co_so, ly_do = _kiem_zip_an_toan_va_lay_ten(info.filename)
                    if ten_co_so is None:
                        ten_hien = PurePosixPath(info.filename.replace("\\", "/")).name or info.filename
                        bo_qua.append({"ten": ten_hien, "ly_do": ly_do})
                        continue
                    if info.file_size > toi_da_giai_nen_tv:
                        raise LoiNhatKy(
                            "Thành viên trong tệp ZIP vượt quá 30 MB sau giải nén."
                        )
                    buf = bytearray()
                    with goi.open(info, "r") as stream:
                        while True:
                            doan = stream.read(KICH_THUOC_DOAN)
                            if not doan:
                                break
                            buf.extend(doan)
                            tong_giai_nen += len(doan)
                            if len(buf) > toi_da_giai_nen_tv:
                                raise LoiNhatKy(
                                    "Thành viên trong tệp ZIP vượt quá 30 MB sau giải nén."
                                )
                            if tong_giai_nen > toi_da_giai_nen_tong:
                                raise LoiNhatKy(
                                    "Tổng dung lượng giải nén tệp ZIP vượt quá 60 MB."
                                )
                    ung_vien.append((ten_co_so, bytes(buf)))
        except (BadZipFile, RuntimeError, OSError, EOFError, zlib.error) as exc:
            raise LoiNhatKy("Tệp ZIP không hợp lệ, bị hỏng hoặc có mật khẩu.") from exc

    # Lấy tập khoá tin hiện có trước khi lưu để tính chính xác số tin mới
    ds_hien_co = list(thu_muc_hien_co) if thu_muc_hien_co else [thu_muc_luu]
    try:
        _, _, da_co_truoc, _, _ = _doc_cac_tep_zalo(
            ds_hien_co, toi_da_byte=toi_da_byte, kiem_duong_dan=kiem_duong_dan
        )
    except LoiNhatKy:
        da_co_truoc = set()

    goc_luu = _chuan_duong_dan(Path(thu_muc_luu), kiem_duong_dan)
    goc_luu.mkdir(parents=True, exist_ok=True)
    thu_muc_cu = goc_luu / "_cu"

    tep_nhan: list[str] = []
    khoa_moi: set[tuple] = set()

    for ten_co_so, data in ung_vien:
        hop_le, ly_do, ds_khoa = _kiem_dinh_dang_bao_cao(ten_co_so, data)
        if not hop_le:
            bo_qua.append({"ten": ten_co_so, "ly_do": ly_do})
            continue
        dich = _chuan_duong_dan(goc_luu / ten_co_so, kiem_duong_dan)
        if dich.exists():
            _chuyen_ban_cu(dich, thu_muc_cu, kiem_duong_dan=kiem_duong_dan)
        tam = dich.with_name(f"{dich.name}.{secrets.token_hex(8)}.tmp")
        try:
            with tam.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            tam.replace(_chuan_duong_dan(dich, kiem_duong_dan))
        finally:
            tam.unlink(missing_ok=True)
        tep_nhan.append(ten_co_so)
        for k in ds_khoa:
            if k not in da_co_truoc:
                khoa_moi.add(k)

    return {
        "so_tep_nhan": len(tep_nhan),
        "so_bo_qua": len(bo_qua),
        "bo_qua": bo_qua,
        "so_tin_moi": len(khoa_moi),
        "tep_nhan": tep_nhan,
    }


def _kiem_du_lieu_ghi_tay(
    du_lieu: dict,
    cong_truong_ids: set[str],
    *,
    hom_nay: date | None = None,
) -> dict:
    if not isinstance(du_lieu, dict):
        raise LoiNhatKy("Dữ liệu ghi tay phải là một đối tượng JSON.")

    ngay_tho = du_lieu.get("ngay")
    if not isinstance(ngay_tho, str) or not MAU_NGAY_ISO.fullmatch(ngay_tho.strip()):
        raise LoiNhatKy("Ngày ghi tay phải theo định dạng YYYY-MM-DD.")
    ngay_str = ngay_tho.strip()
    try:
        ngay_obj = date.fromisoformat(ngay_str)
    except ValueError as exc:
        raise LoiNhatKy("Ngày ghi tay không hợp lệ.") from exc
    moc = hom_nay or date.today()
    if ngay_obj > moc + timedelta(days=1):
        raise LoiNhatKy("Ngày ghi tay không được quá 1 ngày ở tương lai.")

    gio_tho = du_lieu.get("gio")
    if not isinstance(gio_tho, str) or not MAU_GIO.fullmatch(gio_tho.strip()):
        raise LoiNhatKy("Giờ ghi tay phải theo định dạng HH:MM.")
    gio = zalo_nhat_ky._chuan_hoa_gio(gio_tho.strip())
    if gio is None:
        raise LoiNhatKy("Giờ ghi tay không hợp lệ (00:00–23:59).")

    ct = du_lieu.get("cong_truong", ID_CHUA_PHAN)
    if ct is None or ct == "":
        ct = ID_CHUA_PHAN
    if not isinstance(ct, str) or (ct != ID_CHUA_PHAN and ct not in cong_truong_ids):
        raise LoiNhatKy("Công trường được chọn không tồn tại.")

    noi_dung_tho = du_lieu.get("noi_dung")
    if not isinstance(noi_dung_tho, str):
        raise LoiNhatKy("Nội dung ghi tay phải là chuỗi ký tự.")
    noi_dung = _bo_ky_tu_dieu_khien(noi_dung_tho)
    if not 1 <= len(noi_dung) <= TOI_DA_NOI_DUNG_TAY:
        raise LoiNhatKy(
            f"Nội dung ghi tay phải từ 1 đến {TOI_DA_NOI_DUNG_TAY} ký tự."
        )

    nhom_viec_tho = du_lieu.get("nhom_viec", "")
    if nhom_viec_tho is None or nhom_viec_tho == "":
        nhom_viec = zalo_nhat_ky.gan_nhan(noi_dung)
    elif isinstance(nhom_viec_tho, str) and nhom_viec_tho in NHOM_ZALO:
        nhom_viec = nhom_viec_tho
    else:
        raise LoiNhatKy("Nhóm công việc không hợp lệ.")

    return {
        "ngay": ngay_str,
        "gio": gio,
        "cong_truong": ct,
        "nhom_viec": nhom_viec,
        "noi_dung": noi_dung,
    }


def _tep_ghi_tay_ngay(thu_muc_ghi_tay: Path, ngay_str: str) -> Path:
    return thu_muc_ghi_tay / f"ghi_tay_{ngay_str.replace('-', '')}.json"


def _doc_tep_ghi_tay(tep: Path, ngay_str: str) -> dict:
    if not tep.is_file():
        return {"ngay": ngay_str, "muc": []}
    du_lieu = json.loads(tep.read_text(encoding="utf-8"))
    if not isinstance(du_lieu, dict) or not isinstance(du_lieu.get("muc"), list):
        return {"ngay": ngay_str, "muc": []}
    return du_lieu


def _dinh_dang_muc_tay_ra(muc: dict) -> dict:
    nhom_viec = muc.get("nhom_viec", "khac")
    if nhom_viec not in NHOM_ZALO:
        nhom_viec = "khac"
    return {
        "id": muc["id"],
        "ngay": muc["ngay"],
        "gio": muc["gio"],
        "cong_truong": muc.get("cong_truong", ID_CHUA_PHAN),
        "nhom_viec": nhom_viec,
        "nhom": NHOM_ZALO[nhom_viec],
        "noi_dung": muc["noi_dung"],
        "nguon": "tay",
    }


def tao_ghi_tay(
    thu_muc_ghi_tay: Path,
    du_lieu: dict,
    cong_truong_ids: set[str],
    *,
    hom_nay: date | None = None,
    kiem_duong_dan=None,
) -> dict:
    """Tạo mới một mục nhật ký ghi tay và lưu nguyên tử theo ngày."""
    chuan = _kiem_du_lieu_ghi_tay(du_lieu, cong_truong_ids, hom_nay=hom_nay)
    goc = _chuan_duong_dan(Path(thu_muc_ghi_tay), kiem_duong_dan)
    goc.mkdir(parents=True, exist_ok=True)
    tep = _chuan_duong_dan(_tep_ghi_tay_ngay(goc, chuan["ngay"]), kiem_duong_dan)
    goi = _doc_tep_ghi_tay(tep, chuan["ngay"])
    da_co = {m.get("id", "") for m in goi["muc"] if isinstance(m, dict)}
    muc_moi = {
        "id": _sinh_id("gt", da_co),
        **chuan,
        "tao_luc": datetime.now().isoformat(timespec="seconds"),
        "da_xoa": False,
    }
    goi["muc"].append(muc_moi)
    _ghi_json_nguyen_tu(tep, goi, kiem_duong_dan=kiem_duong_dan)
    return _dinh_dang_muc_tay_ra(muc_moi)


def _tim_muc_ghi_tay(goc: Path, ma_id: str, kiem_duong_dan=None) -> tuple[Path, dict, int] | None:
    if not goc.is_dir():
        return None
    for tep in sorted(goc.glob("ghi_tay_*.json")):
        if not MAU_TEP_GHI_TAY.fullmatch(tep.name):
            continue
        try:
            tep_at = _chuan_duong_dan(tep, kiem_duong_dan)
            goi = json.loads(tep_at.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        muc_ds = goi.get("muc") if isinstance(goi, dict) else None
        if not isinstance(muc_ds, list):
            continue
        for chi_so, muc in enumerate(muc_ds):
            if isinstance(muc, dict) and muc.get("id") == ma_id and not muc.get("da_xoa"):
                return tep_at, goi, chi_so
    return None


def sua_ghi_tay(
    thu_muc_ghi_tay: Path,
    du_lieu: dict,
    cong_truong_ids: set[str],
    *,
    hom_nay: date | None = None,
    kiem_duong_dan=None,
) -> dict:
    """Cập nhật một mục ghi tay theo id (chuyển tệp nếu đổi ngày)."""
    if not isinstance(du_lieu, dict):
        raise LoiNhatKy("Dữ liệu cập nhật ghi tay không hợp lệ.")
    ma_id = du_lieu.get("id")
    if not isinstance(ma_id, str) or not ma_id.strip():
        raise LoiNhatKy("Thiếu mã mục ghi tay cần sửa.")
    goc = _chuan_duong_dan(Path(thu_muc_ghi_tay), kiem_duong_dan)
    tim = _tim_muc_ghi_tay(goc, ma_id.strip(), kiem_duong_dan=kiem_duong_dan)
    if tim is None:
        raise LoiNhatKy("Không tìm thấy mục ghi tay.")
    tep_cu, goi_cu, chi_so = tim
    muc_cu = goi_cu["muc"][chi_so]

    hop_nhat = {
        "ngay": du_lieu.get("ngay", muc_cu["ngay"]),
        "gio": du_lieu.get("gio", muc_cu["gio"]),
        "cong_truong": du_lieu.get("cong_truong", muc_cu.get("cong_truong", ID_CHUA_PHAN)),
        "nhom_viec": du_lieu.get("nhom_viec", muc_cu.get("nhom_viec", "")),
        "noi_dung": du_lieu.get("noi_dung", muc_cu["noi_dung"]),
    }
    chuan = _kiem_du_lieu_ghi_tay(hop_nhat, cong_truong_ids, hom_nay=hom_nay)
    muc_moi = {
        **muc_cu,
        **chuan,
        "cap_nhat_luc": datetime.now().isoformat(timespec="seconds"),
        "da_xoa": False,
    }

    if chuan["ngay"] == muc_cu["ngay"]:
        goi_cu["muc"][chi_so] = muc_moi
        _ghi_json_nguyen_tu(tep_cu, goi_cu, kiem_duong_dan=kiem_duong_dan)
    else:
        tep_moi = _chuan_duong_dan(
            _tep_ghi_tay_ngay(goc, chuan["ngay"]), kiem_duong_dan
        )
        goi_moi = _doc_tep_ghi_tay(tep_moi, chuan["ngay"])
        goi_moi["muc"].append(muc_moi)
        _ghi_json_nguyen_tu(tep_moi, goi_moi, kiem_duong_dan=kiem_duong_dan)
        goi_cu["muc"].pop(chi_so)
        _ghi_json_nguyen_tu(tep_cu, goi_cu, kiem_duong_dan=kiem_duong_dan)

    return _dinh_dang_muc_tay_ra(muc_moi)


def xoa_ghi_tay(
    thu_muc_ghi_tay: Path,
    ma_id: str,
    *,
    kiem_duong_dan=None,
) -> dict:
    """Xoá mềm một mục ghi tay (đánh dấu da_xoa=True, không xoá hẳn dữ liệu)."""
    if not isinstance(ma_id, str) or not ma_id.strip():
        raise LoiNhatKy("Thiếu mã mục ghi tay cần xoá.")
    goc = _chuan_duong_dan(Path(thu_muc_ghi_tay), kiem_duong_dan)
    tim = _tim_muc_ghi_tay(goc, ma_id.strip(), kiem_duong_dan=kiem_duong_dan)
    if tim is None:
        raise LoiNhatKy("Không tìm thấy mục ghi tay.")
    tep, goi, chi_so = tim
    goi["muc"][chi_so]["da_xoa"] = True
    goi["muc"][chi_so]["xoa_luc"] = datetime.now().isoformat(timespec="seconds")
    _ghi_json_nguyen_tu(tep, goi, kiem_duong_dan=kiem_duong_dan)
    return {"id": ma_id.strip(), "da_xoa": True}


def liet_ke_ghi_tay(
    thu_muc_ghi_tay: Path | None,
    *,
    ngay: str | None = None,
    cong_truong_ids: set[str] | None = None,
    ct_loc: list[str] | None = None,
    kiem_duong_dan=None,
) -> list[dict]:
    """Liệt kê các mục ghi tay chưa bị xoá, có thể lọc theo ngày và công trường."""
    if ngay is not None:
        if not isinstance(ngay, str) or not MAU_NGAY_ISO.fullmatch(ngay):
            raise LoiNhatKy("Ngày lọc không hợp lệ (cần YYYY-MM-DD).")
        try:
            date.fromisoformat(ngay)
        except ValueError as exc:
            raise LoiNhatKy("Ngày lọc không hợp lệ (cần YYYY-MM-DD).") from exc

    tat_ca = _doc_tat_ca_ghi_tay(thu_muc_ghi_tay, kiem_duong_dan=kiem_duong_dan)
    hop_le = cong_truong_ids if cong_truong_ids is not None else set()

    tap_loc = None
    if ct_loc is not None:
        tap_loc = {ma for ma in ct_loc if ma in hop_le or ma == ID_CHUA_PHAN}

    ket_qua: list[dict] = []
    for muc in tat_ca:
        if ngay is not None and muc["ngay"] != ngay:
            continue
        ct_id = muc["cong_truong"]
        if hop_le and ct_id not in hop_le:
            ct_id = ID_CHUA_PHAN
        muc["cong_truong"] = ct_id
        if tap_loc is not None and ct_id not in tap_loc:
            continue
        ket_qua.append(muc)

    ket_qua.sort(key=lambda m: (m["ngay"], m["gio"]), reverse=True)
    return ket_qua


def _luc_cap_nhat(thu_muc_nguon: list[Path], thu_muc_ghi_tay: Path | None, kiem_duong_dan=None) -> str:
    """Giờ sửa mới nhất của tệp báo cáo (đồng bộ/tải lên) hoặc tệp ghi tay; "" nếu chưa có."""
    nguon = [(goc, "DAILY_REPORT_*.md", MAU_BAO_CAO) for goc in thu_muc_nguon]
    nguon.append((thu_muc_ghi_tay, "ghi_tay_*.json", MAU_TEP_GHI_TAY))
    moc: list[float] = []
    for goc, mau_tim, mau_ten in nguon:
        if goc is None:
            continue
        try:
            for tep in _chuan_duong_dan(Path(goc), kiem_duong_dan).glob(mau_tim):
                if mau_ten.fullmatch(tep.name):
                    moc.append(_chuan_duong_dan(tep, kiem_duong_dan).stat().st_mtime)
        except Exception:
            continue
    return datetime.fromtimestamp(max(moc)).isoformat(timespec="seconds") if moc else ""


def trang_thai_zalo_sync(
    thu_muc_nguon: list[Path],
    *,
    thu_muc_cau_hinh: str = "",
    thu_muc_ton_tai: bool = False,
    thu_muc_ghi_tay: Path | None = None,
    goi_y_thu_muc: str = "",
    toi_da_byte: int = TOI_DA_TEP_BAO_CAO,
    kiem_duong_dan=None,
    hom_nay: date | None = None,
) -> dict:
    """Tổng hợp trạng thái nguồn báo cáo Zalo Sync (không tự đọc thư mục gợi ý)."""
    tin_zalo, nhom_map, _, so_tep, _ = _doc_cac_tep_zalo(
        thu_muc_nguon, toi_da_byte=toi_da_byte, kiem_duong_dan=kiem_duong_dan
    )
    tin_tay = _doc_tat_ca_ghi_tay(thu_muc_ghi_tay, kiem_duong_dan=kiem_duong_dan)

    ngay_hop_le: list[str] = []
    for tin in (*tin_zalo, *tin_tay):
        n = tin.get("ngay", "")
        if MAU_NGAY_ISO.fullmatch(n):
            ngay_hop_le.append(n)

    ngay_moi_nhat = max(ngay_hop_le) if ngay_hop_le else ""
    so_ngay_cach = None
    if ngay_moi_nhat:
        try:
            moc = hom_nay or date.today()
            so_ngay_cach = (moc - date.fromisoformat(ngay_moi_nhat)).days
        except ValueError:
            so_ngay_cach = None

    return {
        "so_tep": so_tep,
        "so_tin": len(tin_zalo),
        "so_tin_ghi_tay": len(tin_tay),
        "so_nhom": len(nhom_map),
        "ngay_moi_nhat": ngay_moi_nhat,
        "so_ngay_cach_hom_nay": so_ngay_cach,
        "cap_nhat_luc": _luc_cap_nhat(thu_muc_nguon, thu_muc_ghi_tay, kiem_duong_dan),
        "thu_muc_dang_dung": thu_muc_cau_hinh,
        "thu_muc_ton_tai": bool(thu_muc_ton_tai),
        "goi_y_thu_muc": goi_y_thu_muc,
    }


NHAN_NHOM_VIEC: tuple[tuple[str, str], ...] = (
    ("concrete", "Đổ BT"),
    ("accept", "Nghiệm thu"),
    ("material", "Vật tư"),
    ("safety", "An toàn"),
    ("other", "Khác"),
)
_MA_NHOM_HOP_LE = frozenset(ma for ma, _ in NHAN_NHOM_VIEC)
TOI_DA_HANG_TONG_HOP = 5000


def kiem_tra_ngay_loc(ngay: str | None) -> str | None:
    """Kiểm tra định dạng YYYY-MM-DD hợp lệ cho tham số ngày lọc (hoặc None)."""
    if ngay is None or ngay == "":
        return None
    if not isinstance(ngay, str):
        raise LoiNhatKy("Ngày lọc không hợp lệ (cần YYYY-MM-DD).")
    sach = ngay.strip()
    if not sach:
        return None
    if not MAU_NGAY_ISO.fullmatch(sach):
        raise LoiNhatKy("Ngày lọc không hợp lệ (cần YYYY-MM-DD).")
    try:
        date.fromisoformat(sach)
    except ValueError as exc:
        raise LoiNhatKy("Ngày lọc không hợp lệ (cần YYYY-MM-DD).") from exc
    return sach


def chon_tap_hang_tong_hop(
    nhat_ky: list[dict],
    cong_truong: list[dict] | None = None,
    *,
    ct_loc: list[str] | None = None,
) -> list[tuple[str, str]]:
    """Quy tắc duy nhất tính tập hàng cho Bảng tổng hợp (khớp JS/PDF/Excel):
    - Các công trường thường (id != ID_CHUA_PHAN) theo bộ lọc ct_loc (hoặc đang bật khi ct_loc is None).
    - Hàng 'Chưa phân công trường' xuất hiện KHI VÀ CHỈ KHI có ít nhất 1 mục thuộc ID này
      (hoặc không thuộc công trường thường nào) trong tập dữ liệu đang xét sau lọc ct_loc.
    """
    ds_ct = [c for c in (cong_truong or []) if isinstance(c, dict) and isinstance(c.get("id"), str)]
    tap_loc = set(ct_loc) if ct_loc is not None else None

    tap_hang: list[tuple[str, str]] = []
    id_thuong: set[str] = set()
    for ct in ds_ct:
        ma_id = ct["id"]
        if ma_id == ID_CHUA_PHAN or ma_id in id_thuong:
            continue
        if tap_loc is not None:
            if ma_id not in tap_loc:
                continue
        elif ct.get("bat", True) is False:
            continue
        id_thuong.add(ma_id)
        tap_hang.append((ma_id, str(ct.get("ten") or ma_id)))

    co_chua_phan = False
    for muc in nhat_ky or []:
        if not isinstance(muc, dict):
            continue
        ma_ct = muc.get("cong_truong") or ID_CHUA_PHAN
        if tap_loc is not None and ma_ct not in tap_loc:
            continue
        if ma_ct == ID_CHUA_PHAN or ma_ct not in id_thuong:
            co_chua_phan = True
            break

    if co_chua_phan:
        tap_hang.append((ID_CHUA_PHAN, TEN_CHUA_PHAN))
    return tap_hang


def dung_ma_tran_tong_hop(
    nhat_ky: list[dict],
    cong_truong: list[dict] | None = None,
    *,
    ct_loc: list[str] | None = None,
    ngay_loc: str | None = None,
) -> dict:
    """Dựng ma trận Công trường × Nhóm việc kèm tổng từng hàng, từng cột và tổng cộng."""
    ngay_sach = kiem_tra_ngay_loc(ngay_loc)
    muc_hop_le = [
        muc
        for muc in (nhat_ky or [])
        if isinstance(muc, dict) and (ngay_sach is None or muc.get("ngay") == ngay_sach)
    ]
    tap_loc = set(ct_loc) if ct_loc is not None else None
    tap_hang = chon_tap_hang_tong_hop(muc_hop_le, cong_truong, ct_loc=ct_loc)

    hang_theo_id: dict[str, dict] = {}
    thu_tu_hang: list[str] = []
    for ma_id, ten in tap_hang:
        hang_theo_id[ma_id] = {
            "id": ma_id,
            "ten": ten,
            "dem": {ma: 0 for ma, _ in NHAN_NHOM_VIEC},
            "tong": 0,
        }
        thu_tu_hang.append(ma_id)

    tong_cot = {ma: 0 for ma, _ in NHAN_NHOM_VIEC}
    tong_cong = 0

    for muc in muc_hop_le:
        ma_ct = muc.get("cong_truong") or ID_CHUA_PHAN
        if tap_loc is not None and ma_ct not in tap_loc:
            continue
        if ma_ct not in hang_theo_id:
            if ID_CHUA_PHAN in hang_theo_id:
                ma_ct = ID_CHUA_PHAN
            else:
                continue
        nhom = muc.get("nhom")
        if nhom not in _MA_NHOM_HOP_LE:
            nhom = "other"
        hang_theo_id[ma_ct]["dem"][nhom] += 1
        hang_theo_id[ma_ct]["tong"] += 1
        tong_cot[nhom] += 1
        tong_cong += 1

    return {
        "cot": [{"ma": ma, "ten": ten} for ma, ten in NHAN_NHOM_VIEC],
        "hang": [hang_theo_id[ma_id] for ma_id in thu_tu_hang],
        "tong_cot": tong_cot,
        "tong_cong": tong_cong,
    }


def chuan_hoa_ma_tran_tong_hop(ma_tran: dict) -> dict:
    """Kiểm tra và chuẩn hoá ma trận Bảng tổng hợp gửi từ giao diện để dựng workbook."""
    if not isinstance(ma_tran, dict):
        raise LoiNhatKy("Dữ liệu ma trận bảng tổng hợp không hợp lệ.")
    ds_hang_tho = ma_tran.get("hang") if "hang" in ma_tran else ma_tran.get("rows")
    if not isinstance(ds_hang_tho, list) or len(ds_hang_tho) > TOI_DA_HANG_TONG_HOP:
        raise LoiNhatKy("Danh sách hàng trong ma trận bảng tổng hợp không hợp lệ.")

    ds_hang: list[dict] = []
    tong_cot = {ma: 0 for ma, _ in NHAN_NHOM_VIEC}
    tong_cong = 0

    for hang_tho in ds_hang_tho:
        if not isinstance(hang_tho, dict):
            raise LoiNhatKy("Hàng trong ma trận bảng tổng hợp không hợp lệ.")
        ten = hang_tho.get("ten")
        if not isinstance(ten, str) or not ten.strip() or _co_ky_tu_dieu_khien(ten):
            raise LoiNhatKy("Tên công trường trong ma trận bảng tổng hợp không hợp lệ.")
        dem_tho = hang_tho.get("dem") if "dem" in hang_tho else hang_tho.get("counts")
        if not isinstance(dem_tho, dict):
            raise LoiNhatKy("Số đếm theo nhóm việc trong ma trận bảng tổng hợp không hợp lệ.")

        dem: dict[str, int] = {}
        tong_hang = 0
        for ma, _ in NHAN_NHOM_VIEC:
            gia_tri = dem_tho.get(ma, 0)
            if isinstance(gia_tri, bool) or not isinstance(gia_tri, int) or gia_tri < 0:
                raise LoiNhatKy("Giá trị đếm trong bảng tổng hợp phải là số nguyên không âm.")
            dem[ma] = gia_tri
            tong_hang += gia_tri
            tong_cot[ma] += gia_tri
            tong_cong += gia_tri

        ma_id = hang_tho.get("id")
        ds_hang.append(
            {
                "id": ma_id if isinstance(ma_id, str) else "",
                "ten": ten,
                "dem": dem,
                "tong": tong_hang,
            }
        )

    return {
        "cot": [{"ma": ma, "ten": ten} for ma, ten in NHAN_NHOM_VIEC],
        "hang": ds_hang,
        "tong_cot": tong_cot,
        "tong_cong": tong_cong,
    }


def xuat_excel_tong_hop(ma_tran: dict, *, ngay: str | None = None) -> bytes:
    """Dựng tệp Excel (.xlsx) mới cho Bảng tổng hợp Công trường × Nhóm việc."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    wb.properties.creator = ""
    wb.properties.lastModifiedBy = None
    wb.properties.title = ""

    ws = wb.active
    ws.title = "Bảng tổng hợp"

    cot = ma_tran["cot"]
    hang_ds = ma_tran["hang"]
    tong_cot = ma_tran["tong_cot"]
    tong_cong = ma_tran["tong_cong"]

    ws.append(["Ngày", ngay or "Tất cả các ngày"])
    ws["A1"].data_type = "s"
    ws["B1"].data_type = "s"
    ws["A1"].font = Font(bold=True)

    tieu_de = ["Công trường", *[c["ten"] for c in cot], "Tổng"]
    ws.append(tieu_de)
    header_fill = PatternFill("solid", fgColor="23405B")
    header_font = Font(bold=True, color="FFFFFF")
    for chi_so, o in enumerate(ws[2]):
        o.data_type = "s"
        o.font = header_font
        o.fill = header_fill
        o.alignment = Alignment(horizontal="left" if chi_so == 0 else "right", vertical="center")

    for hang in hang_ds:
        gia_tri = [hang["ten"], *[int(hang["dem"][c["ma"]]) for c in cot], int(hang["tong"])]
        ws.append(gia_tri)
        dong_moi = ws[ws.max_row]
        dong_moi[0].data_type = "s"
        dong_moi[0].alignment = Alignment(horizontal="left", vertical="center")
        for o in dong_moi[1:]:
            o.number_format = "0"
            o.alignment = Alignment(horizontal="right", vertical="center")

    dong_tong_gia_tri = ["Tổng", *[int(tong_cot[c["ma"]]) for c in cot], int(tong_cong)]
    ws.append(dong_tong_gia_tri)
    total_fill = PatternFill("solid", fgColor="E8F0FE")
    total_font = Font(bold=True)
    dong_tong = ws[ws.max_row]
    dong_tong[0].data_type = "s"
    dong_tong[0].font = total_font
    dong_tong[0].fill = total_fill
    dong_tong[0].alignment = Alignment(horizontal="left", vertical="center")
    for o in dong_tong[1:]:
        o.font = total_font
        o.fill = total_fill
        o.number_format = "0"
        o.alignment = Alignment(horizontal="right", vertical="center")

    ws.freeze_panes = "A3"
    ws.column_dimensions["A"].width = 32
    for idx in range(1, len(tieu_de)):
        ws.column_dimensions[ws.cell(row=2, column=idx + 1).column_letter].width = 14

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()
