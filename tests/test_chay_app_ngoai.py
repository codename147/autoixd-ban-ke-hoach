import ctypes
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch


GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from app import chay_app_ngoai


LANG_NGHE = """
import socket
def lang_nghe(cong):
    s = socket.socket()
    s.bind(('127.0.0.1', int(cong)))
    s.listen()
    return s
"""


class KiemChayAppNgoai(unittest.TestCase):
    def setUp(self):
        self.thu_muc = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def cong_trong(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    def tao_app(self, ma, cong):
        app = chay_app_ngoai.AppNgoai(
            self.thu_muc, [sys.executable, "-I", "-u", "-B", "-c", ma, str(cong)],
            cong,
        )
        self.addCleanup(app.tat)
        return app

    def cho_cong_dong(self, cong):
        han = time.monotonic() + 5
        while time.monotonic() < han:
            with socket.socket() as sock:
                sock.settimeout(0.1)
                if sock.connect_ex(("127.0.0.1", cong)) != 0:
                    return
            time.sleep(0.02)
        self.fail(f"Cổng {cong} vẫn còn mở.")

    @unittest.skipUnless(os.name == "nt", "Job Object chỉ có trên Windows.")
    def test_giet_cung_tien_trinh_cha_thi_ca_cay_app_chet(self):
        cong = self.cong_trong()
        tep_pid = self.thu_muc / "pid.txt"
        chau = LANG_NGHE + """
import sys, time
s = lang_nghe(sys.argv[1])
time.sleep(60)
"""
        con = f"""
import os, subprocess, sys, time
from pathlib import Path
p = subprocess.Popen([sys.executable, '-I', '-c', {chau!r}, sys.argv[1]])
Path('pid.txt').write_text(f'{{os.getpid()}} {{p.pid}}')
time.sleep(60)
"""
        cha = f"""
import sys, time
sys.path.insert(0, {str(GOC)!r})
from app import chay_app_ngoai
app = chay_app_ngoai.AppNgoai({str(self.thu_muc)!r}, [sys.executable, '-I', '-c', {con!r}, '{cong}'], {cong})
app.mo()
print('san_sang', flush=True)
time.sleep(60)
"""
        proc = subprocess.Popen([sys.executable, "-I", "-u", "-B", "-c", cha],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)

        def don():
            pids = tep_pid.read_text().split() if tep_pid.exists() else []
            for pid in [str(proc.pid), *pids]:
                subprocess.run(["taskkill", "/T", "/F", "/PID", pid], capture_output=True, timeout=5)
            proc.wait(timeout=5)
            proc.stdout.close()
            time.sleep(0.3)

        self.addCleanup(don)
        hen_gio = threading.Timer(20, proc.kill)
        hen_gio.start()
        self.addCleanup(hen_gio.cancel)
        self.assertEqual(proc.stdout.readline().strip(), b"san_sang")
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        cac_handle = [k32.OpenProcess(0x100000, False, int(pid)) for pid in tep_pid.read_text().split()]
        for handle in cac_handle:
            self.addCleanup(k32.CloseHandle, handle)
            self.assertTrue(handle)
        proc.kill()
        proc.wait(timeout=5)
        for ten, handle in zip(("app", "tiến trình cháu"), cac_handle):
            self.assertEqual(k32.WaitForSingleObject(handle, 5000), 0, f"{ten} vẫn sống")
        self.cho_cong_dong(cong)

    def test_cong_da_bi_chiem_khong_chay_lenh(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            cong = sock.getsockname()[1]
            app = self.tao_app("raise AssertionError('Khong duoc chay')", cong)
            with patch("subprocess.Popen") as popen:
                with self.assertRaisesRegex(chay_app_ngoai.LoiAppNgoai, "cổng đã có dịch vụ khác"):
                    app.mo()
            popen.assert_not_called()
            self.assertEqual(sock.getsockname()[1], cong)

    def test_thoat_som_bao_ma_va_dong_stderr_cuoi(self):
        app = self.tao_app("""
import sys
sys.stderr.write('x' * 200000 + '\\nDong loi cuoi\\n')
sys.exit(7)
""", self.cong_trong())
        with self.assertRaisesRegex(chay_app_ngoai.LoiAppNgoai, r"mã 7.*Dong loi cuoi"):
            app.mo()

    def test_che_tai_khoan_trong_dong_loi(self):
        app = self.tao_app("""
import sys
sys.stderr.write('Loi proxy http://nguoi:mat!khau' '@may:1\\n')
sys.exit(3)
""", self.cong_trong())
        with self.assertRaises(chay_app_ngoai.LoiAppNgoai) as loi:
            app.mo()
        self.assertNotIn("khau", str(loi.exception))
        self.assertEqual(app.trang_thai()["dong_loi_cuoi"], "Loi proxy http://***:***" "@may:1")

    def test_tien_trinh_thoat_khi_cong_la_cua_nguoi_khac_thi_khong_tra_ma(self):
        # Dịch vụ lạ chiếm cổng ngay sau bước kiểm cổng, app của mình thoát liền sau đó.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            app = self.tao_app("import sys, time; time.sleep(0.1); sys.exit(5)", sock.getsockname()[1])
            with patch.object(app, "_kiem_cong_trong"):
                with self.assertRaisesRegex(chay_app_ngoai.LoiAppNgoai, "mã 5"):
                    app.mo()
            self.assertNotIn("ma_phien", app.trang_thai())

    def test_mo_hai_lan_va_chi_truyen_bien_cho_phep(self):
        app = self.tao_app(LANG_NGHE + """
import json, os, sys, time
from pathlib import Path
with Path('lan_chay.txt').open('a') as f:
    f.write('chay\\n')
Path('bien.json').write_text(json.dumps(dict(os.environ)))
s = lang_nghe(sys.argv[1])
time.sleep(60)
""", self.cong_trong())
        danh_sach = ("SystemRoot", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP",
                     "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "SystemDrive")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "khoa-gia", "TELEGRAM_TOKEN": "khoa-gia",
                                     "DU_LIEU_MAU": "gia-tri", "AUTOIXD_GOC": "thu-muc-gia"}):
            mong_doi = {k.upper(): os.environ[k] for k in danh_sach if k in os.environ}
            with ThreadPoolExecutor(2) as pool:
                ma_phien, cung_phien = list(pool.map(lambda _: app.mo(), range(2)))
        self.assertTrue(ma_phien)
        self.assertEqual(cung_phien, ma_phien)
        self.assertEqual((self.thu_muc / "lan_chay.txt").read_text(), "chay\n")
        mong_doi["AUTOIXD_MA_PHIEN"] = ma_phien
        mong_doi["AUTOIXD_GOC"] = str(Path(__file__).resolve().parents[1])
        bien_con = json.loads((self.thu_muc / "bien.json").read_text())
        bien_con = {k.upper(): v for k, v in bien_con.items()}
        self.assertEqual(bien_con.keys(), mong_doi.keys())
        self.assertTrue(all(bien_con[k] == v for k, v in mong_doi.items()))

    def test_het_han_thi_dung_tien_trinh(self):
        app = self.tao_app("import time; time.sleep(60)", self.cong_trong())
        with patch.object(chay_app_ngoai, "THOI_HAN_MO", 0.3):
            for _ in range(2):
                with self.assertRaisesRegex(chay_app_ngoai.LoiAppNgoai, "mở cổng"):
                    app.mo()

    def test_tat_ca_cay_tien_trinh_va_mo_lai(self):
        cong, cong_con = self.cong_trong(), self.cong_trong()
        while cong_con == cong:
            cong_con = self.cong_trong()
        ma_con = LANG_NGHE + f"\nimport time\ns = lang_nghe({cong_con})\ntime.sleep(60)\n"
        app = self.tao_app(LANG_NGHE + f"""
import subprocess, sys, time
subprocess.Popen([sys.executable, '-I', '-B', '-c', {ma_con!r}])
with socket.socket() as thu:
    han = time.monotonic() + 5
    while thu.connect_ex(('127.0.0.1', {cong_con})) != 0:
        if time.monotonic() >= han:
            raise RuntimeError('Tien trinh con chua lang nghe')
        time.sleep(0.02)
s = lang_nghe(sys.argv[1])
time.sleep(60)
""", cong)
        ma_phien = app.mo()
        app.tat()
        self.cho_cong_dong(cong)
        self.cho_cong_dong(cong_con)
        self.assertNotEqual(app.mo(), ma_phien)
