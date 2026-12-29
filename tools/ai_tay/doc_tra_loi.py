"""Đọc, tách JSON an toàn và kiểm tra mã phiên từ câu trả lời dán về."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
import unicodedata
from typing import Any, List, Optional, Tuple

from .soan_goi import TEN_TRUONG_MA_PHIEN_MAC_DINH

GIOI_HAN_BYTE_MAC_DINH: int = 1 * 1024 * 1024  # 1 MiB

TRANG_THAI_KHOP: str = "khop"
TRANG_THAI_PHIEN_KHAC: str = "phien_khac"
TRANG_THAI_KHONG_CO_MA: str = "khong_co_ma"

_MAU_KHOI_MA = re.compile(
    r"```[ \t]*([A-Za-z0-9_-]*)[ \t]*(?:\r?\n|[ \t]+)(.*?)```",
    re.DOTALL,
)


class LoiDocTraLoi(ValueError):
    """Lỗi khi câu trả lời dán về không hợp lệ hoặc không thể tách JSON an toàn."""

    def __init__(self, ma_loi: str, ly_do: str) -> None:
        super().__init__(ly_do)
        self.ma_loi = ma_loi
        self.ly_do = ly_do


@dataclass(frozen=True)
class KetQuaDocTraLoi:
    """Kết quả đọc và kiểm tra mã phiên của câu trả lời dán về."""

    hop_le: bool
    du_lieu: Optional[Any]
    trang_thai_ma_phien: Optional[str]
    ma_phien_nhan_duoc: Optional[str]
    can_xac_nhan: bool
    ly_do: str = ""
    ma_loi: str = ""

    @property
    def json_sach(self) -> Optional[str]:
        """Chuỗi JSON đã bỏ trường ma_phien (None nếu kết quả không hợp lệ)."""
        if not self.hop_le or self.du_lieu is None:
            return None
        return json.dumps(self.du_lieu, ensure_ascii=False)


def _tu_choi_hang_so_json(hang_so: str) -> Any:
    raise ValueError(f"Hằng số không hợp lệ theo chuẩn JSON: {hang_so}")


def _kiem_do_sau(du_lieu: Any) -> None:
    ngan_xep = [(du_lieu, 1)]
    while ngan_xep:
        muc, do_sau = ngan_xep.pop()
        if isinstance(muc, (dict, list)):
            if do_sau > 100:
                raise LoiDocTraLoi("json_hong", "JSON lồng quá sâu (hơn 100 tầng).")
            ngan_xep.extend((con, do_sau + 1) for con in (muc.values() if isinstance(muc, dict) else muc))


def _giai_ma_json_nghiem_ngat(chuoi: str) -> Any:
    try:
        du_lieu = json.loads(chuoi, parse_constant=_tu_choi_hang_so_json)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise LoiDocTraLoi("json_hong", f"JSON không hợp lệ: {exc}") from exc
    return du_lieu


def _chuan_hoa_so_sanh(du_lieu: Any) -> str:
    return json.dumps(du_lieu, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _giong_json_bi_hong(doan: str, ky_tu_mo: str) -> bool:
    sau_mo = doan[1:].lstrip()
    if ky_tu_mo == "{":
        return sau_mo.startswith('"') or sau_mo.startswith("}")
    if ky_tu_mo == "[":
        return sau_mo.startswith("{") or sau_mo.startswith('"') or sau_mo.startswith("[")
    return False


def _la_trich_dan_so_trong_van_ban(du_lieu: Any) -> bool:
    """Nhận diện các cụm trích dẫn kiểu [1], [1, 2] trong lời dẫn tự nhiên."""
    return (
        isinstance(du_lieu, list)
        and len(du_lieu) > 0
        and all(isinstance(phan_tu, int) and not isinstance(phan_tu, bool) for phan_tu in du_lieu)
    )


def _quet_json_trong_van_ban(van_ban: str, *, chi_doi_tuong: bool = False) -> List[Any]:
    sach = van_ban.strip()
    if not sach:
        return []

    decoder = json.JSONDecoder(parse_constant=_tu_choi_hang_so_json)
    ket_qua: List[Any] = []
    bat_dau = 0

    if sach[0] in ("{", "[") and (not chi_doi_tuong or sach[0] == "{"):
        try:
            obj, vi_tri_het = decoder.raw_decode(sach, 0)
        except (json.JSONDecodeError, ValueError, RecursionError) as exc:
            raise LoiDocTraLoi("json_hong", f"JSON không hợp lệ hoặc bị cắt cụt: {exc}") from exc

        du_lai = sach[vi_tri_het:].strip()
        if not du_lai:
            return [obj]
        if du_lai[0] in ("}", "]"):
            raise LoiDocTraLoi(
                "json_hong",
                "JSON không hợp lệ: có dấu ngoặc đóng thừa ở cuối.",
            )
        ket_qua.append(obj)
        bat_dau = vi_tri_het

    ky_tu_muc_tieu = ("{",) if chi_doi_tuong else ("{", "[")
    do_dai = len(sach)
    idx = bat_dau

    while idx < do_dai:
        ch = sach[idx]
        if ch in ky_tu_muc_tieu:
            try:
                obj, vi_tri_het = decoder.raw_decode(sach, idx)
            except RecursionError as exc:
                raise LoiDocTraLoi(
                    "json_hong",
                    "JSON lồng nhau quá sâu, không an toàn để đọc.",
                ) from exc
            except (json.JSONDecodeError, ValueError) as exc:
                if _giong_json_bi_hong(sach[idx:], ch):
                    raise LoiDocTraLoi(
                        "json_hong",
                        f"JSON không hợp lệ hoặc bị cắt cụt: {exc}",
                    ) from exc
                idx += 1
                continue

            sau_khoi = sach[vi_tri_het:].lstrip()
            if sau_khoi and sau_khoi[0] in ("}", "]"):
                raise LoiDocTraLoi(
                    "json_hong",
                    "JSON không hợp lệ: có dấu ngoặc đóng thừa sau khối JSON.",
                )

            ket_qua.append(obj)
            idx = vi_tri_het
            continue
        idx += 1

    if not chi_doi_tuong and any(isinstance(k, dict) for k in ket_qua):
        ket_qua = [k for k in ket_qua if not _la_trich_dan_so_trong_van_ban(k)]

    return ket_qua


def tach_json_tu_tra_loi(
    van_ban: str,
    *,
    gioi_han_byte: int = GIOI_HAN_BYTE_MAC_DINH,
) -> Any:
    """Tách duy nhất một khối JSON hợp lệ từ câu trả lời dán về (không bao giờ eval)."""
    if not isinstance(gioi_han_byte, int) or isinstance(gioi_han_byte, bool) or gioi_han_byte <= 0:
        raise ValueError("gioi_han_byte phải là số nguyên dương.")

    if not isinstance(van_ban, str):
        raise LoiDocTraLoi("rong", "Câu trả lời phải là chuỗi văn bản.")

    if len(van_ban) > gioi_han_byte:
        raise LoiDocTraLoi(
            "qua_lon",
            f"Câu trả lời quá lớn (vượt giới hạn {gioi_han_byte} byte).",
        )

    so_byte = len(van_ban.encode("utf-8"))
    if so_byte > gioi_han_byte:
        raise LoiDocTraLoi(
            "qua_lon",
            f"Câu trả lời quá lớn ({so_byte} byte, vượt giới hạn {gioi_han_byte} byte).",
        )

    noi_dung = van_ban.lstrip("\ufeff").strip()
    if not noi_dung:
        raise LoiDocTraLoi("rong", "Câu trả lời rỗng, không có dữ liệu JSON.")

    cac_khoi_json: List[Any] = []
    cac_khop_fence = list(_MAU_KHOI_MA.finditer(noi_dung))

    if cac_khop_fence:
        co_khoi_fence_json = False
        for khop in cac_khop_fence:
            nhan = khop.group(1).strip().lower()
            ruot = khop.group(2).strip()
            if nhan == "json":
                co_khoi_fence_json = True
                if not ruot:
                    raise LoiDocTraLoi("json_hong", "Khối ```json bị rỗng.")
                cac_khoi_json.append(_giai_ma_json_nghiem_ngat(ruot))
            elif nhan == "" and ruot and ruot[0] in ("{", "["):
                co_khoi_fence_json = True
                cac_khoi_json.append(_giai_ma_json_nghiem_ngat(ruot))

        van_ban_ngoai = _MAU_KHOI_MA.sub("\n", noi_dung)
        if co_khoi_fence_json:
            cac_khoi_json.extend(_quet_json_trong_van_ban(van_ban_ngoai, chi_doi_tuong=True))
        else:
            cac_khoi_json.extend(_quet_json_trong_van_ban(van_ban_ngoai, chi_doi_tuong=False))
    else:
        cac_khoi_json.extend(_quet_json_trong_van_ban(noi_dung, chi_doi_tuong=False))

    if not cac_khoi_json:
        raise LoiDocTraLoi(
            "khong_co_json",
            "Không tìm thấy khối JSON hợp lệ nào trong câu trả lời.",
        )

    for khoi in cac_khoi_json:
        _kiem_do_sau(khoi)

    duy_nhat: List[Any] = []
    da_thay = set()
    for khoi in cac_khoi_json:
        chuoi_chuan = _chuan_hoa_so_sanh(khoi)
        if chuoi_chuan not in da_thay:
            da_thay.add(chuoi_chuan)
            duy_nhat.append(khoi)

    if len(duy_nhat) > 1:
        raise LoiDocTraLoi(
            "nhieu_khoi_json",
            f"Phát hiện {len(duy_nhat)} khối JSON khác nhau trong câu trả lời. "
            "Từ chối để tránh nhận nhầm dữ liệu.",
        )

    return duy_nhat[0]


def kiem_tra_ma_phien(
    du_lieu: Any,
    ma_phien_ky_vong: str,
    *,
    ten_truong_ma_phien: str = TEN_TRUONG_MA_PHIEN_MAC_DINH,
    van_ban: str = "",
) -> Tuple[str, Optional[str]]:
    """Phân loại mã phiên trong JSON (và văn bản thô): 'khop', 'phien_khac' hoặc 'khong_co_ma'."""
    if not isinstance(ma_phien_ky_vong, str) or not ma_phien_ky_vong.strip():
        raise ValueError("ma_phien_ky_vong phải là chuỗi không rỗng.")
    if not isinstance(ten_truong_ma_phien, str) or not ten_truong_ma_phien.strip():
        raise ValueError("ten_truong_ma_phien phải là chuỗi không rỗng.")

    ky_vong = ma_phien_ky_vong.strip()
    truong = ten_truong_ma_phien.strip()

    ma_khac = _tim_ma_phien_khac(du_lieu, van_ban, ky_vong, truong)
    if ma_khac is not None:
        return TRANG_THAI_PHIEN_KHAC, ma_khac

    if not isinstance(du_lieu, dict) or truong not in du_lieu:
        return TRANG_THAI_KHONG_CO_MA, None

    gia_tri = du_lieu[truong]
    if gia_tri is None:
        return TRANG_THAI_KHONG_CO_MA, None

    if isinstance(gia_tri, str):
        ma_nhan = gia_tri.strip()
        if not ma_nhan:
            return TRANG_THAI_KHONG_CO_MA, None
        if ma_nhan == ky_vong:
            return TRANG_THAI_KHOP, ma_nhan
        return TRANG_THAI_PHIEN_KHAC, ma_nhan

    ma_chuoi = str(gia_tri).strip()
    if isinstance(gia_tri, (int, float)) and not isinstance(gia_tri, bool) and ma_chuoi == ky_vong:
        return TRANG_THAI_KHOP, ma_chuoi
    return TRANG_THAI_PHIEN_KHAC, ma_chuoi


def _chuan_hoa_khoa(chuoi: str) -> str:
    tach_dau = unicodedata.normalize("NFD", chuoi)
    return "".join(c for c in tach_dau.lower() if c.isalnum())


def _tim_ma_phien_khac(du_lieu: Any, van_ban: str, ky_vong: str, truong: str) -> Optional[str]:
    """Tìm mã của phiên khác ở mọi tầng JSON và trong văn bản thô, kể cả khi khoá viết khác."""
    khoa_chuan = _chuan_hoa_khoa(truong)
    ngan_xep = [du_lieu]
    while ngan_xep:
        muc = ngan_xep.pop()
        if isinstance(muc, list):
            ngan_xep.extend(muc)
        elif isinstance(muc, dict):
            for khoa, gia_tri in muc.items():
                ngan_xep.append(gia_tri)
                if _chuan_hoa_khoa(khoa) == khoa_chuan and type(gia_tri) in (str, int):
                    ma = str(gia_tri).strip()
                    if ma and ma != ky_vong:
                        return ma

    bo_dau = "".join(c for c in unicodedata.normalize("NFD", van_ban) if not unicodedata.combining(c))
    ten = r"[ \t_-]*".join(map(re.escape, khoa_chuan))
    mau = rf"""(?i:{ten})[ \t"'`*]*[:=]?[ \t"'`*\[]*(?:(?:la|is)[ \t"'`*]+)?([A-Za-z0-9_-]+)(?![\w-])"""
    for khop in re.finditer(mau, bo_dau):
        ma = khop.group(1)
        # Chỉ coi là mã khi cùng dạng với mã kỳ vọng, để không chặn nhầm lời dẫn.
        if (len(ma) == len(ky_vong) and ma.upper() != ky_vong.upper()
                and (ma == ma.upper() or any(c.isdigit() for c in ma))):
            return ma
    return None


def _bo_truong_ma_phien(du_lieu: Any, ten_truong_ma_phien: str) -> Any:
    if isinstance(du_lieu, dict):
        return {k: v for k, v in du_lieu.items() if k != ten_truong_ma_phien}
    return du_lieu


def doc_tra_loi(
    van_ban: str,
    ma_phien_ky_vong: str,
    *,
    nguoi_dung_da_xac_nhan: bool = False,
    gioi_han_byte: int = GIOI_HAN_BYTE_MAC_DINH,
    ten_truong_ma_phien: str = TEN_TRUONG_MA_PHIEN_MAC_DINH,
) -> KetQuaDocTraLoi:
    """Đọc câu trả lời dán về, kiểm tra mã phiên và trả về JSON đã bỏ trường ma_phien.

    Quy tắc phân loại mã phiên:
    - 'khop': nhận ngay.
    - 'phien_khac': CHẶN HẲN, không có đường cho qua kể cả khi nguoi_dung_da_xac_nhan=True.
    - 'khong_co_ma': chỉ nhận khi nguoi_dung_da_xac_nhan=True.
    """
    if not isinstance(ma_phien_ky_vong, str) or not ma_phien_ky_vong.strip():
        raise ValueError("ma_phien_ky_vong phải là chuỗi không rỗng.")
    if not isinstance(ten_truong_ma_phien, str) or not ten_truong_ma_phien.strip():
        raise ValueError("ten_truong_ma_phien phải là chuỗi không rỗng.")

    try:
        du_lieu_tho = tach_json_tu_tra_loi(van_ban, gioi_han_byte=gioi_han_byte)
    except LoiDocTraLoi as exc:
        return KetQuaDocTraLoi(
            hop_le=False,
            du_lieu=None,
            trang_thai_ma_phien=None,
            ma_phien_nhan_duoc=None,
            can_xac_nhan=False,
            ly_do=exc.ly_do,
            ma_loi=exc.ma_loi,
        )

    truong = ten_truong_ma_phien.strip()
    trang_thai, ma_nhan = kiem_tra_ma_phien(
        du_lieu_tho,
        ma_phien_ky_vong,
        ten_truong_ma_phien=truong,
        van_ban=van_ban,
    )

    if trang_thai == TRANG_THAI_PHIEN_KHAC:
        return KetQuaDocTraLoi(
            hop_le=False,
            du_lieu=None,
            trang_thai_ma_phien=TRANG_THAI_PHIEN_KHAC,
            ma_phien_nhan_duoc=ma_nhan,
            can_xac_nhan=False,
            ly_do=(
                f"Mã phiên không khớp (nhận '{ma_nhan}', kỳ vọng '{ma_phien_ky_vong.strip()}'). "
                "Có thể đã dán nhầm câu trả lời từ phiên khác — bị chặn."
            ),
            ma_loi=TRANG_THAI_PHIEN_KHAC,
        )

    if trang_thai == TRANG_THAI_KHONG_CO_MA and not nguoi_dung_da_xac_nhan:
        return KetQuaDocTraLoi(
            hop_le=False,
            du_lieu=None,
            trang_thai_ma_phien=TRANG_THAI_KHONG_CO_MA,
            ma_phien_nhan_duoc=None,
            can_xac_nhan=True,
            ly_do=(
                f"Câu trả lời không có trường '{truong}'. "
                "Cần người dùng xác nhận đúng phiên trước khi nhận."
            ),
            ma_loi=TRANG_THAI_KHONG_CO_MA,
        )

    du_lieu_sach = _bo_truong_ma_phien(du_lieu_tho, truong)
    return KetQuaDocTraLoi(
        hop_le=True,
        du_lieu=du_lieu_sach,
        trang_thai_ma_phien=trang_thai,
        ma_phien_nhan_duoc=ma_nhan,
        can_xac_nhan=False,
        ly_do="",
        ma_loi="",
    )
