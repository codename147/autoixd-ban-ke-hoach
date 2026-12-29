"""Kiểm thử bộ tổng hợp KPI thật và API /api/tong-quan."""

from datetime import datetime
import json
from pathlib import Path
import sys
from threading import Thread
import unittest
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from app.may_chu import tao_may_chu
from tools import kpi_tong_hop


class TestKpiTongHop(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_kpi_{uuid4().hex}"
        self.goc.mkdir(parents=True)

    def test_thu_muc_rong_khong_bia_so(self):
        kq = kpi_tong_hop.tong_hop_kpi(
            cau_hinh={"cong_truong": [], "nhom_cong_truong": {}, "base_request_bat": False},
            du_lieu_dir=self.goc / "khong_ton_tai",
            da_cau_hinh_zalo=False,
            thu_muc_zalo_ton_tai=False,
            bay_gio=datetime(2026, 4, 15, 10, 0, 0),
        )
        self.assertIsNone(kq["chi_so"]["hang_muc"])
        self.assertIsNone(kq["chi_so"]["nghiem_thu"])
        self.assertIsNone(kq["chi_so"]["thanh_toan"])
        self.assertEqual(kq["chi_so"]["so_cong_truong"], 0)
        self.assertEqual(kq["canh_bao"], [])

    def test_gop_du_lieu_that_tu_o_dia(self):
        vi_du = json.loads((GOC / "core" / "contract" / "vi_du" / "k95_nen_duong.json").read_text(encoding="utf-8"))
        dl_dir = self.goc / "du_lieu"
        dl_dir.mkdir()
        (dl_dir / "hop_dong_mau.json").write_text(json.dumps(vi_du, ensure_ascii=False), encoding="utf-8")

        zalo_dir = self.goc / "zalo"
        zalo_dir.mkdir()
        (zalo_dir / "DAILY_REPORT_20260410.md").write_text(
            "## Nhóm: NHOM_CT_A\n| Giờ | Người gửi | Nội dung |\n|---|---|---|\n| 08:00 | NGUOI_A | Đổ bê tông bệ trụ T1 12m3 |\n",
            encoding="utf-8",
        )

        base_tep = self.goc / "base.json"
        base_payload = {
            "schema": "base_request.v1",
            "ngay_lay": "2026-04-14T10:00:00",
            "yeu_cau": [
                {
                    "id": "BR-01",
                    "tieu_de": "Đề xuất vật tư thép",
                    "trang_thai": "Chờ duyệt",
                    "nguoi_tao": "Người tạo giả lập",
                    "nguoi_duyet": ["Người duyệt A"],
                    "han_duyet": "2026-04-12",
                    "link": "https://request.base.vn/home?request=1",
                    "tin_cuoi_gio": "2026-04-10T08:00:00",
                    "so_thao_luan": 1,
                    "tep": [],
                }
            ],
        }
        base_tep.write_text(json.dumps(base_payload, ensure_ascii=False), encoding="utf-8")

        kq = kpi_tong_hop.tong_hop_kpi(
            cau_hinh={
                "cong_truong": [{"id": "ct_a", "ten": "Công trường A", "bat": True}],
                "nhom_cong_truong": {"NHOM_CT_A": "ct_a"},
                "base_request_bat": True,
                "base_request_mien": "request.base.vn",
            },
            tep_base=base_tep,
            thu_muc_zalo=[zalo_dir],
            du_lieu_dir=dl_dir,
            da_cau_hinh_zalo=True,
            thu_muc_zalo_ton_tai=True,
            bay_gio=datetime(2026, 4, 15, 10, 0, 0),
        )
        self.assertEqual(kq["chi_so"]["hang_muc"], len(vi_du["hang_muc"]))
        self.assertEqual(kq["chi_so"]["so_cong_truong"], 1)
        self.assertEqual(kq["chi_so"]["base_request"]["tong"], 1)
        self.assertEqual(kq["chi_so"]["base_request"]["so_qua_han"], 1)
        self.assertTrue(kq["so_cong_truong"]["theo_cong_truong"][0]["nghen"])
        self.assertGreaterEqual(len(kq["canh_bao"]), 2)

    def test_api_tong_quan_qua_http(self):
        tep_cfg = self.goc / "cau_hinh.json"
        phien = self.goc / "phien"
        mc = tao_may_chu(0, cau_hinh=tep_cfg, phien=phien)
        self.addCleanup(mc.server_close)
        luong = Thread(target=mc.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        luong.start()
        self.addCleanup(lambda: (mc.shutdown(), luong.join(2)))
        host = f"127.0.0.1:{mc.server_port}"
        opener = build_opener(ProxyHandler({}))
        req = Request(f"http://{host}/api/tong-quan", headers={"X-Bo-Token": mc.ung_dung.token})
        with opener.open(req, timeout=10) as resp:
            self.assertEqual(resp.code, 200)
            body = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(body["ok"])
        self.assertIn("chi_so", body)
        self.assertIn("so_cong_truong", body)


if __name__ == "__main__":
    unittest.main()
