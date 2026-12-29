"""Kiểm tra bất thường và gợi ý chuẩn hóa cho Sổ công trường (Zalo Sync & ghi tay)."""

from __future__ import annotations

from difflib import get_close_matches
import re
import unicodedata

_RE_MA_CAU_KIEN = re.compile(
    r"\b(?:(?:CM|CL|CKN|C|T|M|P|D)\d+(?:[-/][A-Za-z0-9]+)?|Km\d+\+\d+(?:[.,]\d+)?)\b",
    re.IGNORECASE,
)
_RE_KHOI_LUONG = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:m3|m³|m2|m²|kg|tấn|tan|cây|cay|bao|xe|chuyến|chuyen|cọc|coc|thanh|md|m|lít|lit|t)\b",
    re.IGNORECASE,
)
_RE_THAO_TAC_CAN_KL = re.compile(
    r"\b(?:đổ\s*(?:bê\s*tông|bt)|bơm\s*(?:bê\s*tông|bt)|nhập\s*(?:vật\s*tư|thép|xi\s*măng|cát|đá)|đắp\s*(?:đất|k95|k98))\b",
    re.IGNORECASE,
)
# Đơn vị khối lượng viết thường (m2, m3) trùng dạng M\d+ nhưng không phải mã cấu kiện.
_DON_VI_BO_QUA = frozenset({"m2", "m3"})


def _chuan_ma(ma: str) -> str:
    return re.sub(r"\s+", "", (ma or "").strip()).upper()


def _bo_dau(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D").lower()


def lay_danh_muc_chuan(hang_muc_data: dict | None) -> dict[str, str]:
    """Rút bản đồ `{MA_CHUAN_UPPER: ma_goc}` từ tệp hợp đồng `hang_muc.schema.json`."""
    ket_qua: dict[str, str] = {}
    if not isinstance(hang_muc_data, dict):
        return ket_qua
    for item in hang_muc_data.get("hang_muc") or []:
        if not isinstance(item, dict):
            continue
        ck = item.get("cau_kien")
        if isinstance(ck, dict):
            for truong in ("so_hieu", "vi_tri", "ly_trinh"):
                val = str(ck.get(truong) or "").strip()
                if val:
                    ket_qua[_chuan_ma(val)] = val
        # Bắt thêm mã cấu kiện nhúng trong tên hạng mục nếu có
        for m in _RE_MA_CAU_KIEN.findall(str(item.get("ten") or "")):
            if m in _DON_VI_BO_QUA:
                continue
            ket_qua.setdefault(_chuan_ma(m), m)
    return ket_qua


def _trich_ma_trong_tin(noi_dung: str) -> list[str]:
    ds: list[str] = []
    for m in _RE_MA_CAU_KIEN.findall(noi_dung or ""):
        if m in _DON_VI_BO_QUA:
            continue
        chuan = _chuan_ma(m)
        # Bỏ qua mác bê tông / cấp độ chặt không phải tên cấu kiện (C30, M300, D20...)
        if re.fullmatch(r"(?:C\d{2}|M\d{3}|D\d{1,2}|K\d{2})", chuan):
            continue
        if chuan not in ds:
            ds.append(chuan)
    return ds


def kiem_bat_thuong(
    nhat_ky: list[dict],
    *,
    hang_muc_data: dict | None = None,
) -> dict:
    """Rà lỗi sai tên cấu kiện, trùng ngày thực hiện và thiếu khối lượng trên Sổ công trường."""
    danh_muc = lay_danh_muc_chuan(hang_muc_data)
    ma_hop_le = list(danh_muc.keys())
    canh_bao: list[dict] = []

    # Theo dõi (ma_cau_kien, nhom_viec) -> danh sách ngày đã xuất hiện
    lich_su: dict[tuple[str, str], list[tuple[str, int]]] = {}

    for idx, muc in enumerate(nhat_ky or []):
        if not isinstance(muc, dict):
            continue
        ngay = str(muc.get("ngay") or "").strip()
        gio = str(muc.get("gio") or "").strip()
        noi_dung = str(muc.get("noi_dung") or "").strip()
        nhom_viec = str(muc.get("nhom_viec") or "")
        if not nhom_viec:
            nhom_map = {
                "concrete": "do_bt",
                "accept": "nghiem_thu",
                "material": "vat_tu",
                "safety": "an_toan",
                "other": "khac",
            }
            nhom_viec = nhom_map.get(str(muc.get("nhom") or ""), "khac")

        cac_ma = _trich_ma_trong_tin(noi_dung)

        # 1. Kiểm tra sai tên / nhầm mã cấu kiện so với danh mục chuẩn
        if ma_hop_le:
            for ma in cac_ma:
                if ma in danh_muc:
                    continue
                goi_y_keys = get_close_matches(ma, ma_hop_le, n=2, cutoff=0.65)
                if goi_y_keys:
                    goi_y = [danh_muc[k] for k in goi_y_keys]
                    canh_bao.append(
                        {
                            "loai": "sai_ma_cau_kien",
                            "muc_do": "warn",
                            "chi_so": idx,
                            "ngay": ngay,
                            "gio": gio,
                            "ma_phat_hien": ma,
                            "goi_y": goi_y,
                            "mo_ta": f"Mã '{ma}' không khớp danh mục chuẩn; nghi nhầm với {', '.join(goi_y)}.",
                            "noi_dung": noi_dung,
                        }
                    )

        # Ghi nhận lịch sử cho các việc thi công/nghiệm thu trọng yếu
        if nhom_viec in ("do_bt", "nghiem_thu") and ngay:
            for ma in cac_ma:
                khoa = (ma, nhom_viec)
                lich_su.setdefault(khoa, []).append((ngay, idx))

        # 2. Kiểm tra thiếu khối lượng trên tin đổ bê tông / nhập vật tư / đắp đất
        if nhom_viec in ("do_bt", "vat_tu", "nghiem_thu") and _RE_THAO_TAC_CAN_KL.search(noi_dung):
            if not _RE_KHOI_LUONG.search(noi_dung):
                canh_bao.append(
                    {
                        "loai": "thieu_khoi_luong",
                        "muc_do": "warn",
                        "chi_so": idx,
                        "ngay": ngay,
                        "gio": gio,
                        "ma_phat_hien": "",
                        "goi_y": ["[?]"],
                        "mo_ta": "[?] Tin thi công/vật tư chưa ghi khối lượng và đơn vị.",
                        "noi_dung": noi_dung,
                    }
                )

    # 3. Kiểm tra trùng lặp cấu kiện trên nhiều ngày khác nhau (vd báo đổ cùng 1 cọc ở 2 ngày)
    for (ma, nhom_viec), ds_ngay in lich_su.items():
        ngay_duy_nhat = sorted({ng for ng, _ in ds_ngay})
        if len(ngay_duy_nhat) > 1:
            ten_viec = "đổ bê tông" if nhom_viec == "do_bt" else "nghiệm thu"
            canh_bao.append(
                {
                    "loai": "trung_ngay_cau_kien",
                    "muc_do": "bad",
                    "chi_so": ds_ngay[0][1],
                    "ngay": ngay_duy_nhat[-1],
                    "gio": "",
                    "ma_phat_hien": ma,
                    "goi_y": ngay_duy_nhat,
                    "mo_ta": f"Cấu kiện '{ma}' xuất hiện tin {ten_viec} ở nhiều ngày: {', '.join(ngay_duy_nhat)}.",
                    "noi_dung": "",
                }
            )

    return {
        "tong_kiem": len(nhat_ky or []),
        "so_canh_bao": len(canh_bao),
        "co_danh_muc_chuan": bool(ma_hop_le),
        "so_ma_chuan": len(ma_hop_le),
        "canh_bao_chuan_hoa": canh_bao,
    }
