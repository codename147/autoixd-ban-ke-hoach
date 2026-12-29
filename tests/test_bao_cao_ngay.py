"""Kiểm thử báo cáo ngày bằng workbook OOXML giả, không dùng dữ liệu dự án."""

from __future__ import annotations

import base64
import importlib.util
import io
import re
import struct
import tempfile
import unittest
import unicodedata
from datetime import date
from pathlib import Path
from unittest.mock import patch
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZIP_DEFLATED, ZipFile

import openpyxl

# Bản gói rút gọn không có core/tools. Chạy được logic mới độc lập,
# không giả lập các import của app và không thay suite kiểm thử cũ.
MA = Path(__file__).resolve().parents[1] / "modules/lap_bao_cao/bao_cao_ngay.py"
SPEC = importlib.util.spec_from_file_location("bao_cao_ngay", MA)
bcn = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bcn)

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"


def _cell(a, v=None, f=None, s=None):
    style = f' s="{s}"' if s is not None else ""
    if isinstance(v, str):
        return f'<c r="{a}"{style} t="inlineStr"><is><t>{escape(v)}</t></is></c>'
    formula = f"<f>{escape(f)}</f>" if f is not None else ""
    value = f"<v>{v}</v>" if v is not None else ""
    return f'<c r="{a}"{style}>{formula}{value}</c>'


def _sheet(rows, extra=""):
    data = "".join(f'<row r="{i}"' + (' ht="21" customHeight="1"' if i == 3 else '') +
                   '>' + "".join(cells) + '</row>' for i, cells in sorted(rows.items()))
    return f'<worksheet xmlns="{NS}" xmlns:r="{REL}"><sheetData>{data}</sheetData>{extra}</worksheet>'


def _serial(d):
    return (d - date(1899, 12, 30)).days


def tao_xlsx(d=8, *, i=14, j=5, k=None, co_ke_hoach=True, tham_chieu=True):
    serial = _serial(date(2026, 12, d))
    rows = {
        3: [_cell("D3", serial, "NOW()-1", 1)],
        5: [_cell("L5", serial + 1, "D3+1", 1)],
        8: [_cell("B8", "I"), _cell("D8", "Phần một")],
        9: [_cell("B9", "C9"), _cell("D9", "Nhóm A")],
        10: [_cell("B10", "C9.2"), _cell("D10", "Tổ một")],
        13: [_cell("B13", "C9.3"), _cell("D13", "Tổ hai")],
        15: [_cell("B15", "1"), _cell("D15", "Nhánh 1")],
    }
    for r, ten, lkc, lam, tong, kh in [
        (11, "Cùng tên", i, j, k, 3 if co_ke_hoach else None),
        (12, "Cùng tên", 20, 0, 20, None),
        (14, "Cùng tên", 40, 0, 40, None),
        (16, "Có kế hoạch 0", 1, 0, 1, 0 if co_ke_hoach else None),
    ]:
        rows[r] = [_cell(f"A{r}", 999), _cell(f"B{r}", "1.1"), _cell(f"D{r}", ten),
                   _cell(f"F{r}", "m³"), _cell(f"H{r}", 1000), _cell(f"I{r}", lkc),
                   _cell(f"J{r}", lam, s=2 if r == 11 else None), _cell(f"K{r}", tong, f"J{r}+I{r}"),
                   _cell(f"L{r}", kh), _cell(f"M{r}", None, f"K{r}+L{r}")]
    if tham_chieu:
        rows[17] = [_cell("M17", None, "'đổ thải'!G5+LEN(\"G5\")")]
    def dat(thai):
        return _sheet({
            1: [_cell("B1", "Mục 1")],
            3: [_cell("B3", 4), _cell("C3", serial, s=1), _cell("E3", 45 if thai else 38, "H3*15" if thai else None),
                _cell("F3", 1.2), _cell("G3", 54, "F3*E3"), _cell("H3", 3)],
            4: [_cell("B4", "MỤC SAU, KHÔNG GHI ĐÈ")],
            5: [_cell("B5", 1), _cell("C5", serial, s=1), _cell("E5", 30, "H5*15"),
                _cell("F5", 2), _cell("G5", 60, "F5*E5"), _cell("H5", 2)],
        }, '<mergeCells count="1"><mergeCell ref="B4:H4"/></mergeCells>')
    ns = _sheet({2: [_cell(f"{c}2", t) for c, t in zip("BCDEFG", ("CHỈ HUY", "KỸ THUẬT HIỆN TRƯỜNG",
             "KỸ THUẬT NỘI NGHIỆP", "KẾ TOÁN, THỦ KHO", "LÁI XE LÁI MÁY", "KHÁC"))],
             3: [_cell(f"{c}3", v) for c, v in zip("BCDEFG", ("1 người", "2 người", 3, 4, 5, 6))]})
    ss = [bcn.SAN_LUONG, "đổ thải", " đất đắp", bcn.NHAN_SU, "Mẫu giữ nguyên"]
    sci = {"[Content_Types].xml": f'<Types xmlns="{CT}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
           '<Default Extension="xml" ContentType="application/xml"/><Default Extension="bin" ContentType="application/octet-stream"/>'
           '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
           '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
           '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
           + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                     for i in range(1, 6)) + '</Types>',
           "_rels/.rels": f'<Relationships xmlns="{PR}"><Relationship Id="r1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/>'
           f'<Relationship Id="r2" Type="{PR}/metadata/core-properties" Target="docProps/core.xml"/></Relationships>',
           "docProps/core.xml": '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
           ' xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:creator>Tác giả giả</dc:creator>'
           '<cp:lastModifiedBy>Người lưu giả</cp:lastModifiedBy><dc:title>Tiêu đề giữ lại</dc:title></cp:coreProperties>',
           "xl/workbook.xml": f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>' +
           "".join(f'<sheet name={quoteattr(n)} sheetId="{i}" r:id="r{i}"/>' for i, n in enumerate(ss, 1)) +
           '</sheets><definedNames><definedName name="_xlnm.Print_Area" localSheetId="1">\'đổ thải\'!$B$1:$H$5</definedName>'
           '</definedNames><calcPr calcMode="manual"/></workbook>',
           "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PR}">' +
           "".join(f'<Relationship Id="r{i}" Type="{REL}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,6)) +
           f'<Relationship Id="r6" Type="{REL}/styles" Target="styles.xml"/></Relationships>',
           "xl/styles.xml": f'<styleSheet xmlns="{NS}"><fonts count="1"><font><sz val="11"/></font></fonts>'
           '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
           '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
           '<cellXfs count="3"><xf/><xf numFmtId="14" applyNumberFormat="1"/><xf numFmtId="2" applyNumberFormat="1"/></cellXfs>'
           '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
           "xl/worksheets/sheet1.xml": _sheet(rows),
           "xl/worksheets/sheet2.xml": dat(True),
           "xl/worksheets/sheet3.xml": dat(False),
           "xl/worksheets/sheet4.xml": ns,
           "xl/worksheets/sheet5.xml": _sheet({1: [_cell("A1", "Nguyên byte")]}),
           "xl/media/media-gia.bin": b"du lieu media gia, giu nguyen byte",
    }
    raw = io.BytesIO()
    with ZipFile(raw, "w", ZIP_DEFLATED) as goi:
        for p, val in sci.items():
            goi.writestr(p, val)
    return raw.getvalue()


def _ten(d):
    return f"Báo cáo sản lượng ngày {d:02}.12.2026.xlsx"


def _zip(raw, ten, legacy=False):
    b = io.BytesIO()
    with ZipFile(b, "w", ZIP_DEFLATED) as z:
        z.writestr("Qua Zalo/" + ten, raw)
        z.writestr("Qua Zalo/~$" + ten, b"khong phai workbook")
    out = bytearray(b.getvalue())
    if legacy:
        # ZIP cũ có tên lưu bằng UTF-8 nhưng thiếu cờ: mô phỏng đúng ở cả 2 header.
        for sig, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
            for m in re.finditer(re.escape(sig), out):
                p = m.start() + offset
                flag = struct.unpack_from("<H", out, p)[0]
                struct.pack_into("<H", out, p, flag & ~0x800)
    return bytes(out)


class TestBaoCaoNgay(unittest.TestCase):
    def test_doc_ten_unicode_va_zip_utf8_va_zip_cu(self):
        raw = tao_xlsx()
        ten = unicodedata.normalize("NFD", _ten(8).replace("sản lượng", "sản   lượng"))
        for tep in ([(ten, raw)], [("Zalo.zip", _zip(raw, ten))], [("Zalo.zip", _zip(raw, ten, legacy=True))]):
            with self.subTest(ten=tep[0][0]):
                dl, chon = bcn.phan_tich(tep)
                self.assertEqual(dl["ngay"], "2026-12-08")
                self.assertEqual(dl["ngay_xuat"], "2026-12-09")
                self.assertEqual(chon, raw)
                k = list(dl["muc"])
                self.assertEqual(len(set(k)), 4)
                self.assertTrue(k[0].endswith("#1") and k[1].endswith("#2") and k[2].endswith("#1"))
                self.assertIn("Tổ hai", dl["muc"][k[2]]["nhom"])

    def test_loc_hoat_dong_va_canh_bao(self):
        dl, _ = bcn.phan_tich([(_ten(8), tao_xlsx(j=0)), (_ten(5), tao_xlsx(5, j=3)),
                             (_ten(7), tao_xlsx(7, i=2, j=0))])
        self.assertEqual(dl["thieu"], [["2026-12-06", "2026-12-06"]])
        self.assertEqual(len(dl["lech"]), 1)
        self.assertEqual(dl["lech"][0]["hom_truoc"], 2)
        self.assertEqual(dl["lech"][0]["ghi"], 14)
        self.assertEqual([x["hoat_dong"] for x in dl["muc"].values()], [True, False, False, True])

    def test_xuat_cong_thuc_cach_dong_anh_va_metadata(self):
        raw = tao_xlsx(k=27)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, _ten(8))
            src.write_bytes(raw)
            dl, mau = bcn.phan_tich([(src.name, src.read_bytes())])
            id1 = next(iter(dl["muc"]))
            ten, xlsx = bcn.xuat(mau, dl, {"ngay": "2026-12-09", "muc": {id1: {"lam":"2,5", "kh":"0"}},
                                 "dat": {"đổ thải": {"chuyen": 4}, " đất đắp": {"chuyen": 2, "kl": 77}},
                                 "nhan_su": {"0": 7, "1": 2}})
            self.assertEqual(src.read_bytes(), raw)
            self.assertEqual(ten, _ten(9))
        with ZipFile(io.BytesIO(xlsx)) as out, ZipFile(io.BytesIO(raw)) as org:
            for p in ("xl/worksheets/sheet5.xml", "xl/media/media-gia.bin"):
                self.assertEqual(out.read(p), org.read(p))
            core = out.read("docProps/core.xml")
            self.assertNotIn(b"creator", core)
            self.assertNotIn(b"lastModifiedBy", core)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx))
        try:
            s = wb[bcn.SAN_LUONG]
            self.assertEqual(s["D3"].value.date(), date(2026, 12, 9))
            self.assertEqual(s["L5"].value, "=D3+1")
            self.assertEqual([s[f"I{r}"].value for r in (11, 12, 14, 16)], [27, 20, 40, 1])
            self.assertEqual(s["J11"].value, 2.5)
            self.assertEqual(s["L11"].value, 0)
            self.assertIsNone(s["L16"].value)
            self.assertIsNone(s["J12"].value)
            self.assertEqual(s["K11"].value, "=J11+I11")
            self.assertEqual(s["M11"].value, "=K11+L11")
            self.assertEqual(s["M17"].value, "='đổ thải'!G6+LEN(\"G5\")")
            for addr in ("D3", "J11", "L11"):
                self.assertEqual(s[addr].fill.fgColor.rgb, "FFFFFF00")
            self.assertEqual(s["J11"].number_format, "0.00")
            self.assertNotEqual(s["I11"].fill.fgColor.rgb, "FFFFFF00")
            d = wb["đổ thải"]
            self.assertEqual(d["B4"].value, 5)
            self.assertEqual(d["C4"].value.date(), date(2026, 12, 9))
            self.assertEqual(d["E4"].value, "=H4*15")
            self.assertEqual(d["F4"].value, 1.2)
            self.assertEqual(d["G4"].value, "=F4*E4")
            self.assertEqual(d["H4"].value, 4)
            self.assertEqual(d["B5"].value, "MỤC SAU, KHÔNG GHI ĐÈ")
            self.assertIn("B5:H5", d.merged_cells)
            self.assertEqual(d["G6"].value, "=F6*E6")
            self.assertIn("$B$1:$H$6", d.print_area)
            da = wb[" đất đắp"]
            self.assertEqual((da["E4"].value, da["H4"].value), (77, 2))
            self.assertEqual(da["E4"].fill.fgColor.rgb, "FFFFFF00")
            self.assertEqual(wb["Nhan su"]["B3"].value, "7 người")
            self.assertEqual(wb["Nhan su"]["B3"].fill.fgColor.rgb, "FFFFFF00")
            self.assertEqual(wb["Nhan su"]["C3"].value, "2 người")
            self.assertNotEqual(wb["Nhan su"]["C3"].fill.fgColor.rgb, "FFFFFF00")
            self.assertTrue(wb.calculation.fullCalcOnLoad and wb.calculation.forceFullCalc)
            self.assertEqual(wb.calculation.calcMode, "auto")
            self.assertEqual(wb.properties.title, "Tiêu đề giữ lại")
        finally:
            wb.close()
        dl_moi, _ = bcn.phan_tich([(ten, xlsx)])
        self.assertEqual(dl_moi["muc"][id1]["k"], 29.5)

    def test_giu_cong_thuc_j_va_dien_dong_trong_co_san(self):
        doi = {"xl/worksheets/sheet1.xml": [('<c r="J12"><v>0</v></c>', '<c r="J12"><f>J11*2</f><v>0</v></c>')],
               "xl/worksheets/sheet3.xml": [('<c r="B4" t="inlineStr"><is><t>MỤC SAU, KHÔNG GHI ĐÈ</t></is></c>',
                                             '<c r="B4"><f>B3+1</f><v>5</v></c>'),
                                            ('<mergeCells count="1"><mergeCell ref="B4:H4"/></mergeCells>', '')]}
        moi = io.BytesIO()
        with ZipFile(io.BytesIO(tao_xlsx())) as cu, ZipFile(moi, "w") as z:
            for p in cu.namelist():
                x = cu.read(p)
                for a, b in doi.get(p, []):
                    self.assertIn(a.encode(), x)
                    x = x.replace(a.encode(), b.encode())
                z.writestr(p, x)
        dl, raw = bcn.phan_tich([(_ten(8), moi.getvalue())])
        _, out = bcn.xuat(raw, dl, {"ngay": "2026-12-09", "dat": {" đất đắp": {"chuyen": 2, "kl": 77}}})
        wb = openpyxl.load_workbook(io.BytesIO(out))
        self.assertEqual(wb[bcn.SAN_LUONG]["J12"].value, "=J11*2")
        da = wb[" đất đắp"]
        self.assertEqual((da["B4"].value, da["E4"].value, da["H4"].value), ("=B3+1", 77, 2))
        self.assertEqual(da["B5"].value, 1)  # không chèn dòng: mục phía sau giữ nguyên vị trí

    def test_giu_nguyen_sheet_nhan_su_neu_khong_sua(self):
        dl, raw = bcn.phan_tich([(_ten(8), tao_xlsx())])
        _, out = bcn.xuat(raw, dl, {"ngay": "2026-12-09", "nhan_su": {"0": 1}})
        with ZipFile(io.BytesIO(raw)) as old, ZipFile(io.BytesIO(out)) as new:
            self.assertEqual(old.read("xl/worksheets/sheet4.xml"), new.read("xl/worksheets/sheet4.xml"))

    def test_gioi_han_giai_nen_va_ban_trung(self):
        raw = tao_xlsx()
        with patch.object(bcn, "GIOI_HAN_BUNG_ZIP", 300):
            with self.assertRaisesRegex(bcn.LoiBaoCaoNgay, "giới hạn"):
                bcn.phan_tich([("zalo.zip", _zip(raw, _ten(8)))])
        with self.assertRaisesRegex(bcn.LoiBaoCaoNgay, "hai bản"):
            bcn.phan_tich([(_ten(8), raw), (_ten(8), tao_xlsx(i=1))])
        dl, _ = bcn.phan_tich([(_ten(8), raw), ("zalo.zip", _zip(raw, _ten(8)))])
        self.assertEqual(dl["ngay"], "2026-12-08")

    def test_workbook_3700_dong_khong_dung_ma_id(self):
        raw = tao_xlsx()
        r = io.BytesIO()
        with ZipFile(io.BytesIO(raw)) as z, ZipFile(r, "w", ZIP_DEFLATED) as o:
            for item in z.infolist():
                data = z.read(item)
                if item.filename == "xl/worksheets/sheet1.xml":
                    rows = []
                    for dong in range(18, 3718):
                        rows.append(f'<row r="{dong}">' + _cell(f"A{dong}", 999)
                                    + _cell(f"D{dong}", f"Mục giả {dong}") + _cell(f"F{dong}", "m³")
                                    + _cell(f"I{dong}", dong) + _cell(f"J{dong}", 0)
                                    + _cell(f"K{dong}", None, f"I{dong}+J{dong}") + '</row>')
                    data = data.replace(b"</sheetData>", ("".join(rows) + "</sheetData>").encode())
                o.writestr(item, data)
        dl, src = bcn.phan_tich([(_ten(8), r.getvalue())])
        self.assertEqual(len(dl["muc"]), 3704)
        _, out = bcn.xuat(src, dl, {"ngay": "2026-12-09"})
        with ZipFile(io.BytesIO(out)) as z:
            self.assertIn(b'<c r="I3717"><v>3717</v></c>', z.read("xl/worksheets/sheet1.xml"))

    def test_route_cho_nap_tong_lon_hon_gioi_han_cu(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, kq = bcn.xu_ly_route(Path(tmp), "/bao-cao-ngay/khoi-tao", {
                "tep": [{"ten": _ten(i), "kich_thuoc": 2 * bcn.MIB} for i in range(1, 15)]})
            self.assertEqual(code, 200, kq)
            self.assertEqual(kq["khoi"], bcn.MIB)
            code, _ = bcn.xu_ly_route(Path(tmp), "/bao-cao-ngay/khoi-tao", {
                "tep": [{"ten": "Zalo.zip", "kich_thuoc": bcn.GIOI_HAN_NAP + 1}]})
            self.assertEqual(code, 400)

    def test_route_zip_khong_ghi_xlsx_trich_ra_dia(self):
        raw = _zip(tao_xlsx(), _ten(8), legacy=True)
        with tempfile.TemporaryDirectory() as tmp:
            def post(action, **kwargs):
                return bcn.xu_ly_route(Path(tmp), "/bao-cao-ngay/" + action, kwargs)
            status, info = post("khoi-tao", tep=[{"ten": "Zalo.zip", "kich_thuoc": len(raw)}])
            self.assertEqual(status, 200, info)
            ma = info["ma"]
            self.assertEqual(post("khoi", ma=ma, i=0, offset=0,
                                  noi_dung_b64=base64.b64encode(raw).decode())[0], 200)
            status, dl = post("phan-tich", ma=ma)
            self.assertEqual(status, 200, dl)
            self.assertFalse(list(Path(tmp).rglob("*.xlsx")))
            self.assertEqual(next(Path(tmp).rglob("nguon.bin")).read_bytes(), raw)
            status, kq = post("xuat", ma=ma, ngay=dl["ngay_xuat"])
            self.assertEqual(status, 200, kq)
            self.assertEqual(kq["ten_tep"], _ten(9))
            self.assertFalse(list(Path(tmp).rglob("*.xlsx")))

    def test_route_nap_nhieu_khoi_va_xuat(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = tao_xlsx()
            def post(action, **kwargs):
                return bcn.xu_ly_route(Path(tmp), "/bao-cao-ngay/" + action, kwargs)
            status, r = post("khoi-tao", tep=[{"ten": _ten(8), "kich_thuoc": len(raw)}])
            self.assertEqual(status, 200)
            ma = r["ma"]
            self.assertEqual(post("khoi", ma=ma, i=0, offset=3, noi_dung_b64="YQ==")[0], 400)
            self.assertEqual(post("khoi", ma=ma, i=0, offset=0, noi_dung_b64="%%%%")[0], 400)
            self.assertEqual(post("phan-tich", ma=ma)[0], 400)
            for a, z in ((0, 20), (20, len(raw))):
                status, _ = post("khoi", ma=ma, i=0, offset=a, noi_dung_b64=base64.b64encode(raw[a:z]).decode())
                self.assertEqual(status, 200)
            status, dl = post("phan-tich", ma=ma)
            self.assertEqual(status, 200, dl)
            self.assertEqual(dl["ngay_xuat"], "2026-12-09")
            self.assertEqual(post("xuat", ma=ma, ngay="2026-12-08")[0], 400)
            self.assertEqual(post("xuat", ma=ma, ngay=dl["ngay_xuat"], muc={"gia": {"lam": 1}})[0], 400)
            status, kq = post("xuat", ma=ma, ngay=dl["ngay_xuat"])
            self.assertEqual(status, 200, kq)
            self.assertEqual(kq["ten_tep"], _ten(9))
            self.assertTrue(base64.b64decode(kq["noi_dung_b64"]).startswith(b"PK\x03\x04"))
            self.assertEqual(post("huy", ma=ma)[0], 200)


def _doi_phan(raw, phan, them_sheet=None):
    """Thay vài phần XML của workbook giả; them_sheet = (tên, xml) thêm một sheet sau cùng."""
    with ZipFile(io.BytesIO(raw)) as z:
        noi = {n: z.read(n) for n in z.namelist()}
    noi.update({k: v.encode() for k, v in phan.items()})
    if them_sheet:
        ten, xml = them_sheet
        noi["xl/worksheets/sheet6.xml"] = xml.encode()
        noi["xl/workbook.xml"] = noi["xl/workbook.xml"].replace(
            b"</sheets>", f'<sheet name={quoteattr(ten)} sheetId="6" r:id="r9"/></sheets>'.encode())
        noi["xl/_rels/workbook.xml.rels"] = noi["xl/_rels/workbook.xml.rels"].replace(
            b"</Relationships>", f'<Relationship Id="r9" Type="{REL}/worksheet" Target="worksheets/sheet6.xml"/></Relationships>'.encode())
        noi["[Content_Types].xml"] = noi["[Content_Types].xml"].replace(
            b"</Types>", b'<Override PartName="/xl/worksheets/sheet6.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
    out = io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        for n, b in noi.items():
            z.writestr(n, b)
    return out.getvalue()


class TestBaoCaoNgaySuaT5(unittest.TestCase):
    def test_dong_ngay_go_san_khong_phai_hom_truoc_va_xuat_dien_vao_dong_co_san(self):
        s15, s20 = _serial(date(2026, 12, 15)), _serial(date(2026, 12, 20))
        def dat(thai):
            return _sheet({
                3: [_cell("B3", 1), _cell("C3", s15, s=1), _cell("E3", 45 if thai else 38, "H3*15" if thai else None),
                    _cell("F3", 1.2), _cell("G3", 54, "F3*E3"), _cell("H3", 3)],
                4: [_cell("B4", 2), _cell("C4", s20, "C3+5", 1), _cell("E4", None, "H4*15" if thai else None),
                    _cell("F4", None, "F3"), _cell("G4", None, "F4*E4")],
                5: [_cell("B5", "MỤC SAU")]})
        raw = _doi_phan(tao_xlsx(15), {"xl/worksheets/sheet2.xml": dat(True), "xl/worksheets/sheet3.xml": dat(False)})
        dl, _ = bcn.phan_tich([(_ten(15), raw)])
        self.assertEqual({k: (v["dong"], v["san"]) for k, v in dl["dat"].items()},
                         {t: (3, {"2026-12-20": 4}) for t in bcn.DAT})
        _, out = bcn.xuat(raw, dl, {"ngay": "2026-12-20", "dat": {"đổ thải": {"chuyen": 2}, bcn.DAT[0]: {"chuyen": 1, "kl": 7}}})
        ws = openpyxl.load_workbook(io.BytesIO(out))["đổ thải"]
        self.assertEqual((ws["H4"].value, ws["E4"].value, ws["C4"].value, ws["B5"].value), (2, "=H4*15", "=C3+5", "MỤC SAU"))
        wd = openpyxl.load_workbook(io.BytesIO(out))[bcn.DAT[0]]
        self.assertEqual((wd["H4"].value, wd["E4"].value), (1, 7))
        # ngày chưa gõ sẵn: chèn dòng như cũ
        _, out = bcn.xuat(raw, dl, {"ngay": "2026-12-16", "dat": {"đổ thải": {"chuyen": 2}}})
        self.assertEqual(openpyxl.load_workbook(io.BytesIO(out))["đổ thải"]["B6"].value, "MỤC SAU")

    def test_xuat_tu_tinh_j_cong_thuc_de_nap_lai_duoc(self):
        raw = tao_xlsx()
        with ZipFile(io.BytesIO(raw)) as z:
            x = z.read("xl/worksheets/sheet1.xml").decode()
        x = x.replace('<c r="J12"><v>0</v></c>', '<c r="J12"><f>+J11*2</f><v>0</v></c>')
        raw = _doi_phan(raw, {"xl/worksheets/sheet1.xml": x})
        dl, _ = bcn.phan_tich([(_ten(8), raw)])
        k11 = next(k for k, m in dl["muc"].items() if m["dong"] == 11)
        ten, out = bcn.xuat(raw, dl, {"ngay": "2026-12-09", "muc": {k11: {"lam": "5"}}})
        dl2, _ = bcn.phan_tich([(ten, out)])
        m12 = next(m for m in dl2["muc"].values() if m["dong"] == 12)
        self.assertEqual((m12["i"], m12["j"], m12["k"]), (20, 10, 30))

    def test_hai_sheet_san_luong_phai_chon(self):
        raw = tao_xlsx()
        with ZipFile(io.BytesIO(raw)) as z:
            x = z.read("xl/worksheets/sheet1.xml").decode()
        raw = _doi_phan(raw, {}, ("Bao cao san luong ngay.", x.replace('<c r="J11" s="2"><v>5</v></c>', '<c r="J11" s="2"><v>9</v></c>')))
        with self.assertRaises(bcn.CanChonSheet) as cm:
            bcn.phan_tich([(_ten(8), raw)])
        self.assertEqual([(s["ten"], s["d3"], s["so_j"]) for s in cm.exception.ds],
                         [(bcn.SAN_LUONG, "2026-12-08", 1), ("Bao cao san luong ngay.", "2026-12-08", 1)])
        dl, _ = bcn.phan_tich([(_ten(8), raw)], chon_sheet={_ten(8): "Bao cao san luong ngay."})
        self.assertEqual(next(m for m in dl["muc"].values() if m["dong"] == 11)["j"], 9)
        _, out = bcn.xuat(raw, dl, {"ngay": "2026-12-09"})
        wb = openpyxl.load_workbook(io.BytesIO(out))
        self.assertEqual((wb["Bao cao san luong ngay."]["I11"].value, wb[bcn.SAN_LUONG]["I11"].value), (23, 14))

    def test_thong_bao_tep_xau_ro_ten(self):
        with tempfile.TemporaryDirectory() as d:
            for t, ky_vong in (({"ten": "a.xlsx", "kich_thuoc": 0}, "a.xlsx: tệp rỗng"),
                               ({"ten": "b.xls", "kich_thuoc": 9}, "b.xls: chỉ nhận"),
                               ({"ten": "c" * 300 + ".xlsx", "kich_thuoc": 9}, "dài quá 255")):
                with self.assertRaisesRegex(bcn.LoiBaoCaoNgay, ky_vong):
                    bcn._khoi_tao(Path(d), {"tep": [t]})
        with self.assertRaisesRegex(bcn.LoiBaoCaoNgay, "Quá 100 tệp"):
            bcn._gioi_han_xlsx("x.xlsx", 1, 1, 101)
        with self.assertRaisesRegex(bcn.LoiBaoCaoNgay, "Tổng dung lượng"):
            bcn._gioi_han_xlsx("x.xlsx", 1, bcn.GIOI_HAN_BUNG_ZIP + 1, 1)


if __name__ == "__main__":
    unittest.main()
