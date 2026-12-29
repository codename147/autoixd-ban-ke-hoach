"""Soạn gói câu lệnh cho chế độ AI làm tay (chỉ dùng thư viện chuẩn)."""

from __future__ import annotations

from dataclasses import dataclass
import os
import secrets
from typing import Optional, Sequence, Tuple, Union

BANG_KY_TU_MA_PHIEN: str = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
DO_DAI_MA_PHIEN_MAC_DINH: int = 8
TEN_TRUONG_MA_PHIEN_MAC_DINH: str = "ma_phien"


@dataclass(frozen=True)
class TepDinhKem:
    """Thông tin một tệp người dùng cần đính kèm khi dán lên web AI."""

    duong_dan: str
    ten_tep: str
    ton_tai: bool
    kich_thuoc_byte: Optional[int] = None
    ghi_chu: str = ""


@dataclass(frozen=True)
class GoiAiTay:
    """Gói câu lệnh hoàn chỉnh để người dùng sao chép và dán lên web AI."""

    ma_phien: str
    cau_lenh_goc: str
    cau_lenh_day_du: str
    danh_sach_tep: Tuple[TepDinhKem, ...]
    ten_truong_ma_phien: str = TEN_TRUONG_MA_PHIEN_MAC_DINH


def sinh_ma_phien(do_dai: int = DO_DAI_MA_PHIEN_MAC_DINH) -> str:
    """Sinh mã phiên ngẫu nhiên an toàn mật mã, dễ đọc cho người dùng."""
    if not isinstance(do_dai, int) or isinstance(do_dai, bool) or do_dai < 4:
        raise ValueError("do_dai phải là số nguyên lớn hơn hoặc bằng 4.")
    return "".join(secrets.choice(BANG_KY_TU_MA_PHIEN) for _ in range(do_dai))


def _chuan_hoa_tep(muc: Union[str, os.PathLike, TepDinhKem]) -> TepDinhKem:
    if isinstance(muc, TepDinhKem):
        return muc
    if isinstance(muc, (str, os.PathLike)):
        duong_dan = os.fspath(muc)
        if not isinstance(duong_dan, str) or not duong_dan.strip():
            raise ValueError("Đường dẫn tệp đính kèm không được rỗng.")
        duong_dan = duong_dan.strip()
        ten_tep = os.path.basename(duong_dan) or duong_dan
        ton_tai = os.path.isfile(duong_dan)
        kich_thuoc: Optional[int] = None
        if ton_tai:
            try:
                kich_thuoc = os.path.getsize(duong_dan)
            except OSError:
                kich_thuoc = None
        return TepDinhKem(
            duong_dan=duong_dan,
            ten_tep=ten_tep,
            ton_tai=ton_tai,
            kich_thuoc_byte=kich_thuoc,
        )
    raise TypeError(f"Kiểu tệp đính kèm không hợp lệ: {type(muc).__name__}")


def soan_goi(
    cau_lenh_goc: str,
    danh_sach_tep: Optional[Sequence[Union[str, os.PathLike, TepDinhKem]]] = None,
    *,
    ma_phien: Optional[str] = None,
    ten_truong_ma_phien: str = TEN_TRUONG_MA_PHIEN_MAC_DINH,
) -> GoiAiTay:
    """Soạn gói câu lệnh gồm câu lệnh gốc, danh sách tệp và yêu cầu JSON có mã phiên."""
    if not isinstance(cau_lenh_goc, str) or not cau_lenh_goc.strip():
        raise ValueError("cau_lenh_goc phải là chuỗi không rỗng.")
    if not isinstance(ten_truong_ma_phien, str) or not ten_truong_ma_phien.strip():
        raise ValueError("ten_truong_ma_phien phải là chuỗi không rỗng.")

    goc_sach = cau_lenh_goc.strip()
    truong_ma = ten_truong_ma_phien.strip()

    if ma_phien is None:
        ma = sinh_ma_phien()
    else:
        if not isinstance(ma_phien, str) or not ma_phien.strip():
            raise ValueError("ma_phien phải là chuỗi không rỗng nếu được truyền vào.")
        ma = ma_phien.strip()

    tep_chuan = tuple(_chuan_hoa_tep(muc) for muc in (danh_sach_tep or ()))

    cac_phan = [goc_sach]

    if tep_chuan:
        dong_tep = ["TỆP ĐÍNH KÈM CẦN ĐỌC:"]
        for idx, tep in enumerate(tep_chuan, start=1):
            mo_ta = f"{idx}. {tep.ten_tep}"
            if tep.ghi_chu:
                mo_ta += f" ({tep.ghi_chu})"
            dong_tep.append(mo_ta)
        cac_phan.append("\n".join(dong_tep))

    yeu_cau_json = (
        "YÊU CẦU ĐỊNH DẠNG TRẢ LỜI (BẮT BUỘC):\n"
        "- Chỉ trả về DUY NHẤT một khối JSON hợp lệ (đối tượng JSON `{...}`, bọc trong ```json ... ```).\n"
        f'- Bắt buộc có trường "{truong_ma}": "{ma}" ở cấp gốc của đối tượng JSON.\n'
        "- Không trả về nhiều khối JSON khác nhau, không dùng chú thích (comment) hay dấu phẩy thừa trong JSON."
    )
    cac_phan.append(yeu_cau_json)

    cau_lenh_day_du = "\n\n".join(cac_phan)

    return GoiAiTay(
        ma_phien=ma,
        cau_lenh_goc=goc_sach,
        cau_lenh_day_du=cau_lenh_day_du,
        danh_sach_tep=tep_chuan,
        ten_truong_ma_phien=truong_ma,
    )
