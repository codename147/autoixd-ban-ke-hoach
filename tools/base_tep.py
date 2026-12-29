"""Xếp tệp đính kèm Base Request từ thư mục tải về vào thư mục theo đề xuất, dựa trên bảng kê base_tep.v1."""

import filecmp
import json
import re
import shutil
from pathlib import Path

SCHEMA = "base_tep.v1"
MAU_KE = "base_tep_*.json"
_MAU_LUOT = re.compile(r"\d{14}")
_MAU_TEP = re.compile(r"BR_\d{14}_[A-Za-z0-9-]{1,40}_\d{2,4}(?:\.[A-Za-z0-9]{1,8})?")
_CAM = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_DANH_RIENG = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?")
_TRANG_LOI = (b"BAD_", b"<!DOCTYPE", b"<html", b"{")


def ten_an_toan(ten, toi_da, *, giu_duoi=True):
    """Tên tệp/thư mục hợp lệ trên Windows, dài không quá toi_da ký tự."""
    ten = _CAM.sub("_", str(ten)).strip(" .") or "khong_ten"
    if _DANH_RIENG.fullmatch(ten):
        ten = "_" + ten
    duoi = giu_duoi and re.search(r"\.[A-Za-z0-9]{1,8}$", ten)
    duoi = duoi[0] if duoi else ""
    than = ten[:len(ten) - len(duoi)] if duoi else ten
    return than[:toi_da - len(duoi)].rstrip(" .") + duoi


def _doc_ke(tep):
    try:
        ke = json.loads(Path(tep).read_text(encoding="utf-8"))
        hop_le = ke["schema"] == SCHEMA and _MAU_LUOT.fullmatch(ke["luot"]) and all(
            isinstance(m["id"], str) and isinstance(m["tieu_de"], str) and all(
                _MAU_TEP.fullmatch(t["ma"]) and isinstance(t["ten"], str) for t in m["tep"])
            for m in ke["muc"])
    except (OSError, ValueError, KeyError, TypeError) as loi:
        raise ValueError("Không đọc được bảng kê tệp đính kèm.") from loi
    if not hop_le:
        raise ValueError("Bảng kê tệp đính kèm không đúng định dạng.")
    return ke


def _dung_co(muc, tep):
    """Tệp có đúng dung lượng Base ghi không (byte chính xác, hoặc chữ '7.94 MB' làm tròn)."""
    co = tep.stat().st_size
    if not co:
        return False
    if type(muc.get("byte")) is int and muc["byte"] > 0:
        return co == muc["byte"]
    m = re.fullmatch(r"([\d.]+)\s*(B|KB|MB|GB)", str(muc.get("dung_luong") or "").strip())
    if m:
        try:
            so = float(m[1])
        except ValueError:
            return False
        return abs(co / 1024 ** ("B", "KB", "MB", "GB").index(m[2]) - so) < (0.011 if "." in m[1] else 1.001)
    with tep.open("rb") as f:
        return not f.read(16).startswith(_TRANG_LOI)


def _ung_vien(dich):
    yield dich
    for i in range(2, 1000):
        yield dich.with_name(f"{dich.stem}_{i}{dich.suffix}")


def da_co(goc_dich):
    """Tệp đã lưu trong mọi thư mục "Tep dinh kem ..." của goc_dich: [mã đề xuất, đuôi, byte, tên (rỗng nếu còn tên mã)]."""
    ra = set()
    for dot in Path(goc_dich).glob("*"):
        if not (dot.is_dir() and dot.name.lower().startswith("tep dinh kem")):
            continue
        for tep in dot.rglob("*"):
            if not tep.is_file() or tep.name.lower() == "desktop.ini" or tep.match(MAU_KE):
                continue
            ma = _MAU_TEP.fullmatch(tep.name)
            if ma:
                ra.add((tep.name.split("_")[2], tep.suffix.lower(), tep.stat().st_size, ""))
                continue
            muc = re.match(r"([A-Za-z0-9-]+) - ", tep.parent.name)
            if muc:
                ra.add((muc[1], tep.suffix.lower(), tep.stat().st_size, re.sub(r" \(\d+\)$", "", tep.stem)))
    return sorted(ra)


def xep(thu_muc_tai, goc_dich):
    """Chuyển tệp của lượt tải mới nhất vào goc_dich; không ghi đè, chạy lại được. Trả về bản tóm tắt."""
    thu_muc_tai, goc_dich = Path(thu_muc_tai), Path(goc_dich)
    ds_ke = sorted(thu_muc_tai.glob(MAU_KE), key=lambda p: p.stat().st_mtime_ns)
    if not ds_ke:
        raise ValueError(f"Chưa thấy lượt tải nào trong {thu_muc_tai}. Hãy bấm nút tải tệp trên trang Base trước.")
    ke = _doc_ke(ds_ke[-1])
    luot = ke["luot"]
    goc = goc_dich / f"Tep dinh kem {luot[:4]}-{luot[4:6]}-{luot[6:8]}"
    kq = {"thu_muc": str(goc), "tong": 0, "da_xep": 0, "da_co": 0, "byte": 0, "thieu": [],
          "canh_bao": [str(c) for c in ke.get("canh_bao") or []]}
    for muc in ke["muc"]:
        noi = goc / ten_an_toan(f"{muc['id']} - {muc['tieu_de']}", 60, giu_duoi=False)
        toi_da = min(150, 235 - len(str(noi)))
        if toi_da < 20:
            raise ValueError("Thư mục lưu tệp có đường dẫn quá dài, hãy chọn thư mục ngắn hơn.")
        da_dung = set()  # hai tệp khác nhau cùng tên trong một đề xuất không được tính chung một bản
        for t in muc["tep"]:
            kq["tong"] += 1
            nguon = thu_muc_tai / t["ma"]
            ung_vien = _ung_vien(noi / ten_an_toan(t["ten"], toi_da))
            if not nguon.is_file():
                cu = next(d for d in ung_vien if not d.exists() or d not in da_dung and _dung_co(t, d))
                if cu.exists():
                    da_dung.add(cu)
                    kq["da_co"] += 1
                    kq["byte"] += cu.stat().st_size
                else:
                    kq["thieu"].append({"id": muc["id"], "ten": t["ten"], "ly_do": "chưa tải về"})
                continue
            if not _dung_co(t, nguon):
                kq["thieu"].append({"id": muc["id"], "ten": t["ten"], "ly_do": "sai dung lượng"})
                continue
            co = nguon.stat().st_size
            for dich in ung_vien:
                if not dich.exists():
                    noi.mkdir(parents=True, exist_ok=True)
                    tam = dich.with_name(f"~{t['ma']}.tam")
                    shutil.copy2(nguon, tam)
                    if tam.stat().st_size != co:
                        raise ValueError(f"Chép chưa đủ tệp {t['ten']}, bản gốc vẫn còn trong {thu_muc_tai}.")
                    tam.rename(dich)
                    nguon.unlink()
                    kq["da_xep"] += 1
                    break
                if dich not in da_dung and filecmp.cmp(nguon, dich, shallow=False):
                    kq["da_co"] += 1  # đã có bản giống hệt; bản vừa tải để nguyên trong Downloads
                    break
            da_dung.add(dich)
            kq["byte"] += co
    return kq
