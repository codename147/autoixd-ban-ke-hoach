"""Gói lõi cho chế độ AI làm tay (chỉ dùng thư viện chuẩn, không giao diện)."""

from .doc_tra_loi import (
    GIOI_HAN_BYTE_MAC_DINH,
    TRANG_THAI_KHONG_CO_MA,
    TRANG_THAI_KHOP,
    TRANG_THAI_PHIEN_KHAC,
    KetQuaDocTraLoi,
    LoiDocTraLoi,
    doc_tra_loi,
    kiem_tra_ma_phien,
    tach_json_tu_tra_loi,
)
from .soan_goi import (
    BANG_KY_TU_MA_PHIEN,
    DO_DAI_MA_PHIEN_MAC_DINH,
    TEN_TRUONG_MA_PHIEN_MAC_DINH,
    GoiAiTay,
    TepDinhKem,
    sinh_ma_phien,
    soan_goi,
)

__all__ = [
    "BANG_KY_TU_MA_PHIEN",
    "DO_DAI_MA_PHIEN_MAC_DINH",
    "GIOI_HAN_BYTE_MAC_DINH",
    "TEN_TRUONG_MA_PHIEN_MAC_DINH",
    "TRANG_THAI_KHONG_CO_MA",
    "TRANG_THAI_KHOP",
    "TRANG_THAI_PHIEN_KHAC",
    "GoiAiTay",
    "KetQuaDocTraLoi",
    "LoiDocTraLoi",
    "TepDinhKem",
    "doc_tra_loi",
    "kiem_tra_ma_phien",
    "sinh_ma_phien",
    "soan_goi",
    "tach_json_tu_tra_loi",
]
