import importlib.util
import json
import shutil
import subprocess
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("base_request", ROOT / "tools/base_request.py")
base_request = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(base_request)
SPEC_TEP = importlib.util.spec_from_file_location("base_tep", ROOT / "tools/base_tep.py")
base_tep = importlib.util.module_from_spec(SPEC_TEP)
SPEC_TEP.loader.exec_module(base_tep)


def _yeu_cau(stt, han, tin_cuoi="2030-01-10T09:00:00", **doi):
    yeu_cau = {
        "id": str(stt),
        "tieu_de": f"Yêu cầu giả lập {stt}",
        "trang_thai": "Đang chờ duyệt",
        "nguoi_tao": "Người tạo giả lập",
        "nguoi_duyet": ["Người duyệt giả lập"],
        "han_duyet": han,
        "link": f"https://request.base.vn/request/{stt}",
        "tin_cuoi_gio": tin_cuoi,
        "so_thao_luan": 1,
        "tep": [],
    }
    yeu_cau.update(doi)
    return yeu_cau


def _du_lieu(*yeu_cau):
    return {"schema": "base_request.v1", "ngay_lay": "2030-01-10T12:00:00", "yeu_cau": list(yeu_cau)}


def _yc_v2(stt, **doi):
    yeu_cau = {
        "id": str(stt), "link": f"https://request.base.vn/home?request={stt}",
        "tieu_de": f"Đề xuất giả lập {stt}", "trang_thai": "Đang chờ duyệt",
        "nguoi_tao": "Người tạo giả lập", "nhom": "Nhóm giả lập",
        "thoi_gian_tao": "09:00 03/12/2030", "cap_nhat": "10:00 03/12/2030", "han": "[?]",
        "noi_dung": "Nội dung giả lập", "nguoi_xet_duyet": ["Người duyệt giả lập"],
        "tep": [], "thao_luan": [], "so_thao_luan": 0, "so_dinh_kem_thao_luan": 0,
    }
    yeu_cau.update(doi)
    return yeu_cau


def _du_lieu_v2(*yeu_cau):
    return {"schema": "base_request.v2", "ngay_lay": "2030-12-04T12:00:00", "nguon": "https://request.base.vn",
            "yeu_cau": list(yeu_cau), "canh_bao": []}


class BaseRequestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Giữ tệp kiểm thử trong out để có thể xem lại khi kiểm thử lỗi.
        cls.thu_muc = ROOT / "out" / f"test_base_request_{uuid4().hex}"
        cls.thu_muc.mkdir(parents=True)

    def _ghi_json(self, ten, data):
        tep = self.thu_muc / ten
        tep.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return tep

    def test_doc_du_lieu_hop_le(self):
        data = _du_lieu(_yeu_cau(1, "2030-01-12"))
        self.assertEqual(base_request.doc(self._ghi_json("hop_le.json", data)), data)

    def test_doc_bao_thieu_truong(self):
        data = _du_lieu(_yeu_cau(1, "2030-01-12"))
        del data["yeu_cau"][0]["nguoi_duyet"]
        with self.assertRaisesRegex(ValueError, "nguoi_duyet"):
            base_request.doc(self._ghi_json("thieu_truong.json", data))

    def test_doc_bao_json_hong(self):
        tep = self.thu_muc / "hong.json"
        tep.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "JSON"):
            base_request.doc(tep)

    def test_doc_chan_link_khong_hop_le(self):
        for i, link in enumerate((
            "http://request.base.vn/request/1",
            "https://request.base.vn.example.invalid/request/1",
            "https://request.base.vn@evil.invalid/request/1",  # gitguard:ignore
            "javascript:alert(1)",
        )):
            with self.subTest(link=link), self.assertRaises(ValueError):
                base_request.doc(self._ghi_json(f"link_sai_{i}.json", _du_lieu(
                    _yeu_cau(1, "2030-01-12", link=link),
                )))
        with self.assertRaises(ValueError):
            base_request.doc(self._ghi_json("tep_link_sai.json", _du_lieu(
                _yeu_cau(1, "2030-01-12", tep=[{"ten": "Tệp giả", "link": "https://example.invalid/x"}]),
            )))

    def test_tong_hop_nhom_va_sap_theo_han(self):
        data = _du_lieu(
            _yeu_cau(1, "2030-01-17", "2030-01-01T09:00:00"),
            _yeu_cau(2, "2030-01-12"),
            _yeu_cau(3, "2030-01-09"),
            _yeu_cau(4, "2030-01-20"),
            _yeu_cau(5, "2030-01-01", trang_thai="Đã duyệt"),
            _yeu_cau(6, "2030-01-10"),
        )
        ket_qua = base_request.tong_hop(data, ngay_hom_nay="2030-01-10")
        self.assertEqual([x["id"] for x in ket_qua["yeu_cau"]], ["3", "6", "2", "1", "4"])
        self.assertEqual([x["id"] for x in ket_qua["qua_han"]], ["3"])
        self.assertEqual([x["id"] for x in ket_qua["sap_han"]], ["6", "2"])
        self.assertEqual([x["id"] for x in ket_qua["cho_lau"]], ["1"])
        self.assertEqual([x["id"] for x in ket_qua["con_lai"]], ["4"])
        self.assertEqual(ket_qua["qua_han"][0]["con_lai_ngay"], -1)
        ket_qua = base_request.tong_hop(
            data, ngay_hom_nay="2030-01-10", nguong_sap_han=0, nguong_cho_lau_gio=300,
        )
        self.assertEqual([x["id"] for x in ket_qua["sap_han"]], ["6"])
        self.assertEqual(ket_qua["cho_lau"], [])

    def test_tong_hop_nhieu_yeu_cau_chua_co_han_va_ngay_excel_mui_gio(self):
        from datetime import datetime

        data = {
            "schema": "base_request.v1",
            "ngay_lay": "2030-01-10T02:30:00Z",
            "yeu_cau": [
                _yeu_cau(1, "[?]", "2030-01-10T01:00:00Z"),
                _yeu_cau(2, "2030-01-12", "2030-01-10T09:00:00+07:00"),
                _yeu_cau(3, "[?]", "2030-01-01T09:00:00+07:00"),
            ],
        }
        ket_qua = base_request.tong_hop(data, ngay_hom_nay="2030-01-10")
        self.assertEqual([x["id"] for x in ket_qua["yeu_cau"]], ["2", "1", "3"])
        self.assertIsNone(ket_qua["yeu_cau"][1]["con_lai_ngay"])
        self.assertIsNone(ket_qua["yeu_cau"][2]["con_lai_ngay"])

        duong_dan = self.thu_muc / "nhieu_chua_ro.xlsx"
        base_request.xuat_xlsx(data, duong_dan, ngay_hom_nay="2030-01-10")
        wb = load_workbook(duong_dan)
        try:
            ws = wb["Tổng hợp"]
            # 02:30Z -> 09:30 giờ Việt Nam (UTC+7)
            self.assertEqual(ws["B1"].value, datetime(2030, 1, 10, 9, 30))
            self.assertEqual(ws["B1"].number_format, "dd/mm/yyyy hh:mm")
            # Dòng 4 là yêu cầu id=1 với tin_cuoi 01:00Z -> 08:00 giờ Việt Nam
            self.assertEqual(ws["H4"].value, datetime(2030, 1, 10, 8, 0))
        finally:
            wb.close()

    def _du_lieu_xuat(self):
        return _du_lieu(
            _yeu_cau(1, "2000-01-01", tieu_de="<script>alert(1)</script>"),
            _yeu_cau(2, "2030-01-11", tieu_de="=1+1", tep=[
                {"ten": "Tệp giả lập", "link": "https://request.base.vn/file/2"},
            ]),
        )

    def test_xlsx_cot_hyperlink_mau_va_metadata(self):
        data = self._du_lieu_xuat()
        duong_dan = self.thu_muc / "bao_cao.xlsx"
        self.assertEqual(base_request.xuat_xlsx(data, duong_dan, ngay_hom_nay="2030-01-10"), duong_dan)
        workbook = load_workbook(duong_dan)
        try:
            tong_hop = workbook["Tổng hợp"]
            tieu_de = (
                "STT", "Tiêu đề", "Trạng thái", "Người tạo", "Người duyệt",
                "Hạn duyệt", "Còn lại (ngày)", "Tin cuối (giờ)", "Số thảo luận", "Liên kết",
            )
            hang = [tuple(cell.value for cell in row) for row in tong_hop]
            self.assertIn(tieu_de, hang)
            hang_qua_han = hang.index(tieu_de) + 2
            for cot in (2, 10):
                cell = tong_hop.cell(hang_qua_han, cot)
                self.assertEqual(cell.hyperlink.target, data["yeu_cau"][0]["link"])
            cell = tong_hop.cell(hang_qua_han + 1, 2)
            self.assertEqual(cell.data_type, "s")
            self.assertEqual(cell.value, "=1+1")
            self.assertEqual(tong_hop.cell(hang_qua_han, 1).fill.patternType, "solid")
            self.assertTrue(tong_hop.cell(hang_qua_han, 1).fill.fgColor.rgb.endswith("FDE8E7"))
            self.assertEqual(tong_hop.cell(hang_qua_han + 1, 1).fill.patternType, "solid")
            self.assertTrue(tong_hop.cell(hang_qua_han + 1, 1).fill.fgColor.rgb.endswith("FFF0DD"))
            self.assertTrue(tong_hop.freeze_panes)
            self.assertTrue(tong_hop.auto_filter.ref)
            self.assertFalse(workbook.properties.creator)
            self.assertFalse(workbook.properties.lastModifiedBy)
            self.assertEqual(sum(
                any(cell.hyperlink and cell.hyperlink.target == "https://request.base.vn/file/2"
                    for cell in row)
                for row in workbook["Tệp đính kèm"]
            ), 1)
        finally:
            workbook.close()

    def test_html_du_hang_escape_loc_sap_xep_va_in_ngang(self):
        data = self._du_lieu_xuat()
        duong_dan = self.thu_muc / "bao_cao.html"
        self.assertEqual(base_request.xuat_html(data, duong_dan, ngay_hom_nay="2030-01-10"), duong_dan)
        html = duong_dan.read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("=1+1", html)
        self.assertIn("https://request.base.vn/request/1", html)
        self.assertIn("https://request.base.vn/file/2", html)
        self.assertIn('id="loc-tu-khoa"', html)
        self.assertIn('id="loc-nhom"', html)
        self.assertIn('data-col="0"', html)
        self.assertIn("@page", html)
        self.assertIn("landscape", html)

    def test_doc_trung_id_va_mien_cau_hinh(self):
        trung = _du_lieu(_yeu_cau(1, "2030-01-12"), _yeu_cau(1, "2030-01-13"))
        with self.assertRaisesRegex(ValueError, "mã trùng"):
            base_request.doc(self._ghi_json("trung_id.json", trung))

        mien_rieng = _du_lieu(_yeu_cau(1, "2030-01-12", link="https://req.example.test/home?request=1"))
        tep = self._ghi_json("mien_rieng.json", mien_rieng)
        with self.assertRaises(ValueError):
            base_request.doc(tep)
        self.assertEqual(base_request.doc(tep, mien_cho_phep="req.example.test"), mien_rieng)

    def test_chuyen_tu_du_lieu_cu_tep_va_thu_muc(self):
        thu_muc_cu = self.thu_muc / "cu"
        thu_muc_cu.mkdir(exist_ok=True)
        ban_cu_1 = {
            "lay_luc": "2030-01-09T08:00:00+07:00",
            "items": [
                {
                    "id": "101",
                    "status": "Chờ duyệt",
                    "creator": "Người tạo giả lập A",
                    "cmt": "2",
                    "full": "Đề xuất giả lập cũ   Nhóm: Nội bộ · Chi tiết",
                },
            ],
        }
        ban_cu_2 = {
            "lay_luc": "2030-01-10T09:30:00+07:00",
            "items": [
                {
                    "id": "202",
                    "status": "Chờ duyệt",
                    "creator": "Người tạo giả lập B",
                    "cmt": "3",
                    "full": "Đề xuất giả lập mới   Nhóm: Dự án · Nội dung",
                },
                {
                    "id": "203",
                    "status": "Chấp thuận",
                    "creator": "Người tạo giả lập C",
                    "cmt": None,
                    "full": "Đề xuất đã duyệt",
                },
            ],
        }
        (thu_muc_cu / "2030-01-09_danh_sach.json").write_text(
            json.dumps(ban_cu_1, ensure_ascii=False), encoding="utf-8"
        )
        tep_2 = thu_muc_cu / "2030-01-10_danh_sach.json"
        tep_2.write_text(json.dumps(ban_cu_2, ensure_ascii=False), encoding="utf-8")

        ket_qua = base_request.chuyen_tu_du_lieu_cu(thu_muc_cu)
        self.assertEqual(ket_qua["schema"], "base_request.v1")
        self.assertEqual(ket_qua["ngay_lay"], "2030-01-10T09:30:00+07:00")
        self.assertEqual(len(ket_qua["yeu_cau"]), 2)
        dong_dau = ket_qua["yeu_cau"][0]
        self.assertEqual(dong_dau["id"], "202")
        self.assertEqual(dong_dau["tieu_de"], "Đề xuất giả lập mới")
        self.assertEqual(dong_dau["so_thao_luan"], 3)
        self.assertEqual(dong_dau["link"], "https://request.base.vn/home?request=202")
        self.assertEqual(dong_dau["nguoi_duyet"], ["[?]"])
        self.assertEqual(dong_dau["han_duyet"], "[?]")
        self.assertEqual(dong_dau["tep"], "[?]")
        self.assertEqual(ket_qua["yeu_cau"][1]["so_thao_luan"], "[?]")

        # Bản v1 đưa vào chuyen_tu_du_lieu_cu vẫn hợp lệ
        tep_v1 = self._ghi_json("v1_qua_chuyen.json", _du_lieu(_yeu_cau(9, "2030-01-12")))
        self.assertEqual(base_request.chuyen_tu_du_lieu_cu(tep_v1)["schema"], "base_request.v1")

        # File thiếu items bị từ chối
        tep_loi = self._ghi_json("cu_loi.json", {"lay_luc": "2030-01-10"})
        with self.assertRaisesRegex(ValueError, "items"):
            base_request.chuyen_tu_du_lieu_cu(tep_loi)

    def test_plugin_thu_thap_chi_doc_va_khong_cung_mien(self):
        js_path = ROOT / "plugins" / "base_request" / "thu_thap.js"
        readme_path = ROOT / "plugins" / "base_request" / "README.md"
        self.assertTrue(js_path.is_file())
        self.assertTrue(readme_path.is_file())
        noi_dung = js_path.read_text(encoding="utf-8")
        self.assertIn("base_request.v2", noi_dung)
        self.assertIn("location.origin", noi_dung)
        for cam in ("fetch(", "XMLHttpRequest", "document.cookie", "localStorage", "password", "request.base.vn",
                    "data-file", "dataset"):
            self.assertNotIn(cam, noi_dung)

    def test_v2_doc_hop_le_va_tu_choi(self):
        data = _du_lieu_v2(_yc_v2(1))
        self.assertEqual(base_request.doc(self._ghi_json("v2_hop_le.json", data)), data)
        sai = {
            "link_sai_mien": {"link": "https://example.invalid/home?request=1"},
            "tep_sai_kieu": {"tep": "[?]"},
            "thao_luan_sai": {"thao_luan": ["x"]},
            "duyet_sai": {"nguoi_xet_duyet": "An"},
            "so_sai": {"so_thao_luan": "2"},
        }
        for ten, doi in sai.items():
            with self.subTest(ten), self.assertRaises(ValueError):
                base_request.doc(self._ghi_json(f"v2_{ten}.json", _du_lieu_v2(_yc_v2(1, **doi))))
        with self.assertRaises(ValueError):
            base_request.doc(self._ghi_json("v2_schema_la.json", {**data, "schema": "base_request.v9"}))

    def test_v2_tong_hop_khong_hong(self):
        data = _du_lieu_v2(_yc_v2(1, han="03/12/2030"), _yc_v2(2, trang_thai="Đã duyệt"))
        kq = base_request.tong_hop(data, ngay_hom_nay="2030-12-01")
        self.assertEqual([x["id"] for x in kq["yeu_cau"]], ["1"])
        self.assertEqual(kq["yeu_cau"][0]["con_lai_ngay"], 2)

    def test_xuat_md_v2_thu_tu_noi_dung_thao_luan(self):
        data = _du_lieu_v2(
            _yc_v2(2, thoi_gian_tao="10:00 05/12/2030", tieu_de="Đề xuất sau"),
            _yc_v2(3, thoi_gian_tao="[?]", tieu_de="Đề xuất chưa rõ ngày", han="[?]", tep=[], thao_luan=[]),
            _yc_v2(1, thoi_gian_tao="09:00 03/12/2030", tieu_de="Đề xuất trước <b>",
                   noi_dung="Dòng một\nDòng hai",
                   tep=[{"ten": "Bản vẽ giả.pdf", "dung_luong": "506 KB", "thoi_gian": "17:16 03/12/2030"}],
                   thao_luan=[{"nguoi": "Người A", "gio": "18:32 Dec 03, 2030", "noi_dung": "Trả lời giả", "so_dinh_kem": 2}]),
        )
        dich = base_request.xuat_md(data, self.thu_muc / "bao_cao.md", ngay_hom_nay="2030-12-06")
        md = dich.read_text(encoding="utf-8")
        self.assertTrue(md.startswith("# Base Request - tổng hợp 2030-12-06"))
        self.assertLess(md.index("## 1. Đề xuất trước"), md.index("## 2. Đề xuất sau"))
        self.assertLess(md.index("## 2. Đề xuất sau"), md.index("## 3. Đề xuất chưa rõ ngày"))
        for chuoi in ("> Dòng một\n> Dòng hai", "Bản vẽ giả.pdf (506 KB)", "Người A", "18:32 Dec 03, 2030",
                      "Trả lời giả", "đính kèm: 2", "\\<b\\>"):
            self.assertIn(chuoi, md)
        self.assertNotIn("<b>", md)

    def test_xuat_md_v1_van_chay(self):
        dich = base_request.xuat_md(self._du_lieu_xuat(), self.thu_muc / "v1.md", ngay_hom_nay="2030-01-10")
        md = dich.read_text(encoding="utf-8")
        self.assertIn("Tệp giả lập", md)
        self.assertIn("=1+1", md)

    @unittest.skipUnless(shutil.which("node"), "Không có Node")
    def test_phan_tich_chi_tiet_bang_node(self):
        van_ban = "\n".join([
            "Trạng thái: Đang chờ duyệt", "THÔNG TIN ĐỀ XUẤT", "MÃ ĐỀ XUẤT: 123",
            "Người tạo", "Người tạo giả", "Nhóm đề xuất", "Nhóm giả", "Thời gian tạo", "17:16 03/12/2030",
            "Cập nhật gần nhất", "18:00 03/12/2030", "Thời hạn của đề xuất", "Không có hạn",
            "Nội dung đề xuất", "Dòng một", "Dòng hai", "TÀI LIỆU ĐÍNH KÈM", "CÔNG VIỆC", "LIÊN KẾT",
            "THẢO LUẬN", "1 thảo luận", "TẢI THÊM CÁC THẢO LUẬN TRƯỚC",
            "Người A chia sẻ một thảo luận", "18:32 Dec 03, 2030", "Nội dung giả", "Xem trước · Tải xuống",
            "Thảo luận 0 ·", "Thích", "NGƯỜI XÉT DUYỆT", "Người duyệt giả", "@duyet_gia · Chức danh giả",
            "NGƯỜI THEO DÕI", "CÔNG TY CỔ PHẦN GIẢ Tin nhắn",
        ])
        js = ROOT / "plugins" / "base_request" / "thu_thap.js"
        tep_van_ban = self.thu_muc / "chi_tiet.txt"
        tep_van_ban.write_text(van_ban, encoding="utf-8")
        ma = ("const m=require(process.argv[1]);"
              "console.log(JSON.stringify(m.phanTichChiTiet(require('fs').readFileSync(process.argv[2],'utf8'),'Tiêu đề giả')))")
        kq = subprocess.run(["node", "-e", ma, str(js), str(tep_van_ban)], capture_output=True,
                            encoding="utf-8", timeout=30, check=True)
        r = json.loads(kq.stdout)
        self.assertEqual((r["id"], r["trang_thai"], r["nguoi_tao"], r["nhom"]),
                         ("123", "Đang chờ duyệt", "Người tạo giả", "Nhóm giả"))
        self.assertEqual(r["noi_dung"], "Dòng một\nDòng hai")
        self.assertEqual(r["nguoi_xet_duyet"], ["Người duyệt giả"])
        self.assertEqual(r["so_thao_luan"], 1)
        self.assertEqual(r["thao_luan"][0], {"nguoi": "Người A", "gio": "18:32 Dec 03, 2030",
                                              "noi_dung": "Nội dung giả", "so_dinh_kem": 1})

    # ===== Bảng tổng hợp tiến độ duyệt =====
    @staticmethod
    def _moc(gio, hanh_dong, ai):
        return {"gio": gio, "hanh_dong": hanh_dong, "ai": ai, "mo_ta": f"{ai} {hanh_dong}"}

    def _du_lieu_tien_do(self):
        bon = ["An", "Bình", "Chi", "Dũng"]
        return _du_lieu_v2(
            _yc_v2("A", trang_thai="Đã chấp thuận", thoi_gian_tao="09:00 03/12/2030", han="05/12/2030",
                   nguoi_xet_duyet=bon, nhom="Nhóm 1", so_thao_luan=2,
                   tep=[{"ten": "t.pdf", "dung_luong": "1 KB", "thoi_gian": "[?]"}],
                   moc=[self._moc("2030-12-03 09:00", "tao", "Người tạo giả lập"),
                        self._moc("2030-12-03 11:30", "duyet", "An"),
                        self._moc("2030-12-03 15:00", "duyet", "  bình ")]),
            _yc_v2("B", thoi_gian_tao="09:00 06/12/2030", han="08/12/2030", nguoi_xet_duyet=bon,
                   nhom="Nhóm 1", moc=[self._moc("2030-12-06 10:00", "duyet", "An")]),
            _yc_v2("C", thoi_gian_tao="09:00 09/12/2030", han="[?]", nhom="Nhóm 2"),
            _yc_v2("D", thoi_gian_tao="10:00 09/12/2030", han="20/12/2030", nguoi_xet_duyet=["[?]"]),
        )

    def test_tong_hop_tien_do(self):
        bay_gio = datetime(2030, 12, 10, 9, 0)
        kq = base_request.tong_hop_tien_do(self._du_lieu_tien_do(), bay_gio=bay_gio)
        a, b, c, d = kq["dong"]
        self.assertEqual((a["so_da_duyet"], a["tong_nguoi_duyet"], a["ti_le"], a["dang_cho"]), (2, 4, 100, []))
        self.assertEqual(a["gio_duyet_xong"], datetime(2030, 12, 3, 15, 0))
        self.assertEqual((a["gio_xu_ly"], a["gio_da_cho"], a["cho_lau"], a["qua_han"]), (6.0, None, False, False))
        self.assertEqual((a["so_thao_luan"], a["so_tep"]), (2, 1))
        self.assertEqual((b["ti_le"], b["dang_cho"]), (25.0, ["Bình", "Chi", "Dũng"]))
        self.assertEqual((b["gio_da_cho"], b["cho_lau"], b["qua_han"], b["gio_xu_ly"]), (96.0, True, True, None))
        self.assertEqual((c["gio_da_cho"], c["cho_lau"], c["qua_han"], c["ti_le"]), (24.0, False, None, 0.0))
        self.assertIsNone(c["han"])
        self.assertEqual((d["tong_nguoi_duyet"], d["ti_le"], d["qua_han"]), (0, None, False))
        s = kq["thong_ke"]
        self.assertEqual((s["tong"], s["cho_duyet"], s["da_chap_thuan"], s["da_tu_choi"], s["qua_han"]), (4, 3, 1, 0, 1))
        self.assertEqual((s["gio_xu_ly_tb"], s["cho_lau_nhat"]), (6.0, 96.0))
        self.assertEqual(s["theo_nhom"]["Nhóm 1"], {"so_luong": 2, "gio_xu_ly_tb": 6.0, "gio_xu_ly_max": 6.0})
        self.assertEqual(s["theo_nguoi_tao"]["Người tạo giả lập"]["so_luong"], 4)

    def test_tu_choi_ghi_ro_tu_choi(self):
        bon = ["An", "Bình", "Chi", "Dũng"]
        data = _du_lieu_v2(_yc_v2("E", trang_thai="Đã từ chối", thoi_gian_tao="09:00 03/12/2030", han="05/12/2030",
                                  nguoi_xet_duyet=bon, nhom="Nhóm 1",
                                  moc=[self._moc("2030-12-03 10:00", "duyet", "An"),
                                       self._moc("2030-12-03 12:00", "tu_choi", "Bình")]))
        bay_gio = datetime(2030, 12, 10, 9, 0)
        e = base_request.tong_hop_tien_do(data, bay_gio=bay_gio)["dong"][0]
        self.assertEqual((e["tu_choi"], e["dang_cho"], e["gio_da_cho"], e["cho_lau"]), (True, [], None, False))
        duong_dan = self.thu_muc / "tu_choi.xlsx"
        base_request.xuat_xlsx_tien_do(data, duong_dan, bay_gio=bay_gio)
        wb = load_workbook(duong_dan)
        try:
            ws = wb["Tổng hợp"]
            self.assertEqual((ws.cell(2, 7).value, ws.cell(2, 8).value, ws.cell(2, 9).value), ("Đã từ chối", "Từ chối", None))
        finally:
            wb.close()

    def test_parse_ngay_ba_dinh_dang(self):
        for chuoi in ("17:16 05/12/2026", "17:16 Dec 05, 2026", "2026-12-05T17:16:00"):
            self.assertEqual(base_request._ngay_vn(chuoi), datetime(2026, 12, 5, 17, 16), chuoi)
        for chuoi in ("[?]", "Không có hạn", "", None):
            self.assertIsNone(base_request._ngay_vn(chuoi))

    def test_xuat_xlsx_tien_do(self):
        duong_dan = self.thu_muc / "tien_do.xlsx"
        base_request.xuat_xlsx_tien_do(self._du_lieu_tien_do(), duong_dan, bay_gio=datetime(2030, 12, 10, 9, 0))
        with zipfile.ZipFile(duong_dan) as z:
            self.assertEqual(sum(1 for n in z.namelist() if n.startswith("xl/worksheets/sheet")), 3)
        wb = load_workbook(duong_dan)
        try:
            self.assertEqual(wb.sheetnames, ["Tổng hợp", "Người duyệt", "Thống kê"])
            ws = wb["Tổng hợp"]
            self.assertEqual(ws.max_row, 5)  # 1 tiêu đề + 4 đề xuất
            self.assertEqual([c.value for c in ws[1]][:2], ["Mã", "Tiêu đề"])
            self.assertEqual([ws.cell(r, 1).value for r in range(2, 6)], ["D", "C", "B", "A"])  # ngày tạo giảm dần
            ma = {ws.cell(r, 1).value: r for r in range(2, 6)}
            self.assertEqual(ws.cell(ma["B"], 8).value, "1/4 (25%)")
            self.assertEqual(ws.cell(ma["A"], 8).value, "100%")
            self.assertEqual(ws.cell(ma["B"], 13).value, "Có")
            self.assertTrue(ws.cell(ma["B"], 13).fill.fgColor.rgb.endswith("FDE8E7"))
            self.assertTrue(ws.cell(ma["B"], 12).fill.fgColor.rgb.endswith("FFF0DD"))
            self.assertEqual(ws.cell(ma["B"], 5).number_format, "dd/mm/yyyy hh:mm")
            self.assertEqual(ws.cell(ma["B"], 12).value, 96.0)
            self.assertTrue(ws.freeze_panes and ws.auto_filter.ref)
            nd = wb["Người duyệt"]
            self.assertEqual(nd.max_row, 1 + 4 + 4 + 0 + 1)  # A: 4 người, B: 4, C: 1 (Người duyệt giả lập), D: 1 ([?] bị bỏ -> 0)
            self.assertFalse(wb.properties.creator)
            self.assertTrue(all(s.sheet_state == "visible" for s in wb.worksheets))
        finally:
            wb.close()

    def test_v2_moc_tuy_chon(self):
        moc = [self._moc("2030-12-03 09:00", "tao", "Người tạo giả lập")]
        self.assertTrue(base_request.doc(self._ghi_json("v2_moc.json", _du_lieu_v2(_yc_v2(1, moc=moc)))))
        self.assertTrue(base_request.doc(self._ghi_json("v2_cu.json", _du_lieu_v2(_yc_v2(1)))))
        for sai in ("x", ["x"], [{**moc[0], "hanh_dong": "la"}]):
            with self.assertRaises(ValueError):
                base_request.doc(self._ghi_json("v2_moc_sai.json", _du_lieu_v2(_yc_v2(1, moc=sai))))

    @unittest.skipUnless(shutil.which("node"), "Không có Node")
    def test_phan_tich_moc_bang_node(self):
        van_ban = "\n".join([
            "THÔNG TIN ĐỀ XUẤT", "MÃ ĐỀ XUẤT: 7", "Thời gian tạo", "10:13 30/12/2030",
            "NGƯỜI THEO DÕI", "HÀNH ĐỘNG CHÍNH",
            "DEC 30", "10:13", "Request created", "Nguyễn Văn An created this request",
            "DEC 31", "17:31", "Trần Thị Bình approved the request",
            "JAN 02", "09:05", "Lê Văn Chi rejected the request",
            "JAN 03", "09:10", "Lê Văn Chi đã chuyển tiếp",
            "LỊCH SỬ HOẠT ĐỘNG", "DEC 29", "01:00", "Không thuộc mục",
        ])
        ma = ("const m=require(process.argv[1]);"
              "console.log(JSON.stringify(m.phanTichChiTiet(require('fs').readFileSync(process.argv[2],'utf8'),'T').moc))")
        tep_van_ban = self.thu_muc / "moc.txt"
        tep_van_ban.write_text(van_ban, encoding="utf-8")
        kq = subprocess.run(["node", "-e", ma, str(ROOT / "plugins" / "base_request" / "thu_thap.js"), str(tep_van_ban)],
                            capture_output=True, encoding="utf-8", timeout=30, check=True)
        moc = json.loads(kq.stdout)
        self.assertEqual([(m["gio"], m["hanh_dong"], m["ai"]) for m in moc], [
            ("2030-12-30 10:13", "tao", "Nguyễn Văn An"),
            ("2030-12-31 17:31", "duyet", "Trần Thị Bình"),
            ("2031-01-02 09:05", "tu_choi", "Lê Văn Chi"),
            ("2031-01-03 09:10", "khac", "[?]"),
        ])

    # Trang giả với đồng hồ ảo: nút tải thêm không bao giờ biến mất, thảo luận về trễ, 20 thảo luận mỗi lần.
    TRANG_GIA = r"""
const fs = require("fs"), vm = require("vm");
const [tep, cauHinh] = [process.argv[2], JSON.parse(process.argv[3])];
let gio = 0; const hen = [];
const setTimeoutAo = (f, ms) => { hen.push({ t: gio + (ms || 0), f }); };
let mo = null, bamNut = 0, taiVe = 0;
const NUT = "TẢI THÊM CÁC THẢO LUẬN TRƯỚC";
const nut = { children: [], textContent: NUT, click() {
  bamNut++; const m = mo; setTimeoutAo(() => { m.hien = Math.min(m.n, m.hien + 20); }, 400); } };
const hang = cauHinh.muc.map((c) => {
  const m = { ...c, hien: 0 };
  const h = { getAttribute: () => m.id };
  m.el = { innerText: "Đề xuất " + m.id, closest: () => h, click() {
    if (m.hong) return;
    setTimeoutAo(() => { m.hien = 0; mo = m; setTimeoutAo(() => { m.hien = Math.min(m.n, 20); }, 200); }, 200); } };
  return m;
});
const vanBan = () => !mo ? "" : ["THÔNG TIN ĐỀ XUẤT", "MÃ ĐỀ XUẤT: " + mo.id, "Thời gian tạo", "09:00 03/12/2030",
  "THẢO LUẬN", "Ghim", mo.n + " thảo luận",
  ...Array.from({ length: mo.hien }, (_, i) => `Người A chia sẻ một thảo luận\n18:32 Dec 03, 2030\nTin ${i}`),
  NUT, "NGƯỜI XÉT DUYỆT"].join("\n");
const document = { title: "Gốc", body: { get innerText() { return vanBan(); }, appendChild() {} },
  createElement: (the) => the === "iframe" ? { set src(u) { khung.push(u); } }
    : { click() { taiVe++; tenTai.push(this.download); }, remove() {} },
  querySelectorAll: (q) => q === ".name.text-link" ? hang.map((m) => m.el) : q.startsWith("a, button") ? [nut]
    : !mo ? [] : q === ".file-list .file" ? (mo.tep || []).map((t) => ({ querySelector: (c) =>
      c === ".a.url" ? { getAttribute: () => t.link } : c === ".file-desc" ? { innerText: t.co + " · 1 phút trước" } : null }))
    : q === ".request-posts .li.post" ? (mo.bai || []) : [] };
const khung = [], tenTai = [];
class DateAo extends Date { static now() { return gio; } }
const ctx = { document, setTimeout: setTimeoutAo, Date: DateAo, URL, URLSearchParams, Blob, console: { log() {} },
  window: { jQuery: (p) => ({ data: () => p }) },
  location: { hostname: "request.base.vn", origin: "https://request.base.vn", get search() { return mo ? "?request=" + mo.id : ""; } } };
(async () => {
  let xong = null;
  vm.runInNewContext(fs.readFileSync(tep, "utf8").replace('CHE_DO = "day_du"', `CHE_DO = "${cauHinh.che_do}"`), ctx).then((r) => { xong = r; });
  while (xong === null) {
    await new Promise(setImmediate);
    if (xong !== null || !hen.length) continue;
    hen.sort((a, b) => a.t - b.t); const h = hen.shift(); gio = h.t; h.f();
  }
  console.log(JSON.stringify({ kq: xong ? JSON.parse(xong) : null, giay: gio / 1000, bamNut, taiVe, khung, tenTai, tieuDe: document.title }));
})();
"""

    def test_chi_tai_tep_moi(self):
        goc = self.thu_muc / "luu"
        noi = goc / "Tep dinh kem 2030-12-01" / "77 - Mua thep"
        noi.mkdir(parents=True)
        (noi / "cu.pdf").write_bytes(b"x" * 2048)
        (goc / "tep dinh kem moi").mkdir()
        (goc / "tep dinh kem moi" / "BR_20301203000000_78_01.pdf").write_bytes(b"y" * 4096)
        ds = base_tep.da_co(goc)
        self.assertEqual(ds, [("77", ".pdf", 2048, "cu"), ("78", ".pdf", 4096, "")])
        js = self.thu_muc / "thu_thap_da_co.js"
        js.write_text((ROOT / "plugins" / "base_request" / "thu_thap.js").read_text(encoding="utf-8")
                      .replace("const DA_TAI = [];", f"const DA_TAI = {json.dumps(ds)};"), encoding="utf-8")
        link = lambda n: f"https://api.base.vn/files/a?name={n}"
        r = self._chay_trang_gia({"id": "77", "n": 0, "tep": [{"link": link("cu.pdf"), "co": "2 KB"}, {"link": link("moi.pdf"), "co": "9 KB"},
                                                              {"link": link("moi.pdf"), "co": "9 KB"}]},
                                 {"id": "78", "n": 0, "tep": [{"link": link("ten that.pdf"), "co": "4 KB"}]}, che_do="tep", js=js)
        self.assertEqual([(m["id"], [t["ten"] for t in m["tep"]]) for m in r["kq"]["muc"]], [("77", ["moi.pdf"])])
        self.assertEqual(len(r["khung"]), 1)

    def _chay_trang_gia(self, *muc, che_do="day_du", js=None):
        tep = self.thu_muc / "trang_gia.js"
        tep.write_text(self.TRANG_GIA, encoding="utf-8")
        kq = subprocess.run(["node", str(tep), str(js or ROOT / "plugins" / "base_request" / "thu_thap.js"),
                             json.dumps({"muc": list(muc), "che_do": che_do})],
                            capture_output=True, encoding="utf-8", timeout=60, check=True)
        return json.loads(kq.stdout)

    @unittest.skipUnless(shutil.which("node"), "Không có Node")
    def test_thu_thap_du_thao_luan_va_khong_bam_thua(self):
        r = self._chay_trang_gia({"id": "1", "n": 5}, {"id": "2", "n": 45}, {"id": "3", "n": 20})
        self.assertEqual([(x["id"], x["so_thao_luan"]) for x in r["kq"]["yeu_cau"]], [("1", 5), ("2", 45), ("3", 20)])
        self.assertEqual(r["kq"]["canh_bao"], [])
        self.assertEqual((r["bamNut"], r["taiVe"], r["tieuDe"]), (2, 1, "Gốc"))
        self.assertLess(r["giay"], 10)
        base_request.doc(self._ghi_json("trang_gia.json", r["kq"]))

    @unittest.skipUnless(shutil.which("node"), "Không có Node")
    def test_thu_thap_hong_mot_muc_va_dung_khi_hong_lien_tiep(self):
        tot, hong = {"id": "1", "n": 1}, [{"id": str(i), "n": 1, "hong": True} for i in range(2, 6)]
        r = self._chay_trang_gia(tot, hong[0], {"id": "9", "n": 2})
        self.assertEqual([x["id"] for x in r["kq"]["yeu_cau"]], ["1", "[?]", "9"])
        self.assertEqual(len(r["kq"]["canh_bao"]), 1)
        r = self._chay_trang_gia(tot, *hong)
        self.assertEqual((r["kq"], r["taiVe"]), (None, 0))
        self.assertIn("DỪNG ở 4/5", r["tieuDe"])

    @unittest.skipUnless(shutil.which("node"), "Không có Node")
    def test_che_do_tep_ke_khong_co_duong_dan_va_chi_nhan_mien_base(self):
        goc = "https://api.base.vn/files/download?fid=BIMAT"
        r = self._chay_trang_gia({"id": "77", "n": 1, "tep": [
            {"link": goc + "1&name=T%E1%BB%9D%20tr%C3%ACnh.pdf", "co": "5.00 MB"},
            {"link": "https://kexau.invalid/files/download?fid=BIMAT2&name=x.pdf", "co": "1 KB"},
        ], "bai": [{"attachments": [{"name": "anh.jpg", "size": 9, "download": goc + "3&name=anh.jpg"}]}, {}]},
            che_do="tep")
        luot = r["kq"]["luot"]
        self.assertEqual(r["tenTai"], [f"base_tep_{luot}.json"])
        self.assertEqual([(t["ma"], t["ten"], t["nguon"], t["byte"], t["dung_luong"]) for t in r["kq"]["muc"][0]["tep"]], [
            (f"BR_{luot}_77_01.pdf", "Tờ trình.pdf", "chinh", None, "5.00 MB"),
            (f"BR_{luot}_77_02.jpg", "anh.jpg", "thao_luan", 9, "")])
        self.assertEqual(r["khung"], [f"{goc}1&name=BR_{luot}_77_01.pdf", f"{goc}3&name=BR_{luot}_77_02.jpg"])
        self.assertEqual(len(r["kq"]["canh_bao"]), 1)
        self.assertNotIn("BIMAT", json.dumps(r["kq"]))
        self.assertNotIn("http", json.dumps(r["kq"]["muc"]))

    def _luot_tep(self, ten_thu_muc, tep, luot="20301204080910"):
        tai = self.thu_muc / ten_thu_muc / "tai"
        dich = self.thu_muc / ten_thu_muc / "dich"
        tai.mkdir(parents=True, exist_ok=True)
        dich.mkdir(exist_ok=True)
        ds = []
        for i, (ten, noi_dung, doi) in enumerate(tep, 1):
            ma = f"BR_{luot}_77_{i:02d}.pdf"
            if noi_dung is not None:
                (tai / ma).write_bytes(noi_dung)
            ds.append({"ma": ma, "ten": ten, "nguon": "chinh", "byte": len(noi_dung or b"x"), "dung_luong": "", **doi})
        (tai / f"base_tep_{luot}.json").write_text(json.dumps({
            "schema": "base_tep.v1", "luot": luot, "muc": [{"id": "77", "tieu_de": "Mua: thép/ống", "tep": ds}],
            "canh_bao": []}), encoding="utf-8")
        return tai, dich

    def test_xep_tep_trung_ten_thieu_va_chay_lai(self):
        tai, dich = self._luot_tep("xep", [
            ("a.pdf", b"mot", {}), ("a.pdf", b"hai", {}), ("..\\..\\con.pdf", b"ba", {}),
            ("b.pdf", None, {}), ("c.pdf", b"BAD_REQUEST_1", {"byte": None, "dung_luong": "2 KB"}),
            ("d.pdf", b"BAD_REQUEST_1", {"byte": None}), ("e.pdf", b"x" * 2100, {"byte": None, "dung_luong": "2 KB"})])
        kq = base_tep.xep(tai, dich)
        noi = dich / "Tep dinh kem 2030-12-04" / "77 - Mua_ thép_ống"
        self.assertEqual({p.name: p.read_bytes()[:3] for p in noi.iterdir()},
                         {"a.pdf": b"mot", "a_2.pdf": b"hai", "_.._con.pdf": b"ba", "e.pdf": b"xxx"})
        self.assertEqual((kq["tong"], kq["da_xep"], [t["ten"] for t in kq["thieu"]]), (7, 4, ["b.pdf", "c.pdf", "d.pdf"]))
        self.assertEqual([p.name for p in dich.iterdir()], ["Tep dinh kem 2030-12-04"])
        (tai / "BR_20301204080910_77_04.pdf").write_bytes(b"x")
        kq = base_tep.xep(tai, dich)
        self.assertEqual((kq["da_xep"], kq["da_co"], len(kq["thieu"])), (1, 4, 2))
        self.assertEqual((noi / "a.pdf").read_bytes(), b"mot")
        # Lượt mới cùng ngày: bản giống hệt thì bỏ qua, bản khác nội dung thì thêm hậu tố.
        self._luot_tep("xep", [("a.pdf", b"mot", {}), ("b.pdf", b"moi", {})], luot="20301204100000")
        kq = base_tep.xep(tai, dich)
        self.assertEqual((kq["da_xep"], kq["da_co"], kq["thieu"]), (1, 1, []))
        self.assertEqual(((noi / "b.pdf").read_bytes(), (noi / "b_2.pdf").read_bytes()), (b"x", b"moi"))

    def test_ten_an_toan(self):
        self.assertEqual(base_tep.ten_an_toan("Tờ trình rất dài 30.11.2026", 20, giu_duoi=False), "Tờ trình rất dài 30")
        self.assertEqual(base_tep.ten_an_toan("Tờ trình rất dài.xlsx", 13), "Tờ trình.xlsx")
        self.assertEqual(base_tep.ten_an_toan("con.pdf", 20), "_con.pdf")

    def test_xep_tep_tu_choi_bang_ke_xau(self):
        for i, ma in enumerate(("..\\x.pdf", "C:/x.pdf", "BR_20301204080910_77_01.pdf/../y")):
            tai, dich = self._luot_tep(f"xau_{i}", [("a.pdf", b"mot", {"ma": ma})])
            with self.subTest(ma), self.assertRaises(ValueError):
                base_tep.xep(tai, dich)


if __name__ == "__main__":
    unittest.main()
