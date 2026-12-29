"""API module Dữ liệu giá vật tư. Trình duyệt không gửi đường dẫn: tệp chọn bằng hộp thoại Windows ở máy này."""

from __future__ import annotations

import base64
import datetime as dt
import json
import logging
import subprocess
from pathlib import Path

from . import du_lieu

LOG = logging.getLogger(__name__)

_HOP_CHON = (
    "Add-Type -AssemblyName System.Windows.Forms;"
    "$o=New-Object System.Windows.Forms.Form -Property @{TopMost=$true};"
    "$d=New-Object System.Windows.Forms.OpenFileDialog;"
    "$d.Filter='CSV, Excel|*.csv;*.xlsx;*.xlsm';"
    "if($d.ShowDialog($o) -eq 'OK'){[Console]::OutputEncoding=[Text.Encoding]::UTF8;[Console]::Write($d.FileName)}"
)


def chon_tep() -> str:
    try:
        kq = subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", _HOP_CHON], capture_output=True,
                            encoding="utf-8", timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Không mở được hộp chọn tệp.") from exc
    if kq.returncode:
        raise ValueError("Không mở được hộp chọn tệp.")
    return kq.stdout.strip()


def _tep_nho(ctx) -> Path:
    # ngoài thư mục phiên để còn sau khi mở lại app
    return Path(ctx.phien).resolve().parent.parent / "du_lieu_gia" / "cau_hinh.json"


def _tep_dang_dung(ctx) -> Path | None:
    try:
        return Path(json.loads(_tep_nho(ctx).read_text(encoding="utf-8"))["tep"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _nho(ctx, tep: Path) -> None:
    f = _tep_nho(ctx)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"tep": str(tep)}, ensure_ascii=False), encoding="utf-8")


def _nap(ctx) -> dict:
    """Bộ dữ liệu đang dùng, đọc lại khi tệp đổi."""
    tep = _tep_dang_dung(ctx)
    if tep is None:
        raise ValueError("Chưa chọn tệp dữ liệu.")
    if not tep.is_file():
        raise ValueError(f"Không còn thấy tệp {tep}. Bấm Chọn tệp.")
    tt = tep.stat()
    the = f"{tt.st_mtime_ns}-{tt.st_size}"
    cu = ctx.trang_thai.get("du_lieu")
    if not cu or cu["tep"] != tep or cu["the"] != the:
        cu = ctx.trang_thai["du_lieu"] = {"tep": tep, "the": the, "dong": du_lieu.doc(tep)[1], "luc": tt.st_mtime}
    return cu


def _trang_thai(ctx) -> dict:
    if _tep_dang_dung(ctx) is None:
        return {"tep": None, "loai_gia": []}
    d = _nap(ctx)
    return {"tep": {"ten": d["tep"].name, "duong_dan": str(d["tep"]), "so_dong": len(d["dong"]),
                    "cap_nhat": f"{dt.datetime.fromtimestamp(d['luc']):%d/%m/%Y %H:%M}"},
            "loai_gia": sorted({r.get("Loại giá", "") for r in d["dong"]} - {""})}


def _loc(ctx, q) -> tuple[dict, list, list]:
    d = _nap(ctx)
    chu = lambda k: str(q.get(k) or "")[:200]
    khop = du_lieu.loc(d["dong"], chu("tim"), chu("loai"), du_lieu.ngay_iso(q.get("tu")), du_lieu.ngay_iso(q.get("den")),
                       q.get("chac") is True)
    return d, khop, du_lieu.tong_hop([r for _, r in khop])


def _dong_gui(i: int, r: dict) -> dict:
    return {"i": i, "ngay": du_lieu.ngay_iso(r.get("Ngày")) or r.get("Ngày", ""), "ncc": r.get("Nhà cung cấp", ""),
            "mat_hang": r.get("Mặt hàng", ""), "quy_cach": r.get("Quy cách", ""), "dvt": r.get("ĐVT", ""),
            "gia": du_lieu.so(r.get("Đơn giá trước VAT")), "loai": r.get("Loại giá", ""), "doc_tu": r.get("Đọc từ", ""),
            "mo_ho": not du_lieu.doc_chac(r), "nguon": Path(r.get("Nguồn tệp", "").replace("\\", "/")).name,
            "vi_tri": r.get("Trang/dòng", ""), "mo_duoc": du_lieu.tep_mo_duoc(r.get("Nguồn tệp")) is not None}


def xu_ly(ctx, phuong_thuc: str, duong_dan: str, q):
    q = q if isinstance(q, dict) else {}
    try:
        if (phuong_thuc, duong_dan) == ("GET", "/trang-thai"):
            return 200, _trang_thai(ctx)
        if phuong_thuc != "POST":
            return 404, {"loi": "Không có chức năng này."}
        if duong_dan == "/chon-tep":
            chon = chon_tep()
            if chon:
                du_lieu.doc(Path(chon))  # tệp sai cột thì giữ tệp đang dùng
                _nho(ctx, Path(chon))
            return 200, _trang_thai(ctx)
        if duong_dan == "/doc-lai":
            ctx.trang_thai.pop("du_lieu", None)
            return 200, _trang_thai(ctx)
        if duong_dan == "/them":
            d, chon = _nap(ctx), chon_tep()
            if not chon:
                return 200, _trang_thai(ctx)
            moi, them, trung = du_lieu.gop(d["tep"], Path(chon))
            _nho(ctx, moi)
            bao = f"Đã gộp {Path(chon).name}: thêm {them} dòng mới, bỏ {trung} dòng trùng. "
            bao += f"Ghi ra {moi.name}, tệp cũ giữ nguyên." if them else "Không ghi tệp mới."
            return 200, {**_trang_thai(ctx), "bao": bao}
        if duong_dan == "/loc":
            d, khop, tong = _loc(ctx, q)
            return 200, {"the": d["the"], "so_khop": len(khop), "so_nhom": len(tong),
                         "so_chenh": sum(x["chenh"] > 10 for x in tong), "tong_hop": tong[:du_lieu.HIEN],
                         "chi_tiet": [_dong_gui(i, r) for i, r in khop[:du_lieu.HIEN]]}
        if duong_dan == "/xuat":
            _, khop, tong = _loc(ctx, q)
            raw = du_lieu.xuat_xlsx(tong, [r for _, r in khop])
            return 200, {"ten_tep": f"du_lieu_gia_{dt.date.today():%Y%m%d}.xlsx",
                         "noi_dung_b64": base64.b64encode(raw).decode("ascii")}
        if duong_dan == "/mo-tep":
            du_lieu.mo(_nap(ctx)["tep"])
            return 200, {}
        if duong_dan == "/mo-nguon":
            d, i = _nap(ctx), q.get("i")
            if q.get("the") != d["the"] or type(i) is not int or not 0 <= i < len(d["dong"]):
                raise ValueError("Dữ liệu đã đổi, hãy lọc lại.")
            p = du_lieu.tep_mo_duoc(d["dong"][i].get("Nguồn tệp"))
            if p is None:
                raise ValueError("Không mở được tệp gốc của dòng này.")
            du_lieu.mo(p)
            return 200, {}
        return 404, {"loi": "Không có chức năng này."}
    except ValueError as exc:
        return 400, {"loi": str(exc)}
    except Exception:
        LOG.exception("du_lieu_gia")
        return 500, {"loi": "Dữ liệu giá gặp lỗi, xem nhật ký máy chủ."}
