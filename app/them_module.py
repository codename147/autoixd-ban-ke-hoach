"""Thêm module: đọc code của người dùng, nhờ AI đề xuất thẻ module kiểu chạy lệnh, ghi vào AutoIXD.

Không sửa code của người dùng: module mới chỉ là một thư mục `modules_nguoi_dung\\<id>\\module.json`
trỏ tới lệnh chạy code đó. AI chỉ nhận phần trích văn bản từ thư mục đã chọn.
"""

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

NHOM = ("QS", "KCS", "Nội nghiệp", "Khác")
MAU_ID = re.compile(r"[a-z][a-z0-9_]{0,63}")
CHUONG_TRINH = {"python", "pythonw", "py", "node"}
CO_CHAY_MA_TRUC_TIEP = {"-c", "-e", "--eval", "-m", "-p", "--print", "-i", "--interactive",
                        "-r", "--require", "--import", "--loader", "--experimental-loader", "--env-file"}
KHOA_DE_XUAT = threading.Lock()  # mỗi lần chỉ một yêu cầu AI đọc code
THU_MUC_CAM = {".ssh", ".aws", ".gnupg", ".config", "appdata", ".claude", ".gemini", "windows", "program files",
               "program files (x86)", "programdata", "$recycle.bin", "system volume information"}
MAU_BI_MAT_TRONG_CODE = re.compile(
    r"(?i)((?:password|passwd|secret|token|api[_-]?key|authorization|private[_-]?key)[\w\-]*[\"']?\s*[:=]\s*[\"']?)([^\s\"',;]{6,})")
MAU_KHOA_DAI = re.compile(r"sk-[A-Za-z0-9_\-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|xox[abpr]-[A-Za-z0-9\-]{10,}")
KHOA_RIENG_TU = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")

BO_QUA_THU_MUC = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build",
    ".idea", ".vscode", "out", "_rac", ".pytest_cache", ".mypy_cache",
}
TEN_BI_MAT = {
    ".env", ".credentials.json", "session.json", "api_key.txt", "credentials.csv", "tg_config.local.json",
    "webshare_proxies.txt", "danh_sach_dang_nhap_memu.csv", "book1.xlsx",
}
MAU_TEN_NHAY_CAM = re.compile(r"(secret|password|passwd|token|credential|api[_-]?key|private[_-]?key)|\.(pem|key|pfx|p12)$|^\.env", re.I)
DUOI_DOC = {".py", ".js", ".mjs", ".json", ".md", ".txt", ".bat", ".cmd", ".ps1", ".toml", ".cfg", ".ini",
            ".yml", ".yaml", ".html", ".lsp", ".csv"}
TEN_UU_TIEN = re.compile(r"^(readme|package|requirements|pyproject|main|app|server|run|chay|index|__main__|may_chu|start)", re.I)

MAX_LIET_KE = 300
MAX_TEP_DOC = 14
MAX_MOI_TEP = 8000
MAX_TONG = 60000
MAX_DUNG_LUONG_TEP = 1024 * 1024


class LoiThemModule(ValueError):
    pass


def la_ten_nhay_cam(ten):
    thap = ten.lower()
    return thap in TEN_BI_MAT or bool(MAU_TEN_NHAY_CAM.search(ten))


def _kiem_thu_muc(duong_dan):
    if not isinstance(duong_dan, str) or not duong_dan.strip() or "\x00" in duong_dan:
        raise LoiThemModule("Hãy chọn thư mục chứa code.")
    p = Path(duong_dan.strip())
    if not p.is_absolute() or ".." in p.parts or str(p).startswith("\\\\"):
        raise LoiThemModule("Hãy nhập đường dẫn tuyệt đối trên ổ đĩa của máy này.")
    try:
        if not p.is_dir():
            raise LoiThemModule("Không tìm thấy thư mục này.")
        p = p.resolve()
    except OSError as exc:
        raise LoiThemModule("Không mở được thư mục này.") from exc
    if len(p.parts) <= 1 or {x.lower() for x in p.parts[1:]} & THU_MUC_CAM:
        raise LoiThemModule("Không đọc ổ đĩa gốc, thư mục hệ thống hoặc thư mục cấu hình cá nhân. Hãy chọn thư mục chứa code.")
    return p


def che_bi_mat(van_ban):
    """Che giá trị giống khoá/mật khẩu trong code trước khi gửi cho AI. Trả None nếu tệp chứa khoá riêng."""
    if KHOA_RIENG_TU.search(van_ban):
        return None
    van_ban = MAU_BI_MAT_TRONG_CODE.sub(lambda m: m.group(1) + "***", van_ban)
    return MAU_KHOA_DAI.sub("***", van_ban)


def doc_thu_muc(duong_dan):
    """Liệt kê tệp và trích nội dung các tệp văn bản chính, bỏ qua tệp nhạy cảm."""
    goc = _kiem_thu_muc(duong_dan)
    cay, ung_vien, tong_so = [], [], 0
    for thu_muc, ten_con, ten_tep in os.walk(goc, onerror=lambda _e: None):
        ten_con[:] = sorted(d for d in ten_con if d.lower() not in BO_QUA_THU_MUC and not la_ten_nhay_cam(d))
        for ten in sorted(ten_tep):
            if la_ten_nhay_cam(ten):
                continue
            tong_so += 1
            tep = Path(thu_muc) / ten
            rel = tep.relative_to(goc).as_posix()
            if len(cay) < MAX_LIET_KE:
                cay.append(rel)
            if tep.suffix.lower() in DUOI_DOC:
                try:
                    dung_luong = tep.stat().st_size
                except OSError:
                    continue
                if dung_luong <= MAX_DUNG_LUONG_TEP:
                    sau = rel.count("/")
                    ung_vien.append((0 if TEN_UU_TIEN.match(ten) else 1, sau, dung_luong, rel, tep))
    ung_vien.sort(key=lambda x: x[:4])
    doan, tong = [], 0
    for _, _, _, rel, tep in ung_vien[:MAX_TEP_DOC]:
        try:
            van_ban = tep.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        van_ban = che_bi_mat(van_ban[:MAX_MOI_TEP])
        if van_ban is None:
            continue
        if tong + len(van_ban) > MAX_TONG:
            van_ban = van_ban[:max(0, MAX_TONG - tong)]
        if not van_ban:
            break
        doan.append({"tep": rel, "noi_dung": van_ban})
        tong += len(van_ban)
    if not cay:
        raise LoiThemModule("Thư mục này không có tệp nào đọc được.")
    return {"goc": str(goc), "ten_thu_muc": goc.name, "cay": cay, "so_tep": tong_so,
            "bi_cat": tong_so > len(cay), "doan": doan}


def tao_prompt(tt):
    khung = {
        "phu_hop": "true nếu code này chạy được như một ứng dụng có giao diện web tại http://127.0.0.1:<cổng>; false nếu không",
        "ly_do": "một câu giải thích vì sao phù hợp hoặc chưa phù hợp (tiếng Việt)",
        "id": "mã module: chữ thường, số, dấu gạch dưới, bắt đầu bằng chữ (ví dụ cat_thep_ngoai)",
        "ten": "tên hiển thị ngắn, tiếng Việt",
        "nhom": "một trong: QS, KCS, Nội nghiệp, Khác",
        "mo_ta": "1 đến 2 câu mô tả module làm gì",
        "lenh": "danh sách đối số của lệnh chạy, ví dụ [\"python\", \"-u\", \"app.py\"]; chương trình chỉ được là python, py hoặc node; "
                "đường dẫn tệp viết tương đối so với thư mục code; KHÔNG dùng -c, -e, -m",
        "cong": "cổng TCP ứng dụng lắng nghe trên 127.0.0.1 (số nguyên 1024 đến 65535, khác 8765)",
        "ghi_chu": "lưu ý khi chạy (thư viện cần cài, tham số cần nhập...)",
    }
    cay = "\n".join(tt["cay"])
    doan = "\n\n".join(f"### {d['tep']}\n```\n{d['noi_dung']}\n```" for d in tt["doan"])
    return (
        "Bạn giúp tích hợp một ứng dụng của người dùng vào AutoIXD (kiểu module chạy lệnh).\n"
        "Chỉ dựa vào nội dung bên dưới. Không bịa tệp hay cổng không có trong code. "
        "Nếu không xác định được cổng hoặc cách chạy thì đặt phu_hop = false và nêu lý do.\n"
        "Không đề xuất sửa code của người dùng.\n\n"
        f"Thư mục: {tt['ten_thu_muc']} ({tt['so_tep']} tệp"
        f"{', danh sách bị cắt bớt' if tt['bi_cat'] else ''})\n\n"
        f"## Danh sách tệp\n{cay}\n\n## Nội dung các tệp chính\n{doan}\n\n"
        "## Trả lời\nChỉ trả đúng MỘT khối JSON, không giải thích thêm, theo khung sau (giá trị là mô tả):\n"
        + json.dumps(khung, ensure_ascii=False, indent=2)
    )


def _chuan_id(ma, ten_thu_muc, da_co):
    ma = ma if isinstance(ma, str) else ""
    ma = re.sub(r"_+", "_", re.sub(r"[^a-z0-9_]", "_", ma.strip().lower())).strip("_")
    if not MAU_ID.fullmatch(ma):
        ma = re.sub(r"[^a-z0-9_]", "_", ten_thu_muc.lower()).strip("_")
        ma = ma if MAU_ID.fullmatch(ma) else "module_" + ma
    ma = ma[:60]
    goc, so = ma, 2
    while ma in da_co:
        ma = f"{goc}_{so}"
        so += 1
    return ma


def kiem_de_xuat(du_lieu, tt, cong_may_chu, ma_da_co=()):
    """Kiểm và chuẩn hoá câu trả lời của AI; không tin dữ liệu AI trả về."""
    if not isinstance(du_lieu, dict):
        raise LoiThemModule("AI không trả về đề xuất hợp lệ.")
    phu_hop = du_lieu.get("phu_hop")
    if type(phu_hop) is not bool:
        raise LoiThemModule("AI không nói rõ code có phù hợp hay không.")
    ly_do = str(du_lieu.get("ly_do") or "")[:400]
    if not phu_hop:
        return {"phu_hop": False, "ly_do": ly_do or "Code này chưa phù hợp kiểu chạy lệnh."}

    ten = str(du_lieu.get("ten") or "").strip()[:80] or tt["ten_thu_muc"]
    nhom = du_lieu.get("nhom") if du_lieu.get("nhom") in NHOM else "Khác"
    mo_ta = str(du_lieu.get("mo_ta") or "").strip()[:300] or f"Ứng dụng từ thư mục {tt['ten_thu_muc']}."
    lenh = du_lieu.get("lenh")
    if (not isinstance(lenh, list) or not 1 <= len(lenh) <= 12
            or not all(isinstance(a, str) and a and len(a) <= 260 and not re.search(r"[\x00-\x1f]", a) for a in lenh)):
        raise LoiThemModule("Lệnh chạy AI đề xuất không hợp lệ.")
    chuong_trinh = Path(lenh[0]).name.lower().removesuffix(".exe")
    if chuong_trinh not in CHUONG_TRINH or lenh[0] != Path(lenh[0]).name:
        raise LoiThemModule("Lệnh chỉ được bắt đầu bằng python, py hoặc node.")
    if any(a.lower() in CO_CHAY_MA_TRUC_TIEP for a in lenh[1:]):
        raise LoiThemModule("Không nhận lệnh chạy mã trực tiếp (-c, -e, -m). Hãy dùng đường dẫn tệp.")
    goc = Path(tt["goc"])
    lenh_tuyet_doi = [lenh[0]]
    for a in lenh[1:]:
        if a.startswith("-"):
            lenh_tuyet_doi.append(a)
            continue
        p = Path(a)
        if ".." in p.parts:
            raise LoiThemModule("Đường dẫn trong lệnh không được chứa '..'.")
        dich = p if p.is_absolute() else goc / p
        if dich.exists():
            try:
                dich = dich.resolve()
                dich.relative_to(goc)
            except (OSError, ValueError) as exc:
                raise LoiThemModule("Lệnh trỏ ra ngoài thư mục code đã chọn.") from exc
            lenh_tuyet_doi.append(str(dich))
        else:
            lenh_tuyet_doi.append(a)
    if not any(Path(a).is_absolute() for a in lenh_tuyet_doi[1:]):
        raise LoiThemModule("Không tìm thấy tệp để chạy trong thư mục đã chọn.")
    cong = du_lieu.get("cong")
    if type(cong) is not int or not 1024 <= cong <= 65535 or cong in (8765, cong_may_chu):
        raise LoiThemModule("Cổng AI đề xuất không hợp lệ (cần 1024 đến 65535, khác cổng của AutoIXD).")
    return {
        "phu_hop": True, "ly_do": ly_do, "id": _chuan_id(du_lieu.get("id"), tt["ten_thu_muc"], set(ma_da_co)),
        "ten": ten, "nhom": nhom, "mo_ta": mo_ta, "lenh": lenh_tuyet_doi, "cong": cong,
        "ghi_chu": str(du_lieu.get("ghi_chu") or "")[:400],
    }


def chuan_hoa_de_xuat_nguoi_dung(du_lieu, cong_may_chu, ma_da_co=(), thu_muc_nguon=None):
    """Kiểm đề xuất người dùng đã xem/sửa trên giao diện trước khi ghi."""
    if not isinstance(du_lieu, dict):
        raise LoiThemModule("Đề xuất không hợp lệ.")
    ma = du_lieu.get("id")
    if not isinstance(ma, str) or not MAU_ID.fullmatch(ma):
        raise LoiThemModule("Mã module chỉ dùng chữ thường, số, gạch dưới và bắt đầu bằng chữ.")
    if ma in set(ma_da_co):
        raise LoiThemModule(f"Đã có module mã {ma}. Hãy đổi mã khác.")
    ten = du_lieu.get("ten")
    mo_ta = du_lieu.get("mo_ta")
    if not isinstance(ten, str) or not ten.strip() or len(ten) > 80:
        raise LoiThemModule("Hãy nhập tên module (tối đa 80 ký tự).")
    if not isinstance(mo_ta, str) or not mo_ta.strip() or len(mo_ta) > 300:
        raise LoiThemModule("Hãy nhập mô tả module (tối đa 300 ký tự).")
    if du_lieu.get("nhom") not in NHOM:
        raise LoiThemModule("Nhóm phải là QS, KCS, Nội nghiệp hoặc Khác.")
    lenh = du_lieu.get("lenh")
    if (not isinstance(lenh, list) or not 2 <= len(lenh) <= 12
            or not all(isinstance(a, str) and a and len(a) <= 260 and not re.search(r"[\x00-\x1f]", a) for a in lenh)):
        raise LoiThemModule("Lệnh chạy không hợp lệ.")
    if Path(lenh[0]).name.lower().removesuffix(".exe") not in CHUONG_TRINH or lenh[0] != Path(lenh[0]).name:
        raise LoiThemModule("Lệnh chỉ được bắt đầu bằng python, py hoặc node.")
    if any(a.lower() in CO_CHAY_MA_TRUC_TIEP for a in lenh[1:]):
        raise LoiThemModule("Không nhận lệnh chạy mã trực tiếp (-c, -e, -m).")
    tep_chay = [a for a in lenh[1:] if not a.startswith("-")]
    if not tep_chay or not (Path(tep_chay[0]).is_absolute() and Path(tep_chay[0]).exists()):
        raise LoiThemModule("Tệp chạy phải là đường dẫn tuyệt đối đang tồn tại.")
    if thu_muc_nguon is not None:
        goc = Path(thu_muc_nguon).resolve()
        for a in tep_chay:
            if Path(a).is_absolute():
                try:
                    Path(a).resolve().relative_to(goc)
                except (OSError, ValueError) as exc:
                    raise LoiThemModule("Tệp trong lệnh phải nằm trong thư mục code đã chọn.") from exc
    cong = du_lieu.get("cong")
    if type(cong) is not int or not 1024 <= cong <= 65535 or cong in (8765, cong_may_chu):
        raise LoiThemModule("Cổng không hợp lệ (1024 đến 65535, khác cổng của AutoIXD).")
    return {"id": ma, "ten": ten.strip(), "mo_ta": mo_ta.strip(), "nhom": du_lieu["nhom"], "lenh": lenh,
            "cong": cong}


def ghi_module(de_xuat, thu_muc_nguon, goc_nguoi_dung):
    """Tạo thư mục module (không ghi đè), trả đường dẫn thư mục module."""
    from app import quan_ly_module

    manifest = {
        "id": de_xuat["id"], "ten": de_xuat["ten"], "phien_ban": "1.0", "hop_dong": "1",
        "mo_ta": de_xuat["mo_ta"], "nhom": de_xuat["nhom"],
        "chay": {"lenh": de_xuat["lenh"], "dia_chi": f"http://127.0.0.1:{de_xuat['cong']}"},
        "bat_mac_dinh": False,
    }
    thu_muc = Path(goc_nguoi_dung) / de_xuat["id"]
    quan_ly_module.kiem_manifest(manifest, de_xuat["id"], thu_muc)  # ném ValueError nếu manifest sai
    thu_muc.mkdir(parents=True, exist_ok=False)
    with (thu_muc / "module.json").open("x", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    with (thu_muc / "NGUON.txt").open("x", encoding="utf-8") as f:
        f.write(f"Thêm ngày {datetime.now():%d/%m/%Y %H:%M}\nThư mục code: {thu_muc_nguon}\n")
    return thu_muc
