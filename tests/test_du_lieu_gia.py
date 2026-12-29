"""Module Dữ liệu giá vật tư: đọc, lọc, tổng hợp, gộp, xuất (dữ liệu giả)."""
import base64
import csv
import io
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.du_lieu_gia import du_lieu, module  # noqa: E402

COT = ["Ngày", "Nhà cung cấp", "Mặt hàng", "Quy cách", "ĐVT", "Số lượng", "Đơn giá", "Đơn giá trước VAT",
       "Loại giá", "Nguồn tệp", "Trang/dòng", "Đọc từ", "Nhân công/máy", "Trùng với", "Cần xem"]


def dong(ngay, ncc, mat, gia, **khac):
    r = dict.fromkeys(COT, "")
    r.update({"Ngày": ngay, "Nhà cung cấp": ncc, "Mặt hàng": mat, "ĐVT": "kg", "Số lượng": "1", "Đơn giá": str(gia),
              "Đơn giá trước VAT": str(gia), "Loại giá": "Báo giá", "Đọc từ": "Chữ"})
    r.update(khac)
    return r


DONG = [dong("2026-11-10", "Công ty Mẫu A", "Thép cây CB400V", 14850, **{"Quy cách": "D14"}),
        dong("2026-12-20", "Công ty Mẫu B", "Thép cuộn", "16.650", **{"Quy cách": "d14"}),
        dong("2026-12-01", "Công ty Mẫu B", "Thép thanh D14", "", **{"Cần xem": "không rõ VAT", "Đơn giá": "99"}),
        dong("2026-12-02", "Công ty Mẫu B", "Thép thanh D14", 1, **{"Loại giá": "Dự toán"}),
        dong("2026-12-03", "Công ty Mẫu B", "Thép thanh D14", 2, **{"Cần xem": "bên bán là tổng thầu, không phải giá mua"}),
        dong("2026-12-04", "Công ty Mẫu B", "Thép thanh D14", 3, **{"Trùng với": "x"}),
        dong("2026-12-05", "Công ty Mẫu C", "Cát vàng [?]", 400000, **{"ĐVT": "m3"}),
        dong("2026-12-06", "Công ty Mẫu C", "=1+1", 5, **{"Đọc từ": "OCR"})]


def ghi_csv(tep, ds, cot=COT):
    with open(tep, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, cot, delimiter=";")
        w.writeheader()
        w.writerows(ds)
    return Path(tep)


class TestDuLieuGia(unittest.TestCase):
    def setUp(self):
        tam = TemporaryDirectory()
        self.addCleanup(tam.cleanup)
        self.d = Path(tam.name)
        self.tep = ghi_csv(self.d / "gia.csv", DONG)
        self.ctx = SimpleNamespace(phien=self.d / "out" / "phien" / "x", cau_hinh={}, trang_thai={})

    def goi(self, duong, q=None, chon=None, pt="POST"):
        with mock.patch.object(module, "chon_tep", return_value=str(chon or "")):
            return module.xu_ly(self.ctx, pt, duong, q or {})

    def test_so_va_loc(self):
        self.assertEqual([du_lieu.so(x) for x in ("15.140", "15050.0", "198.4", "1.234,5", "[?]")],
                         [15140, 15050, 198.4, 1234.5, None])
        rows = du_lieu.doc(self.tep)[1]
        self.assertEqual(len(du_lieu.loc(rows, tim="thep d14")), 6)  # bỏ dấu vẫn tìm được
        self.assertEqual(len(du_lieu.loc(rows, tu="2026-12-05", den="2026-12-06")), 2)
        self.assertEqual(len(du_lieu.loc(rows, loai="Dự toán")), 1)
        self.assertEqual(len(du_lieu.loc(rows, chac=True)), 7)  # dòng [?] bị loại, OCR rõ số vẫn tính

    def test_tong_hop_bo_dong_khong_dung_va_gop_thep(self):
        th = du_lieu.tong_hop(du_lieu.doc(self.tep)[1])
        thep = next(x for x in th if x["mat_hang"] == "Thép thanh/cuộn")
        self.assertEqual((thep["so_lan"], thep["thap"], thep["cao"], thep["moi"], thep["ncc_moi"], thep["chenh"]),
                         (2, 14850, 16650, 16650, "Công ty Mẫu B", 12.1))

    def test_chon_tep_nho_lai_va_xuat_khong_thanh_cong_thuc(self):
        self.assertEqual(self.goi("/trang-thai", pt="GET")[1]["tep"], None)
        ma, kq = self.goi("/chon-tep", chon=self.tep)
        self.assertEqual((ma, kq["tep"]["so_dong"], kq["loai_gia"]), (200, 8, ["Báo giá", "Dự toán"]))
        self.ctx.trang_thai = {}  # mở lại app
        self.assertEqual(self.goi("/trang-thai", pt="GET")[1]["tep"]["ten"], "gia.csv")
        sai = ghi_csv(self.d / "sai.csv", [], ["Ngày"])
        ma, kq = self.goi("/chon-tep", chon=sai)
        self.assertEqual(ma, 400)
        self.assertIn("thiếu cột", kq["loi"])
        self.assertEqual(self.goi("/trang-thai", pt="GET")[1]["tep"]["ten"], "gia.csv")
        ma, kq = self.goi("/xuat", {"tim": "=1+1"})
        wb = openpyxl.load_workbook(io.BytesIO(base64.b64decode(kq["noi_dung_b64"])))
        self.assertEqual((wb.sheetnames, wb["Chi tiết"]["C2"].value, wb["Chi tiết"]["C2"].data_type),
                         (["Tổng hợp", "Chi tiết"], "=1+1", "s"))

    def test_them_du_lieu_csv_va_excel_bo_trung_giu_tep_cu(self):
        self.goi("/chon-tep", chon=self.tep)
        goc = self.tep.read_bytes()
        wb = openpyxl.Workbook()
        wb.active.title = "DuLieu"
        wb.active.append(COT)
        wb.active.append([DONG[0][c] if c != "Đơn giá" else 14850 for c in COT])  # trùng dù ghi dạng số
        moi = dong("2026-12-21", "Công ty Mẫu D", "Đá 1x2", 345000)
        wb.active.append([moi[c] for c in COT])
        wb.active.append([moi[c] for c in COT])
        them = self.d / "them.xlsx"
        wb.save(them)
        ma, kq = self.goi("/them", chon=them)
        self.assertEqual(ma, 200)
        self.assertIn("thêm 1 dòng mới, bỏ 2 dòng trùng", kq["bao"])
        self.assertNotEqual(kq["tep"]["ten"], "gia.csv")
        self.assertEqual((kq["tep"]["so_dong"], self.tep.read_bytes()), (9, goc))
        ma, kq = self.goi("/them", chon=them)
        self.assertIn("thêm 0 dòng mới", kq["bao"])
        self.assertEqual(len(list(self.d.glob("gia*.csv"))), 2)

    def test_khoa_trung_bo_qua_sai_so_le(self):
        a, b = dong("2026-12-01", "A", "B", "16339.999999999998"), dong("2026-12-01", "A", "B", 16340)
        self.assertEqual(du_lieu._khoa_trung(a), du_lieu._khoa_trung(b))

    def test_gop_ghi_chu_dau_gach_khong_thanh_cong_thuc_va_doc_lai_nguyen(self):
        them = ghi_csv(self.d / "them.csv", [dong("2026-12-22", "A", "=cmd", 9, **{"Trang/dòng": "- mục 2"})])
        ra = du_lieu.gop(self.tep, them)[0]
        self.assertIn("'=cmd", ra.read_text(encoding="utf-8-sig"))
        moi = du_lieu.doc(ra)[1][-1]
        self.assertEqual((moi["Mặt hàng"], moi["Trang/dòng"]), ("=cmd", "- mục 2"))

    def test_mo_nguon_chi_mo_tai_lieu_tren_may(self):
        pdf, bat = self.d / "bg.pdf", self.d / "x.bat"
        pdf.write_bytes(b"%PDF")
        bat.write_text("x")
        self.assertEqual(du_lieu.tep_mo_duoc(str(pdf)), pdf)
        for xau in (str(bat), r"\\may\chia\a.pdf", "//may/chia/a.pdf", "bg.pdf", "http://x/a.pdf", ""):
            self.assertIsNone(du_lieu.tep_mo_duoc(xau), xau)
        ghi_csv(self.tep, [dong("2026-12-01", "A", "B", 1, **{"Nguồn tệp": str(pdf)})])
        self.goi("/chon-tep", chon=self.tep)
        kq = self.goi("/loc")[1]
        self.assertTrue(kq["chi_tiet"][0]["mo_duoc"])
        with mock.patch.object(du_lieu, "mo") as mo:
            self.assertEqual(self.goi("/mo-nguon", {"i": 0, "the": kq["the"]})[0], 200)
            self.assertEqual(self.goi("/mo-nguon", {"i": 0, "the": "cũ"})[0], 400)
        mo.assert_called_once_with(pdf)


if __name__ == "__main__":
    unittest.main()
