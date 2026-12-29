"""Kiểm thử Phase 2: hộp thoại duyệt thư mục Base Request & redesign Sổ tin công trường."""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from openpyxl import load_workbook

GOC = Path(__file__).resolve().parents[1]
if str(GOC) not in sys.path:
    sys.path.insert(0, str(GOC))

from app.may_chu import tao_may_chu


def _bao_cao_zalo_mau(ngay: str) -> str:
    d = "/".join(reversed(ngay.split("-")))
    return "\n".join(
        [
            f"# Báo cáo tổng hợp ngày {ngay}",
            "",
            "#### 📌 [nhom_a] Nhóm Cầu Km19",
            f'- `08:15 {d}` **NGUOI_A**: "Đổ bê tông bệ trụ T1 đạt 25 m3"',
            f'- `09:40 {d}` **NGUOI_B**: "Nghiệm thu cốt thép xà mũ T1 với TVGS"',
            "",
            "#### 📌 [nhom_b] Nhóm Hầm Km51",
            f'- `08:55 {d}` **NGUOI_C**: "Nhập vật tư 15 tấn thép D16 về kho"',
            "",
            "#### 📌 [nhom_chua_gan] Nhóm Chưa Gán",
            f'- `09:12 {d}` **NGUOI_D**: "Cảnh báo an toàn lao động sạt lở taluy Km21"',
            f'- `10:05 {d}` **NGUOI_E**: "Báo cáo tình hình thời tiết mưa nhẹ"',
        ]
    ) + "\n"


class TestPhase2(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_phase2_{uuid4().hex}"
        self.goc.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.goc, True)
        self.tep_cau_hinh = self.goc / "cau_hinh.json"
        self.phien = self.goc / "phien"
        self.may_chu = tao_may_chu(0, cau_hinh=self.tep_cau_hinh, phien=self.phien)
        self.addCleanup(self.may_chu.server_close)
        self.thread = Thread(
            target=self.may_chu.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread.start()
        self.addCleanup(self.dung_may_chu)
        self.host = f"127.0.0.1:{self.may_chu.server_port}"
        self.http = build_opener(ProxyHandler({}))
        self.token = self.may_chu.ung_dung.token

    def dung_may_chu(self):
        self.may_chu.shutdown()
        self.thread.join(2)

    def api(self, dia_chi, du_lieu=None, *, trang_thai=200, headers=None, token=True):
        data = None
        tieu_de = {}
        if du_lieu is not None:
            data = json.dumps(du_lieu, ensure_ascii=False).encode("utf-8")
            tieu_de["Content-Type"] = "application/json"
        if token:
            tieu_de["X-Bo-Token"] = self.token
        tieu_de.update(headers or {})
        req = Request(f"http://{self.host}/api/{dia_chi}", data=data, headers=tieu_de)
        try:
            res = self.http.open(req, timeout=15)
        except HTTPError as exc:
            res = exc
        with res:
            kq = json.loads(res.read().decode("utf-8"))
            self.assertEqual(res.code, trang_thai, kq)
            self.assertIs(kq["ok"], trang_thai == 200)
            return kq

    # --- Việc 1: Endpoint duyệt thư mục ---

    def test_viec1_duyet_thu_muc_hop_le_va_chi_liet_ke_thu_muc_con(self):
        with tempfile.TemporaryDirectory() as tam:
            goc_tam = Path(tam).resolve()
            (goc_tam / "ThuMuc_B").mkdir()
            (goc_tam / "thu_muc_a").mkdir()
            (goc_tam / ".an_di").mkdir()
            (goc_tam / "tep_khong_hien.json").write_text("{}", encoding="utf-8")
            (goc_tam / "ghi_chu.txt").write_text("hello", encoding="utf-8")

            # Duyệt thư mục ngoài gốc dự án hoạt động bình thường
            kq = self.api(f"thu-muc/duyet?duong_dan={quote(str(goc_tam))}")
            self.assertEqual(Path(kq["duong_dan"]), goc_tam)
            self.assertEqual(Path(kq["cha"]), goc_tam.parent)
            # Chỉ trả tên thư mục con (đã lọc file và thư mục ẩn), sắp xếp không phân biệt hoa thường
            self.assertEqual(kq["thu_muc"], ["thu_muc_a", "ThuMuc_B"])
            self.assertIsInstance(kq.get("o_dia"), list)
            self.assertTrue(len(kq["o_dia"]) >= 1)

            # Đường dẫn rỗng -> trả về thư mục mặc định hợp lệ
            kq_mac_dinh = self.api("thu-muc/duyet")
            self.assertTrue(Path(kq_mac_dinh["duong_dan"]).is_dir())
            self.assertIsInstance(kq_mac_dinh["thu_muc"], list)

            # Gốc ổ đĩa -> cha là None
            goc_o = str(Path(goc_tam.anchor))
            kq_goc = self.api(f"thu-muc/duyet?duong_dan={quote(goc_o)}")
            self.assertEqual(kq_goc["duong_dan"], goc_o)
            self.assertIsNone(kq_goc["cha"])

    def test_duyet_mac_dinh_bo_qua_thu_muc_khong_doc_duoc(self):
        ho_so = self.goc / "ho_so"
        ho_so.mkdir()
        scandir = os.scandir

        def doc_thu_muc(duong_dan):
            if Path(duong_dan) == ho_so:
                raise PermissionError
            return scandir(duong_dan)

        with patch.object(Path, "home", return_value=ho_so), patch.object(os, "scandir", doc_thu_muc):
            kq = self.api("thu-muc/duyet")
            self.assertNotEqual(Path(kq["duong_dan"]), ho_so)
            self.api(f"thu-muc/duyet?duong_dan={quote(str(ho_so))}", trang_thai=400)

    def test_viec1_duyet_thu_muc_bao_loi_khong_ton_tai_tep_va_bao_mat(self):
        with tempfile.TemporaryDirectory() as tam:
            goc_tam = Path(tam).resolve()
            tep = goc_tam / "base_request_mau.json"
            tep.write_text("{}", encoding="utf-8")

            # 1. Đường dẫn không tồn tại -> HTTP 400 rõ ràng
            khong_co = goc_tam / "thu_muc_khong_ton_tai"
            kq_404 = self.api(f"thu-muc/duyet?duong_dan={quote(str(khong_co))}", trang_thai=400)
            self.assertIn("Không tìm thấy thư mục", kq_404["loi"])

            # 2. Đường dẫn là tệp (không phải thư mục) -> HTTP 400 rõ ràng
            kq_tep = self.api(f"thu-muc/duyet?duong_dan={quote(str(tep))}", trang_thai=400)
            self.assertIn("không phải thư mục", kq_tep["loi"])

            # 3. Chặn '..' và kiểm tra token/Origin
            kq_dotdot = self.api(
                f"thu-muc/duyet?duong_dan={quote(str(goc_tam) + os.sep + '..')}", trang_thai=400
            )
            self.assertIn("..", kq_dotdot["loi"])
            self.api("thu-muc/duyet", token=False, trang_thai=403)
            self.api("thu-muc/duyet", headers={"Origin": "http://evil.invalid"}, trang_thai=403)

            # 4. Chặn junction/symlink (nếu hệ thống cho tạo)
            dich_that = goc_tam / "dich_that"
            dich_that.mkdir()
            lien_ket = goc_tam / "lien_ket_ngoai"
            tao_duoc = False
            if os.name == "nt":
                r = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(lien_ket), str(dich_that)],
                    capture_output=True,
                )
                tao_duoc = r.returncode == 0
            else:
                try:
                    os.symlink(dich_that, lien_ket)
                    tao_duoc = True
                except OSError:
                    tao_duoc = False
            if tao_duoc:
                try:
                    kq_cha = self.api(f"thu-muc/duyet?duong_dan={quote(str(goc_tam))}")
                    self.assertNotIn("lien_ket_ngoai", kq_cha["thu_muc"])
                    self.api(f"thu-muc/duyet?duong_dan={quote(str(lien_ket))}", trang_thai=400)
                finally:
                    if os.name == "nt":
                        subprocess.run(["cmd", "/c", "rmdir", str(lien_ket)], capture_output=True)
                    else:
                        lien_ket.unlink(missing_ok=True)

    # --- Việc 2: Ma trận & Xuất Excel Bảng tổng hợp ---





    # --- Kiểm thử JS thật trong Node VM cho cả Việc 1 và Việc 2 ---




if __name__ == "__main__":
    unittest.main()
