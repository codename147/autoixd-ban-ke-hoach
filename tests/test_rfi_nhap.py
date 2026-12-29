"""Kiểm thử lõi tạo nháp RFI / kiểm checklist đính kèm và xuất .md / .docx sạch."""

import base64
from io import BytesIO
import json
from pathlib import Path
import sys
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4
from zipfile import ZipFile

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from app.may_chu import tao_may_chu
from tools import rfi_nhap


class TestRfiNhap(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_rfi_{uuid4().hex}"
        self.goc.mkdir(parents=True)

    def test_tao_nhap_giu_nguyen_nguon_va_xuat_docx_sach(self):
        nhap = rfi_nhap.tao_nhap_rfi(
            tieu_de="Làm rõ quy định đắp K95 đoạn đầu",
            loai="rfi",
            noi_dung="Đề nghị xác nhận chiều dày lớp lu lèn theo [HS-1] và [NK-1].",
            nguon_trich=[
                {"id_the": "HS-1", "loai_nguon": "ho_so", "tieu_de": "CDKT_Mau.pdf · trang 5", "doan_trich": "Lớp lu lèn tối đa 25 cm."},
                {"id_the": "NK-1", "loai_nguon": "nhat_ky", "tieu_de": "Nhật ký 2026-04-10", "doan_trich": "Đắp đất K95 đoạn 1."},
            ],
            danh_sach_tep=["ban_ve_trac_ngang.pdf", "cdkt_nen_duong.pdf", "nhat_ky_20260410.md"],
            cong_truong="Công trường A",
        )
        self.assertTrue(nhap["checklist"]["du_ho_so"])
        self.assertEqual(len(nhap["nguon_trich"]), 2)
        md = rfi_nhap.xuat_rfi_markdown(nhap)
        self.assertIn("[HS-1]", md)
        self.assertIn("[NK-1]", md)
        self.assertIn("ĐỦ HỒ SƠ", md)

        docx_path = self.goc / "phieu_rfi.docx"
        rfi_nhap.xuat_rfi_docx(nhap, docx_path)
        self.assertTrue(docx_path.is_file())
        with ZipFile(docx_path) as zf:
            names = set(zf.namelist())
            self.assertIn("word/document.xml", names)
            self.assertFalse(any(n.startswith("docProps/") for n in names))
            xml_text = zf.read("word/document.xml").decode("utf-8")
            self.assertIn("[HS-1]", xml_text)

    def test_checklist_phat_hien_thieu_ho_so(self):
        cl = rfi_nhap.kiem_checklist_ho_so("nghiem_thu_k95", danh_sach_tep=["bang_khoi_luong_k95.xlsx"])
        self.assertFalse(cl["du_ho_so"])
        self.assertEqual(cl["so_dat"], 1)
        self.assertEqual(cl["tong_bat_buoc"], 3)
        self.assertEqual(len(cl["con_thieu"]), 2)

    def test_api_rfi_va_checklist_qua_http(self):
        tep_cfg = self.goc / "cau_hinh.json"
        phien = self.goc / "phien"
        mc = tao_may_chu(0, cau_hinh=tep_cfg, phien=phien)
        self.addCleanup(mc.server_close)
        luong = Thread(target=mc.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        luong.start()
        self.addCleanup(lambda: (mc.shutdown(), luong.join(2)))
        host = f"127.0.0.1:{mc.server_port}"
        opener = build_opener(ProxyHandler({}))

        def api(path, payload=None):
            headers = {"X-Bo-Token": mc.ung_dung.token}
            data = None
            if payload is not None:
                headers["Content-Type"] = "application/json"
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            req = Request(f"http://{host}{path}", data=data, headers=headers)
            try:
                resp = opener.open(req, timeout=15)
            except HTTPError as exc:
                resp = exc
            with resp:
                return resp.code, json.loads(resp.read().decode("utf-8"))

        # 1. Tạo RFI qua /api/rfi/tao
        ma, kq = api(
            "/api/rfi/tao",
            {
                "tieu_de": "Kiểm tra chênh lệch K95",
                "loai": "nghiem_thu_k95",
                "noi_dung": "Hai đoạn đắp nền vượt ngưỡng lệch.",
                "nguon_trich": [{"id_the": "HD-1", "tieu_de": "Hợp đồng mẫu", "doan_trich": "K95 đoạn 1"}],
            },
        )
        self.assertEqual(ma, 200, kq)
        rfi_id = kq["nhap"]["id"]

        # 2. Liệt kê RFI đã lưu
        ma_ds, ds = api("/api/rfi/danh-sach")
        self.assertEqual(ma_ds, 200)
        self.assertTrue(any(x["id"] == rfi_id for x in ds["danh_sach"]))

        # 3. Xuất .docx sạch qua /api/rfi/xuat
        ma_x, xuat = api("/api/rfi/xuat", {"id": rfi_id, "dinh_dang": "docx"})
        self.assertEqual(ma_x, 200, xuat)
        raw_docx = base64.b64decode(xuat["noi_dung_base64"])
        with ZipFile(BytesIO(raw_docx)) as zf:
            self.assertIn("word/document.xml", zf.namelist())

        # 4. Kiểm checklist đính kèm qua module lap_bao_cao
        ma_cl, cl = api(
            "/api/module/lap_bao_cao/kiem-ho-so-dinh-kem",
            {"loai": "trinh_duyet", "danh_sach_tep": ["to_trinh_mau.docx", "ban_ve_mau.pdf"]},
        )
        self.assertEqual(ma_cl, 200, cl)
        self.assertFalse(cl["du_ho_so"])
        self.assertEqual(cl["so_dat"], 2)

        # 5. Tạo nháp RFI trực tiếp từ module tra_cuu_ho_so
        ma_tc, kq_tc = api(
            "/api/module/tra_cuu_ho_so/tao-rfi",
            {
                "tieu_de": "Xác nhận cọc CM1-1",
                "noi_dung": "Cần kiểm tra [HS-1]",
                "nguon": [{"id_the": "HS-1", "tieu_de": "CDKT.pdf · trang 2", "doan_trich": "Chi tiết cọc CM1-1"}],
                "dinh_dang": "docx",
            },
        )
        self.assertEqual(ma_tc, 200, kq_tc)
        self.assertIn("noi_dung_base64", kq_tc)


if __name__ == "__main__":
    unittest.main()
