"""Kiểm API cục bộ qua HTTP bằng dữ liệu giả lập."""
import base64
import io
import json
import socket
import sys
import unittest
from datetime import datetime
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from app.may_chu import tao_may_chu


class TestMayChu(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_may_chu_{uuid4().hex}"
        self.goc.mkdir()
        self.tep_cau_hinh = self.goc / "cau_hinh.json"
        self.phien = self.goc / "phien"
        self.may_chu = tao_may_chu(0, cau_hinh=self.tep_cau_hinh, phien=self.phien)
        self.addCleanup(self.may_chu.server_close)
        self.thread = Thread(target=self.may_chu.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.dung_may_chu)
        self.host = "127.0.0.1:" + str(self.may_chu.server_port)
        self.http = build_opener(ProxyHandler({}))
        self.token = self.may_chu.ung_dung.token

    def dung_may_chu(self):
        self.may_chu.shutdown()
        self.thread.join(2)

    def gui(self, dia_chi, du_lieu=None, *, headers=None, token=True):
        data = None
        tieu_de = {}
        if du_lieu is not None:
            data = json.dumps(du_lieu, ensure_ascii=False).encode()
            tieu_de["Content-Type"] = "application/json"
        if token and dia_chi.startswith("/api/"):
            tieu_de["X-Bo-Token"] = self.token
        tieu_de.update(headers or {})
        yeu_cau = Request(f"http://{self.host}{dia_chi}", data=data, headers=tieu_de)
        try:
            phan_hoi = self.http.open(yeu_cau, timeout=10)
        except HTTPError as exc:
            phan_hoi = exc
        with phan_hoi:
            text = phan_hoi.read().decode("utf-8")
            return phan_hoi.code, json.loads(text) if phan_hoi.headers.get_content_type() == "application/json" else text

    def api(self, dia_chi, du_lieu=None, *, trang_thai=200, **kwargs):
        ma, kq = self.gui("/api/" + dia_chi, du_lieu, **kwargs)
        self.assertEqual(ma, trang_thai, kq)
        self.assertIs(kq["ok"], ma == 200)
        if ma != 200:
            self.assertRegex(kq["loi"], r"[À-ỹ]")
            self.assertNotIn("Traceback", kq["loi"])
            self.assertNotIn(str(self.goc), kq["loi"])
        return kq

    def tai_len(self, ten, data):
        return {"tai_len": {"ten": ten, "base64": base64.b64encode(data).decode("ascii")}}

    def tao_xlsx_coc(self, *hang, ten="du-lieu.xlsx"):
        tep = self.phien / ten
        self.phien.mkdir(exist_ok=True)
        wb = Workbook()
        for dong in hang:
            wb.active.append(dong)
        wb.create_sheet("Bỏ qua").append(["Không lấy dòng này"])
        with patch("tempfile.tempdir", str(self.goc)):
            wb.save(tep)
        wb.close()
        return tep

    def test_nghiem_thu_coc_doc_va_xuat_xlsx(self):
        api = "nghiem-thu-coc/"
        self.assertEqual(self.api(api + "mau")["mau"], [])
        tep_mau = self.tao_xlsx_coc(
            ["{{ cọc }}", "{{ chieu_dai }}", "{{nguoi_ky}}", "{{ngay}}", "=B1+1", "{{ghi_chu}}"],
            ten="Mẫu.xlsx",
        )
        mau = self.api(api + "mau", self.tai_len(tep_mau.name, tep_mau.read_bytes()))["mau"]
        self.assertEqual(len(mau["the"]), 5)
        self.assertEqual(self.api(api + "mau")["mau"], [mau])
        tep = self.tao_xlsx_coc(["Cọc", "Chiều   dài"], ["../A/B", 0], ["../a\\b", None])
        bang = self.api(api + "doc", {"duong_dan": str(tep)})
        self.assertEqual(bang["cot"], [
            {"ten": "Cọc", "khoa": "coc"}, {"ten": "Chiều   dài", "khoa": "chieu_dai"},
        ])
        self.assertEqual(bang["hang"], [
            {"coc": "../A/B", "chieu_dai": "0"}, {"coc": "../a\\b", "chieu_dai": ""},
        ])
        self.assertEqual(self.api(api + "doc", self.tai_len(tep.name, tep.read_bytes())), bang)
        self.api(api + "thong-tin", {"thong_tin": {"nguoi_ky": "Nguyễn Văn A"}})
        bang["hang"][0]["ghi_chu"] = "Đã bổ sung"
        payload = {"ma_mau": mau["ma"], "cot_ten": "coc", "hang": bang["hang"]}
        xuat = self.api(api + "xuat", payload)
        self.assertEqual(xuat["can_xem"], 1)
        self.assertTrue(xuat["ten_tep"].endswith(".zip"))
        with ZipFile(io.BytesIO(base64.b64decode(xuat["noi_dung_base64"]))) as goi:
            ten = goi.namelist()
            self.assertEqual(len({t.casefold() for t in ten}), 2)
            for idx, t in enumerate(ten):
                self.assertRegex(t, r"^BBNT_Coc-khoan-nhoi_[^/\\:]+_\d{8}\.xlsx$")
                with io.BytesIO(goi.read(t)) as source:
                    wb = load_workbook(source)
                    self.assertEqual(wb.active["B1"].value, 0 if idx == 0 else "[?]")
                    self.assertEqual(wb.active["C1"].value, "Nguyễn Văn A")
                    self.assertEqual(wb.active["D1"].value, datetime.now().strftime("%d/%m/%Y"))
                    self.assertEqual(wb.active["E1"].value, "=B1+1")
                    self.assertEqual(wb.active["F1"].value, "Đã bổ sung" if idx == 0 else "[?]")
                    self.assertNotEqual(wb.properties.creator, "openpyxl")
                    wb.close()

    def test_nghiem_thu_coc_docx_va_thong_tin_theo_cong_truong(self):
        api = "nghiem-thu-coc/"
        self.api("cau-hinh", {"cong_truong": [
            {"id": "ct_a", "ten": "Công trường A"}, {"id": "ct_b", "ten": "Công trường B"},
        ]})
        for ma, ten in [("", "Dự án chung"), ("ct_a", "Dự án A"), ("ct_b", "Dự án B")]:
            self.api(api + "thong-tin", {"cong_truong": ma, "thong_tin": {"du_an": ten}})
        self.assertEqual(self.api(api + "thong-tin?cong_truong=ct_b")["thong_tin"]["du_an"], "Dự án B")
        self.assertEqual(self.api(api + "thong-tin")["thong_tin"]["du_an"], "Dự án chung")
        raw = io.BytesIO()
        with ZipFile(raw, "w") as goi:
            goi.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                         'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{{du_an}} {{coc}}</w:t>'
                         '</w:r></w:p></w:body></w:document>')
        mau = self.api(api + "mau", self.tai_len("BBNT.docx", raw.getvalue()))["mau"]
        payload = {"cong_truong": "ct_a", "ma_mau": mau["ma"], "cot_ten": "coc", "hang": [{"coc": "M1-C1"}]}
        for _ in range(2):
            xuat = self.api(api + "xuat", payload)
            self.assertRegex(xuat["ten_tep"], r"^BBNT_Coc-khoan-nhoi_M1-C1_\d{8}\.docx$")
            self.assertEqual(xuat["can_xem"], 0)
            with ZipFile(io.BytesIO(base64.b64decode(xuat["noi_dung_base64"]))) as goi:
                self.assertIn("Dự án A M1-C1", goi.read("word/document.xml").decode())

    def test_nghiem_thu_coc_du_lieu_sai(self):
        api = "nghiem-thu-coc/"
        tep = self.tao_xlsx_coc(["Cọc", "Coc"], ["C01", 1])
        raw = tep.read_bytes()
        for ten, noi_dung in [("mau.csv", raw), ("../mau.xlsx", raw), ("mau.xlsx", b"khong phai excel")]:
            self.api(api + "mau", self.tai_len(ten, noi_dung), trang_thai=400)
        macro = io.BytesIO(raw)
        with ZipFile(macro, "a") as goi:
            goi.writestr("xl/vbaProject.bin", b"macro gia lap")
        self.assertIn("macro", self.api(api + "mau", self.tai_len("mau.xlsx", macro.getvalue()),
                                        trang_thai=400)["loi"])
        self.api(api + "doc", self.tai_len(tep.name, raw), trang_thai=400)
        self.api(api + "doc", self.tai_len("du-lieu.xlsx", b"khong phai excel"), trang_thai=400)
        self.api(api + "doc", {"duong_dan": str(self.goc / ".." / "ngoai.xlsx")}, trang_thai=400)
        self.api(api + "xuat", {"ma_mau": "../mau", "hang": []}, trang_thai=400)
        self.api(api + "thong-tin", {"thong_tin": {"du_an": []}}, trang_thai=400)
        self.api(api + "thong-tin?cong_truong=../ngoai", trang_thai=400)

    def tao_excel(self):
        tep = self.goc / "mau.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.title = "Khoi luong"
        ws.cell(15, 1, "DẤU GIẢ LẬP")
        ws.append(["C01", 0, None, 1, 2, 3])
        ws.append([None, None, 10, None, None, None, 42, 40.2, 40])
        ws.append(["C02", 10, None, 3, 4, 5])
        ws.append([None, None, 10, None, None, None, 56, 50, 50])
        ws.append(["C03", 20, None, 5, 6, 5])
        ws.append(["Tổng", None, None, None, None, None, 98, 90.2, 90])
        ws = wb.create_sheet("Công thức")
        ws["A1"] = "=2+3"
        ws["A2"] = "=#REF!+1"
        ws["A3"] = "='[mau_ngoai.xlsx]Sheet1'!A1"
        with patch("tempfile.tempdir", str(self.goc)):
            wb.save(tep)
        wb.close()
        return tep

    def test_bao_ve_host_origin_token_va_tep_tinh(self):
        self.api("trang-thai", headers={"Host": "example.invalid"}, trang_thai=403)
        self.api("trang-thai", headers={"Host": "localhost:" + str(self.may_chu.server_port)})
        payload = {"mo_cung_windows": True}
        self.api("cau-hinh", payload, token=False, trang_thai=403)
        self.api("cau-hinh", payload, headers={"X-Bo-Token": "sai"}, trang_thai=403)
        self.api("cau-hinh", payload, headers={"Origin": "http://example.invalid"}, trang_thai=403)
        self.api("cau-hinh", payload, headers={"Content-Type": "text/plain"}, trang_thai=415)
        self.assertFalse(self.tep_cau_hinh.exists())
        self.api("cau-hinh", payload, headers={"Origin": "http://" + self.host})
        self.assertEqual(self.gui("/out/cau_hinh.json")[0], 404)
        self.assertEqual(self.gui("/may_chu.py")[0], 404)
        self.assertEqual(self.gui("/giao_dien.js")[0], 200)
        with tao_may_chu(0, cau_hinh=self.tep_cau_hinh, phien=self.phien) as khac:
            self.assertNotEqual(self.token, khac.ung_dung.token)

    def test_get_va_head_can_ma_phien_va_html_khong_co_ma(self):
        ma, html = self.gui("/")
        self.assertEqual(ma, 200)
        self.assertFalse(self.token in html, "HTML chứa bí mật phiên")
        for dia_chi in ("trang-thai", "cau-hinh", "so-cong-truong"):
            self.api(dia_chi, token=False, trang_thai=403)
            self.api(dia_chi, headers={"X-Bo-Token": "sai"}, trang_thai=403)
            self.api(dia_chi)
        yeu_cau = Request(f"http://{self.host}/api/cau-hinh", method="HEAD")
        with self.assertRaises(HTTPError) as loi:
            self.http.open(yeu_cau, timeout=10)
        self.assertEqual(loi.exception.code, 403)
        loi.exception.close()

    def test_trinh_chay_cap_ma_qua_fragment(self):
        from app.chay import main

        class Console(io.StringIO):
            def reconfigure(self, **kwargs):
                pass

        out = Console()
        with (patch("sys.argv", ["chay", "--cong", "0"]),
              patch("sys.stdout", out), patch("sys.stderr", Console()),
              patch("app.chay.tao_may_chu", return_value=self.may_chu),
              patch.object(self.may_chu, "server_close"),
              patch.object(self.may_chu, "serve_forever")):
            self.assertEqual(main(), 0)
        self.assertIn(f"http://{self.host}/#phien={self.token}", out.getvalue())

    def test_trinh_chay_doi_sang_cong_trong_khi_cong_ban(self):
        from app.chay import main

        class Console(io.StringIO):
            def reconfigure(self, **kwargs):
                pass

        with socket.socket() as dang_giu:
            dang_giu.bind(("127.0.0.1", 0))
            dang_giu.listen()
            cong = dang_giu.getsockname()[1]
            with (patch("sys.argv", ["chay", "--cong", str(cong)]),
                  patch("sys.stdout", Console()), patch("sys.stderr", Console()),
                  patch("app.chay.tao_may_chu", return_value=self.may_chu) as tao,
                  patch.object(self.may_chu, "server_close"),
                  patch.object(self.may_chu, "serve_forever")):
                self.assertEqual(main(), 0)
        self.assertGreater(tao.call_args.args[0], cong)

    def test_cau_hinh_sai_kieu_danh_sach_khong_lam_hong_tong_quan(self):
        self.tep_cau_hinh.write_text(json.dumps({"cong_truong": 1, "module_bat": []}), encoding="utf-8")
        cau_hinh = self.api("cau-hinh")["cau_hinh"]
        self.assertEqual((cau_hinh["cong_truong"], cau_hinh["module_bat"]), ([], {}))
        self.api("tong-quan")
        self.api("so-cong-truong/ghi-tay")

    def test_cau_hinh_va_so_cong_truong_chi_doc_nguon_du_an(self):
        kq = self.api("cau-hinh")
        self.assertEqual(kq["cau_hinh"]["du_lieu"], "")
        nhat_ky = self.api("so-cong-truong")
        self.assertEqual(nhat_ky["nhat_ky"], [])
        self.assertIn("cấu hình", nhat_ky["goi_y"])
        da_mat = self.goc / "chua_co"
        da_mat.mkdir()
        self.api("cau-hinh", {"du_lieu": str(self.goc), "cad": str(da_mat),
                              "nhat_ky_zalo": str(self.goc), "mo_cung_windows": True})
        da_mat.rmdir()
        with tao_may_chu(0, cau_hinh=self.tep_cau_hinh, phien=self.phien) as khac:
            self.assertTrue(khac.ung_dung.doc_cau_hinh()["mo_cung_windows"])
        module = self.api("trang-thai")["module"]
        self.assertTrue(module["du_lieu"]["ton_tai"])
        self.assertFalse(module["cad"]["ton_tai"])
        self.assertTrue(module["k95"]["san_sang"])
        (self.goc / "chat_rieng.md").write_text("[08:00] NGUOI_MAU: Mục riêng mẫu.", encoding="utf-8")
        self.assertEqual(self.api("so-cong-truong")["nhat_ky"], [])
        tep = self.goc / "DAILY_REPORT_20300101.md"
        dong = {"ngay": "2030-01-01", "gio": "08:00", "nhom": "accept", "noi_dung": "Nghiệm thu mẫu."}
        tep.write_text("# Báo cáo 2030-01-01\n[08:00] NGUOI_MAU: Nghiệm thu mẫu.\n", encoding="utf-8")
        truoc = tep.read_bytes()
        self.assertEqual(self.api("so-cong-truong")["nhat_ky"], [dong])
        self.assertEqual(tep.read_bytes(), truoc)

    def test_luu_thu_muc_khong_ton_tai_hoac_tuong_doi_bi_tu_choi(self):
        thieu = str(self.goc / "khong_ton_tai")
        for khoa in ("du_lieu", "tra_cuu", "cad", "dung_de", "nhat_ky_zalo"):
            with self.subTest(khoa=khoa):
                kq = self.api("cau-hinh", {khoa: thieu}, trang_thai=400)
                self.assertEqual(kq["loi"], "Không tìm thấy thư mục.")
                kq = self.api("cau-hinh", {khoa: "khong-phai-duong-dan-tuyet-doi"}, trang_thai=400)
                self.assertEqual(kq["loi"], "Cần đường dẫn đầy đủ (ví dụ D:\\Thu muc).")
        self.api("cau-hinh", {"dung_de": str(GOC / "links" / "khong_co.exe")}, trang_thai=400)
        self.assertEqual(self.api("cau-hinh")["cau_hinh"]["du_lieu"], "")

    def test_thu_muc_da_luu_bi_mat_khong_chan_luu(self):
        mat = self.goc / "se_mat"
        mat.mkdir()
        self.api("cau-hinh", {"du_lieu": str(mat), "dung_de": str(mat)})
        mat.rmdir()
        self.api("trang-thai")
        self.api("cau-hinh", {"cad": str(self.goc)})
        # Gửi lại đúng giá trị đã lưu cùng mục khác thì vẫn lưu được.
        kq = self.api("cau-hinh", {"du_lieu": str(mat), "dung_de": str(mat), "mo_cung_windows": True})
        self.assertTrue(kq["cau_hinh"]["mo_cung_windows"])
        self.assertEqual(kq["cau_hinh"]["du_lieu"], str(mat))

    def test_k95_nhap_duong_dan_va_nguong_phan_tram(self):
        tep = self.tao_excel()
        self.api("cau-hinh", {"du_lieu": str(self.goc)})
        kq = self.api("k95/doc", {"duong_dan": str(tep)})
        self.assertTrue(kq["khop_tong"])
        self.assertEqual(kq["tong"], "90")
        self.assertEqual(kq["dong_tong"], 21)
        dat, lech = kq["doan"]
        self.assertEqual(dat["coc"], "C01")
        self.assertEqual(dat["coc_cuoi"], "C02")
        self.assertIn("Km00+010.00", dat["ly_trinh"])
        self.assertEqual([dat[k] for k in ("dien_tich_tk", "dien_tich_tc", "dien_tich_nt")], ["2", "3", "4"])
        self.assertEqual(float(dat["lech_tc_nt"]), 0.5)
        self.assertEqual(float(dat["lech_tk_nt"]), 5)
        self.assertEqual(dat["ket_qua"], "ĐẠT")
        self.assertEqual(lech["ket_qua"], "LỆCH")

    def test_lam_sach_khong_ghi_de_va_yeu_cau_xac_nhan(self):
        tep = self.goc / "mau.xlsx"
        wb = Workbook()
        wb.properties.creator = "TÁC GIẢ MẪU"
        with patch("tempfile.tempdir", str(self.goc)):
            wb.save(tep)
        wb.close()
        truoc = tep.read_bytes()
        self.api("cau-hinh", {"du_lieu": str(self.goc)})
        payload = {"duong_dan": str(tep)}
        report = self.api("kiem-file/lam-sach", payload)
        self.assertTrue(report["se_xoa"])
        self.assertNotIn("tep_sach", report)
        self.assertFalse(self.phien.exists())
        self.api("kiem-file/lam-sach", {**payload, "che_do": "ghi"}, trang_thai=400)
        ghi = {**payload, "che_do": "ghi", "xac_nhan": True}
        tep_sach = Path(self.api("kiem-file/lam-sach", ghi)["tep_sach"])
        self.assertEqual(tep_sach.name, "mau_sach.xlsx")
        self.assertTrue(tep_sach.is_file())
        self.assertNotEqual(Path(self.api("kiem-file/lam-sach", ghi)["tep_sach"]), tep_sach)
        self.assertEqual(tep.read_bytes(), truoc)

    def test_dau_vet_va_cong_thuc_doc_tep_tai_len(self):
        tep = self.tao_excel()
        payload = self.tai_len(tep.name, tep.read_bytes())
        dau_vet = self.api("kiem-file/dau-vet", {**payload, "dau": ["dấu giả lập"]})["dau_vet"]
        self.assertTrue(any("A15" in x["vi_tri"] for x in dau_vet))
        cong_thuc = self.api("kiem-file/cong-thuc", payload)
        self.assertEqual([cong_thuc[k] for k in ("so_cong_thuc", "so_o_loi", "so_lien_ket_ngoai")], [3, 1, 1])

    def test_chan_tep_khong_hop_le(self):
        for name in ("out/../mau.xlsx", "../mau.xlsx", r"..\mau.xlsx", "mau.exe",
                     r"R:\mau.xlsx", r"\\may-mau\share\mau.xlsx", "mau.xlsx:du_lieu"):
            with self.subTest(name=name):
                self.api("k95/doc", {"duong_dan": name}, trang_thai=400)
        self.api("k95/doc", {"duong_dan": str(self.tao_excel())}, trang_thai=400)
        self.api("k95/doc", self.tai_len("../mau.xlsx", b"du lieu mau"), trang_thai=400)
        self.api("k95/doc", self.tai_len("hong.xlsx", b"du lieu mau"), trang_thai=400)
        self.api("k95/doc", {"tai_len": {"ten": "mau.xlsx", "base64": "%%"}}, trang_thai=400)
        with patch("app.may_chu.TOI_DA_TEP", 3):
            self.api("k95/doc", self.tai_len("mau.xlsx", b"ABCD"), trang_thai=400)

    def test_k95_thieu_sheet_va_cong_cu_chua_cau_hinh_bao_ro(self):
        wb = Workbook()
        tep = self.goc / "thieu_sheet.xlsx"
        wb.save(tep)
        wb.close()
        kq = self.api("k95/doc", self.tai_len(tep.name, tep.read_bytes()), trang_thai=400)
        self.assertIn("sheet Khoi luong", kq["loi"])
        kq = self.api("mo-cong-cu", {"module": "tra_cuu"}, trang_thai=400)
        self.assertIn("Cấu hình", kq["loi"])

    def test_mo_cong_cu_da_cau_hinh(self):
        self.api("cau-hinh", {"dung_de": str(self.goc)})
        with patch("app.may_chu.os.startfile", create=True) as start:
            self.api("mo-cong-cu", {"module": "dung_de"})
            start.assert_called_with(str(self.goc))
            self.api("mo-cong-cu", {"module": "cad"}, trang_thai=400)
            self.assertEqual(start.call_count, 1)

    def test_base_request_api_bat_nhap_va_xuat(self):
        self.api("base-request", token=False, trang_thai=403)
        dau = self.api("base-request")
        self.assertFalse(dau["bat"])
        self.assertEqual(dau["mien"], "request.base.vn")
        self.assertFalse(dau["co_du_lieu"])
        self.assertIsNone(dau["tien_do"])
        self.assertIsNone(datetime.fromisoformat(dau["bay_gio"]).tzinfo)
        self.assertIn("base_request.v2", dau["script_thu_thap"])

        self.api("cau-hinh", {"base_request_mien": "https://request.base.vn"}, trang_thai=400)
        self.api("cau-hinh", {"du_lieu": str(self.goc), "base_request_bat": True})
        self.assertTrue(self.api("trang-thai")["module"]["base_request"]["san_sang"])

        self.api("base-request/xuat", {"dinh_dang": "xlsx"}, trang_thai=400)
        self.api("base-request/xuat", {"dinh_dang": "md"}, trang_thai=400)

        mau_v1 = {
            "schema": "base_request.v1",
            "ngay_lay": "2030-01-10T10:00:00",
            "yeu_cau": [
                {
                    "id": "101",
                    "tieu_de": "<script>alert(1)</script>",
                    "trang_thai": "Chờ duyệt",
                    "nguoi_tao": "Người tạo giả lập",
                    "nguoi_duyet": ["Người duyệt A"],
                    "han_duyet": "2020-01-01",
                    "link": "https://request.base.vn/home?request=101",
                    "tin_cuoi_gio": "2030-01-09T08:00:00",
                    "so_thao_luan": 2,
                    "tep": [],
                    "moc": ["Trường ngoài schema v1"],
                }
            ],
        }
        nhap1 = self.api(
            "base-request/nhap",
            self.tai_len("mau.json", json.dumps(mau_v1, ensure_ascii=False).encode("utf-8")),
        )
        self.assertTrue(nhap1["co_du_lieu"])
        self.assertEqual(nhap1["tong_hop"]["tong"], 1)
        self.assertEqual(len(nhap1["tong_hop"]["qua_han"]), 1)
        dong = nhap1["tien_do"]["dong"][0]
        self.assertEqual(dong["han"], "2020-01-01T23:59:00")
        self.assertEqual(dong["dang_cho"], ["Người duyệt A"])
        self.assertIsNone(dong["ngay_tao"])

        # Nhập lần 2 dạng bản chụp cũ qua noi_dung_json -> không ghi đè tệp trước
        mau_cu = {
            "lay_luc": "2030-01-11T09:00:00+07:00",
            "items": [
                {
                    "id": "202",
                    "status": "Chờ duyệt",
                    "creator": "Người tạo B",
                    "cmt": "1",
                    "full": "Đề xuất giả lập 2   Nhóm: Nội bộ · Mô tả",
                }
            ],
        }
        nhap2 = self.api(
            "base-request/nhap",
            {"noi_dung_json": json.dumps(mau_cu, ensure_ascii=False)},
        )
        self.assertNotEqual(nhap2["ten_tep"], nhap1["ten_tep"])
        self.assertEqual(nhap2["tong_hop"]["tong"], 1)

        # Từ chối liên kết miền lạ, không lộ đường dẫn máy
        sai_link = json.loads(json.dumps(mau_v1))
        sai_link["yeu_cau"][0]["link"] = "https://evil.invalid/request/101"
        self.api("base-request/nhap", {"noi_dung_json": json.dumps(sai_link)}, trang_thai=400)

        doc_lai = self.api("base-request")
        self.assertTrue(doc_lai["bat"] and doc_lai["co_du_lieu"])
        self.assertEqual(doc_lai["ten_tep"], nhap2["ten_tep"])

        # Nhập lại bản v1 có <script> để kiểm xuất xlsx & html
        self.api("base-request/nhap", {"noi_dung_json": json.dumps(mau_v1, ensure_ascii=False)})
        xuat_x1 = self.api("base-request/xuat", {"dinh_dang": "xlsx"})
        xuat_x2 = self.api("base-request/xuat", {"dinh_dang": "xlsx"})
        self.assertTrue(xuat_x1["ten_tep"].endswith(".xlsx"))
        self.assertNotEqual(xuat_x1["ten_tep"], xuat_x2["ten_tep"])
        self.assertTrue(base64.b64decode(xuat_x1["noi_dung_base64"]).startswith(b"PK"))

        xuat_h = self.api("base-request/xuat", {"dinh_dang": "html"})
        self.assertTrue(xuat_h["ten_tep"].endswith(".html"))
        html_noi_dung = base64.b64decode(xuat_h["noi_dung_base64"]).decode("utf-8")
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_noi_dung)
        self.assertNotIn("<script>alert(1)</script>", html_noi_dung)

    def test_base_request_api_tien_do_v2_va_excel_tat_ca(self):
        mien = "base.gia-lap.invalid"
        self.api("cau-hinh", {
            "du_lieu": str(self.goc), "base_request_bat": True, "base_request_mien": mien,
        })
        self.assertIsNone(self.api("base-request")["tien_do"])
        self.api("base-request/xuat", {"dinh_dang": "xlsx_tien_do"}, trang_thai=400)
        self.api("base-request/xuat", {"dinh_dang": ["xlsx_tien_do"]}, trang_thai=400)
        self.api("base-request/nhap", {"noi_dung_json": {}}, trang_thai=400)

        def dong(ma, trang_thai, nhom):
            return {
                "id": ma, "link": f"https://{mien}/home?request={ma}", "tieu_de": f"Đề xuất giả lập {ma}",
                "nguoi_tao": "Người tạo giả lập", "nhom": nhom, "trang_thai": trang_thai,
                "thoi_gian_tao": "2020-01-01T09:00:00", "cap_nhat": "2020-01-02T16:12:00",
                "han": "2020-01-03", "noi_dung": "Nội dung giả lập",
                "nguoi_xet_duyet": ["Người duyệt A", "Người duyệt B"],
                "so_thao_luan": 0, "so_dinh_kem_thao_luan": 0, "tep": [], "thao_luan": [],
            }

        duyet = {"gio": "2020-01-02T16:12:00", "hanh_dong": "duyet", "ai": "Người duyệt A", "mo_ta": "Giả lập"}
        tu_choi = {**duyet, "hanh_dong": "tu_choi", "ai": "Người duyệt B"}
        yeu_cau = [
            {**dong("101", "Đã chấp thuận", "Nhóm A"), "moc": [duyet]},
            {**dong("102", "Chờ duyệt", "Nhóm A"), "moc": [duyet]},
            {**dong("103", "Đã từ chối", "Nhóm B"), "moc": [duyet, tu_choi], "han": "[?]"},
        ]
        mau_v2 = {"schema": "base_request.v2", "ngay_lay": "2020-01-04T10:00:00", "yeu_cau": yeu_cau}
        sai_mien = {**mau_v2, "yeu_cau": [{**yeu_cau[0], "link": "https://request.base.vn/home?request=101"}]}
        self.api("base-request/nhap", sai_mien, trang_thai=400)
        nhap = self.api("base-request/nhap", mau_v2)
        self.assertEqual(nhap["tien_do"]["thong_ke"]["tong"], 3)
        doc = self.api("base-request")
        self.assertEqual(doc["ten_tep"], nhap["ten_tep"])
        bay_gio = datetime.fromisoformat(doc["bay_gio"])
        self.assertLessEqual(datetime.fromisoformat(nhap["bay_gio"]), bay_gio)
        xong, cho, bi_tu_choi = doc["tien_do"]["dong"]
        self.assertEqual(xong["ti_le"], 100)
        self.assertEqual(xong["gio_duyet_xong"], "2020-01-02T16:12:00")
        self.assertEqual(xong["gio_xu_ly"], 31.2)
        self.assertEqual(xong["chi_tiet_duyet"][0][2], xong["gio_duyet_xong"])
        self.assertEqual(cho["ti_le"], 50)
        self.assertEqual(cho["dang_cho"], ["Người duyệt B"])
        self.assertEqual(cho["gio_da_cho"], round((bay_gio - datetime.fromisoformat(cho["ngay_tao"])).total_seconds() / 3600, 1))
        self.assertTrue(cho["cho_lau"] and cho["qua_han"])
        self.assertTrue(bi_tu_choi["tu_choi"])
        self.assertEqual(bi_tu_choi["dang_cho"], [])
        self.assertIsNone(bi_tu_choi["han"])
        thong_ke = doc["tien_do"]["thong_ke"]
        self.assertEqual(thong_ke["theo_nhom"]["Nhóm A"]["so_luong"], 2)
        self.assertEqual(thong_ke["theo_nguoi_tao"]["Người tạo giả lập"]["gio_xu_ly_tb"], 31.2)

        xuat = self.api("base-request/xuat", {"dinh_dang": "xlsx_tien_do", "nhom": "Nhóm B"})
        self.assertEqual(xuat["dinh_dang"], "xlsx_tien_do")
        self.assertTrue(xuat["ten_tep"].endswith(".xlsx"))
        sach = load_workbook(io.BytesIO(base64.b64decode(xuat["noi_dung_base64"])), read_only=True)
        try:
            self.assertEqual(sach.sheetnames, ["Tổng hợp", "Người duyệt", "Thống kê"])
            hang = list(sach["Tổng hợp"].iter_rows(min_row=2, values_only=True))
            self.assertEqual([(r[0], r[7]) for r in hang], [
                ("101", "100%"), ("102", "1/2 (50%)"), ("103", "Từ chối"),
            ])
        finally:
            sach.close()


if __name__ == "__main__":
    unittest.main()
