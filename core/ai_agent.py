"""Lõi cấu hình và tiến trình cho các agent dòng lệnh trên máy."""

import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import threading
import time


MODELS = {
    "claude": ("sonnet", "opus", "haiku", "claude-sonnet-4-6", "claude-opus-4-6", "claude-haiku-4-5"),
    "codex": ("gpt-6.2-sol", "gpt-6.2-astra", "o3", "o4-mini", "gpt-5", "gpt-5-codex"),
    "agy": ("gemini-4-neon-medium", "gemini-4-neon-high", "gemini-4-neon-low", "gemini-4-neon-xhigh",
            "gemini-helium-medium", "gemini-helium-high", "gemini-helium-low",
            "gemini-4-carbon-medium", "gemini-4-carbon-high"),
}
# Agent có lệnh liệt kê model; danh sách lấy được lưu lại và dùng thay MODELS (nút "Cập nhật danh sách model").
LENH_DS_MODEL = {"agy": ("agy", "models")}
DONG_MODEL = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._:/@+-]{0,99})(?:\t|\s{2,}|$)")
AGENTS = {
    "claude": ("Claude Code", ("claude", "-p", "--output-format", "stream-json", "--verbose", "--model", "{model}")),
    "codex": ("ChatGPT (Codex)", ("codex", "exec", "-m", "{model}", "-c", "windows.sandbox=unelevated",
                        "--sandbox", "read-only", "--skip-git-repo-check", "-")),
    "agy": ("Gemini CLI / Antigravity", ("agy", "-p", "Doc PROMPT.md trong thu muc hien tai va lam dung theo do.",
                    "--model", "{model}", "--print-timeout", "{thoi_han}s")),
}
MAC_DINH = {"bat": False, "model": "", "thoi_han_bang": 600, "thoi_han_ban_ve": 1800}
MANG_MAC_DINH = {"may_chu": "1.1.1.1", "cong": 443}
MAX_JSON = 512 * 1024
MAX_STDOUT = 4 * 1024 * 1024
MODEL = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,99})?")
_cache = {}
_khoa_cache = threading.Lock()


class LoiAI(ValueError):
    pass


def kiem_model(model):
    if not isinstance(model, str) or not MODEL.fullmatch(model):
        raise LoiAI("Model không hợp lệ.")
    return model


def tuy_chon(raw):
    if not isinstance(raw, dict) or raw.keys() - MAC_DINH.keys():
        raise LoiAI("Tùy chọn agent không hợp lệ.")
    if "bat" in raw and type(raw["bat"]) is not bool:
        raise LoiAI("Hãy chọn Bật hoặc Tắt.")
    if "model" in raw:
        kiem_model(raw["model"])
    for khoa in ("thoi_han_bang", "thoi_han_ban_ve"):
        if khoa in raw and (type(raw[khoa]) is not int or not 1 <= raw[khoa] <= 3600):
            raise LoiAI("Thời hạn agent phải từ 1 đến 3.600 giây.")
    return raw


def cai_dat(cau_hinh, ma):
    raw = cau_hinh.get("ai_agent", {})
    try:
        return MAC_DINH | tuy_chon(raw.get(ma, {}) if isinstance(raw, dict) else {})
    except LoiAI:
        return MAC_DINH.copy()


def tuy_chon_mang(raw):
    if not isinstance(raw, dict) or set(raw) != set(MANG_MAC_DINH):
        raise LoiAI("Cần địa chỉ máy chủ và cổng kiểm tra mạng.")
    may, cong = raw["may_chu"], raw["cong"]
    if (not isinstance(may, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.:-]{0,252}", may)
            or type(cong) is not int or not 1 <= cong <= 65535):
        raise LoiAI("Địa chỉ kiểm tra mạng không hợp lệ.")
    return raw


def kiem_mang(may, cong):
    try:
        with socket.create_connection((may, cong), timeout=1.5):
            return True
    except OSError:
        return False


def dung_lenh(mau, model, thoi_han):
    model = kiem_model(model)
    lenh = []
    for doi_so in mau:
        if doi_so == "{model}" and not model:
            if lenh and lenh[-1] in ("--model", "-m"):
                lenh.pop()
        else:
            lenh.append(doi_so.replace("{model}", model).replace("{thoi_han}", str(thoi_han)))
    return lenh


class _JobWindows:
    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w

        self.k32 = k32 = c.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
        k32.CreateJobObjectW.restype = w.HANDLE
        k32.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        k32.AssignProcessToJobObject.restype = w.BOOL
        k32.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        k32.TerminateJobObject.restype = w.BOOL
        k32.CloseHandle.argtypes = [w.HANDLE]
        k32.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
        k32.SetInformationJobObject.restype = w.BOOL

        class GioiHan(c.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
            _fields_ = [("thoi_gian", c.c_int64 * 2), ("co", w.DWORD), ("bo_nho_lam_viec", c.c_size_t * 2),
                        ("so_tien_trinh", w.DWORD), ("affinity", c.c_size_t), ("uu_tien", w.DWORD * 2),
                        ("io", c.c_uint64 * 6), ("bo_nho", c.c_size_t * 4)]

        self.handle = k32.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError("Không tạo được nhóm tiến trình.")
        # KILL_ON_JOB_CLOSE: tiến trình giữ job chết đột ngột thì Windows diệt cả cây con.
        gioi_han = GioiHan(co=0x2000)
        if not k32.SetInformationJobObject(self.handle, 9, c.byref(gioi_han), c.sizeof(gioi_han)):
            k32.CloseHandle(self.handle)
            raise OSError("Không cấu hình được nhóm tiến trình.")

    def gan(self, proc):
        if not self.k32.AssignProcessToJobObject(self.handle, int(proc._handle)):
            raise OSError("Không gán được nhóm tiến trình.")

    def dung(self):
        self.k32.TerminateJobObject(self.handle, 1)

    def dong(self):
        self.k32.CloseHandle(self.handle)


def _mo(lenh, **kw):
    if os.name != "nt":
        return subprocess.Popen(lenh, start_new_session=True, **kw), None

    import ctypes as c
    from ctypes import wintypes as w

    job = _JobWindows()
    proc = None
    try:
        resume = c.WinDLL("ntdll").NtResumeProcess
        resume.argtypes = [w.HANDLE]
        resume.restype = c.c_long
        proc = subprocess.Popen(lenh, creationflags=subprocess.CREATE_NO_WINDOW | 4, **kw)
        job.gan(proc)
        if resume(int(proc._handle)) != 0:
            raise OSError("Không tiếp tục được tiến trình.")
        return proc, job
    except BaseException:
        if proc is not None:
            proc.kill()
            proc.wait()
        job.dong()
        raise


def _moi_truong():
    return {k: v for k, v in os.environ.items()
            if not k.upper().startswith(("TG_", "TELEGRAM_", "AWS_", "GH_", "GITHUB_"))}


def chay_lenh(lenh, stdin, thu_muc, thoi_han, dung=None, gioi_han=MAX_STDOUT):
    """Đọc stdout theo giới hạn cứng và dọn cả nhóm tiến trình khi đóng."""
    exe = shutil.which(lenh[0])
    if not exe:
        raise LoiAI("Không tìm thấy lệnh trên máy.")
    if exe.lower().endswith((".cmd", ".bat")) and any(re.search(r'[&|<>^%!"\r\n]', x) for x in lenh[1:]):
        raise LoiAI("Đối số của agent không hợp lệ.")
    try:
        proc, job = _mo([exe, *lenh[1:]], cwd=thu_muc, stdin=stdin, stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL, env=_moi_truong())
    except OSError as exc:
        raise LoiAI("Không khởi động được agent.") from exc
    stdout = bytearray()
    doc_xong = threading.Event()

    def doc():
        try:
            while len(stdout) <= gioi_han:
                khoi = proc.stdout.read1(min(65536, gioi_han + 1 - len(stdout)))
                if not khoi:
                    break
                stdout.extend(khoi)
        finally:
            doc_xong.set()

    luong = threading.Thread(target=doc, daemon=True)
    luong.start()
    han = time.monotonic() + thoi_han
    try:
        while True:
            if dung is not None and dung.is_set():
                raise LoiAI("Đã dừng kiểm tra.")
            if len(stdout) > gioi_han:
                raise LoiAI("Kết quả agent vượt giới hạn dung lượng.")
            if doc_xong.is_set() and proc.poll() is not None:
                if proc.returncode:
                    raise LoiAI(f"Agent kết thúc với mã lỗi {proc.returncode}.")
                return bytes(stdout)
            if time.monotonic() >= han:
                raise LoiAI("Agent đã quá thời hạn kiểm tra.")
            time.sleep(0.03)
    finally:
        if job:
            job.dung()
            job.dong()
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        luong.join(timeout=1)
        if not luong.is_alive():
            proc.stdout.close()


def kiem_cai_dat(ma, lam_moi=False):
    mau = AGENTS[ma][1]
    with _khoa_cache:
        cu = _cache.get(mau)
        if not lam_moi and cu and time.monotonic() - cu[0] < 30:
            return cu[1]
    lenh = [mau[0], "--version"]
    if len(mau) > 1 and mau[1].endswith(".py") and Path(mau[0]).stem.lower().startswith("python"):
        lenh.insert(1, mau[1])
    try:
        chay_lenh(lenh, subprocess.DEVNULL, None, 2, gioi_han=16 * 1024)
        co = True
    except (LoiAI, OSError, subprocess.TimeoutExpired):
        co = False
    with _khoa_cache:
        _cache[mau] = (time.monotonic(), co)
    return co


def doc_models_cli(stdout):
    """Tách mã model từ kết quả lệnh liệt kê (mỗi dòng: mã<TAB>tên); bỏ dòng tiêu đề/thông báo."""
    ds = []
    for dong in stdout.decode("utf-8", errors="replace").splitlines():
        khop = DONG_MODEL.match(dong)
        if khop and ("-" in khop.group(1) or "." in khop.group(1)) and khop.group(1) not in ds:
            ds.append(khop.group(1))
    return ds


def lay_models_cli(ma, thoi_han=40):
    """Hỏi CLI danh sách model hiện có. Chỉ agent có lệnh liệt kê (LENH_DS_MODEL)."""
    lenh = LENH_DS_MODEL.get(ma)
    if not lenh:
        raise LoiAI("Agent này không có lệnh liệt kê model.")
    ds = doc_models_cli(chay_lenh(lenh, subprocess.DEVNULL, None, thoi_han, gioi_han=256 * 1024))
    if not ds:
        raise LoiAI("Lệnh liệt kê model không trả về model nào.")
    return ds


def the_agent(cau_hinh, ma, lam_moi=False, models_luu=None):
    ten, _ = AGENTS[ma]
    cfg = cai_dat(cau_hinh, ma)
    co = kiem_cai_dat(ma, lam_moi)
    luu = (models_luu or {}).get(ma) or {}
    goc = tuple(luu.get("models") or ()) or MODELS.get(ma, ())
    return {"ma": ma, "ten": ten, **cfg, "bat": co and cfg["bat"], "co": co,
            "models": list(dict.fromkeys((*goc, *([cfg["model"]] if cfg["model"] else [])))),
            "cap_nhat_model": ma in LENH_DS_MODEL, "models_luc": luu.get("luc", "")}


def _json(chuoi):
    def doi_tuong(cap):
        ob = dict(cap)
        if len(ob) != len(cap):
            raise ValueError
        return ob

    def hang_so(_):
        raise ValueError

    return json.loads(chuoi, object_pairs_hook=doi_tuong, parse_constant=hang_so)


def doc_ket_qua(stdout, stream=False):
    if len(stdout) > MAX_STDOUT:
        raise LoiAI("Kết quả agent vượt giới hạn dung lượng.")
    try:
        if stream:
            ket_qua = None
            for dong in stdout.splitlines():
                if dong.strip():
                    obj = _json(dong)
                    if isinstance(obj, dict) and obj.get("type") == "result":
                        if ket_qua is not None or obj.get("is_error") or not isinstance(obj.get("result"), str):
                            raise ValueError
                        ket_qua = obj["result"].encode("utf-8")
            if ket_qua is not None:
                stdout = ket_qua
        if len(stdout) > MAX_JSON:
            raise LoiAI("JSON của agent vượt giới hạn dung lượng.")
        van = stdout.decode("utf-8-sig").strip()
        khung = re.fullmatch(r"```(?:json)?\s*\n(.*)\n```", van, re.S)  # agy hay bọc JSON trong khung markdown
        return _json(khung.group(1) if khung else van)
    except LoiAI:
        raise
    except (ValueError, RecursionError) as exc:
        raise LoiAI("Agent không trả về một khối JSON hợp lệ.") from exc


def chay_agent(ma, model, thu_muc, thoi_han, dung):
    lenh = dung_lenh(AGENTS[ma][1], model, thoi_han)
    with (thu_muc / "PROMPT.md").open("rb") as prompt:
        stdout = chay_lenh(lenh, prompt, thu_muc, thoi_han, dung)
    return doc_ket_qua(stdout, stream=ma == "claude")


def chay_prompt(ma, model, noi_dung_prompt, thu_muc, thoi_han=120, dung=None):
    """Ghi `PROMPT.md` trong thư mục làm việc tạm rồi gọi agent và trả JSON."""
    if ma not in AGENTS:
        raise LoiAI("Agent không hợp lệ.")
    if not isinstance(noi_dung_prompt, str) or not noi_dung_prompt.strip():
        raise LoiAI("Nội dung prompt không được rỗng.")
    goc = Path(thu_muc)
    goc.mkdir(parents=True, exist_ok=True)
    tep_prompt = goc / "PROMPT.md"
    tep_prompt.write_text(noi_dung_prompt, encoding="utf-8")
    return chay_agent(ma, model, goc, thoi_han, dung)
