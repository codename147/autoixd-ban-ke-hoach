"""Quét gói tặng: phát hiện dữ liệu nhạy cảm, đường dẫn cứng, tệp cấm và dấu dự án."""
import argparse
import hashlib
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.project_contamination_guard import _khoang, chuan_hoa, doc_dau


THU_MUC_BO_QUA_MAC_DINH = {"out", ".git", "__pycache__"}
KICH_THUOC_DOAN_BAM = 1024 * 1024
MAU_SHA256 = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")

DANH_SACH_TRANG_NHI_PHAN = {
    "ngoai/ZaloSync/ZaloSync.exe": "181eaff934620926c4518c44c9fcfff3b633214a258f1fb4cb363c981397f040",
}

LUAT = {
    "so_dai": {
        "mo_ta": "Số có từ 7 chữ số liền trở lên",
        "loai": "noi_dung",
        "mau": re.compile(r"(?<!\d)\d{7,}(?!\d)"),
    },
    "sdt_vn": {
        "mo_ta": "Số điện thoại Việt Nam",
        "loai": "noi_dung",
        "mau": re.compile(r"(?<!\d)(?:\+84|84|0)[\s.\-]?(?:3|5|7|8|9)(?:[\s.\-]?\d){8}(?!\d)"),
    },
    "email": {
        "mo_ta": "Địa chỉ email",
        "loai": "noi_dung",
        "mau": re.compile(
            r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}(?![A-Za-z0-9.\-])"
        ),
    },
    "duong_dan_o_dia": {
        "mo_ta": "Đường dẫn ổ đĩa tuyệt đối ngoài docs/",
        "loai": "noi_dung",
        "mau": re.compile(r"(?<![A-Za-z0-9_])[A-Z]:\\[^\s\"'`<>|]*"),
        "bo_qua_thu_muc": ("docs",),
    },
    "tu_khoa_nhay_cam": {
        "mo_ta": "Từ khoá nhạy cảm kèm giá trị",
        "loai": "noi_dung",
        "mau": re.compile(
            r"(?i)\b(token|password|api_key|secret)\b\s*[:=]\s*(?:[\"']([^\"'\s]{3,})[\"']|([A-Za-z0-9_\-./+]{4,}))"
        ),
        "gia_tri_bo_qua": {
            "none", "null", "true", "false", "str", "int", "bool",
            "dict", "list", "any", "optional", "required", "example", "placeholder",
        },
    },
    "dau_du_an": {
        "mo_ta": "Tên người/dự án/công ty theo --dau",
        "loai": "dau",
    },
    "tep_nhay_cam": {
        "mo_ta": "Tệp cấu hình/bí mật (.env, *.local.json, tg_config*)",
        "loai": "ten_tep",
        "mau": re.compile(r"(?i)^(?:\.env(?:\..+)?|.*\.local\.json|tg_config.*)$"),
    },
    "tep_nhi_phan_ben_thu_ba": {
        "mo_ta": "Tệp thực thi, macro hoặc thư viện bên thứ ba (exe/dll/xla/vlx/macro)",
        "loai": "duoi_tep",
        "duoi": {".exe", ".dll", ".xla", ".xlam", ".vlx", ".xlsm", ".docm", ".dotm", ".pptm", ".fas", ".arx"},
    },
}


@dataclass(frozen=True)
class ViPham:
    tep: str
    dong: int
    luat: str
    trich: str


def che_trich(luat, match_or_text):
    """Che phần nhạy cảm trước khi in ra báo cáo."""
    if isinstance(match_or_text, re.Match):
        text = match_or_text.group(0)
    else:
        text = str(match_or_text)

    if luat == "so_dai":
        if len(text) <= 4:
            return "*" * len(text)
        return f"{text[:2]}{'*' * (len(text) - 4)}{text[-2:]}"

    if luat == "sdt_vn":
        so = re.sub(r"\D", "", text)
        if len(so) <= 5:
            return "*" * len(so)
        return f"{so[:3]}{'*' * (len(so) - 5)}{so[-2:]}"

    if luat == "email":
        local, _, domain = text.partition("@")
        dau = local[:1] if local else ""
        _, _, tld = domain.rpartition(".")
        return f"{dau}***@***.{tld}" if tld else f"{dau}***@***"

    if luat == "duong_dan_o_dia":
        return f"{text[:3]}***"

    if luat == "tu_khoa_nhay_cam":
        khoa = match_or_text.group(1) if isinstance(match_or_text, re.Match) else text.split("=")[0].strip()
        return f"{khoa}=***"

    if luat == "dau_du_an":
        s = text.strip()
        return (s[:1] + "***") if s else "***"

    if luat in ("tep_nhay_cam", "tep_nhi_phan_ben_thu_ba"):
        return text

    return "***"


def bam_sha256_theo_doan(tep, kich_thuoc_doan=KICH_THUOC_DOAN_BAM):
    """Tính mã băm SHA-256 của tệp theo từng đoạn để không nạp cả tệp lớn vào RAM."""
    h = hashlib.sha256()
    with Path(tep).open("rb") as stream:
        while True:
            doan = stream.read(kich_thuoc_doan)
            if not doan:
                break
            h.update(doan)
    return h.hexdigest().lower()


def _doc_van_ban(tep):
    """Đọc tệp văn bản theo dòng; trả về None nếu là tệp nhị phân."""
    with tep.open("rb") as stream:
        dau = stream.read(8192)
        if b"\x00" in dau and not dau.startswith((b"\xff\xfe", b"\xfe\xff")):
            return None
        data = dau + stream.read()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            text = data.decode("utf-16")
        except UnicodeError:
            return None
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError:
            return None
    if any(ord(c) < 32 and c not in "\n\r\t\f" for c in text):
        return None
    return text.splitlines()


def _la_trong_thu_muc(rel_parts, ds_thu_muc):
    return bool(rel_parts) and rel_parts[0].lower() in {x.lower() for x in ds_thu_muc}


def quet_repo(goc, *, dau=None, bo_qua_thu_muc=None, bo_qua_tep=(), danh_sach_trang=None):
    """Quét chỉ đọc toàn bộ repo và trả về danh sách ViPham."""
    goc_path = Path(goc).resolve()
    if not goc_path.exists():
        raise FileNotFoundError(goc_path)

    bo_qua_dir = set(THU_MUC_BO_QUA_MAC_DINH if bo_qua_thu_muc is None else bo_qua_thu_muc)
    bo_qua_files = {Path(p).resolve() for p in bo_qua_tep}
    ds_trang = DANH_SACH_TRANG_NHI_PHAN if danh_sach_trang is None else danh_sach_trang
    ds_trang_chuan = {k.replace("\\", "/").lower(): v.lower() for k, v in ds_trang.items()}

    cam = {}
    cho_phep = set()
    if dau is not None:
        cam = {chuan_hoa(x): x for x in reversed(dau["cam"])}
        cho_phep = set(map(chuan_hoa, dau["cho_phep"]))

    ket_qua = []
    loi_doc = []

    def kiem_dau(rel_str, dong, text):
        if not cam or not text:
            return
        chuan = chuan_hoa(text)
        mien = [k for cum in cho_phep for k in _khoang(chuan, cum)]
        for khoa, cum in cam.items():
            for a, b in _khoang(chuan, khoa):
                if not any(m <= a and b <= n for m, n in mien):
                    ket_qua.append(ViPham(rel_str, dong, "dau_du_an", che_trich("dau_du_an", cum)))
                    break

    for root, dirs, files in os.walk(goc_path, onerror=lambda exc: loi_doc.append(str(exc))):
        root_path = Path(root)
        dirs[:] = sorted(
            d for d in dirs
            if d not in bo_qua_dir
            and not (root_path / d).is_symlink()
            and not (root_path / d).is_junction()
        )
        for ten in sorted(files):
            tep = root_path / ten
            if tep.is_symlink() or tep.resolve() in bo_qua_files:
                continue
            rel = tep.relative_to(goc_path)
            rel_str = rel.as_posix()
            rel_parts = rel.parts

            if LUAT["tep_nhay_cam"]["mau"].match(ten):
                ket_qua.append(ViPham(rel_str, 0, "tep_nhay_cam", che_trich("tep_nhay_cam", ten)))

            if tep.suffix.lower() in LUAT["tep_nhi_phan_ben_thu_ba"]["duoi"]:
                ma_cho_phep = ds_trang_chuan.get(rel_str.lower())
                if ma_cho_phep is not None:
                    try:
                        ma_thuc = bam_sha256_theo_doan(tep)
                    except OSError as exc:
                        loi_doc.append(f"{rel_str} | {exc}")
                        continue
                    if ma_thuc == ma_cho_phep:
                        kiem_dau(rel_str, 0, ten)
                        continue
                ket_qua.append(
                    ViPham(rel_str, 0, "tep_nhi_phan_ben_thu_ba", che_trich("tep_nhi_phan_ben_thu_ba", ten))
                )
                kiem_dau(rel_str, 0, ten)
                continue

            kiem_dau(rel_str, 0, ten)

            try:
                cac_dong = _doc_van_ban(tep)
            except OSError as exc:
                loi_doc.append(f"{rel_str} | {exc}")
                continue
            if cac_dong is None:
                continue

            for idx, dong in enumerate(cac_dong, 1):
                mien_sha256 = [m.span() for m in MAU_SHA256.finditer(dong)]
                for ten_luat, spec in LUAT.items():
                    if spec["loai"] != "noi_dung":
                        continue
                    if "bo_qua_thu_muc" in spec and _la_trong_thu_muc(rel_parts, spec["bo_qua_thu_muc"]):
                        continue
                    for m in spec["mau"].finditer(dong):
                        if ten_luat == "so_dai" and any(a <= m.start() and m.end() <= b for a, b in mien_sha256):
                            continue
                        if ten_luat == "tu_khoa_nhay_cam":
                            val = (m.group(2) or m.group(3) or "").strip().lower()
                            if val in spec["gia_tri_bo_qua"]:
                                continue
                        ket_qua.append(ViPham(rel_str, idx, ten_luat, che_trich(ten_luat, m)))
                kiem_dau(rel_str, idx, dong)

    return ket_qua, loi_doc


def dinh_dang_bang(vi_pham):
    dong = ["tệp:dòng | luật | trích đã che", "--- | --- | ---"]
    for vp in vi_pham:
        dong.append(f"{vp.tep}:{vp.dong} | {vp.luat} | {vp.trich}")
    return "\n".join(dong)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("duong_dan", nargs="?", type=Path, default=Path("."))
    parser.add_argument("--dau", type=Path, help="Tệp JSON chứa cam và cho_phep (như project_contamination_guard.py)")
    args = parser.parse_args(argv)

    try:
        dau = doc_dau(args.dau) if args.dau else None
        bo_qua_tep = (args.dau,) if args.dau else ()
        vi_pham, loi_doc = quet_repo(args.duong_dan, dau=dau, bo_qua_tep=bo_qua_tep)
    except (OSError, ValueError) as exc:
        print(f"Lỗi | {exc}", file=sys.stderr)
        return 2

    if vi_pham:
        print(dinh_dang_bang(vi_pham))
    else:
        print("Sạch: 0 vi phạm.")

    for msg in loi_doc:
        print(f"Lỗi đọc | {msg}", file=sys.stderr)

    print(f"Tổng: {len(vi_pham)} vi phạm | {len(loi_doc)} lỗi đọc")
    return 1 if vi_pham else (2 if loi_doc else 0)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
