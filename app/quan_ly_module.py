"""Đăng ký module và kiểm tra đường dẫn tài nguyên."""
import ntpath
import json
import os
import re
import sys
from dataclasses import dataclass, field
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path, PureWindowsPath
from secrets import token_hex

from app.chay_app_ngoai import AppNgoai


MAU_ID = re.compile(r"[a-z][a-z0-9_]{0,63}")
MAU_DIA_CHI_APP = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})(?:[/?#][^\s\\\x00-\x1f\x7f]*)?")
NHOM = ("QS", "KCS", "Nội nghiệp", "Khác")
MIME = {
    ".html": "text/html", ".css": "text/css", ".js": "text/javascript",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".svg": "image/svg", ".ico": "image/x-icon",
    ".woff2": "font/woff2", ".json": "application/json",
}


def _bi_danh_rieng(ten):
    """Tên thiết bị Windows (CON, NUL...); Python 3.15 đã bỏ PureWindowsPath.is_reserved."""
    kiem = getattr(ntpath, "isreserved", None)
    return kiem(ten) if kiem else PureWindowsPath(ten).is_reserved()


def ten_cam(ten):
    if hasattr(os.path, "isreserved"):
        return os.path.isreserved(ten)
    return _bi_danh_rieng(ten)


_GET_DRIVE_TYPE = None
if os.name == "nt":
    import ctypes
    _KERNEL32 = ctypes.WinDLL("kernel32")
    _GET_DRIVE_TYPE = _KERNEL32.GetDriveTypeW
    _GET_DRIVE_TYPE.argtypes = [ctypes.c_wchar_p]
    _GET_DRIVE_TYPE.restype = ctypes.c_uint


def _kiem_o_cuc_bo(tep):
    if _GET_DRIVE_TYPE is not None:
        if (not re.fullmatch(r"[A-Za-z]:\\", tep.anchor)
                or _GET_DRIVE_TYPE(tep.anchor) not in (2, 3, 5, 6)):
            raise ValueError("Thư mục module phải nằm trên ổ đĩa cục bộ.")


def tep_tuong_doi(goc, ten):
    if not isinstance(ten, str):
        raise ValueError("Đường dẫn web phải là chuỗi.")
    phan = ten.split("/")
    if (any(p in ("", ".", "..") or p.endswith((" ", ".")) or ten_cam(p)
            for p in phan)
            or any(c in ten for c in '\\:<>|?*" #%') or any(ord(c) < 32 for c in ten)):
        raise ValueError("Đường dẫn phải tương đối và dùng dấu gạch chéo xuôi.")
    dich = goc.joinpath(*phan)
    if dich.resolve() != dich:
        raise ValueError("Đường dẫn không được qua liên kết.")
    return dich


def chuoi_hop_le(gia_tri):
    return (isinstance(gia_tri, str) and bool(gia_tri.strip())
            and not any(0xD800 <= ord(c) <= 0xDFFF for c in gia_tri))


def lenh_hop_le(lenh):
    return (isinstance(lenh, list) and bool(lenh) and chuoi_hop_le(lenh[0])
            and all(isinstance(s, str) and "\x00" not in s
                    and not any(0xD800 <= ord(c) <= 0xDFFF for c in s) for s in lenh))


def kiem_chay(chay, cong_may_chu):
    if not isinstance(chay, dict) or chay.keys() != {"lenh", "dia_chi"}:
        raise ValueError("Trường chay cần có lenh và dia_chi.")
    lenh, dia_chi = chay["lenh"], chay["dia_chi"]
    if not lenh_hop_le(lenh):
        raise ValueError("Lệnh chạy cần là danh sách đối số có tên chương trình.")
    khop = MAU_DIA_CHI_APP.fullmatch(dia_chi) if chuoi_hop_le(dia_chi) else None
    if khop is None or int(khop[1]) > 65535:
        raise ValueError("Địa chỉ app ngoài phải dùng http://127.0.0.1 và ghi rõ cổng.")
    cong = int(khop[1])
    if cong in (8765, cong_may_chu):
        raise ValueError("App ngoài không được dùng cổng của AutoIXD.")
    return cong


def kiem_manifest(du_lieu, ma, goc, *, cong_may_chu=8765):
    chuoi = {"id", "ten", "phien_ban", "mo_ta", "nhom"}
    bat_buoc = chuoi | {"bat_mac_dinh"}
    if not isinstance(du_lieu, dict) or not bat_buoc <= du_lieu.keys():
        raise ValueError("Manifest thiếu trường bắt buộc.")
    if du_lieu.keys() - (bat_buoc | {"api", "hop_dong", "web", "chay", "gop_vao", "ten_tab_con"}):
        raise ValueError("Manifest có trường không hỗ trợ.")
    if "gop_vao" in du_lieu and (not isinstance(du_lieu["gop_vao"], str)
                                 or not MAU_ID.fullmatch(du_lieu["gop_vao"]) or du_lieu["gop_vao"] == ma):
        raise ValueError("gop_vao phải là id của một module khác.")
    if "ten_tab_con" in du_lieu and not chuoi_hop_le(du_lieu["ten_tab_con"]):
        raise ValueError("Trường ten_tab_con phải là chuỗi có nội dung.")
    hop_dong = du_lieu.get("hop_dong", "1")
    if not chuoi_hop_le(hop_dong):
        raise ValueError('Trường hop_dong phải là chuỗi "1".')
    if hop_dong != "1":
        raise ValueError(f'Phiên bản hop_dong {hop_dong!r} chưa được hỗ trợ. AutoIXD hỗ trợ "1".')
    for k in sorted(chuoi):
        if not chuoi_hop_le(du_lieu[k]):
            raise ValueError(f"Trường {k} phải là chuỗi có nội dung.")
    if du_lieu["id"] != ma or not MAU_ID.fullmatch(ma):
        raise ValueError("id phải trùng tên thư mục và dùng chữ thường, số hoặc dấu gạch dưới.")
    if du_lieu["nhom"] not in NHOM:
        raise ValueError("Nhóm phải là QS, KCS, Nội nghiệp hoặc Khác.")
    if type(du_lieu["bat_mac_dinh"]) is not bool:
        raise ValueError("bat_mac_dinh phải là true hoặc false.")
    if ("web" in du_lieu) == ("chay" in du_lieu) or ("chay" in du_lieu and "api" in du_lieu):
        raise ValueError("Manifest phải chọn một trong hai kiểu web hoặc chay.")
    if "chay" in du_lieu:
        cong = kiem_chay(du_lieu["chay"], cong_may_chu)
        du_lieu.setdefault("hop_dong", "1")
        return cong
    api = f"/api/module/{ma}"
    if "api" in du_lieu and du_lieu["api"] != api:
        raise ValueError(f"Tiền tố api phải là {api}.")
    if not chuoi_hop_le(du_lieu["web"]):
        raise ValueError("Trường web phải là chuỗi có nội dung.")
    web = tep_tuong_doi(goc, du_lieu["web"])
    if web.suffix.lower() != ".html" or not web.is_file():
        raise ValueError("Không tìm thấy trang HTML khai báo trong web.")
    du_lieu.setdefault("hop_dong", "1")
    return web


def nap_goi(tep, ten, *, thu_muc=None):
    spec = spec_from_file_location(ten, tep, submodule_search_locations=thu_muc)
    goi = module_from_spec(spec)
    sys.modules[ten] = goi
    try:
        spec.loader.exec_module(goi)
    except BaseException:
        sys.modules.pop(ten, None)
        raise
    return goi


@dataclass(frozen=True)
class NguCanh:
    phien: Path
    cau_hinh: dict
    trang_thai: dict
    goc_tin_cay: tuple[Path, ...] = ()


@dataclass
class Module:
    id: str
    manifest: dict = field(default_factory=dict)
    web: Path | None = None
    goc: Path | None = None
    commit: str | None = None
    app_ngoai: AppNgoai | None = None
    xu_ly: object = None
    loi: str = ""
    trang_thai: dict = field(default_factory=dict)

    def bat(self, tuy_chon):
        gia_tri = tuy_chon.get(self.id) if isinstance(tuy_chon, dict) else None
        return not self.loi and (gia_tri if type(gia_tri) is bool else self.manifest.get("bat_mac_dinh", False))

    def can_khoi_dong_lai(self, tuy_chon):
        return self.bat(tuy_chon) and self.app_ngoai is None and self.xu_ly is None

    def nguon_khung(self):
        return f"http://127.0.0.1:{self.app_ngoai.dia_chi[1]}"

    def the(self, tuy_chon):
        thong_tin = {
            k: self.manifest[k] for k in ("ten", "phien_ban", "mo_ta", "nhom", "gop_vao", "ten_tab_con")
            if chuoi_hop_le(self.manifest.get(k))
        }
        chay = self.manifest.get("chay")
        lenh = chay.get("lenh") if isinstance(chay, dict) else None
        return {
            "id": self.id, "ten": self.id, **thong_tin, "bat": self.bat(tuy_chon), "loi": self.loi,
            "web": f"/module/{self.id}/{self.manifest['web']}" if self.web else None,
            "duong_dan_nguon": str(self.goc) if self.goc else None, "commit": self.commit,
            "kieu": "b" if "chay" in self.manifest else "a",
            "lenh": lenh if lenh_hop_le(lenh) else None,
            "cong": self.app_ngoai.dia_chi[1] if self.app_ngoai else None,
            "can_khoi_dong_lai": self.can_khoi_dong_lai(tuy_chon),
        }

    def tep_web(self, ten):
        dich = tep_tuong_doi(self.goc, ten)
        loai = MIME.get(dich.suffix.lower())
        if (loai is None or not dich.is_relative_to(self.web.parent)
                or dich.name.lower() == "module.json" or not dich.is_file()):
            raise FileNotFoundError
        return dich.read_bytes(), loai


def doc_nguon(goc):
    try:
        cac_nguon = json.loads(tep_tuong_doi(goc, "nguon.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RuntimeError):
        return {}
    return cac_nguon if isinstance(cac_nguon, dict) else {}


def quet(goc, *, tuy_chon=None, thu_muc_them=(), cong_may_chu=8765):
    danh_sach = {}
    cac_thu_muc = []
    nguon = {}
    if goc.is_dir() and goc.resolve() == goc:
        cac_thu_muc = [(d, True) for d in sorted(goc.iterdir()) if d.is_dir()]
        nguon = doc_nguon(goc)
    cac_thu_muc.extend((Path(d).absolute(), False) for d in thu_muc_them)
    trung_id = {}
    for thu_muc, noi_bo in cac_thu_muc:
        ma = thu_muc.name
        muc = Module(ma, goc=thu_muc)
        try:
            _kiem_o_cuc_bo(thu_muc)
            if thu_muc.resolve() != thu_muc:
                raise ValueError("Thư mục module không được là liên kết.")
            du_lieu = json.loads(tep_tuong_doi(thu_muc, "module.json").read_text(encoding="utf-8"))
            if isinstance(du_lieu, dict):
                muc.manifest = du_lieu
                if not noi_bo:
                    ma_khai_bao = du_lieu.get("id")
                    if isinstance(ma_khai_bao, str) and MAU_ID.fullmatch(ma_khai_bao):
                        muc.id = ma_khai_bao
            dich = kiem_manifest(du_lieu, ma if noi_bo else muc.id, thu_muc, cong_may_chu=cong_may_chu)
            if isinstance(dich, Path):
                if not tep_tuong_doi(thu_muc, "module.py").is_file():
                    raise ValueError("Thiếu module.py.")
                muc.web = dich
            else:
                muc.app_ngoai = AppNgoai(thu_muc, du_lieu["chay"]["lenh"], dich, doi_cong=True)
        except FileNotFoundError:
            muc.loi = "Thiếu module.json."
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            muc.loi = "module.json phải là JSON hợp lệ, mã hóa UTF-8."
        except ValueError as exc:
            muc.loi = str(exc)
        except (OSError, RuntimeError):
            muc.loi = "Không đọc được tệp đăng ký module."
        thong_tin = nguon.get(muc.id)
        if noi_bo and isinstance(thong_tin, dict) and chuoi_hop_le(thong_tin.get("commit")):
            muc.commit = thong_tin["commit"]
        if muc.id in danh_sach:
            trung_id.setdefault(muc.id, [danh_sach[muc.id].goc]).append(thu_muc)
        else:
            danh_sach[muc.id] = muc
    for ma, cac_goc in trung_id.items():
        danh_sach[ma].loi = f"Module trùng id {ma}: " + ", ".join(map(str, cac_goc))

    for muc in danh_sach.values():
        if muc.app_ngoai is not None or not muc.bat(tuy_chon):
            continue
        ten = f"_autoixd_{muc.id}_{token_hex(8)}"
        try:
            tep = tep_tuong_doi(muc.goc, "module.py")
            goi = nap_goi(tep, ten, thu_muc=[str(muc.goc)])
            if not callable(goi.xu_ly):
                raise TypeError
            muc.xu_ly = goi.xu_ly
        except ModuleNotFoundError as exc:
            muc.loi = f"Thiếu thư viện Python: {exc.name}."
        except (AttributeError, TypeError):
            muc.loi = "module.py cần cung cấp hàm xu_ly."
        except (Exception, SystemExit):
            muc.loi = "Không nạp được module.py."
    return danh_sach
