"""Tổng hợp KPI thật từ dữ liệu cục bộ cho Tổng quan AutoIXD và đồng bộ nền."""

from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path

from core.contract import validate
from tools import base_request, nhat_ky_cong_truong

NGUONG_NGHEN_NGAY = 3


def _kiem_tep(tep: Path, kiem_duong_dan=None) -> Path | None:
    try:
        return kiem_duong_dan(tep) if kiem_duong_dan else tep.resolve()
    except Exception:
        return None


def _tim_hang_muc_moi_nhat(du_lieu_dir: Path | None, kiem_duong_dan=None) -> tuple[int | None, str | None]:
    """Tìm tệp JSON hạng mục hợp lệ mới nhất trong `du_lieu_dir` (nếu có)."""
    if du_lieu_dir is None:
        return None, None
    goc = _kiem_tep(Path(du_lieu_dir), kiem_duong_dan)
    if goc is None or not goc.is_dir():
        return None, None
    ung_vien: list[tuple[int, str, Path]] = []
    thu_muc_quet = [goc]
    sub = _kiem_tep(goc / "hop_dong", kiem_duong_dan)
    if sub is not None and sub.is_dir():
        thu_muc_quet.append(sub)
    for thu_muc in thu_muc_quet:
        try:
            ds = list(thu_muc.glob("*.json"))
        except OSError:
            continue
        for tep in ds:
            if tep.name.startswith("."):
                continue
            an_toan = _kiem_tep(tep, kiem_duong_dan)
            if an_toan is None or not an_toan.is_file():
                continue
            try:
                stat_res = an_toan.stat()
            except OSError:
                continue
            ung_vien.append((stat_res.st_mtime_ns, an_toan.name, an_toan))
    ung_vien.sort(reverse=True)
    for _, ten, an_toan in ung_vien:
        try:
            raw = json.loads(an_toan.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict) or not isinstance(raw.get("hang_muc"), list):
            continue
        if validate.kiem(raw):
            continue
        return len(raw["hang_muc"]), ten
    return None, None


def _doc_base_request(cau_hinh: dict, tep_base: Path | None, bay_gio: datetime) -> dict:
    bat = bool(cau_hinh.get("base_request_bat"))
    mien = cau_hinh.get("base_request_mien") or base_request.BASE_HOST
    ket_qua = {
        "bat": bat,
        "co_du_lieu": False,
        "ten_tep": None,
        "tong": 0,
        "cho_duyet": 0,
        "da_chap_thuan": 0,
        "so_qua_han": 0,
        "qua_han": [],
    }
    if not bat or tep_base is None or not tep_base.is_file():
        return ket_qua
    try:
        du_lieu = base_request.doc(tep_base, mien_cho_phep=mien)
        th = base_request.tong_hop(du_lieu, ngay_hom_nay=bay_gio, mien_cho_phep=mien)
    except (OSError, ValueError):
        return ket_qua
    qua_han = list(th.get("qua_han") or [])
    yeu_cau = list(du_lieu.get("yeu_cau") or [])
    cho_duyet = int(th.get("tong", 0) or 0)
    da_chap_thuan = sum(
        1 for r in yeu_cau
        if isinstance(r, dict)
        and str(r.get("trang_thai", "")).strip().casefold() in ("đã duyệt", "đã chấp thuận", "hoàn thành")
    )
    ket_qua.update(
        {
            "co_du_lieu": True,
            "ten_tep": tep_base.name,
            "tong": len(yeu_cau),
            "cho_duyet": cho_duyet,
            "da_chap_thuan": da_chap_thuan,
            "so_qua_han": len(qua_han),
            "qua_han": [
                {
                    "id": str(r.get("id", "")),
                    "tieu_de": str(r.get("tieu_de", "")),
                    "han_duyet": str(r.get("han_duyet", "")),
                    "con_lai_ngay": r.get("con_lai_ngay"),
                }
                for r in qua_han[:10]
                if isinstance(r, dict)
            ],
        }
    )
    return ket_qua


def _tom_tat_so_cong_truong(
    cau_hinh: dict,
    *,
    thu_muc_zalo: list[Path] | None,
    thu_muc_ghi_tay: Path | None,
    da_cau_hinh_zalo: bool,
    thu_muc_zalo_ton_tai: bool,
    kiem_duong_dan=None,
    hom_nay: date,
) -> dict:
    try:
        gop = nhat_ky_cong_truong.doc_va_gop_nhat_ky(
            list(thu_muc_zalo or []),
            thu_muc_ghi_tay=thu_muc_ghi_tay,
            cong_truong=cau_hinh.get("cong_truong") or [],
            nhom_cong_truong=cau_hinh.get("nhom_cong_truong") or {},
            kiem_duong_dan=kiem_duong_dan,
            da_cau_hinh_zalo=da_cau_hinh_zalo,
            thu_muc_zalo_ton_tai=thu_muc_zalo_ton_tai,
        )
    except nhat_ky_cong_truong.LoiNhatKy:
        gop = {"nhat_ky": [], "nhom": []}

    tin_ds = gop.get("nhat_ky") or []
    ngay_tat_ca: list[str] = []
    theo_id: dict[str, dict] = {}
    for ct in cau_hinh.get("cong_truong") or []:
        if not isinstance(ct, dict) or not ct.get("id"):
            continue
        cid = str(ct["id"])
        theo_id[cid] = {
            "id": cid,
            "ten": str(ct.get("ten") or cid),
            "bat": bool(ct.get("bat", True)),
            "so_ban_ghi": 0,
            "ngay_moi_nhat": None,
            "so_ngay_tre": None,
            "nghen": False,
        }

    for tin in tin_ds:
        ngay = str(tin.get("ngay") or "").strip()
        if ngay:
            ngay_tat_ca.append(ngay)
        cid = str(tin.get("cong_truong") or "").strip()
        if cid in theo_id:
            muc = theo_id[cid]
            muc["so_ban_ghi"] += 1
            if ngay and (muc["ngay_moi_nhat"] is None or ngay > muc["ngay_moi_nhat"]):
                muc["ngay_moi_nhat"] = ngay

    ngay_moi_nhat = max(ngay_tat_ca) if ngay_tat_ca else None
    so_ngay_chua_cap_nhat = None
    if ngay_moi_nhat:
        try:
            so_ngay_chua_cap_nhat = max(0, (hom_nay - date.fromisoformat(ngay_moi_nhat)).days)
        except ValueError:
            so_ngay_chua_cap_nhat = None

    for muc in theo_id.values():
        if muc["ngay_moi_nhat"]:
            try:
                tre = max(0, (hom_nay - date.fromisoformat(muc["ngay_moi_nhat"])).days)
                muc["so_ngay_tre"] = tre
                if muc["bat"] and tre >= NGUONG_NGHEN_NGAY:
                    muc["nghen"] = True
            except ValueError:
                pass
        elif muc["bat"] and len(tin_ds) > 0:
            muc["nghen"] = True

    return {
        "tong_ban_ghi": len(tin_ds),
        "so_nhom": len(gop.get("nhom") or []),
        "ngay_moi_nhat": ngay_moi_nhat,
        "so_ngay_chua_cap_nhat": so_ngay_chua_cap_nhat,
        "theo_cong_truong": list(theo_id.values()),
    }


def tong_hop_kpi(
    *,
    cau_hinh: dict,
    tep_base: Path | None = None,
    thu_muc_zalo: list[Path] | None = None,
    thu_muc_ghi_tay: Path | None = None,
    du_lieu_dir: Path | None = None,
    da_cau_hinh_zalo: bool = True,
    thu_muc_zalo_ton_tai: bool = True,
    kiem_duong_dan=None,
    bay_gio: datetime | None = None,
) -> dict:
    """Gom KPI thật từ dữ liệu cục bộ để phục vụ Tổng quan AutoIXD và đồng bộ nền."""
    moc = bay_gio or datetime.now()
    hom_nay = moc.date()

    so_hang_muc, ten_tep_hang_muc = _tim_hang_muc_moi_nhat(du_lieu_dir, kiem_duong_dan)
    base_info = _doc_base_request(cau_hinh, tep_base, moc)
    so_ct_info = _tom_tat_so_cong_truong(
        cau_hinh,
        thu_muc_zalo=thu_muc_zalo,
        thu_muc_ghi_tay=thu_muc_ghi_tay,
        da_cau_hinh_zalo=da_cau_hinh_zalo,
        thu_muc_zalo_ton_tai=thu_muc_zalo_ton_tai,
        kiem_duong_dan=kiem_duong_dan,
        hom_nay=hom_nay,
    )

    canh_bao: list[dict] = []
    if base_info["so_qua_han"] > 0:
        canh_bao.append(
            {
                "hash": "#bao-cao/base-request",
                "tieu_de": f"{base_info['so_qua_han']} phiếu Base Request đang chờ duyệt quá hạn",
                "nhan": "Quá hạn",
                "muc": "bad",
            }
        )
    if da_cau_hinh_zalo and not thu_muc_zalo_ton_tai:
        canh_bao.append(
            {
                "hash": "#bao-cao/so-cong-truong",
                "tieu_de": "Không tìm thấy thư mục Zalo Sync đã cấu hình",
                "nhan": "Thiếu nguồn",
                "muc": "warn",
            }
        )
    for muc in so_ct_info["theo_cong_truong"]:
        if not muc["nghen"]:
            continue
        if muc["so_ngay_tre"] is not None:
            mo_ta = f"{muc['ten']}: tin mới nhất đã cách {muc['so_ngay_tre']} ngày"
        else:
            mo_ta = f"{muc['ten']}: chưa có nhật ký nào được gán"
        canh_bao.append(
            {
                "hash": "#bao-cao/so-cong-truong",
                "tieu_de": mo_ta,
                "nhan": "Chậm nhật ký",
                "muc": "warn",
            }
        )

    viec_can_lam: list[dict] = []
    if so_hang_muc is None:
        viec_can_lam.append(
            {
                "hash": "#qs/module-mo-boc_kl",
                "tieu_de": "Chọn JSON hạng mục hợp đồng",
                "nhan": "QS",
            }
        )
    if base_info["cho_duyet"] > 0:
        viec_can_lam.append(
            {
                "hash": "#bao-cao/base-request",
                "tieu_de": f"Theo dõi {base_info['cho_duyet']} phiếu Base Request chờ duyệt",
                "nhan": "Base Request",
            }
        )
    if so_ct_info["tong_ban_ghi"] == 0:
        viec_can_lam.append(
            {
                "hash": "#bao-cao/so-cong-truong",
                "tieu_de": "Đọc lại hoặc nạp nhật ký Zalo Sync",
                "nhan": "Nội nghiệp",
            }
        )

    return {
        "bay_gio": moc.isoformat(),
        "chi_so": {
            "hang_muc": so_hang_muc,
            "ten_tep_hang_muc": ten_tep_hang_muc,
            "nghiem_thu": None,
            "thanh_toan": None,
            "so_cong_truong": so_ct_info["tong_ban_ghi"],
            "base_request": base_info,
        },
        "so_cong_truong": so_ct_info,
        "canh_bao": canh_bao,
        "viec_can_lam": viec_can_lam,
    }
