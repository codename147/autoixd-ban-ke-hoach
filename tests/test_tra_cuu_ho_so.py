"""Kiểm thử tích hợp Tra cứu hồ sơ 1.2 vào AutoIXD (hỏi đáp 3 nguồn, fallback, mở app)."""

import json
import os
import re
from pathlib import Path
import stat
import sys
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from app import cau_hinh_tim
from app.may_chu import tao_may_chu
from modules.tra_cuu_ho_so import module as mod_tchs


_CLI_GIA = """# -*- coding: utf-8 -*-
import json, sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "status":
    print(json.dumps({"ok": True, "ton_tai": True, "stats": {"files": 2, "pages": 10}}, ensure_ascii=False))
elif cmd == "ask":
    print(json.dumps({
        "ok": True,
        "nguon": [{
            "id_the": "HS-1",
            "file_id": 1,
            "rel": "CDKT_Mau.pdf",
            "ext": ".pdf",
            "page": 5,
            "line": 12,
            "tom_tat_dong": "Độ chặt đắp đất K95 đạt >= 0.95 theo 22TCN 333-06.",
            "doan_trich": "[Dòng 12] Độ chặt đắp đất K95 đạt >= 0.95 theo 22TCN 333-06.",
        }],
    }, ensure_ascii=False))
elif cmd == "render-page":
    print(json.dumps({"ok": True, "mime": "image/png", "base64": "iVBORw0KGgo=", "bytes": 8}))
else:
    print(json.dumps({"ok": False, "loi": "Lenh khong hop le"}))
"""


class TestTraCuuHoSoTichHop(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_tchs_{uuid4().hex}"
        self.goc.mkdir(parents=True)
        self.tep_cau_hinh = self.goc / "cau_hinh.json"
        self.phien = self.goc / "phien"

    def _bat_may_chu(self, env_extra=None):
        ctx = patch.dict(os.environ, env_extra or {}, clear=False)
        ctx.start()
        self.addCleanup(ctx.stop)
        mc = tao_may_chu(0, cau_hinh=self.tep_cau_hinh, phien=self.phien)
        self.addCleanup(mc.server_close)
        luong = Thread(target=mc.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        luong.start()
        self.addCleanup(lambda: (mc.shutdown(), luong.join(2)))
        return mc

    def _api(self, mc, path, payload=None):
        host = f"127.0.0.1:{mc.server_port}"
        opener = build_opener(ProxyHandler({}))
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

    def test_cau_hinh_tim_nhan_dien_tracuuhoso_git(self):
        thu_muc_tc = self.goc / "TraCuuHoSo-git"
        thu_muc_tc.mkdir()
        kq = cau_hinh_tim.tim(cac_goc=(self.goc,), cac_o=())
        self.assertEqual(kq["tra_cuu"]["duong_dan"], str(thu_muc_tc))

    def test_cli_tra_cuu_khong_chay_tep_lien_ket(self):
        cli = self.goc / "cli_tracuu.py"
        cli.touch()
        lstat = Path.lstat

        def lstat_lien_ket(tep):
            if tep == cli:
                return SimpleNamespace(st_mode=stat.S_IFLNK)
            return lstat(tep)

        with (patch.object(Path, "lstat", lstat_lien_ket),
              patch.object(mod_tchs.subprocess, "run", return_value=SimpleNamespace(stdout=b"{}")) as chay):
            ctx = SimpleNamespace(cau_hinh={"tra_cuu": str(self.goc)}, goc_tin_cay=(self.goc,))
            self.assertIsNone(mod_tchs._tim_thu_muc_tra_cuu(ctx)[0])
            self.assertFalse(mod_tchs._chay_cli_tra_cuu(self.goc, ["status"])["ok"])
            chay.assert_not_called()

    def test_python_tra_cuu_bo_qua_venv_di_qua_junction(self):
        venv = self.goc / ".venv"
        py = venv / "Scripts" / "python.exe"
        py.parent.mkdir(parents=True)
        py.touch()
        (self.goc / "cli_tracuu.py").touch()
        lstat = Path.lstat

        def lstat_junction(tep):
            if tep == venv:
                return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return lstat(tep)

        with (patch.object(Path, "lstat", lstat_junction),
              patch.object(mod_tchs.subprocess, "run", return_value=SimpleNamespace(stdout=b"{}")) as chay):
            mod_tchs._chay_cli_tra_cuu(self.goc, ["status"])
            self.assertEqual(chay.call_args.args[0][0], sys.executable)

    def test_bo_dau_nhanh_giong_ban_cu(self):
        import unicodedata
        from modules.lap_bao_cao import doc_nguon

        def cu(s):
            s = unicodedata.normalize("NFD", s)
            return "".join(c for c in s if unicodedata.category(c) != "Mn")

        mau = "Đổ bê tông TRỤ T3 cầu Suối Mẫu ≥ 0,95 m³ ẮẰẲẴẶ ỹ " + "".join(map(chr, range(0x20, 0x3000)))
        self.assertEqual(mod_tchs._bo_dau(mau), cu(mau).replace("đ", "d").replace("Đ", "D").lower())
        cu_dn = re.sub(r"\s+", " ", cu(mau.replace("đ", "d").replace("Đ", "D"))).strip().lower()
        self.assertEqual(doc_nguon.bo_dau(mau), cu_dn)

    def test_cli_tra_cuu_qua_han_hoac_khong_chay_duoc_tra_loi_ro(self):
        import subprocess
        (self.goc / "cli_tracuu.py").touch()
        for loi in (subprocess.TimeoutExpired(["py"], 30), FileNotFoundError("python.exe")):
            with patch.object(mod_tchs.subprocess, "run", side_effect=loi):
                kq = mod_tchs._chay_cli_tra_cuu(self.goc, ["status"])
            self.assertFalse(kq["ok"])
            self.assertTrue(kq["loi"])
        # /hoi vẫn trả 200 với cảnh báo khi nguồn hồ sơ quá hạn, không rơi về lỗi 500.
        ctx = SimpleNamespace(cau_hinh={"tra_cuu": str(self.goc)}, goc_tin_cay=(self.goc,), phien=str(self.phien))
        with patch.object(mod_tchs.subprocess, "run", side_effect=subprocess.TimeoutExpired(["py"], 30)):
            ma, kq = mod_tchs.xu_ly(ctx, "POST", "/hoi", {"cau_hoi": "độ chặt K95", "nguon": ["hs"]})
        self.assertEqual(ma, 200)
        self.assertIn("quá thời gian", kq["canh_bao"])
        # JSON chấp nhận Infinity: tham số trang vô hạn phải là 400, không phải OverflowError.
        ma, _ = mod_tchs.xu_ly(ctx, "POST", "/xem-trang", {"file_id": float("inf"), "page": 1})
        self.assertEqual(ma, 400)

    def test_mo_cong_cu_tra_cuu_mo_chay_phan_mem_bat(self):
        tc_dir = self.goc / "TraCuuHoSo-git"
        tc_dir.mkdir()
        bat = tc_dir / "CHAY_PHAN_MEM.bat"
        bat.write_text("@echo off\n", encoding="utf-8")
        mc = self._bat_may_chu({"BO_TRA_CUU": str(tc_dir)})
        ma, _ = self._api(mc, "/api/cau-hinh", {"tra_cuu": str(tc_dir)})
        self.assertEqual(ma, 200)
        da_mo = []
        with patch("os.startfile", side_effect=lambda p: da_mo.append(p), create=True):
            ma_mo, kq_mo = self._api(mc, "/api/mo-cong-cu", {"module": "tra_cuu"})
        self.assertEqual(ma_mo, 200, kq_mo)
        self.assertEqual(da_mo, [str(bat)])

    def test_fallback_khi_chua_cai_tra_cuu_van_hoi_duoc_nk_va_hd(self):
        dl_dir = self.goc / "du_lieu"
        dl_dir.mkdir()
        vi_du = json.loads((GOC / "core" / "contract" / "vi_du" / "k95_nen_duong.json").read_text(encoding="utf-8"))
        (dl_dir / "hang_muc.json").write_text(json.dumps(vi_du, ensure_ascii=False), encoding="utf-8")
        zalo_dir = self.goc / "zalo"
        zalo_dir.mkdir()
        (zalo_dir / "DAILY_REPORT_20260410.md").write_text(
            "## Nhóm: NHOM_A\n| Giờ | Người gửi | Nội dung |\n|---|---|---|\n"
            "| 08:30 | NGUOI_A | Đắp đất K95 đoạn đầu đạt 120 m3 |\n",
            encoding="utf-8",
        )
        mc = self._bat_may_chu({"BO_TRA_CUU": ""})
        self._api(mc, "/api/cau-hinh", {"du_lieu": str(dl_dir), "nhat_ky_zalo": str(zalo_dir)})

        ma_st, st = self._api(mc, "/api/module/tra_cuu_ho_so/trang-thai")
        self.assertEqual(ma_st, 200)
        self.assertFalse(st["tra_cuu"]["san_sang"])
        self.assertEqual(st["nhat_ky"]["tong_ban_ghi"], 1)
        self.assertGreater(st["hop_dong"]["so_hang_muc"], 0)

        ma_h, kq = self._api(mc, "/api/module/tra_cuu_ho_so/hoi", {"cau_hoi": "Đắp đất K95", "che_do": "offline"})
        self.assertEqual(ma_h, 200, kq)
        ids = [m["id_the"] for m in kq["nguon"]]
        self.assertTrue(any(i.startswith("NK-") for i in ids))
        self.assertTrue(any(i.startswith("HD-") for i in ids))

    def test_nguon_base_request_tim_trong_json_moi_nhat(self):
        dl_dir = self.goc / "du_lieu"
        (dl_dir / "base_request").mkdir(parents=True)
        dong = lambda ma, tieu_de, noi_dung, tl="Đồng ý mua thép cọc": {
            "id": ma, "link": f"https://request.base.vn/home?request={ma}", "tieu_de": tieu_de,
            "trang_thai": "Đã chấp thuận", "nguoi_tao": "NGUOI_A", "nhom": "Tờ trình", "thoi_gian_tao": "08/12/2026",
            "cap_nhat": "[?]", "han": "[?]", "noi_dung": noi_dung, "nguoi_xet_duyet": [], "tep": [],
            "thao_luan": [{"nguoi": "NGUOI_B", "gio": "[?]", "noi_dung": tl, "so_dinh_kem": 0}],
            "so_thao_luan": 1, "so_dinh_kem_thao_luan": 0}
        (dl_dir / "base_request" / "base_request_2026-12-10.json").write_text(json.dumps({
            "schema": "base_request.v2", "ngay_lay": "2026-12-10T07:00:00Z", "nguon": "https://request.base.vn",
            "yeu_cau": [dong("101", "Tờ trình mua thép cầu Suối Mẫu", "Mua thép XD"),
                        dong("102", "Đề xuất chấm công", "Bảng công tháng 11", "Đã kiểm tra")], "canh_bao": []},
            ensure_ascii=False), encoding="utf-8")
        mc = self._bat_may_chu({"BO_TRA_CUU": ""})
        self._api(mc, "/api/cau-hinh", {"du_lieu": str(dl_dir)})
        ma, kq = self._api(mc, "/api/module/tra_cuu_ho_so/hoi", {"cau_hoi": "tờ trình mua thép", "che_do": "offline"})
        self.assertEqual(ma, 200, kq)
        br = [m for m in kq["nguon"] if m["id_the"].startswith("BR-")]
        self.assertEqual([m["ma_de_xuat"] for m in br], ["101"])
        self.assertEqual(br[0]["link"], "https://request.base.vn/home?request=101")
        self.assertIn("Đã chấp thuận", br[0]["doan_trich"])
        self.assertIn("Đồng ý mua thép cọc", br[0]["doan_trich"])
        _, kq_tat = self._api(mc, "/api/module/tra_cuu_ho_so/hoi",
                              {"cau_hoi": "tờ trình mua thép", "che_do": "offline", "nguon": ["nk"]})
        self.assertFalse([m for m in kq_tat["nguon"] if m["id_the"].startswith("BR-")])

    def test_hoi_dap_hop_nhat_3_nguon_va_hau_kiem_ai(self):
        tc_dir = self.goc / "TraCuuHoSo-git"
        tc_dir.mkdir()
        (tc_dir / "cli_tracuu.py").write_text(_CLI_GIA, encoding="utf-8")

        dl_dir = self.goc / "du_lieu"
        dl_dir.mkdir()
        vi_du = json.loads((GOC / "core" / "contract" / "vi_du" / "k95_nen_duong.json").read_text(encoding="utf-8"))
        (dl_dir / "hang_muc.json").write_text(json.dumps(vi_du, ensure_ascii=False), encoding="utf-8")

        zalo_dir = self.goc / "zalo"
        zalo_dir.mkdir()
        (zalo_dir / "DAILY_REPORT_20260410.md").write_text(
            "## Nhóm: NHOM_A\n| Giờ | Người gửi | Nội dung |\n|---|---|---|\n"
            "| 08:30 | NGUOI_A | Đắp đất K95 đoạn đầu xong |\n",
            encoding="utf-8",
        )

        mc = self._bat_may_chu({"BO_TRA_CUU": str(tc_dir)})
        self._api(
            mc,
            "/api/cau-hinh",
            {"tra_cuu": str(tc_dir), "du_lieu": str(dl_dir), "nhat_ky_zalo": str(zalo_dir)},
        )

        ma_h, kq = self._api(mc, "/api/module/tra_cuu_ho_so/hoi", {"cau_hoi": "Đắp đất K95", "che_do": "offline"})
        self.assertEqual(ma_h, 200, kq)
        ids = [m["id_the"] for m in kq["nguon"]]
        self.assertIn("HS-1", ids)
        self.assertIn("NK-1", ids)
        self.assertIn("HD-1", ids)

        # Kiểm chế độ AI có hậu kiểm chống bịa thẻ
        with patch.object(mod_tchs.ai_agent, "kiem_cai_dat", return_value=True):
            ma_ch, kq_ch = self._api(mc, "/api/cau-hinh", {"ai_agent": {"agy": {"bat": True}}})
        self.assertEqual(ma_ch, 200, kq_ch)
        with patch.object(
            mod_tchs.ai_agent,
            "chay_prompt",
            return_value={"tra_loi": "Độ chặt K95 >= 0.95 [HS-1], bịa [HS-99].", "the_su_dung": ["HS-1", "HS-99"]},
        ):
            ma_ai, kq_ai = self._api(
                mc, "/api/module/tra_cuu_ho_so/hoi", {"cau_hoi": "Đắp đất K95", "che_do": "ai"}
            )
        self.assertEqual(ma_ai, 200, kq_ai)
        self.assertFalse(kq_ai["hop_le"])
        self.assertIn("[nguồn không hợp lệ]", kq_ai["tra_loi"])
        self.assertIn("HS-99", kq_ai["canh_bao"])

        # Kiểm endpoint kiểm bất thường Sổ công trường qua HTTP
        ma_bt, bt = self._api(mc, "/api/so-cong-truong/kiem-bat-thuong")
        self.assertEqual(ma_bt, 200, bt)
        self.assertEqual(bt["so_canh_bao"], 1)  # dòng K95 thiếu khối lượng

        # Kiểm render trang PDF qua CLI giả
        ma_rp, rp = self._api(mc, "/api/module/tra_cuu_ho_so/xem-trang", {"file_id": 1, "page": 5, "line": 12})
        self.assertEqual(ma_rp, 200, rp)
        self.assertEqual(rp["mime"], "image/png")

    def test_ai_khong_goi_agent_khi_tat_het(self):
        dl_dir = self.goc / "du_lieu"
        dl_dir.mkdir()
        vi_du = json.loads((GOC / "core" / "contract" / "vi_du" / "k95_nen_duong.json").read_text(encoding="utf-8"))
        (dl_dir / "hang_muc.json").write_text(json.dumps(vi_du, ensure_ascii=False), encoding="utf-8")
        mc = self._bat_may_chu({"BO_TRA_CUU": "", "BO_DATA": ""})
        self._api(mc, "/api/cau-hinh", {"du_lieu": str(dl_dir)})

        with patch.object(
            mod_tchs.ai_agent, "chay_prompt", return_value={"tra_loi": "x", "the_su_dung": []}
        ) as chay:
            for them in ({}, {"agent": "claude"}):
                ma, kq = self._api(
                    mc, "/api/module/tra_cuu_ho_so/hoi", {"cau_hoi": "Đắp đất K95", "che_do": "ai", **them}
                )
                self.assertEqual(ma, 200, kq)
                self.assertEqual(kq["che_do"], "offline_fallback")
                self.assertIn("Chưa bật agent AI nào trong Cấu hình", kq["canh_bao"])
                self.assertTrue(kq["nguon"])
        chay.assert_not_called()

    def test_nguon_nhat_ky_ghi_ten_cong_truong_khong_ghi_ma(self):
        tin = {"ngay": "2026-01-01", "gio": "08:00", "noi_dung": "Đổ bê tông mố M1", "cong_truong": "ct_0a1b2c3d"}
        ctx = SimpleNamespace(cau_hinh={"cong_truong": [{"id": "ct_0a1b2c3d", "ten": "CT-MAU", "bat": True}]})
        with patch.object(mod_tchs, "_doc_so_cong_truong", return_value=[tin]):
            nguon = mod_tchs._tim_trong_nhat_ky(ctx, "bê tông mố M1")[0]
        self.assertIn("CT-MAU", nguon["tieu_de"])
        self.assertNotIn("ct_0a1b2c3d", nguon["tieu_de"] + nguon["doan_trich"])

    def test_hoi_tinh_trang_lay_kem_tin_moi_nhat_cua_cong_trinh(self):
        cu = [{"ngay": f"2026-11-{d:02d}", "gio": "07:00",
               "noi_dung": f"Cầu Sông Mẫu đã khoan và đổ bê tông được {d}/28 cọc"} for d in range(10, 17)]
        moi = {"ngay": "2026-12-07", "gio": "15:00",
               "noi_dung": "Cầu Sông Mẫu còn 2 cọc, chiều nay đổ cọc thứ 27/28, mai đổ cọc cuối"}
        khac = {"ngay": "2026-12-09", "gio": "08:00", "noi_dung": "Đã khoan hết cọc cầu Sông Thử"}
        ctx = SimpleNamespace(cau_hinh={})
        with patch.object(mod_tchs, "_doc_so_cong_truong", return_value=[*cu, moi, khac]):
            nguon = mod_tchs._tim_trong_nhat_ky(ctx, "cầu Sông Mẫu đã khoan hết bao nhiêu cọc")
        self.assertEqual(len(nguon), 6)
        self.assertIn("27/28", nguon[0]["doan_trich"])
        self.assertNotIn("Sông Thử", " ".join(n["doan_trich"] for n in nguon[:3]))
        self.assertEqual([n["id_the"] for n in nguon], [f"NK-{i}" for i in range(1, 7)])

    def test_max_nguon_sai_kieu_tra_400(self):
        mc = self._bat_may_chu({"BO_TRA_CUU": "", "BO_DATA": ""})
        for gia_tri in ("abc", [1]):
            ma, kq = self._api(
                mc, "/api/module/tra_cuu_ho_so/hoi", {"cau_hoi": "K95", "max_nguon": gia_tri}
            )
            self.assertEqual(ma, 400, kq)
            self.assertEqual(kq["loi"], "max_nguon phải là số nguyên.")
        # JSON 1e999 được đọc thành vô cực
        ma, kq = mod_tchs._hoi(SimpleNamespace(), {"cau_hoi": "K95", "max_nguon": float("inf")})
        self.assertEqual(ma, 400, kq)

    def test_rfi_tu_tra_cuu_hien_o_danh_sach_chinh(self):
        mc = self._bat_may_chu({"BO_TRA_CUU": "", "BO_DATA": ""})
        ma, kq = self._api(mc, "/api/module/tra_cuu_ho_so/tao-rfi", {"tieu_de": "Hỏi về K95"})
        self.assertEqual(ma, 200, kq)
        ma_ds, ds = self._api(mc, "/api/rfi/danh-sach")
        self.assertEqual(ma_ds, 200, ds)
        self.assertEqual([m["id"] for m in ds["danh_sach"]], [kq["nhap"]["id"]])


if __name__ == "__main__":
    unittest.main()
