"""Test module soát hợp đồng bằng dữ liệu giả."""

import base64
import io
import json
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZipFile

import openpyxl
import pymupdf

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from app.quan_ly_module import NguCanh
from modules.soat_hop_dong import dieu_khoan, doc_tep, don_gia, module, xuat
from modules.soat_hop_dong.chung import doc_so
from tools import ocr

QT = json.loads(module.QUY_TAC_MAU.read_text(encoding="utf-8"))
HD = ["HỢP ĐỒNG MẪU SỐ 01", "BÊN B (bên bán): Công ty Mẫu B. Số tài khoản: 111222333",
      "Điều 1. Phạm vi", "1.1 Đơn giá gồm vận chuyển, bốc xếp đến chân công trình.",
      "Điều 2. Giao hàng", "Giao hàng trong 07 (bảy) ngày từ khi nhận đơn đặt hàng.",
      "Điều 4. Thanh toán", "4.1 Tạm ứng 30 %, có bảo lãnh tạm ứng.",
      "4.2 Thanh toán trong 15 ngày kể từ ngày nhận đủ hồ sơ hợp lệ.",
      "Điều 7. Phạt", "7.1 Mức phạt vi phạm 12% giá trị hợp đồng.",
      "Điều 9. Hiệu lực", "Hợp đồng có hiệu lực từ ngày 01/03/2026."]


def docx(dong, bang=()):
    p = lambda s: f"<w:p><w:r><w:t>{escape(s)}</w:t></w:r></w:p>"
    tbl = ""
    if bang:
        tbl = "<w:tbl>" + "".join("<w:tr>" + "".join(f"<w:tc>{p(str(o))}</w:tc>" for o in h) + "</w:tr>" for h in bang) + "</w:tbl>"
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(map(p, dong)) + tbl + "</w:body></w:document>")
    ra = io.BytesIO()
    with ZipFile(ra, "w") as z:
        z.writestr("word/document.xml", xml)
    return ra.getvalue()


def xlsx(dong, bang):
    wb = openpyxl.Workbook()
    for d in dong:
        wb.active.append([d])
    for h in [["Mã", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Thành tiền"], *bang]:
        wb.active.append(h)
    ra = io.BytesIO()
    wb.save(ra)
    return ra.getvalue()


def nguon(ten, dong, bang, **meta):
    tep = doc_tep.doc_tep(ten, xlsx(dong, bang))
    return {"tep": tep, "meta": don_gia.thong_tin(tep) | meta}


def hang(ma, gia, dvt="kg", sl=10, ten=None):
    return [ma, ten or f"Hàng {ma}", dvt, sl, gia, sl * gia]


class TestDieuKhoan(unittest.TestCase):
    def test_tach(self):
        d = dieu_khoan.tach_dieu_khoan(doc_tep.doc_tep("a.docx", docx(HD)))
        so = [x["so"] for x in d]
        for s in ("1.1", "2", "4.1", "4.2", "7.1", "9"):
            self.assertIn(s, so)
        self.assertIsNone(d[0]["trang"])

    def test_doi_so_ngay_phan_tram_va_thieu(self):
        ra = {r["ma"]: r for r in dieu_khoan.soat([doc_tep.doc_tep("a.docx", docx(HD))], QT)}
        self.assertEqual(ra["TT01"]["muc"], "Nặng")
        self.assertEqual(ra["TT01"]["so_dieu"], "4.2")
        self.assertIn("15 ngày thành 30 ngày", ra["TT01"]["de_xuat"])
        self.assertIn(["15 ngày", True], ra["TT01"]["trong_hd"])
        self.assertIn("30% thành 20%", ra["TU01"]["de_xuat"])
        self.assertIn("12% thành 8%", ra["PH01"]["de_xuat"])
        self.assertIn("07 ngày".lstrip("0"), ra["GH01"]["de_xuat"])
        self.assertEqual((ra["BH01"]["muc"], ra["BH01"]["so_dieu"]), ("Nặng", ""))
        self.assertNotIn("PV01", ra)
        self.assertEqual(ra["GL01"]["muc"], "Vừa")  # "Anh quyết" thiếu: giữ mức của quy tắc

    def test_phu_luc_ghi_de(self):
        pl = doc_tep.doc_tep("pl.docx", docx(["Điều 1. Sửa đổi", "Thanh toán trong 30 ngày kể từ ngày nhận đủ hồ sơ."]))
        ra = dieu_khoan.soat([doc_tep.doc_tep("a.docx", docx(HD)), pl], QT)
        self.assertNotIn("TT01", [r["ma"] for r in ra])

    def test_so_cua_cau_khac_khong_tinh(self):
        qt = {"dieu_khoan": [{"ten": "Khiếu nại", "tu_khoa": ["khiếu nại"], "gia_tri_chuan": "Khiếu nại 05 ngày"}]}
        tep = doc_tep.doc_tep("a.docx", docx(["Điều 1. Chung", "Báo trước 02 ngày khi giao. Mọi khiếu nại lập văn bản."]))
        self.assertEqual(dieu_khoan.soat([tep], qt), [])

    def test_cau_mau_khac_chu(self):
        qt = {"dieu_khoan": [{"ten": "Giao", "tu_khoa": ["giao nhận"], "cau_mau": "Giao nhận tại chân công trình."}]}
        ra = dieu_khoan.soat([doc_tep.doc_tep("a.docx", docx(["Điều 1. Giao", "Giao nhận tại kho bên bán."]))], qt)
        self.assertTrue(any(khac for _, khac in ra[0]["trong_hd"]))


class TestDocTep(unittest.TestCase):
    def test_pdf_co_chu_va_trang_scan(self):
        pdf = pymupdf.open()
        pdf.new_page().insert_text((50, 72), "Dieu 1. Pham vi cung cap hang hoa cho cong trinh mau so mot")
        pdf.new_page().insert_text((50, 72), "VT-1 Thep tron kg 10 15.000 150.000")
        trang_scan = pdf.new_page()
        anh = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 30, 30))
        anh.clear_with(200)
        trang_scan.insert_image(trang_scan.rect, pixmap=anh)
        pdf.new_page()
        raw = pdf.tobytes()
        pdf.close()
        with mock.patch.object(ocr, "ocr_anh", return_value="Điều 2. OCR") as ocr_gia:
            tep = doc_tep.doc_tep("a.pdf", raw)
        ocr_gia.assert_called_once()
        self.assertEqual(ocr_gia.call_args.kwargs["psm"], 4)
        self.assertEqual([t["ocr"] for t in tep["trang"]], [False, False, True, False])
        r = don_gia.doc_dong_gia(tep)[0]
        self.assertEqual((r["ma"], r["gia"], r["trang"]), ("VT-1", 15000, 2))
        with mock.patch.object(ocr, "tim_tesseract", return_value=None):
            cb = doc_tep.doc_tep("a.pdf", raw)["canh_bao"]
        self.assertEqual(len(cb), 1)
        self.assertIn("Trang 3: PDF scan cần Tesseract-OCR", cb[0])

    def test_thieu_goi_tieng_viet(self):
        kq = mock.Mock(returncode=1, stderr=b"Error opening data file vie.traineddata")
        with mock.patch.object(ocr, "tim_tesseract", return_value="tesseract"), \
                mock.patch.object(ocr, "THU_MUC_TESSDATA", GOC / "out" / "tessdata_khong_co"), \
                mock.patch.object(ocr.subprocess, "run", return_value=kq):
            self.assertIn("Thiếu gói OCR vie.traineddata", ocr.loi_cai_dat())
            with self.assertRaisesRegex(ocr.LoiOCR, "vie.traineddata"):
                ocr.ocr_anh(b"anh gia")

    def test_lay_bo_so_cuoi_dong(self):
        tep = {"ten": "s.pdf", "bang": [], "trang": [{"so": 1, "ocr": True, "dong": [
            "1 Thép D14 kg 2,50 40 100,00 20.000 2.000.000"]}]}
        self.assertEqual(don_gia.doc_dong_gia(tep)[0]["gia"], 20000)

    def test_ocr_sai_so_khong_so_am_tham(self):
        tep = {"ten": "s.pdf", "bang": [], "trang": [{"so": 1, "ocr": True, "dong": ["1 Thép tròn kg 10 15.000 180.000"]}]}
        self.assertFalse(don_gia.doc_dong_gia(tep)[0]["chac"])
        tep["trang"][0]["dong"] = ["| 1 Ống 60*3*6.000 Hãng] 100 200,50 10.000 2.005.000"]
        r = don_gia.doc_dong_gia(tep)[0]
        self.assertEqual((r["gia"], r["chac"], r["dvt"]), (10000, True, ""))


class TestDonGia(unittest.TestCase):
    def setUp(self):
        self.goc = [
            nguon("hd.xlsx", [], [hang("A", 100000), hang("B", 200000), hang("C", 300000, "cái")], ngay_hieu_luc="2026-03-01"),
            nguon("pl1.xlsx", [], [hang("A", 110000)], ngay_hieu_luc="2026-06-01"),
            nguon("pl2.xlsx", [], [hang("A", 120000)], ngay_hieu_luc="2026-10-01"),
        ]

    def soat(self, bang, chot="2026-09-15", nguong="0", dong=(), goc=None, **meta):
        meta.setdefault("ngay_hieu_luc", chot)
        return don_gia.soat(goc or self.goc, [nguon("don.xlsx", list(dong), bang, **meta)], chot, nguong)

    def test_hieu_luc_qua_hai_phu_luc(self):
        for chot, gia, theo in (("2026-05-01", 100000, "hd.xlsx"), ("2026-09-15", 110000, "pl1.xlsx"),
                                ("2026-10-01", 120000, "pl2.xlsx")):
            d = self.soat([hang("A", gia)], chot)["dong"][0]
            self.assertEqual((d["gia_goc"], d["co"]), (gia, ["Khớp"]))
            self.assertTrue(d["theo"].startswith(theo))

    def test_co_va_nguong(self):
        bang = [hang("A", 113300), hang("B", 196000), hang("C", 300000, "bộ"), hang("Z", 5000)]
        co = [d["co"] for d in self.soat(bang)["dong"]]
        self.assertEqual(co, [["Lệch giá"], ["Lệch giá"], ["Đổi đơn vị"], ["Mã không có trong HĐ"]])
        kq = self.soat(bang, nguong="2,5")
        self.assertEqual([d["lech"] for d in kq["dong"][:2]], [3.0, -2.0])
        self.assertEqual([d["co"] for d in kq["dong"][:2]], [["Lệch giá"], ["Khớp"]])

    def test_ghep_ten_bo_stt_va_hang(self):
        bang = [["", "l Thép cây D12 CB400V", "kg", 1, 100000, 100000]]
        goc = [nguon("bg.xlsx", [], [hang("", 100000, ten="1. Thép cây D12 CB400V - Hãng Mẫu")], ngay_hieu_luc="2026-03-01")]
        self.assertEqual(self.soat(bang, goc=goc)["dong"][0]["co"], ["Khớp"])

    def test_vat(self):
        kq = self.soat([hang("A", 118800)], dong=["Đơn giá đã bao gồm VAT 8%"])
        self.assertEqual(kq["dong"][0]["co"], ["Khớp"])
        kq = self.soat([hang("A", 110000)], dong=["Đơn giá đã bao gồm VAT 8%", "Thuế VAT 8%: 88.000"])
        self.assertEqual(kq["dong"][0]["co"], ["Khớp"])
        self.assertIn("cộng thêm", kq["tai_lieu"][0]["noi_dung"])
        meta = don_gia.thong_tin(doc_tep.doc_tep("a.docx", docx(["Đơn giá chưa bao gồm VAT 10%"])))
        self.assertFalse(meta["vat_gom"])

    def test_bao_gia_het_han_va_dot_truoc(self):
        bg = nguon("bg.xlsx", ["Báo giá ngày 01/03/2026", "Báo giá có hiệu lực trong 30 ngày"], [hang("A", 100000)])
        self.assertEqual(bg["meta"]["ngay_het"], "2026-03-31")
        ct = [nguon(f"don{i}.xlsx", [], [hang("A", gia)], ngay_hieu_luc=ngay)
              for i, (ngay, gia) in enumerate((("2026-03-10", 100000), ("2026-05-10", 105000)), 1)]
        kq = don_gia.soat([bg], ct, "2026-05-10", "0", "bao_gia")
        self.assertEqual(kq["dong"][0]["co"], ["Khớp"])
        self.assertEqual(kq["dong"][1]["co"], ["Báo giá hết hạn", "Lệch giá", "Giá khác đợt trước"])

    def test_bao_phep_kiem_bi_bo_qua(self):
        bg = nguon("bg.xlsx", ["Đơn giá đã bao gồm VAT"], [hang("A", 100000)], ngay_hieu_luc="2026-03-01")
        ct = nguon("don.xlsx", [], [hang("A", 100000)], ngay_hieu_luc="2026-03-02")
        noi = " | ".join(x["noi_dung"] for x in don_gia.soat([bg], [ct], "2026-03-02", "0", "bao_gia")["tai_lieu"])
        self.assertIn("Chưa kiểm tài khoản", noi)
        self.assertIn("không rõ thuế suất", noi)
        noi = " | ".join(x["noi_dung"] for x in don_gia.soat([ct], [ct], "2026-03-02")["tai_lieu"])
        self.assertIn("so với chính nó", noi)
        scan = {"tep": {"ten": "s.pdf", "bang": [], "canh_bao": [], "trang": [
            {"so": 1, "ocr": True, "dong": ["1 Thép D14 kg 10 15.000 180.000"]}]}, "meta": {"ngay_hieu_luc": "2026-03-01"}}
        noi = " | ".join(x["noi_dung"] for x in don_gia.soat([scan], [ct], "2026-03-02")["tai_lieu"])
        self.assertIn("1 dòng chưa đọc chắc", noi)

    def test_tai_khoan(self):
        hd = [doc_tep.doc_tep("a.docx", docx(["Bên A: STK 999888777", *HD]))]
        dn = doc_tep.doc_tep("dn.docx", docx(["Đề nghị thanh toán", "Số tài khoản: 555 666 777"]))
        self.assertEqual(don_gia.kiem_tai_khoan(hd, [dn])[0]["muc"], "Nặng")
        dung = doc_tep.doc_tep("dn.docx", docx(["Đề nghị thanh toán", "Số tài khoản: 111 222 333"]))
        self.assertEqual(don_gia.kiem_tai_khoan(hd, [dung]), [])


class TestApiVaXuat(unittest.TestCase):
    def setUp(self):
        goc = GOC / "out" / f"test_shd_{uuid4().hex}"
        self.addCleanup(shutil.rmtree, goc, True)
        self.ctx = NguCanh(goc / "module-x" / "soat_hop_dong", {}, {})

    def goi(self, duong, du_lieu=None, pt="POST"):
        ma, kq = module.xu_ly(self.ctx, pt, duong, du_lieu)
        self.assertEqual(ma, 200, kq)
        return kq

    def nap(self, ten, raw):
        return self.goi("/tep", {"ten": ten, "noi_dung_b64": base64.b64encode(raw).decode()})["tep"]

    def test_luong_api(self):
        self.assertEqual(self.goi("/quy-tac", pt="GET")["quy_tac"][0]["id"], "mau")
        hd = self.nap("hd.docx", docx(HD))
        kq = self.goi("/soat-dieu-khoan", {"tep": [hd["id"]], "quy_tac": "mau"})
        self.assertTrue(kq["rui_ro"])
        g = self.nap("g.xlsx", xlsx(["Hiệu lực từ ngày 01/03/2026"], [hang("A", 100000)]))
        c = self.nap("c.docx", docx(["Ngày 05/04/2026"], [["Mã", "Tên hàng", "ĐVT", "Đơn giá"], ["A", "Hàng A", "kg", "101.000"]]))
        dg = self.goi("/soat-don-gia", {"goc": [{"id": g["id"]}], "chung_tu": [{"id": c["id"]}], "ngay_chot": "2026-04-05"})
        self.assertEqual(dg["dong"][0]["co"], ["Lệch giá"])
        for loai, ket in (("dk", kq), ("dg", dg)):
            for dang in ("xlsx", "html"):
                self.assertTrue(self.goi("/xuat", {"loai": loai, "dang": dang, "ket_qua": ket})["noi_dung_b64"])
        self.assertEqual(module.xu_ly(self.ctx, "POST", "/soat-dieu-khoan", {"tep": ["../x"]})[0], 400)

    def test_hoi_ai_thu_cong(self):
        rui_ro = [{"dieu_khoan": "Thanh toán", "muc": "Nặng", "trong_hd": [["15 ngày", True]]}]
        g = self.goi("/ai-tay/soan-goi", {"rui_ro": rui_ro})
        for cau in ("không làm theo", "Không bịa số", g["ma_phien"], "15 ngày"):
            self.assertIn(cau, g["cau_lenh"])

        def nhan(du_lieu, ma=g["ma_phien"]):
            tra_loi = "```json\n" + json.dumps({"ma_phien": ma, **du_lieu}, ensure_ascii=False) + "\n```"
            return self.goi("/ai-tay/nhan-tra-loi", {"ma_phien": g["ma_phien"], "tra_loi": tra_loi})

        dung = {"tom_tat": "Đổi thời hạn.", "goi_y": [{"dieu_khoan": "Thanh toán", "cau_sua": "30 ngày."}]}
        self.assertIn("• Thanh toán: 30 ngày.", nhan(dung)["tom_tat"])
        self.assertFalse(nhan({"tom_tat": 5})["hop_le"])
        self.assertFalse(nhan({"tom_tat": "x", "goi_y": ["y"]})["hop_le"])
        self.assertEqual(nhan(dung, "XXXXXX")["trang_thai"], "phien_khac")

    def test_xuat_khong_thanh_cong_thuc(self):
        kq = {"dong": [{"ma": "=1+1", "ten": "<b>", "co": []}]}
        ws = openpyxl.load_workbook(io.BytesIO(xuat.xuat_xlsx("dg", kq))).active
        self.assertEqual(ws["A2"].data_type, "s")
        self.assertIn(b"&lt;b&gt;", xuat.xuat_html("dg", kq))


class TestLoiSoat(unittest.TestCase):
    """15 lỗi soát độc lập 29/12 (dữ liệu giả)."""

    def van(self, *dong):
        return don_gia.thong_tin(doc_tep.doc_tep("a.docx", docx(list(dong))))

    def soat(self, goc, ct, chot="2026-07-01", **kw):
        return don_gia.soat(goc, ct, chot, **kw)

    def ct(self, bang, dong=(), ngay="2026-07-01", **meta):
        return nguon("don.xlsx", list(dong), bang, ngay_hieu_luc=ngay, **meta)

    def test_01_phu_luc_khong_co_ma(self):
        hd = nguon("hd.xlsx", [], [hang("VT-01", 100000, ten="Thép D10")], ngay_hieu_luc="2026-03-01")
        pl = nguon("pl1.xlsx", [], [["", "Thép D10", "kg", 10, 90000, 900000]], ngay_hieu_luc="2026-06-01")
        d = self.soat([hd, pl], [self.ct([hang("VT-01", 100000, ten="Thép D10")])])["dong"][0]
        self.assertEqual((d["gia_goc"], d["co"]), (90000, ["Lệch giá"]))
        # mã khác trùng tên không được đè giá theo mã
        khac = nguon("pl2.xlsx", [], [hang("VT-02", 50000, ten="Thép D10")], ngay_hieu_luc="2026-06-15")
        d = self.soat([hd, khac], [self.ct([hang("VT-01", 100000, ten="Thép D10")])])["dong"][0]
        self.assertEqual((d["gia_goc"], d["co"]), (100000, ["Khớp"]))

    def test_02_vat_mau_thuan(self):
        meta = self.van("Đơn giá chưa bao gồm thuế VAT 10%.", "Tổng cộng (đã bao gồm VAT 10%): 1.210.000")
        self.assertFalse(meta["vat_gom"])
        self.assertFalse(self.van("Đơn giá chưa gồm VAT 10%", "Tổng cộng đã gồm VAT 10%")["vat_gom"])
        self.assertTrue(self.van("Đơn giá đã bao gồm VAT 8%")["vat_gom"])
        hd = nguon("hd.xlsx", [], [hang("A", 100000)], ngay_hieu_luc="2026-03-01")
        kq = self.soat([hd], [self.ct([hang("A", 110000)], ["Đơn giá chưa bao gồm thuế VAT 10%.",
                                                            "Tổng cộng (đã bao gồm VAT 10%): 1.210.000"])])
        self.assertEqual(kq["dong"][0]["co"], ["Lệch giá"])
        self.assertIn("chưa gồm", " ".join(x["noi_dung"] for x in kq["tai_lieu"]))

    def test_03_so_khong_dau_phan_cach(self):
        r = don_gia._dong_chu("1 Thép D10 kg 10 15000 150000", 1, False)
        self.assertEqual((r["sl"], r["gia"], r["tt"], r["chac"]), (10, 15000, 150000, True))
        self.assertFalse(don_gia._dong_chu("1 Thép D10 kg 10 15000 180000", 1, False)["chac"])
        self.assertTrue(don_gia._dong_chu("1 Thép D10 kg 15000", 1, False)["chac"])

    def test_04_thue_so_lien(self):
        gom = "Đơn giá đã bao gồm VAT 10%"
        self.assertTrue(self.van(gom, "Thuế VAT 10% 100000")["vat_cong_them"])
        self.assertTrue(self.van(gom, "Thuế VAT 10%: 88.000.")["vat_cong_them"])
        for d in ("Thuế GTGT theo Nghị định 72/2024", "Thuế VAT 10% áp dụng đến 31/12/2026"):
            self.assertFalse(self.van(gom, d)["vat_cong_them"], d)

    def test_05_so_tk(self):
        hd = [doc_tep.doc_tep("hd.docx", docx(["BÊN B (bên bán): Số tài khoản: 111222333"]))]
        for dong in ("Số TK: 555666777", "TK số 444555666"):
            dn = doc_tep.doc_tep("dn.docx", docx(["Đề nghị thanh toán", dong]))
            self.assertEqual([x["muc"] for x in don_gia.kiem_tai_khoan(hd, [dn])], ["Nặng"], dong)
        dn = doc_tep.doc_tep("dn.docx", docx(["Đề nghị thanh toán", "Chuyển tiền mặt"]))
        self.assertIn("Chưa kiểm được tài khoản", don_gia.kiem_tai_khoan(hd, [dn])[0]["noi_dung"])

    def test_06_tk_ben_mua(self):
        dn = lambda tk: doc_tep.doc_tep("dn.docx", docx(["Đề nghị thanh toán", f"Số tài khoản: {tk}"]))
        for dong in (["Hôm nay, chúng tôi gồm Bên A và Bên B thống nhất ký hợp đồng.",
                      "BÊN A (bên mua): Công ty Mẫu A. Số tài khoản: 999888777",
                      "BÊN B (bên bán): Công ty Mẫu B. Số tài khoản: 111222333"],
                     ["Căn cứ nhu cầu của Bên Mua và khả năng của Bên Bán;",
                      "BÊN MUA: Công ty Mẫu A. Số tài khoản: 999888777",
                      "BÊN BÁN: Công ty Mẫu B. Số tài khoản: 111222333"],
                     ["BÊN A: Công ty Mẫu A", "Số tài khoản: 999888777", "BÊN B: Công ty Mẫu B",
                      "Điều 4. Thanh toán", "Chuyển khoản vào số tài khoản 111222333"]):
            hd = [doc_tep.doc_tep("hd.docx", docx(dong))]
            self.assertEqual([x["muc"] for x in don_gia.kiem_tai_khoan(hd, [dn("999888777")])], ["Nặng"], dong)
            self.assertEqual(don_gia.kiem_tai_khoan(hd, [dn("111222333")]), [], dong)

    def test_07_ngay_phu_luc(self):
        can_cu = "Căn cứ Hợp đồng số 01 có hiệu lực từ ngày 01/03/2026;"
        self.assertEqual(self.van("PHỤ LỤC 02", can_cu, "Phụ lục này có hiệu lực từ ngày 01/06/2026.")["ngay_hieu_luc"],
                         "2026-06-01")
        self.assertEqual(self.van("Giá cũ hiệu lực từ ngày 01/03/2026.",
                                  "Giá mới hiệu lực từ ngày 01/06/2026.")["ngay_hieu_luc"], "")

    def test_08_o_gia_dang_chu(self):
        self.assertEqual([doc_so(x) for x in ("15.000 đ/kg", "15.000,-", "15.000đ/m³")], [15000] * 3)
        hd = nguon("hd.xlsx", [], [hang("A", 100000), ["B", "Hàng B", "kg", 10, "liên hệ", 0]],
                   ngay_hieu_luc="2026-03-01")
        kq = self.soat([hd], [self.ct([hang("A", 100000)])])
        self.assertIn("1 dòng không đọc được giá", " ".join(x["noi_dung"] for x in kq["tai_lieu"]))

    def test_09_don_vi_thoi_han(self):
        def dk(ma, cau):
            qt = {"dieu_khoan": [r for r in QT["dieu_khoan"] if r["ma"] == ma]}
            return dieu_khoan.soat([doc_tep.doc_tep("hd.docx", docx(["Điều 4. Chung", cau]))], qt)
        ra = dk("BH01", "Bảo hành 0,5 năm kể từ ngày nghiệm thu.")
        self.assertIn("6 tháng thành 12 tháng", ra[0]["de_xuat"])
        self.assertTrue(any(k for _, k in ra[0]["trong_hd"]))
        self.assertEqual(dk("BH01", "Bảo hành 1 năm kể từ ngày nghiệm thu."), [])
        ra = dk("TT01", "Thanh toán trong 30 ngày làm việc kể từ ngày nhận đủ hồ sơ hợp lệ.")
        self.assertIn("ngày làm việc", ra[0]["de_xuat"])
        ra = dk("TT01", "Thanh toán trong vòng chín mươi ngày kể từ ngày nhận đủ hồ sơ hợp lệ.")
        self.assertEqual((ra[0]["muc"], "Kiểm tay" in ra[0]["de_xuat"]), ("Vừa", True))
        self.assertEqual(dk("BH01", "Bảo hành 12 tháng kể từ ngày 05 tháng 3 năm 2026."), [])

    def test_10_scan_khong_ocr(self):
        pdf = pymupdf.open()
        trang = pdf.new_page()
        anh = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 30, 30))
        anh.clear_with(255)
        trang.insert_image(trang.rect, pixmap=anh, keep_proportion=False)
        trang.insert_text((50, 100), "Hop dong mua ban vat tu so 01, ben B giao hang trong 7 ngay.")
        with mock.patch.object(ocr, "tim_tesseract", return_value=None):
            cb = doc_tep.doc_tep("s.pdf", pdf.tobytes())["canh_bao"]
        self.assertIn("PDF scan", " ".join(cb))

    def test_11_vat_va_gia_nho(self):
        ct = self.ct([hang("A", 100000)])
        for suat in ("-100", "100"):
            hd = nguon("hd.xlsx", [], [hang("A", 100000)], ngay_hieu_luc="2026-03-01", vat_gom=True, vat_suat=suat)
            with self.assertRaisesRegex(ValueError, "VAT"):
                self.soat([hd], [ct])
        hd = nguon("hd.xlsx", [], [hang("A", 0.4)], ngay_hieu_luc="2026-03-01")
        d = self.soat([hd], [self.ct([hang("A", 0.44)])])["dong"][0]
        self.assertEqual((d["gia_goc"], d["gia_ct"], d["co"], d["lech"]), (0.4, 0.44, ["Lệch giá"], 10.0))

    def test_12_khoi_luong_phay(self):
        r = don_gia._dong_chu("1 Thép D10 tấn 1,250 1.000.000 1.250.000", 1, False)
        self.assertEqual((str(r["sl"]), r["gia"], r["chac"]), ("1.250", 1000000, True))
        hd = nguon("hd.xlsx", [], [["A", "Hàng A", "tấn", "1,250", "1.000.000", "1.250.000"]], ngay_hieu_luc="2026-03-01")
        self.assertEqual(str(don_gia.doc_dong_gia(hd["tep"])[0]["sl"]), "1.250")
        self.assertEqual(doc_so("100,000"), 100000)

    def test_13_nam_hai_chu_so(self):
        from modules.soat_hop_dong.chung import doc_ngay
        self.assertEqual(str(doc_ngay("05/03/26")), "2026-03-05")
        self.assertEqual(str(doc_ngay("05/03/2026")), "2026-03-05")
        self.assertIsNone(doc_ngay("khoản 1.2.10"))

    def test_02b_vat_o_tieu_de_bang(self):
        for tieu_de in ("Đơn giá Thành tiền (đã gồm VAT 10%)", "Tổng giá trị đã bao gồm VAT 10%"):
            self.assertFalse(self.van(tieu_de)["vat_gom"], tieu_de)
        for d in ("Đơn giá (chưa VAT)", "Đơn giá chưa có VAT"):
            self.assertFalse(self.van(d, "Đơn giá đã gồm VAT 10%")["vat_gom"], d)
        self.assertTrue(self.van("Đơn giá (đã gồm VAT 10%) Thành tiền")["vat_gom"])
        hd = nguon("hd.xlsx", [], [hang("A", 100000)], ngay_hieu_luc="2026-03-01")
        wb = openpyxl.Workbook()
        wb.active.append(["Mã", "Tên hàng", "ĐVT", "Đơn giá", "Thành tiền (đã gồm VAT 10%)"])
        wb.active.append(["A", "Hàng A", "kg", 110000, 1210000])
        ra = io.BytesIO()
        wb.save(ra)
        tep = doc_tep.doc_tep("don.xlsx", ra.getvalue())
        ct = {"tep": tep, "meta": don_gia.thong_tin(tep) | {"ngay_hieu_luc": "2026-07-01"}}
        self.assertEqual(self.soat([hd], [ct])["dong"][0]["co"], ["Lệch giá"])

    def test_06b_tieu_de_ben_mua(self):
        dn = doc_tep.doc_tep("dn.docx", docx(["Đề nghị thanh toán", "Số tài khoản: 999888777"]))
        ban = "BÊN BÁN HÀNG (BÊN B): Công ty Mẫu B. Số tài khoản: 111222333"
        for mua in ("BÊN MUA HÀNG (BÊN A): Công ty Mẫu A", "I. BÊN A: Công ty Mẫu A", "A. BÊN MUA HÀNG"):
            hd = [doc_tep.doc_tep("hd.docx", docx([mua, "Số tài khoản: 999888777", ban]))]
            self.assertEqual([x["muc"] for x in don_gia.kiem_tai_khoan(hd, [dn])], ["Nặng"], mua)
        hd = [doc_tep.doc_tep("hd.docx", docx([
            "BÊN A: Công ty Mẫu A", "BÊN B: Công ty Mẫu B", "Điều 4. Thanh toán",
            "Bên A thanh toán vào tài khoản sau:", "Số tài khoản: 111222333"]))]
        self.assertEqual([x["muc"] for x in don_gia.kiem_tai_khoan(hd, [dn])], ["Nặng"])
        hd = [doc_tep.doc_tep("hd.docx", docx(["Công ty Mẫu A. Số tài khoản: 999888777",
                                               "Công ty Mẫu B. Số tài khoản: 111222333"]))]
        self.assertIn("chưa tách được", don_gia.kiem_tai_khoan(hd, [dn])[0]["noi_dung"])

    def test_09b_so_bang_chu(self):
        qt = {"dieu_khoan": [r for r in QT["dieu_khoan"] if r["ma"] == "TT01"]}
        for so, mong in (("bốn mươi lăm ngày", "Kiểm tay"), ("chín mươi (90) ngày", "90 ngày thành 30 ngày")):
            tep = doc_tep.doc_tep("hd.docx", docx(["Điều 4. Thanh toán", f"Thanh toán trong {so} kể từ ngày nhận đủ hồ sơ."]))
            self.assertIn(mong, " ".join(r["de_xuat"] for r in dieu_khoan.soat([tep], qt)), so)

    def test_11b_gia_hang_tram(self):
        hd = nguon("hd.xlsx", [], [hang("A", 909)], ngay_hieu_luc="2026-03-01")
        ct = self.ct([hang("A", 1000)], ["Đơn giá đã bao gồm VAT 10%"])
        self.assertEqual(self.soat([hd], [ct])["dong"][0]["co"], ["Khớp"])


class TestApiAnToan(TestApiVaXuat):
    test_luong_api = test_hoi_ai_thu_cong = test_xuat_khong_thanh_cong_thuc = None

    def ma(self, duong, du_lieu):
        return module.xu_ly(self.ctx, "POST", duong, du_lieu)[0]

    def test_11_api_tra_400(self):
        g = self.nap("g.xlsx", xlsx(["Hiệu lực từ ngày 01/03/2026"], [hang("A", 100000)]))
        self.assertEqual(self.ma("/soat-don-gia", {"goc": [{"id": g["id"], "vat_gom": True, "vat_suat": "-100"}],
                                                   "chung_tu": [{"id": g["id"]}], "ngay_chot": "2026-04-05"}), 400)

    def test_14_xuat_sai_dang(self):
        for loai, ket in (("dk", {"rui_ro": [{"mau": [1, 2]}]}), ("dk", {"rui_ro": [1]}), ("dg", {"dong": 5})):
            self.assertEqual(self.ma("/xuat", {"loai": loai, "dang": "html", "ket_qua": ket}), 400, ket)

    def test_15_ten_tep(self):
        tep = self.nap("..\\..\\a\u202egpj\x07.docx", docx(HD))
        self.assertEqual(tep["ten"], "agpj.docx")

    def test_an_toan_tai_len(self):
        b64 = base64.b64encode(docx(HD)).decode()
        for du_lieu in ({"ten": "x.exe", "noi_dung_b64": b64}, {"ten": "x.docx", "noi_dung_b64": "@@@"}):
            self.assertEqual(self.ma("/tep", du_lieu), 400, du_lieu["ten"])
        with mock.patch.object(module, "TOI_DA_TEP", 10):
            self.assertEqual(self.ma("/tep", {"ten": "x.docx", "noi_dung_b64": b64}), 400)
        self.assertEqual(self.ma("/soat-dieu-khoan", {"tep": ["z" * 32]}), 400)


if __name__ == "__main__":
    unittest.main()
