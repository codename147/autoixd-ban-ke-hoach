"""Báo cáo tháng: số tháng = lũy kế cuối kỳ trừ đầu kỳ, giữ mẫu tháng trước, sheet theo dõi từng ngày."""

from __future__ import annotations

import io
import sys
import unittest
from datetime import date
from pathlib import Path

import openpyxl

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "tests")]

from test_bao_cao_ngay import _ten, tao_xlsx  # noqa: E402
import modules.lap_bao_cao.bao_cao_thang as bct  # noqa: E402
from modules.lap_bao_cao.bao_cao_ngay import LoiBaoCaoNgay  # noqa: E402


def tao_mau_thang(k6="Lũy kế đến 25/11/2026"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bao cao sản luong thang 11"
    ws["A1"] = "BÁO CÁO SẢN LƯỢNG THỰC HIỆN THÁNG 11/2026"
    ws["D3"] = "=NOW()-1"
    ws["L5"] = "kế hoạch tháng 12"
    ws["I6"], ws["J6"], ws["K6"], ws["M6"] = "Tháng 10", "Tháng 11", k6, "Lũy kế đến 31/12/2026"
    for r, ten in ((11, "Cùng tên"), (12, "Cùng tên"), (14, "Cùng tên"), (16, "Có kế hoạch 0")):
        ws.cell(r, 4).value = ten
    ws.cell(11, 9).value, ws.cell(11, 10).value, ws.cell(11, 11).value = 3, 7, 14
    ws.cell(11, 12).value, ws.cell(11, 14).value, ws.cell(11, 15).value = 30, 40, 50
    ws.cell(11, 13).value = "=+L11+K11"
    ws.cell(12, 11).value, ws.cell(14, 11).value, ws.cell(16, 11).value = 20, 40, 1
    ws.cell(12, 12).value, ws.cell(12, 15).value = "=+K12*4", "=+M12+N12"  # d3: công thức giữ nguyên
    ws.cell(14, 10).value = "=1.2/38*37"  # công thức tay cột J chuyển sang cột I
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def bo_tep(mau=None):
    return [("BCSL Tháng 11.2026 KHT12.2026.xlsx", mau or tao_mau_thang()),
            (_ten(5), tao_xlsx(5, i=14, j=3)), (_ten(8), tao_xlsx(8, i=20, j=5))]


class TestBaoCaoThang(unittest.TestCase):
    def test_so_thang_lay_luy_ke_chot_va_bao_chenh(self):
        dl, _ = bct.phan_tich(bo_tep())
        self.assertEqual((dl["dau"], dl["cuoi"], dl["ngay_cuoi"]), ("2026-11-26", "2026-12-25", "2026-12-08"))
        x = next(m for m in dl["dong"] if m["dong"] == 11)
        self.assertEqual((x["i_dau"], x["k_cuoi"], x["thang"], x["tong_ngay"], x["chenh"]), (14, 25, 11, 8, 3))
        self.assertIn("2026-12-06", dl["thieu"])
        self.assertNotIn("2026-12-05", dl["thieu"])

    def test_xuat_giu_mau_doi_ky_va_them_sheet_theo_doi(self):
        dl, raw_mau = bct.phan_tich(bo_tep())
        ten, raw = bct.xuat(raw_mau, dl)
        self.assertEqual(ten, "BCSL Tháng 12.2026 KHT01.2027.xlsx")
        wb = openpyxl.load_workbook(io.BytesIO(raw))
        self.assertEqual(wb.sheetnames, ["Bao cao sản luong thang 12", "Theo doi tung ngay"])
        ws = wb["Bao cao sản luong thang 12"]
        self.assertEqual(ws["A1"].value, "BÁO CÁO SẢN LƯỢNG THỰC HIỆN THÁNG 12/2026")
        self.assertEqual((ws["I6"].value, ws["J6"].value, ws["K6"].value), ("Tháng 11", "Tháng 12", "Lũy kế đến 08/12/2026"))
        self.assertEqual((ws["L5"].value, ws["M6"].value), ("kế hoạch tháng 1", "Lũy kế đến 31/01/2027"))
        self.assertEqual([ws.cell(11, c).value for c in (9, 10, 11, 12, 14, 15)], [7, 11, 25, None, None, None])
        self.assertEqual(ws.cell(11, 13).value, "=+L11+K11")
        self.assertEqual(ws["D3"].value, "=NOW()-1")
        td = wb["Theo doi tung ngay"]
        self.assertEqual([c.value for c in td[2]][:2], ["Nhóm", "Hạng mục"])
        self.assertEqual(td.max_row, 3)  # chỉ hạng mục đang thi công

    def test_loi_thieu_hoac_du_mau(self):
        with self.assertRaisesRegex(LoiBaoCaoNgay, "đúng một báo cáo tháng"):
            bct.phan_tich(bo_tep()[1:])
        with self.assertRaisesRegex(LoiBaoCaoNgay, "Không có báo cáo ngày nào trong kỳ"):
            bct.phan_tich([("mau.xlsx", tao_mau_thang("Lũy kế đến 25/12/2026")), (_ten(8), tao_xlsx(8))])

    def test_doi_tieu_de_dau_ngan_khac_gach_cheo(self):
        for cu, moi in (("THÁNG 12.2026", "THÁNG 1.2027"), ("Tháng 12-2026", "Tháng 1-2027"),
                        ("tháng 12 năm 2026", "tháng 1 năm 2027"), ("THÁNG 11.2026", "THÁNG 12.2026"),
                        ("Tháng 12 - 2026", "Tháng 1 - 2027"), ("Kế hoạch tháng 12.", "Kế hoạch tháng 1.")):
            with self.subTest(cu):
                self.assertEqual(bct._sang_thang(cu), moi)

    def test_doi_tieu_de_qua_nam(self):
        self.assertEqual(bct._sang_thang("Kế hoạch tháng 12/2026"), "Kế hoạch tháng 1/2027")
        self.assertEqual(bct._sang_thang("Lũy kế đến 28/02/2027"), "Lũy kế đến 31/03/2027")  # 28/02 là ngày cuối tháng nên sang ngày cuối tháng sau
        self.assertEqual(bct._sang_thang("Lũy kế đến 31/01/2027"), "Lũy kế đến 28/02/2027")


class TestKyTuChonVaNam(unittest.TestCase):
    def test_hai_ngay_chon_loc_ky_va_dau_ky(self):
        self.assertEqual(bct.tinh_ky(date(2026, 12, 25)), (date(2026, 12, 26), date(2027, 1, 25)))  # vắt qua năm
        dl, raw_mau = bct.phan_tich(bo_tep(), tu=date(2026, 11, 26), den=date(2026, 12, 25))
        self.assertEqual(next(m for m in dl["dong"] if m["dong"] == 11)["thang"], 11)  # y như kỳ mặc định
        dl, raw_mau = bct.phan_tich(bo_tep(), tu=date(2026, 12, 8), den=date(2026, 12, 8))  # đúng ngày biên
        self.assertEqual((dl["dau"], dl["cuoi"], dl["co"]), ("2026-12-08", "2026-12-08", ["2026-12-08"]))
        x = next(m for m in dl["dong"] if m["dong"] == 11)
        self.assertEqual((x["i_dau"], x["thang"]), (20, 5))  # không liền mẫu: đầu kỳ lấy lũy kế trước ngày đầu
        self.assertTrue(any("không liền sau" in c for c in dl["canh_bao"]))
        with self.assertRaisesRegex(LoiBaoCaoNgay, "trước hoặc bằng"):
            bct.phan_tich(bo_tep(), tu=date(2026, 12, 9), den=date(2026, 12, 8))

    def test_bao_cao_nam_gom_ngay_va_thang_khong_cong_trung(self):
        def doi(raw, ten_sheet, k11, j11, tieu_de=None):
            wb = openpyxl.load_workbook(io.BytesIO(raw))
            ws = wb.active
            ws.title, ws["J11"], ws["K11"], ws["F11"] = ten_sheet, j11, k11, "m³"
            ws["A1"] = tieu_de or ws["A1"].value
            out = io.BytesIO()
            wb.save(out)
            return out.getvalue()

        nam_truoc = doi(tao_mau_thang("Lũy kế đến 31/12/2025"), "Bao cao san luong nam 2025", 5, 1,
                        "BÁO CÁO SẢN LƯỢNG THỰC HIỆN NĂM 2025")
        thang12 = doi(tao_mau_thang("Lũy kế đến 05/12/2026"), "Bao cao san luong thang 12", 14, 7)
        tep = [("BCSL Năm 2025.xlsx", nam_truoc), ("BCSL Tháng 12.2026.xlsx", thang12),
               (_ten(5), tao_xlsx(5, i=11, j=3)), (_ten(8), tao_xlsx(8, i=20, j=5))]  # ngày 05 đã nằm trong báo cáo tháng
        dl, raw_mau = bct.phan_tich(tep, tu=date(2026, 1, 1), den=date(2026, 12, 31), loai="nam")
        self.assertEqual(dl["mau"], "BCSL Năm 2025.xlsx")
        x = next(m for m in dl["dong"] if m["dong"] == 11)
        self.assertEqual((x["i_dau"], x["k_cuoi"], x["thang"]), (5, 25, 20))
        self.assertEqual((x["theo_ngay"], x["tong_ngay"]), ({"2026-12": 12}, 12))  # 7 + 5, không cộng 3 của ngày 05
        self.assertIn("2026-01", dl["thieu"])
        self.assertTrue(any("đã nằm trong báo cáo tháng" in c for c in dl["bo_qua"]))
        ten, raw = bct.xuat(raw_mau, dl)
        self.assertEqual(ten, "BCSL Năm 2026 KH2027.xlsx")
        wb = openpyxl.load_workbook(io.BytesIO(raw))
        ws = wb["Bao cao san luong nam 2026"]
        self.assertEqual(ws["A1"].value, "BÁO CÁO SẢN LƯỢNG THỰC HIỆN NĂM 2026")
        self.assertEqual((ws["I6"].value, ws["J6"].value, ws["J11"].value), ("Năm 2025", "Năm 2026", 20))
        self.assertEqual((ws["L5"].value, ws["M6"].value), ("kế hoạch năm 2027", "Lũy kế đến 31/12/2027"))
        self.assertEqual([c.value for c in wb["Theo doi tung ngay"][2]][3:5], ["01/2026", "02/2026"])

    def test_bao_cao_nam_khi_chi_co_bao_cao_thang_lam_khung(self):
        def thang(k6, k11, j11):
            wb = openpyxl.load_workbook(io.BytesIO(tao_mau_thang(k6)))
            ws = wb.active
            ws["F11"], ws["I11"], ws["J11"], ws["K11"] = "m³", 3, j11, k11
            ws["A1"] = f"BÁO CÁO SẢN LƯỢNG THỰC HIỆN THÁNG {k6[-7:]}"
            out = io.BytesIO()
            wb.save(out)
            return out.getvalue()

        for ten_ca, mau, k_dau in (("tháng cuối năm trước", thang("Lũy kế đến 25/12/2025", 6, 4), 14),
                                   ("chỉ có tháng trong năm", thang("Lũy kế đến 25/11/2026", 14, 7), 7)):
            with self.subTest(ten_ca):
                tep = [("BC thang.xlsx", mau), (_ten(8), tao_xlsx(8, i=14, j=5))]
                dl, raw_mau = bct.phan_tich(tep, tu=date(2026, 1, 1), den=date(2026, 12, 31), loai="nam")
                x = next(m for m in dl["dong"] if m["dong"] == 11)
                self.assertEqual(x["k_cuoi"], 19)
                self.assertTrue(any("Chưa có báo cáo năm" in c for c in dl["canh_bao"]))
                ws = openpyxl.load_workbook(io.BytesIO(bct.xuat(raw_mau, dl)[1]))["Bao cao san luong nam 2026"]
                self.assertIsNone(ws["I11"].value)  # không lấy số một tháng làm số năm trước
                self.assertEqual((ws["J11"].value, ws["K11"].value, ws["M6"].value, ws["A1"].value),
                                 (19 - x["i_dau"], 19, "Lũy kế đến 31/12/2027",
                                  "BÁO CÁO SẢN LƯỢNG THỰC HIỆN NĂM 2026"))


class TestBaoCaoThangSua(unittest.TestCase):
    def test_dau_ky_lay_k_mau_va_canh_bao_lech_tung_dong(self):
        mau = tao_mau_thang()
        tep = [("BCSL Tháng 11.2026 KHT12.2026.xlsx", mau),
               (_ten(5), tao_xlsx(5, i=10, j=3)), (_ten(8), tao_xlsx(8, i=13, j=5))]
        dl, _ = bct.phan_tich(tep)
        x = next(m for m in dl["dong"] if m["dong"] == 11)
        self.assertEqual((x["i_dau"], x["thang"]), (14, 4))  # 18 − K mẫu 14, không phải 18 − I ngày 10
        self.assertTrue(any("Dòng 11" in c and "khác lũy kế" in c for c in dl["canh_bao"]))
        dl, _ = bct.phan_tich([tep[0], (_ten(8), tao_xlsx(8, i=5, j=1))])
        x = next(m for m in dl["dong"] if m["dong"] == 11)
        self.assertEqual(x["thang"], -8)
        self.assertTrue(any("số tháng âm" in c for c in x["canh_bao"]))

    def test_xuat_giu_cong_thuc_va_excel_doc_duoc(self):
        dl, raw_mau = bct.phan_tich(bo_tep())
        _, raw = bct.xuat(raw_mau, dl)
        ws = openpyxl.load_workbook(io.BytesIO(raw))["Bao cao sản luong thang 12"]
        self.assertEqual((ws["L12"].value, ws["O12"].value), ("=+K12*4", "=+M12+N12"))
        self.assertEqual(ws["I14"].value, "=1.2/38*37")
        self.assertIsNone(ws["J14"].value)
        # tệp xuất làm mẫu được cho kỳ sau (sheet theo dõi thay thế, không nhân đôi)
        dl2, raw2 = bct.phan_tich([("BC thang 12.xlsx", raw), (_ten(8).replace(".12.", ".01.").replace("2026", "2027"),
                                                             tao_xlsx(8))])  # ngoài kỳ vẫn phải đọc được mẫu
        self.assertEqual(dl2["mau"], "BC thang 12.xlsx")
        # tháng sau: mẫu là bản xuất (đã có sheet theo dõi) → thay sheet đó, không thêm sheet trùng tên
        ngay1 = [(f"Báo cáo sản lượng ngày {d:02}.01.2027.xlsx", tao_xlsx(d)) for d in (5,)]
        dl3, raw3 = bct.phan_tich([("BC thang 12.xlsx", raw)] + ngay1)
        _, raw4 = bct.xuat(raw3, dl3)
        wb4 = openpyxl.load_workbook(io.BytesIO(raw4))
        self.assertEqual(wb4.sheetnames, ["Bao cao sản luong thang 1", "Theo doi tung ngay"])
        # tệp ngày ngoài kỳ, trùng ngày khác nội dung: chỉ liệt kê, không dừng
        dl5, _ = bct.phan_tich(bo_tep() + [(_ten(8).replace(".12.", ".10."), tao_xlsx(8)),
                                           ("x/" + _ten(8).replace(".12.", ".10."), tao_xlsx(9))])
        self.assertEqual(sum("ngoài kỳ" in t for t in dl5["bo_qua"]), 2)

    def test_ten_tep_ngoac_va_mau_cu(self):
        from modules.lap_bao_cao.bao_cao_ngay import ngay_tu_ten
        self.assertEqual(str(ngay_tu_ten("X_Báo cáo sản lượng ngày (18.11.2026).xlsx")), "2026-11-18")
        self.assertEqual(str(ngay_tu_ten("(PLK-QN)BC 04.11.2026.xlsx")), "2026-11-04")
        self.assertIsNone(ngay_tu_ten("X_Báo cáo sản lượng tháng đến   25.11.2026.xlsx"))
        self.assertIsNone(ngay_tu_ten("BCSL Tháng 11.2026 KHT12.2026.xlsx"))

    def test_tep_bo_qua_duoc_bao(self):
        dl, _ = bct.phan_tich(bo_tep() + [("ghi chu.xlsx", tao_xlsx(8))])
        self.assertTrue(any("ghi chu.xlsx" in t for t in dl["bo_qua"]))
        self.assertIn("bo_qua", bct._gon(dl))
        dl["bo_qua"].append("tệp thứ hai")
        _, raw = bct.xuat(bct.phan_tich(bo_tep())[1], dl)
        import re
        import zipfile
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = next(z.read(n).decode() for n in z.namelist() if n.startswith("xl/worksheets/")
                       and "Theo doi" not in n and "tệp thứ hai" in z.read(n).decode())
        for so, noi in re.findall(r'<row r="(\d+)"[^>]*>(.*?)</row>', xml):
            self.assertTrue(all(r == so for r in re.findall(r'<c r="[A-Z]+(\d+)"', noi)), so)

    def test_hai_mau_chon_k6_moi_nhat(self):
        tep = bo_tep() + [("cu.xlsx", tao_mau_thang("Lũy kế đến 25/10/2026"))]
        dl, _ = bct.phan_tich(tep)
        self.assertEqual(dl["dau"], "2026-11-26")
        with self.assertRaisesRegex(LoiBaoCaoNgay, "chỉ chọn một tệp"):
            bct.phan_tich(bo_tep() + [("khac.xlsx", tao_mau_thang("Lũy kế đến  25/11/2026"))])


class TestKhopTheoTen(unittest.TestCase):
    """Khung báo cáo ngày khác mẫu tháng (dòng lệch, mã bị đánh lại): khớp theo tên + mục cha."""

    @staticmethod
    def mau_lech():
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Bao cao sản luong thang 11"
        ws["A1"] = "BÁO CÁO SẢN LƯỢNG THỰC HIỆN THÁNG 11/2026"
        ws["I6"], ws["J6"], ws["K6"] = "Tháng 10", "Tháng 11", "Lũy kế đến 25/11/2026"
        for r, stt, ten, dvt, k in ((10, "I", "Phần một", None, None), (11, "C9", "Nhóm A", None, None),
                                    (12, "C9.2", "Tổ một", None, None), (13, "1.1", "Cùng tên", "m³", 14),
                                    (14, "1.1", "CÙNG  tên", "m³", 20), (15, "C9.3", "Tổ hai", None, None),
                                    (16, "1.1", "Cùng tên", "m³", 40), (17, "1", "Nhánh 1", None, None)):
            ws.cell(r, 1).value = f"ID-{r:03}"  # mã khác báo cáo ngày, không dùng để khớp
            ws.cell(r, 2).value, ws.cell(r, 4).value, ws.cell(r, 6).value, ws.cell(r, 11).value = stt, ten, dvt, k
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()

    def test_khop_ten_va_ten_trung_khac_muc_cha(self):
        tep = [("mau.xlsx", self.mau_lech()), (_ten(5), tao_xlsx(5, i=14, j=3)), (_ten(8), tao_xlsx(8, i=20, j=5))]
        dl, raw_mau = bct.phan_tich(tep)
        theo = {x["dong"]: x for x in dl["dong"]}
        self.assertEqual((theo[13]["i_dau"], theo[13]["thang"]), (14, 11))   # dòng 11 ngày → dòng 13 mẫu
        self.assertEqual((theo[14]["i_dau"], theo[14]["thang"]), (20, 0))    # tên trùng thứ hai cùng mục cha
        self.assertEqual((theo[16]["i_dau"], theo[16]["thang"]), (40, 0))    # tên trùng, mục cha "Tổ hai"
        self.assertTrue(any("Không tìm thấy" in c and "Có kế hoạch 0" in c for c in dl["canh_bao"]))
        _, raw = bct.xuat(raw_mau, dl)
        ws = openpyxl.load_workbook(io.BytesIO(raw))["Bao cao sản luong thang 12"]
        self.assertEqual((ws["J13"].value, ws["K13"].value, ws["K16"].value), (11, 25, 40))


if __name__ == "__main__":
    unittest.main()
