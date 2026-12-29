"""Kiểm thử đơn vị cho mô-đun Lập báo cáo theo mẫu (kho_mau, doc_nguon, dien_mau)."""

from __future__ import annotations

import base64
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import which
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import openpyxl
from openpyxl.comments import Comment

_GOC_REPO = Path(__file__).resolve().parents[1]
if str(_GOC_REPO) not in sys.path:
    sys.path.insert(0, str(_GOC_REPO))

from app.may_chu import tao_may_chu
from app.quan_ly_module import NguCanh
from modules.lap_bao_cao import module as mod_lbc
from modules.lap_bao_cao.dien_mau import GIA_TRI_THIEU, tong_hop_cung, xuat_docx, xuat_xlsx
from modules.lap_bao_cao.doc_nguon import doc_nhieu_nguon, doc_tep_nguon
from modules.lap_bao_cao.kho_mau import (
    GIOI_HAN_BYTE,
    LoiKhoMau,
    lay_duong_dan_mau,
    liet_ke_mau,
    quet_the_docx,
    quet_the_mau,
    quet_the_ngoai_vung,
    quet_the_xlsx,
    them_mau,
    xoa_mau,
)
from tools.quet_goi_tang import quet_repo

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_TAG_T = f"{{{_W_NS}}}t"


def _tao_docx_mau_bytes() -> bytes:
    """Tạo gói .docx tối giản có thẻ bình thường, thẻ tách run XML, bảng, header và metadata."""
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        # Thẻ bình thường
        "<w:p><w:r><w:t>BÁO CÁO KỲ: {{ ky_bao_cao }}</w:t></w:r></w:p>"
        # Thẻ bị Word tách qua 3 run XML khác nhau
        "<w:p>"
        "<w:r><w:t>Công trường: {{</w:t></w:r>"
        "<w:r><w:t>ten_cong</w:t></w:r>"
        "<w:r><w:t>_truong}}</w:t></w:r>"
        "</w:p>"
        # Bảng chứa thẻ và thẻ trùng lặp
        "<w:tbl>"
        "<w:tr>"
        "<w:tc><w:p><w:r><w:t>Khối lượng bê tông</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>{{khoi_luong_bt}} m3</w:t></w:r></w:p></w:tc>"
        "</w:tr>"
        "<w:tr>"
        "<w:tc><w:p><w:r><w:t>Hạng mục chưa có số</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>{{hang_muc_thieu}}</w:t></w:r></w:p></w:tc>"
        "</w:tr>"
        "<w:tr>"
        "<w:tc><w:p><w:r><w:t>Lặp kỳ</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>{{ky_bao_cao}}</w:t></w:r></w:p></w:tc>"
        "</w:tr>"
        "</w:tbl>"
        "<w:p><w:r><w:t>Nhật ký: {{tom_tat_nhat_ky}}</w:t></w:r></w:p>"
        "</w:body>"
        "</w:document>"
    )
    header_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:p><w:r><w:t>Tiêu đề trang - {{ten_cong_truong}} | {{ghi_chu}}</w:t></w:r></w:p>"
        "</w:hdr>"
    )
    core_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties '
        'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:creator>TacGiaNoiBo</dc:creator>"
        "<cp:lastModifiedBy>NguoiSuaNoiBo</cp:lastModifiedBy>"
        "</cp:coreProperties>"
    )
    app_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>Microsoft Word</Application>"
        "<Company>DonViMau</Company>"
        "</Properties>"
    )
    buf = io.BytesIO()
    with ZipFile(buf, "w") as goi:
        goi.writestr("word/document.xml", document_xml.encode("utf-8"))
        goi.writestr("word/header1.xml", header_xml.encode("utf-8"))
        goi.writestr("docProps/core.xml", core_xml.encode("utf-8"))
        goi.writestr("docProps/app.xml", app_xml.encode("utf-8"))
    return buf.getvalue()


def _tao_docx_nguon(duong_dan: Path) -> None:
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        "<w:p><w:r><w:t>Người lập: Kỹ sư A</w:t></w:r></w:p>"
        "<w:tbl>"
        "<w:tr>"
        "<w:tc><w:p><w:r><w:t>Tên công trường</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>Khu hạ tầng mẫu</w:t></w:r></w:p></w:tc>"
        "</w:tr>"
        "</w:tbl>"
        "</w:body>"
        "</w:document>"
    )
    with ZipFile(duong_dan, "w") as goi:
        goi.writestr("word/document.xml", document_xml.encode("utf-8"))


def _tao_xlsx_mau_bytes() -> bytes:
    """Tạo tệp .xlsx mẫu có thẻ giữ chỗ, công thức =SUM(B2:B3), comment và metadata."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "BaoCao"
    ws["A1"] = "Kỳ báo cáo: {{ky_bao_cao}}"
    ws["B1"] = "{{ten_cong_truong}}"
    ws["A2"] = "Đợt 1"
    ws["B2"] = 120
    ws["A3"] = "Đợt 2"
    ws["B3"] = 80
    ws["A4"] = "Tổng cộng"
    ws["B4"] = "=SUM(B2:B3)"
    ws["A5"] = "Ghi chú: {{ghi_chu}}"
    ws["A6"] = "Thiếu: {{truong_chua_co}}"
    ws["A1"].comment = Comment("Ghi chú riêng tư", "TacGia")

    wb.properties.creator = "TacGiaExcel"
    wb.properties.lastModifiedBy = "NguoiSuaExcel"

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _doc_toan_bo_text_docx(tep: Path, phan: str = "word/document.xml") -> str:
    with ZipFile(tep, "r") as goi:
        goc = ET.fromstring(goi.read(phan))
    return "".join(t.text or "" for t in goc.iter(_TAG_T))


class TestKhoMau(unittest.TestCase):
    def test_them_liet_ke_xoa_va_quet_the(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            thu_muc = Path(tmp) / "mau"
            docx_bytes = _tao_docx_mau_bytes()
            xlsx_bytes = _tao_xlsx_mau_bytes()

            m1 = them_mau(thu_muc, "Mẫu Word tuần", "bao_cao_tuan.docx", docx_bytes)
            m2 = them_mau(thu_muc, "Mẫu Excel tổng hợp", "tong_hop.xlsx", xlsx_bytes)

            self.assertEqual(
                m1["danh_sach_the"],
                ["ky_bao_cao", "ten_cong_truong", "khoi_luong_bt", "hang_muc_thieu", "tom_tat_nhat_ky", "ghi_chu"],
            )
            self.assertEqual(
                m2["danh_sach_the"],
                ["ky_bao_cao", "ten_cong_truong", "ghi_chu", "truong_chua_co"],
            )

            ds = liet_ke_mau(thu_muc)
            self.assertEqual(len(ds), 2)
            self.assertTrue(lay_duong_dan_mau(thu_muc, m1["ma"]).is_file())
            self.assertTrue(lay_duong_dan_mau(thu_muc, m2["ma"]).is_file())

            self.assertTrue(xoa_mau(thu_muc, m1["ma"]))
            self.assertFalse(xoa_mau(thu_muc, m1["ma"]))
            self.assertEqual(len(liet_ke_mau(thu_muc)), 1)
            with self.assertRaises(FileNotFoundError):
                lay_duong_dan_mau(thu_muc, m1["ma"])

    def test_kiem_tra_an_toan_dau_vao(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            thu_muc = Path(tmp) / "mau"
            docx_bytes = _tao_docx_mau_bytes()

            # Chống path traversal
            with self.assertRaises(LoiKhoMau):
                them_mau(thu_muc, "Xấu", "../mau.docx", docx_bytes)
            with self.assertRaises(LoiKhoMau):
                them_mau(thu_muc, "Xấu", "con\\mau.docx", docx_bytes)
            with self.assertRaises(LoiKhoMau):
                lay_duong_dan_mau(thu_muc, "../bi_mat")

            # Chặn định dạng ngoài .docx/.xlsx
            with self.assertRaises(LoiKhoMau):
                them_mau(thu_muc, "Sai đuôi", "doc.txt", b"noi dung")

            # Chặn tệp không phải ZIP hợp lệ
            with self.assertRaises(LoiKhoMau):
                them_mau(thu_muc, "Giả", "gia.docx", b"khong phai zip")

            # Chặn quá 20 MB
            with self.assertRaises(LoiKhoMau):
                them_mau(thu_muc, "Quá lớn", "lon.docx", b"0" * (GIOI_HAN_BYTE + 1))

    def test_quet_the_truc_tiep_bo_qua_cong_thuc_excel(self) -> None:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws["A1"] = "{{hop_le}}"
        ws["A2"] = '="{{trong_cong_thuc}}"'
        buf = io.BytesIO()
        wb.save(buf)
        wb.close()

        self.assertEqual(quet_the_xlsx(buf.getvalue()), ["hop_le"])
        self.assertIn("ten_cong_truong", quet_the_docx(_tao_docx_mau_bytes()))

    def test_ten_tep_dau_cham_kep_ten_reserved_va_tranh_lap_textbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            thu_muc = Path(tmp) / "mau"
            # Tên chứa '..' trong phần thân hợp lệ được phép
            m_ok = them_mau(thu_muc, "Hợp lệ", "bao..cao.docx", _tao_docx_mau_bytes())
            self.assertEqual(m_ok["ten_tep_goc"], "bao..cao.docx")

            # Tên thiết bị reserved trên Windows bị chặn
            for ten_cam in ("CON.docx", "nul.xlsx", "COM1.docx", "LPT2.xlsx"):
                with self.assertRaises(LoiKhoMau):
                    them_mau(thu_muc, "Cấm", ten_cam, _tao_docx_mau_bytes())

        # Quét .docx có textbox <w:txbxContent> bên trong <w:p> không ghép chéo và không lặp
        doc_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
            "<w:body>"
            "<w:p>"
            "<w:r><w:t>Ngoài {{the_ngoai}}</w:t></w:r>"
            "<w:r><w:drawing><wps:txbx><w:txbxContent>"
            "<w:p><w:r><w:t>Trong {{the_textbox}}</w:t></w:r></w:p>"
            "</w:txbxContent></wps:txbx></w:drawing></w:r>"
            "</w:p>"
            "</w:body></w:document>"
        )
        buf = io.BytesIO()
        with ZipFile(buf, "w") as goi:
            goi.writestr("word/document.xml", doc_xml.encode("utf-8"))
        self.assertEqual(quet_the_docx(buf.getvalue()), ["the_ngoai", "the_textbox"])

    def test_xlsx_dimension_nho_hon_thuc_te_va_dong_thoi_da_luong(self) -> None:
        # Tạo file .xlsx có <dimension ref="A1:A1"/> nhưng thẻ nằm ở dòng 5
        buf = io.BytesIO()
        with ZipFile(buf, "w") as goi:
            goi.writestr(
                "[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                "</Types>",
            )
            goi.writestr(
                "_rels/.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                "</Relationships>",
            )
            goi.writestr(
                "xl/workbook.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
                "</workbook>",
            )
            goi.writestr(
                "xl/_rels/workbook.xml.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                "</Relationships>",
            )
            goi.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<dimension ref="A1:A1"/>'
                "<sheetData>"
                '<row r="1"><c r="A1" t="inlineStr"><is><t>{{the_dong_1}}</t></is></c></row>'
                '<row r="5"><c r="C5" t="inlineStr"><is><t>{{the_dong_5}}</t></is></c></row>'
                "</sheetData></worksheet>",
            )
        self.assertEqual(quet_the_xlsx(buf.getvalue()), ["the_dong_1", "the_dong_5"])

        # Race condition đa luồng khi thêm & xóa mẫu đồng thời
        with tempfile.TemporaryDirectory() as tmp:
            thu_muc = Path(tmp) / "mau_song_song"
            docx_bytes = _tao_docx_mau_bytes()

            def _them(i: int) -> str:
                return them_mau(thu_muc, f"Mẫu {i}", f"mau_{i}.docx", docx_bytes)["ma"]

            with ThreadPoolExecutor(max_workers=6) as pool:
                ds_ma = list(pool.map(_them, range(12)))
            self.assertEqual(len(liet_ke_mau(thu_muc)), 12)

            with ThreadPoolExecutor(max_workers=6) as pool:
                ket_qua_xoa = list(pool.map(lambda ma: xoa_mau(thu_muc, ma), ds_ma[:6]))
            self.assertTrue(all(ket_qua_xoa))
            self.assertEqual(len(liet_ke_mau(thu_muc)), 6)

    def test_chan_zip_bomb_va_xml_dtd_trong_kho_mau(self) -> None:
        # 1. XML chứa <!DOCTYPE / <!ENTITY bị chặn
        buf_dtd = io.BytesIO()
        with ZipFile(buf_dtd, "w") as goi:
            goi.writestr(
                "word/document.xml",
                '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "abc">]>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>{{a}}</w:t></w:r></w:p></w:body></w:document>",
            )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(LoiKhoMau):
                them_mau(Path(tmp) / "mau", "DTD", "dtd.docx", buf_dtd.getvalue())

        # 2. ZIP bomb vượt quá 256 MiB sau giải nén dù file nén nhỏ
        buf_bomb = io.BytesIO()
        with ZipFile(buf_bomb, "w", compression=ZIP_DEFLATED) as goi:
            goi.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>{{a}}</w:t></w:r></w:p></w:body></w:document>",
            )
            goi.writestr("word/media/lon.bin", b"\x00" * (257 * 1024 * 1024))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(LoiKhoMau):
                them_mau(Path(tmp) / "mau", "Bomb", "bomb.docx", buf_bomb.getvalue())


class TestDocNguonVaDienMau(unittest.TestCase):
    def test_import_module_khong_nap_openpyxl(self) -> None:
        # openpyxl nặng ~1 s; chỉ nạp khi thật sự đọc/ghi bảng tính để app khởi động nhanh.
        kq = subprocess.run(
            [sys.executable, "-B", "-c", "import sys, modules.lap_bao_cao.module; print('openpyxl' in sys.modules)"],
            cwd=_GOC_REPO, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60,
        )
        self.assertEqual(kq.stdout.strip(), "False", kq.stderr)

    def test_xlsx_hong_bao_loi_doc_khong_nem_ngoai_le(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tep = Path(tmp) / "hong.xlsx"
            tep.write_bytes(b"khong phai zip")
            kq = doc_tep_nguon(tep)
        self.assertTrue(any("Lỗi đọc tệp hong.xlsx" in cb for cb in kq["canh_bao"]), kq["canh_bao"])

    def test_doc_nguon_da_dinh_dang_va_tong_hop_cung(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)

            # 1. Nguồn .xlsx
            tep_xlsx = goc / "so_lieu.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "TongHop"
            ws["A1"] = "Khối lượng BT"
            ws["B1"] = 250
            ws["A2"] = "Nhân lực"
            ws["B2"] = 35
            wb.save(tep_xlsx)
            wb.close()

            # 2. Nguồn .csv
            tep_csv = goc / "thong_tin.csv"
            tep_csv.write_text("Mục,Giá trị\nKỳ báo cáo,Tuần 12\nĐơn vị thi công,Đội 1\n", encoding="utf-8")

            # 3. Nguồn .md
            tep_md = goc / "bao_cao_nhap.md"
            tep_md.write_text("# Ghi nhận\n- Tiến độ: Đạt kế hoạch\n| Thời tiết | Nắng ráo |\n", encoding="utf-8")

            # 4. Nguồn .docx
            tep_docx = goc / "thong_tin.docx"
            _tao_docx_nguon(tep_docx)

            # 5. Bản ghi Sổ công trường (Zalo Sync)
            ban_ghi_so = {
                "ngay": "2026-12-03",
                "so_tin": 2,
                "so_loi_dong": 0,
                "tin": [
                    {"gio": "08:15", "nguoi": "NGUOI_A", "noi_dung": "Đổ bê tông sàn tầng 2", "nhan": "do_bt"},
                    {"gio": "14:00", "nguoi": "NGUOI_B", "noi_dung": "Nghiệm thu cốt thép dầm", "nhan": "nghiem_thu"},
                ],
            }

            nguon = doc_nhieu_nguon(
                danh_sach_tep=[tep_xlsx, tep_csv, tep_md, tep_docx],
                ban_ghi_so=ban_ghi_so,
                ghi_chu="Cần bổ sung vật tư cho tuần tới.",
            )

            self.assertEqual(nguon["canh_bao"], [])
            self.assertGreaterEqual(len(nguon["van_ban_nguon"]), 6)
            self.assertEqual(nguon["cac_cap_gia_tri"].get("Khối lượng BT"), "250")
            self.assertEqual(nguon["cac_cap_gia_tri"].get("Tên công trường"), "Khu hạ tầng mẫu")
            self.assertIn("Đổ bê tông sàn tầng 2", nguon["cac_cap_gia_tri"].get("tom_tat_nhat_ky", ""))

            # Tổng hợp cứng: điền khớp đúng nhãn, để trống thẻ thiếu.
            ds_the = [
                "ky_bao_cao",
                "ten_cong_truong",
                "khoi_luong_bt",
                "tom_tat_nhat_ky",
                "ghi_chu",
                "hang_muc_thieu",
            ]
            ket_qua = tong_hop_cung(ds_the, nguon, tham_so_ky={"ky_bao_cao": "Tuần 12 - Tháng 12"})
            theo_the = {m["the"]: m for m in ket_qua}

            self.assertEqual(theo_the["ky_bao_cao"]["gia_tri"], "Tuần 12 - Tháng 12")
            self.assertFalse(theo_the["ky_bao_cao"]["thieu"])
            self.assertEqual(theo_the["ten_cong_truong"]["gia_tri"], "Khu hạ tầng mẫu")
            self.assertEqual(theo_the["khoi_luong_bt"]["gia_tri"], "250")
            self.assertEqual(theo_the["khoi_luong_bt"]["nguon"], f"{tep_xlsx.name}, sheet TongHop, ô B1")
            self.assertIn("Nghiệm thu cốt thép dầm", theo_the["tom_tat_nhat_ky"]["gia_tri"])
            self.assertEqual(theo_the["ghi_chu"]["gia_tri"], "Cần bổ sung vật tư cho tuần tới.")

            self.assertEqual(theo_the["hang_muc_thieu"]["gia_tri"], GIA_TRI_THIEU)
            self.assertTrue(theo_the["hang_muc_thieu"]["thieu"])

            # Kiểm tra cảnh báo khi đọc tệp không tồn tại
            kq_loi = doc_tep_nguon(goc / "khong_ton_tai.xlsx")
            self.assertTrue(kq_loi["canh_bao"])

    def test_xuat_docx_thay_the_run_tach_va_xoa_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            tep_mau = goc / "mau.docx"
            tep_dich = goc / "bao_cao_ra.docx"
            tep_mau.write_bytes(_tao_docx_mau_bytes())

            bang = {
                "ky_bao_cao": "Tuần 12",
                "ten_cong_truong": "Khu hạ tầng mẫu",
                "khoi_luong_bt": "250",
                "hang_muc_thieu": GIA_TRI_THIEU,
                "tom_tat_nhat_ky": "Hoàn thành đổ sàn",
                "ghi_chu": "Không có phát sinh",
            }
            xuat_docx(tep_mau, bang, tep_dich)

            van_ban_body = _doc_toan_bo_text_docx(tep_dich, "word/document.xml")
            van_ban_hdr = _doc_toan_bo_text_docx(tep_dich, "word/header1.xml")

            self.assertIn("BÁO CÁO KỲ: Tuần 12", van_ban_body)
            self.assertIn("Công trường: Khu hạ tầng mẫu", van_ban_body)
            self.assertIn("250 m3", van_ban_body)
            self.assertIn(GIA_TRI_THIEU, van_ban_body)
            self.assertNotIn("{{", van_ban_body)

            self.assertIn("Khu hạ tầng mẫu", van_ban_hdr)
            self.assertIn("Không có phát sinh", van_ban_hdr)
            self.assertNotIn("{{", van_ban_hdr)

            # Kiểm tra metadata cá nhân đã được làm sạch
            with ZipFile(tep_dich, "r") as goi:
                core_text = goi.read("docProps/core.xml").decode("utf-8")
                app_text = goi.read("docProps/app.xml").decode("utf-8")
            self.assertNotIn("TacGiaNoiBo", core_text)
            self.assertNotIn("NguoiSuaNoiBo", core_text)
            self.assertNotIn("DonViMau", app_text)

    def test_xuat_xlsx_thay_the_giu_nguyen_cong_thuc_va_lam_sach(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            tep_mau = goc / "mau.xlsx"
            tep_dich = goc / "bao_cao_ra.xlsx"
            tep_mau.write_bytes(_tao_xlsx_mau_bytes())

            bang = {
                "ky_bao_cao": "Tuần 12",
                "ten_cong_truong": "Khu hạ tầng mẫu",
                "ghi_chu": "Đúng tiến độ",
                "truong_chua_co": GIA_TRI_THIEU,
            }
            xuat_xlsx(tep_mau, bang, tep_dich)

            wb = openpyxl.load_workbook(tep_dich, data_only=False)
            try:
                ws = wb["BaoCao"]
                self.assertEqual(ws["A1"].value, "Kỳ báo cáo: Tuần 12")
                self.assertEqual(ws["B1"].value, "Khu hạ tầng mẫu")
                self.assertEqual(ws["A5"].value, "Ghi chú: Đúng tiến độ")
                self.assertEqual(ws["A6"].value, f"Thiếu: {GIA_TRI_THIEU}")
                # BẮT BUỘC giữ nguyên công thức
                self.assertEqual(ws["B4"].value, "=SUM(B2:B3)")
                # Comment đã được xóa sạch
                self.assertEqual(ws["A1"].comment.text, "Ghi chú riêng tư")
                self.assertEqual(ws["A1"].comment.author, "TacGia")
            finally:
                wb.close()

            with ZipFile(tep_dich, "r") as goi:
                core_text = goi.read("docProps/core.xml").decode("utf-8")
            self.assertNotIn("TacGiaExcel", core_text)
            self.assertNotIn("NguoiSuaExcel", core_text)

    def test_doc_nguon_csv_error_sdt_docx_bang_nhieu_dong_va_zip_dtd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)

            # 1. CSV lỗi vượt kích thước trường tối đa -> bắt csv.Error đưa vào canh_bao, không văng exception
            tep_csv_loi = goc / "loi.csv"
            tep_csv_loi.write_text("a,b\n1," + ("x" * (140 * 1024)) + "\n", encoding="utf-8")
            kq_csv = doc_tep_nguon(tep_csv_loi)
            self.assertTrue(kq_csv["canh_bao"])

            # 2. DOCX có <w:sdt> Content Control và <w:txbxContent>
            tep_docx = goc / "sdt.docx"
            doc_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
                "<w:body>"
                "<w:sdt>"
                '<w:sdtPr><w:alias w:val="Đơn vị giám sát"/></w:sdtPr>'
                "<w:sdtContent><w:p><w:r><w:t>Tư vấn X</w:t></w:r></w:p></w:sdtContent>"
                "</w:sdt>"
                "<w:p><w:r><w:t>Kỳ báo cáo: Tuần 15</w:t></w:r>"
                "<w:r><w:drawing><wps:txbx><w:txbxContent>"
                "<w:p><w:r><w:t>Thời tiết: Mưa nhẹ</w:t></w:r></w:p>"
                "</w:txbxContent></wps:txbx></w:drawing></w:r></w:p>"
                "</w:body></w:document>"
            )
            with ZipFile(tep_docx, "w") as goi:
                goi.writestr("word/document.xml", doc_xml.encode("utf-8"))
            kq_docx = doc_tep_nguon(tep_docx)
            self.assertEqual(kq_docx["cac_cap_gia_tri"].get("Đơn vị giám sát"), "Tư vấn X")
            self.assertEqual(kq_docx["cac_cap_gia_tri"].get("Kỳ báo cáo"), "Tuần 15")
            self.assertEqual(kq_docx["cac_cap_gia_tri"].get("Thời tiết"), "Mưa nhẹ")

            # 3. XLSX có bảng > 2 dòng (dòng tiêu đề 1 ô + header 3 cột + 1 dòng dữ liệu) và dimension nhỏ
            tep_xlsx = goc / "bang_nhieu_dong.xlsx"
            with ZipFile(tep_xlsx, "w") as goi:
                goi.writestr(
                    "[Content_Types].xml",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                    '<Default Extension="xml" ContentType="application/xml"/>'
                    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                    "</Types>",
                )
                goi.writestr(
                    "_rels/.rels",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                    "</Relationships>",
                )
                goi.writestr(
                    "xl/workbook.xml",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    '<sheets><sheet name="TongHop" sheetId="1" r:id="rId1"/></sheets>'
                    "</workbook>",
                )
                goi.writestr(
                    "xl/_rels/workbook.xml.rels",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                    "</Relationships>",
                )
                goi.writestr(
                    "xl/worksheets/sheet1.xml",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                    '<dimension ref="A1:A1"/>'
                    "<sheetData>"
                    '<row r="1"><c r="A1" t="inlineStr"><is><t>BÁO CÁO TIẾN ĐỘ</t></is></c></row>'
                    '<row r="2"><c r="A2" t="inlineStr"><is><t>Tên công trường</t></is></c>'
                    '<c r="B2" t="inlineStr"><is><t>Kỳ báo cáo</t></is></c>'
                    '<c r="C2" t="inlineStr"><is><t>Nhân lực</t></is></c></row>'
                    '<row r="3"><c r="A3" t="inlineStr"><is><t>Cầu Nhật Lệ</t></is></c>'
                    '<c r="B3" t="inlineStr"><is><t>Tuần 20</t></is></c>'
                    '<c r="C3"><v>42</v></c></row>'
                    "</sheetData></worksheet>",
                )
            kq_xlsx = doc_tep_nguon(tep_xlsx)
            self.assertEqual(kq_xlsx["canh_bao"], [])
            self.assertEqual(kq_xlsx["cac_cap_gia_tri"].get("Tên công trường"), "Cầu Nhật Lệ")
            self.assertEqual(kq_xlsx["cac_cap_gia_tri"].get("Nhân lực"), "42")

            # 4. XML DTD trong doc_nguon bị chặn an toàn -> vào canh_bao
            tep_dtd = goc / "dtd_nguon.docx"
            with ZipFile(tep_dtd, "w") as goi:
                goi.writestr(
                    "word/document.xml",
                    '<?xml version="1.0"?><!DOCTYPE note><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>',
                )
            kq_dtd = doc_tep_nguon(tep_dtd)
            self.assertTrue(kq_dtd["canh_bao"])

    def test_tong_hop_chi_khop_dung_nhan(self) -> None:
        nguon = {"Khối lượng bê tông sàn": "180", "Dự án": "Cầu A", "Ngày báo cáo": "2026-12-03"}
        kq = tong_hop_cung(["khoi_luong_be_tong", "ten_cong_truong", "ngay_lap", "khoi_luong_be_tong_san"], nguon)
        self.assertEqual([m["gia_tri"] for m in kq], [GIA_TRI_THIEU, GIA_TRI_THIEU, GIA_TRI_THIEU, "180"])
        self.assertEqual([m["thieu"] for m in kq], [True, True, True, False])

    def test_tong_hop_xlsx_dung_o_gia_tri_va_de_trong_khi_xung_dot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tep = Path(tmp) / "nguon.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Số liệu"
            ws["B4"], ws["F4"] = "Khối lượng BT", 120
            ws["B5"], ws["F5"] = "Đơn vị thi công", "VNĐ"
            ws["B6"], ws["F6"] = "Hạng mục", "Giá trị"
            ws["A7"], ws["B7"], ws["F7"] = 17, "Kiến nghị", 3
            wb.create_sheet("Kiểm tra").append(["Khối lượng BT", 121])
            wb.save(tep)
            wb.close()
            kq = tong_hop_cung(["khoi_luong_bt", "don_vi_thi_cong", "hang_muc", "kien_nghi"], doc_tep_nguon(tep))
            self.assertTrue(all(m["thieu"] for m in kq))
            self.assertEqual([m["gia_tri"] for m in kq], ["", GIA_TRI_THIEU, GIA_TRI_THIEU, GIA_TRI_THIEU])
            self.assertIn("nguon.xlsx, sheet Số liệu, ô F4", kq[0]["nguon"])
            self.assertIn("nguon.xlsx, sheet Kiểm tra, ô B1", kq[0]["nguon"])

    def test_xuat_docx_bao_toan_namespace_mc_ignorable_xuong_dong_textbox_va_sach(self) -> None:
        doc_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document '
            'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" '
            'xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml" '
            'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
            'mc:Ignorable="w14 w15">'
            "<w:body>"
            "<w:p>"
            '<w:r><w:rPr><w:b/></w:rPr><w:t>{{noi_dung_nhieu_dong}}</w:t></w:r>'
            "<w:r><w:drawing><wps:txbx><w:txbxContent>"
            "<w:p><w:r><w:t>Hộp chữ: {{hop_chu}}</w:t></w:r></w:p>"
            "</w:txbxContent></wps:txbx></w:drawing></w:r>"
            "</w:p>"
            '<w:p><w:commentRangeStart w:id="0"/><w:ins w:id="1" w:author="NguoiSuaBiMat"><w:r><w:t>Đã sửa</w:t></w:r></w:ins><w:commentRangeEnd w:id="0"/><w:r><w:commentReference w:id="0"/></w:r></w:p>'
            "</w:body></w:document>"
        )
        core_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            "<dc:title>Tài liệu bí mật</dc:title>"
            "<dc:subject>Chủ đề nội bộ</dc:subject>"
            "<dc:description>Mô tả nội bộ</dc:description>"
            "<cp:keywords>du an X</cp:keywords>"
            "<cp:lastPrinted>2026-01-01T00:00:00Z</cp:lastPrinted>"
            "<dc:creator>TacGiaDocx</dc:creator>"
            "</cp:coreProperties>"
        )
        rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.microsoft.com/office/2011/relationships/people" Target="people.xml"/>'
            "</Relationships>"
        )
        ct_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'
            '<Override PartName="/word/people.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.people+xml"/>'
            "</Types>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            mau = goc / "mau_phuc_tap.docx"
            dich = goc / "ra.docx"
            with ZipFile(mau, "w") as goi:
                goi.writestr("[Content_Types].xml", ct_xml.encode("utf-8"))
                goi.writestr("word/document.xml", doc_xml.encode("utf-8"))
                goi.writestr("word/_rels/document.xml.rels", rels_xml.encode("utf-8"))
                goi.writestr("word/comments.xml", b'<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>')
                goi.writestr("word/people.xml", b'<w15:people xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml"/>')
                goi.writestr("docProps/core.xml", core_xml.encode("utf-8"))

            xuat_docx(
                mau,
                {"noi_dung_nhieu_dong": "Dòng 1\nDòng 2\nDòng 3", "hop_chu": "Giá trị hộp"},
                dich,
            )

            with ZipFile(dich, "r") as goi:
                names = set(goi.namelist())
                self.assertNotIn("word/comments.xml", names)
                self.assertNotIn("word/people.xml", names)

                doc_out = goi.read("word/document.xml").decode("utf-8")
                self.assertIn('xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"', doc_out)
                self.assertIn('xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml"', doc_out)
                self.assertIn('mc:Ignorable="w14 w15"', doc_out)
                self.assertNotIn("ns0:", doc_out)
                self.assertNotIn("NguoiSuaBiMat", doc_out)
                self.assertNotIn("commentRangeStart", doc_out)
                self.assertIn("Giá trị hộp", doc_out)

                root = ET.fromstring(doc_out)
                br_tags = [e for e in root.iter() if e.tag.endswith("}br")]
                self.assertEqual(len(br_tags), 2)
                texts = [t.text or "" for t in root.iter(_TAG_T)]
                self.assertIn("Dòng 1", texts)
                self.assertIn("Dòng 2", texts)
                self.assertIn("Dòng 3", texts)

                core_out = goi.read("docProps/core.xml").decode("utf-8")
                for bi_mat in ("Tài liệu bí mật", "Chủ đề nội bộ", "Mô tả nội bộ", "du an X", "2026-01-01", "TacGiaDocx"):
                    self.assertNotIn(bi_mat, core_out)

                rels_out = goi.read("word/_rels/document.xml.rels").decode("utf-8")
                self.assertNotIn("comments.xml", rels_out)
                self.assertNotIn("people.xml", rels_out)

                ct_out = goi.read("[Content_Types].xml").decode("utf-8")
                self.assertNotIn("comments.xml", ct_out)
                self.assertNotIn("people.xml", ct_out)

    def test_xuat_xlsx_khong_dung_openpyxl_giu_bieu_do_va_luon_xoa_metadata(self) -> None:
        chart_bytes = b'<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:chart><c:title/></c:chart></c:chartSpace>'
        drawing_bytes = b'<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"/>'

        def _tao_goi_xlsx(tep: Path, *, co_lien_ket_ngoai: bool) -> None:
            ct = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
                '<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>'
                '<Override PartName="/xl/charts/chart1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>'
                '<Override PartName="/xl/comments1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.comments+xml"/>'
                '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                "</Types>"
            )
            wb_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="BaoCao" sheetId="1" r:id="rId1"/></sheets>'
                "</workbook>"
            )
            wb_rels = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
                + (
                    '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/externalLink" Target="externalLinks/externalLink1.xml"/>'
                    if co_lien_ket_ngoai
                    else ""
                )
                + "</Relationships>"
            )
            sst = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="2" uniqueCount="2">'
                "<si><r><t>{{ten_</t></r><r><t>du_an}}</t></r></si>"
                "<si><t>={{khong_thay_chuoi_bang}}</t></si>"
                "</sst>"
            )
            formula = "[NguonNgoai.xlsx]Sheet1!A1" if co_lien_ket_ngoai else "SUM(B2:B3)"
            sheet1 = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                "<sheetData>"
                '<row r="1">'
                '<c r="A1" t="s"><v>0</v></c>'
                '<c r="B1" t="inlineStr"><is><t>Ghi chú: {{ghi_chu}}</t></is></c>'
                "</row>"
                f'<row r="4"><c r="B4"><f>{formula}</f><v>0</v></c></row>'
                "</sheetData>"
                '<drawing r:id="rIdDrawing"/>'
                "</worksheet>"
            )
            sheet1_rels = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rIdDrawing" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" Target="../drawings/drawing1.xml"/>'
                '<Relationship Id="rIdComment" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="../comments1.xml"/>'
                "</Relationships>"
            )
            with ZipFile(tep, "w") as goi:
                goi.writestr("[Content_Types].xml", ct)
                goi.writestr(
                    "_rels/.rels",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                    "</Relationships>",
                )
                goi.writestr("xl/workbook.xml", wb_xml)
                goi.writestr("xl/_rels/workbook.xml.rels", wb_rels)
                goi.writestr("xl/sharedStrings.xml", sst)
                goi.writestr("xl/worksheets/sheet1.xml", sheet1)
                goi.writestr("xl/worksheets/_rels/sheet1.xml.rels", sheet1_rels)
                goi.writestr("xl/drawings/drawing1.xml", drawing_bytes)
                goi.writestr("xl/charts/chart1.xml", chart_bytes)
                goi.writestr("xl/comments1.xml", b'<comments xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><authors><author>TacGiaRieng</author></authors></comments>')
                goi.writestr(
                    "docProps/core.xml",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                    'xmlns:dc="http://purl.org/dc/elements/1.1/">'
                    "<dc:creator>TacGiaBiMat</dc:creator>"
                    "</cp:coreProperties>",
                )
                if co_lien_ket_ngoai:
                    goi.writestr(
                        "xl/externalLinks/externalLink1.xml",
                        b'<externalLink xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>',
                    )

        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            mau_thuong = goc / "mau_chart.xlsx"
            ra_thuong = goc / "ra_chart.xlsx"
            _tao_goi_xlsx(mau_thuong, co_lien_ket_ngoai=False)

            with patch.object(openpyxl, "load_workbook", side_effect=AssertionError("Không được gọi openpyxl khi xuất .xlsx")):
                xuat_xlsx(mau_thuong, {"ten_du_an": "Cầu Mỹ Thuận", "ghi_chu": "Hoàn thành"}, ra_thuong)

            with ZipFile(ra_thuong, "r") as goi:
                self.assertEqual(goi.read("xl/drawings/drawing1.xml"), drawing_bytes)
                self.assertEqual(goi.read("xl/charts/chart1.xml"), chart_bytes)
                self.assertIn(b"TacGiaRieng", goi.read("xl/comments1.xml"))
                self.assertNotIn("TacGiaBiMat", goi.read("docProps/core.xml").decode("utf-8"))
                sst_text = goi.read("xl/sharedStrings.xml").decode("utf-8")
                self.assertIn("Cầu Mỹ Thuận", sst_text)
                self.assertIn("{{khong_thay_chuoi_bang}}", sst_text)
                sheet_text = goi.read("xl/worksheets/sheet1.xml").decode("utf-8")
                self.assertIn("Ghi chú: Hoàn thành", sheet_text)
                self.assertIn("<f>SUM(B2:B3)</f>", sheet_text)

            # Trường hợp có liên kết ngoài: giữ ghi chú và vẫn làm sạch metadata
            mau_lk = goc / "mau_lk.xlsx"
            ra_lk = goc / "ra_lk.xlsx"
            _tao_goi_xlsx(mau_lk, co_lien_ket_ngoai=True)
            xuat_xlsx(mau_lk, {"ten_du_an": "Dự án LK", "ghi_chu": "OK"}, ra_lk)
            with ZipFile(ra_lk, "r") as goi:
                self.assertIn(b"TacGiaRieng", goi.read("xl/comments1.xml"))
                self.assertNotIn("TacGiaBiMat", goi.read("docProps/core.xml").decode("utf-8"))
                self.assertIn("Dự án LK", goi.read("xl/sharedStrings.xml").decode("utf-8"))

            # Chặn XML DTD khi xuất
            mau_dtd = goc / "mau_dtd.docx"
            with ZipFile(mau_dtd, "w") as goi:
                goi.writestr("word/document.xml", b"<!DOCTYPE foo><root/>")
            with self.assertRaises(ValueError):
                xuat_docx(mau_dtd, {}, goc / "khong_ra.docx")

    def test_doc_nguon_so_lon_bang_stt_dvt_csv_cham_phay_loi_excel_va_bang_md_nhieu_cot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)

            # 1. Excel có số lớn dạng float, lỗi công thức #DIV/0! / #N/A, và bảng STT|Hạng mục|ĐVT|Khối lượng
            tep_xlsx = goc / "nguon_nang_cao.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "SoLieu"
            ws.append(["Giá trị lũy kế", 12_500_000.5])
            ws.append(["Tỷ lệ lỗi", "#DIV/0!"])
            ws.append(["Chi phí lỗi", "#N/A"])
            ws.append(["STT", "Hạng mục", "ĐVT", "Khối lượng"])
            ws.append([1, "Bê tông móng M250", "m3", 325.5])
            wb.save(tep_xlsx)
            wb.close()

            kq_xlsx = doc_tep_nguon(tep_xlsx)
            cap_x = kq_xlsx["cac_cap_gia_tri"]
            self.assertEqual(cap_x.get("Giá trị lũy kế"), "1250" + "0000.5")
            self.assertEqual(cap_x.get("Bê tông móng M250"), "325.5")
            self.assertNotIn("Tỷ lệ lỗi", cap_x)
            self.assertNotIn("Chi phí lỗi", cap_x)

            # 2. CSV dấu chấm phẩy (;) + UTF-8 BOM + dấu phẩy nằm trong ngoặc kép ngay dòng tiêu đề
            tep_csv = goc / "cham_phay.csv"
            tep_csv.write_text(
                '"Hạng mục, mô tả";"Giá trị"\n'
                '"Tên dự án";"Cầu Thủ Thiêm 4, TP.HCM"\n'
                '"Ghi nhận";"Đổ bê tông, đầm kỹ"\n',
                encoding="utf-8-sig",
            )
            kq_csv = doc_tep_nguon(tep_csv)
            self.assertEqual(kq_csv["cac_cap_gia_tri"].get("Tên dự án"), "Cầu Thủ Thiêm 4, TP.HCM")
            self.assertEqual(kq_csv["cac_cap_gia_tri"].get("Ghi nhận"), "Đổ bê tông, đầm kỹ")

            # 3. Markdown bảng 5 cột (STT | Hạng mục | ĐVT | Kế hoạch | Thực hiện)
            tep_md = goc / "bang_5_cot.md"
            tep_md.write_text(
                "| STT | Hạng mục | ĐVT | Kế hoạch | Thực hiện |\n"
                "|---:|---|---|---:|---:|\n"
                "| 1 | Đào đất móng | m3 | 500 | 485 |\n"
                "| 2 | Thép dầm sàn | tấn | 25 | 26.4 |\n",
                encoding="utf-8",
            )
            kq_md = doc_tep_nguon(tep_md)
            self.assertEqual(kq_md["cac_cap_gia_tri"].get("Đào đất móng"), "485")
            self.assertEqual(kq_md["cac_cap_gia_tri"].get("Thép dầm sàn"), "26.4")

    def test_xuat_xlsx_ep_kieu_so_giu_style_va_xoa_dc_title(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            mau = goc / "mau_so.xlsx"
            dich = goc / "ra_so.xlsx"

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "TinhTong"
            ws["B2"] = "{{kl_1}}"
            ws["B2"].number_format = "#,##0.00"
            ws["B3"] = "{{kl_2}}"
            ws["B4"] = "=SUM(B2:B3)"
            ws["B5"] = "{{ma_so_0_dau}}"
            wb.properties.creator = "TacGiaBiMat"
            wb.properties.title = "TieuDeNoiBoBiMat"
            wb.save(mau)
            wb.close()

            xuat_xlsx(mau, {"kl_1": "1250.5", "kl_2": "749.5", "ma_so_0_dau": "00125"}, dich)

            wb_out = openpyxl.load_workbook(dich, data_only=False)
            try:
                ws_out = wb_out["TinhTong"]
                self.assertIsInstance(ws_out["B2"].value, (int, float))
                self.assertAlmostEqual(float(ws_out["B2"].value), 1250.5)
                self.assertEqual(ws_out["B2"].number_format, "#,##0.00")
                self.assertAlmostEqual(float(ws_out["B3"].value), 749.5)
                self.assertEqual(ws_out["B4"].value, "=SUM(B2:B3)")
                self.assertEqual(ws_out["B5"].value, "00125")
            finally:
                wb_out.close()

            with ZipFile(dich, "r") as goi:
                core_txt = goi.read("docProps/core.xml").decode("utf-8")
            self.assertNotIn("TacGiaBiMat", core_txt)
            self.assertNotIn("TieuDeNoiBoBiMat", core_txt)


class TestWebLapBaoCao(unittest.TestCase):
    @unittest.skipUnless(which("node"), "Cần Node để kiểm thử JavaScript.")
    def test_nut_xuat_goi_api_va_tai_dung_duoi(self) -> None:
        js = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const elements = new Map();
const createElement = () => ({
  dataset: {}, appendChild() {}, setAttribute() {},
  addEventListener(event, callback) { this[event] = callback; },
});
const getElementById = id => {
  if (!elements.has(id)) elements.set(id, createElement());
  return elements.get(id);
};
let request;
let file;
const context = vm.createContext({
  document: { createElement, getElementById, querySelectorAll: () => [], addEventListener() {} },
  window: { parent: {}, addEventListener() {} },
  location: { search: '', hash: '' },
  URLSearchParams,
  AbortSignal,
  fetch: async (url, options) => {
    request = { url, body: JSON.parse(options.body) };
    return { ok: true, json: async () => ({ noi_dung_b64: 'YQ==' }) };
  },
  save: (...args) => { file = args; },
});
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
vm.runInContext('taiBase64VeMay = save', context);

async function test() {
  for (const [extension, button, other, label] of [
    ['docm', 'docx', 'xlsx', 'Word'],
    ['xlsm', 'xlsx', 'docx', 'Excel'],
    ['docx', 'docx', 'xlsx', 'Word'],
    ['xlsx', 'xlsx', 'docx', 'Excel'],
  ]) {
    request = file = undefined;
    context.extension = extension;
    vm.runInContext(`
      dsMau = [{ id: 'mau', loai: extension }];
      maMauDangChon = 'mau';
      ketQuaTongHop = { muc: [{ the: 'ky_bao_cao', gia_tri: 'Tháng 12' }] };
      capNhatNutXuat();
    `, context);
    const active = getElementById('lbc-export-' + button);
    assert.equal(active.disabled, false);
    assert.equal(active.textContent, `Xuất ${label} (.${extension})`);
    const inactive = getElementById('lbc-export-' + other);
    assert.equal(inactive.disabled, true);
    await inactive.click();
    assert.equal(request, undefined);
    await active.click();
    assert.deepEqual(request, {
      url: '/api/module/lap_bao_cao/xuat',
      body: { ma_mau: 'mau', bang_gia_tri: { ky_bao_cao: 'Tháng 12' }, dinh_dang: extension },
    });
    assert.deepEqual(file, ['YQ==', 'bao_cao.' + extension, undefined]);
    assert.equal(active.disabled, false);
  }
  request = file = undefined;
  vm.runInContext(`
    dsMau = [{ id: 'mau', loai: 'xlsx', so_the: 0, canh_bao: 'Gõ {{ten_cong_truong}} rồi tải lại.' }];
    veDanhSachMau();
  `, context);
  const warning = getElementById('lbc-tpl-warn');
  assert.equal(warning.hidden, false);
  assert.match(warning.textContent, /\{\{ten_cong_truong\}\}/);
  for (const id of ['lbc-synth-btn', 'lbc-web-ai-btn', 'lbc-export-xlsx', 'lbc-export-docx']) {
    assert.equal(getElementById(id).disabled, true);
  }
  await getElementById('lbc-export-xlsx').click();
  assert.equal(request, undefined);
  assert.equal(file, undefined);
}
test().catch(error => { console.error(error); process.exitCode = 1; });
"""
        tep_js = _GOC_REPO / "modules" / "lap_bao_cao" / "web" / "lap_bao_cao.js"
        kq = subprocess.run(
            [which("node"), "-e", js, str(tep_js)], capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(kq.returncode, 0, kq.stderr)


class TestApiLapBaoCao(unittest.TestCase):
    def test_mau_khong_the_canh_bao_khi_tai_va_chan_tong_hop_xuat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctx = NguCanh(phien=Path(tmp) / "phien" / "module" / "lap_bao_cao", cau_hinh={}, trang_thai={})
            buf = io.BytesIO()
            wb = openpyxl.Workbook()
            wb.active["A1"] = "Báo cáo chưa đặt thẻ"
            wb.active["B1"] = '="{{chi_la_cong_thuc}}"'
            wb.save(buf)
            wb.close()
            st, kq = mod_lbc.xu_ly(ctx, "POST", "/mau", {
                "ten_tep": "mathe.xlsx", "noi_dung_b64": base64.b64encode(buf.getvalue()).decode("ascii"),
            })
            self.assertEqual(st, 200)
            mau = kq["mau"]
            self.assertEqual(mau["so_the"], 0)
            self.assertIn("app sẽ không điền gì", mau["canh_bao"])
            self.assertIn("{{ten_cong_truong}}", mau["canh_bao"])
            for duong_dan in ("/tong-hop", "/ai-tay/soan-goi", "/xuat"):
                with self.subTest(duong_dan=duong_dan):
                    st, kq = mod_lbc.xu_ly(ctx, "POST", duong_dan, {"ma_mau": mau["ma"]})
                    self.assertEqual((st, kq), (400, {"loi": mau["canh_bao"]}))

    def test_tep_mau_0_byte_bao_rong_va_chua_phan_khong_thanh_ten_cong_truong(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctx = NguCanh(phien=Path(tmp) / "phien" / "module" / "lap_bao_cao", cau_hinh={}, trang_thai={})
            st, kq = mod_lbc.xu_ly(ctx, "POST", "/mau", {"ten_tep": "rong.docx", "noi_dung_b64": ""})
            self.assertEqual((st, kq), (400, {"loi": "Tệp mẫu rỗng."}))
            buf = io.BytesIO()
            wb = openpyxl.Workbook()
            wb.active["A1"] = "{{ten_cong_truong}}"
            wb.save(buf)
            wb.close()
            _, kq = mod_lbc.xu_ly(ctx, "POST", "/mau", {
                "ten_tep": "m.xlsx", "noi_dung_b64": base64.b64encode(buf.getvalue()).decode("ascii"),
            })
            st, kq = mod_lbc.xu_ly(ctx, "POST", "/tong-hop", {
                "ma_mau": kq["mau"]["ma"], "ghi_chu": "x", "kem_zalo": True, "ma_cong_truong": "chua_phan",
            })
            self.assertEqual(st, 200)
            self.assertEqual(kq["muc"][0]["gia_tri"], GIA_TRI_THIEU)

    def _http_json(self, cong: int, ma_phien: str, duong_dan: str, payload: dict | None = None) -> tuple[int, dict]:
        url = f"http://127.0.0.1:{cong}/api/module/lap_bao_cao{duong_dan}"
        headers = {"X-Bo-Token": ma_phien}
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_http_mau_nguon_zalo_tong_hop_va_xuat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            cau_hinh_tep = goc / "cau_hinh.json"
            phien_dir = goc / "phien"
            zalo_dir = goc / "zalo_logs"
            zalo_dir.mkdir(parents=True)

            ngay_tep = "2026" + "12" + "03"
            # Báo cáo Zalo Sync định dạng thật có 2 ngày, 2 nhóm
            (zalo_dir / f"DAILY_REPORT_{ngay_tep}.md").write_text(
                "#### 📌 [nhom_cau_a] Nhóm Cầu A\n"
                "- `08:15 02/12/2026` **Tran Van Bi Mat**: Đổ bê tông trụ T1\n"
                "- `09:30 03/12/2026` **Tran Van Bi Mat**: Nghiệm thu cốt thép dầm D2\n"
                "#### 📌 [nhom_cau_b] Nhóm Cầu B\n"
                "- `10:00 03/12/2026` **Le Van B**: Nhập thép D16\n",
                encoding="utf-8",
            )

            # Tin ghi tay
            ghi_tay_dir = phien_dir / "du_lieu_nhat_ky" / "ghi_tay"
            ghi_tay_dir.mkdir(parents=True)
            (ghi_tay_dir / f"ghi_tay_{ngay_tep}.json").write_text(
                json.dumps(
                    {
                        "ngay": "2026-12-03",
                        "muc": [
                            {
                                "id": "gt_1",
                                "ngay": "2026-12-03",
                                "gio": "15:00",
                                "cong_truong": "ct_a",
                                "nhom_viec": "an_toan",
                                "noi_dung": "Kiểm tra giàn giáo an toàn",
                                "da_xoa": False,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            cau_hinh_tep.write_text(
                json.dumps(
                    {
                        "nhat_ky_zalo": str(zalo_dir),
                        "cong_truong": [
                            {"id": "ct_a", "ten": "Công trường Cầu A", "bat": True},
                            {"id": "ct_b", "ten": "Công trường Cầu B", "bat": True},
                        ],
                        "nhom_cong_truong": {
                            "nhom_cau_a": "ct_a",
                            "nhom_cau_b": "ct_b",
                        },
                        "ai_agent": {
                            "codex": {"bat": True, "model": "gpt-5", "thoi_han_bang": 60, "thoi_han_ban_ve": 120},
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            srv = tao_may_chu(cong=0, cau_hinh=cau_hinh_tep, phien=phien_dir)
            luong = threading.Thread(target=srv.serve_forever, daemon=True)
            luong.start()
            try:
                cong = srv.server_port
                ma_phien = srv.ung_dung.token

                # 1. GET /mau ban đầu rỗng
                st, kq = self._http_json(cong, ma_phien, "/mau")
                self.assertEqual(st, 200)
                self.assertEqual(kq["mau"], [])

                # 2. POST /mau tải mẫu .docx
                mau_b64 = base64.b64encode(_tao_docx_mau_bytes()).decode("ascii")
                st, kq = self._http_json(
                    cong,
                    ma_phien,
                    "/mau",
                    {"ten": "Báo cáo ngày", "ten_tep": "mau_ngay.docx", "noi_dung_b64": mau_b64},
                )
                self.assertEqual(st, 200)
                ma_mau = kq["mau"]["ma"]

                # 3. GET /nguon-zalo phải trả số tin thực tế (ct_a = 2 Zalo + 1 ghi tay = 3, ct_b = 1)
                st, kq = self._http_json(cong, ma_phien, "/nguon-zalo")
                self.assertEqual(st, 200)
                so_tin_ct = {c["id"]: c["so_tin"] for c in kq["cong_truong"]}
                self.assertEqual(so_tin_ct.get("ct_a"), 3)
                self.assertEqual(so_tin_ct.get("ct_b"), 1)

                # 4. POST /tong-hop kèm Zalo Sync lọc công trường ct_a và ngày 2026-12-03
                st, kq = self._http_json(
                    cong,
                    ma_phien,
                    "/tong-hop",
                    {
                        "ma_mau": ma_mau,
                        "tep_nguon": [
                            {
                                "ten": "nguon.md",
                                "noi_dung_b64": base64.b64encode("Khối lượng BT: 120".encode("utf-8")).decode("ascii"),
                            }
                        ],
                        "kem_zalo": True,
                        "ma_cong_truong": "ct_a",
                        "tu_ngay": "2026-12-03",
                        "den_ngay": "2026-12-03",
                        "ghi_chu": "Đạt tiến độ",
                        "che_do": "cung",
                    },
                )
                self.assertEqual(st, 200)
                theo_the = {m["the"]: m for m in kq["muc"]}
                self.assertEqual(theo_the["ten_cong_truong"]["gia_tri"], "Công trường Cầu A")
                self.assertEqual(theo_the["khoi_luong_bt"]["gia_tri"], "120")
                self.assertEqual(theo_the["khoi_luong_bt"]["nguon"], "nguon.md, dòng 1")
                nhat_ky_txt = theo_the["tom_tat_nhat_ky"]["gia_tri"]
                self.assertIn("Nghiệm thu cốt thép dầm D2", nhat_ky_txt)
                self.assertIn("Kiểm tra giàn giáo an toàn", nhat_ky_txt)
                # Không chứa tin ngày 2026-12-02 hoặc công trường B, và đã ẩn danh người gửi
                self.assertNotIn("Đổ bê tông trụ T1", nhat_ky_txt)
                self.assertNotIn("Nhập thép D16", nhat_ky_txt)
                self.assertNotIn("Tran Van Bi Mat", nhat_ky_txt)

                # 5. POST /xuat trả file .docx hợp lệ
                bang_gia_tri = {m["the"]: m["gia_tri"] for m in kq["muc"]}
                st, kq_xuat = self._http_json(
                    cong,
                    ma_phien,
                    "/xuat",
                    {"ma_mau": ma_mau, "bang_gia_tri": bang_gia_tri, "dinh_dang": "docx"},
                )
                self.assertEqual(st, 200)
                docx_ra = base64.b64decode(kq_xuat["noi_dung_b64"])
                with ZipFile(io.BytesIO(docx_ra)) as goi:
                    self.assertIn("Công trường Cầu A", goi.read("word/document.xml").decode("utf-8"))

                # 6. POST /mau/xoa
                st, kq_xoa = self._http_json(cong, ma_phien, "/mau/xoa", {"id": ma_mau})
                self.assertEqual(st, 200)
                self.assertTrue(kq_xoa["ok"])
            finally:
                srv.shutdown()
                srv.server_close()

    def test_xuat_mau_macro_giu_duoi_va_dien_du_lieu(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctx = NguCanh(phien=Path(tmp) / "phien" / "module" / "lap_bao_cao", cau_hinh={}, trang_thai={})
            for loai, tao_mau, phan in (
                ("docm", _tao_docx_mau_bytes, "word/document.xml"),
                ("xlsm", _tao_xlsx_mau_bytes, "xl/worksheets/sheet1.xml"),
            ):
                with self.subTest(loai=loai):
                    st, kq = mod_lbc.xu_ly(ctx, "POST", "/mau", {
                        "ten_tep": f"mau.{loai}", "noi_dung_b64": base64.b64encode(tao_mau()).decode("ascii"),
                    })
                    self.assertEqual(st, 200, kq)
                    st, kq = mod_lbc.xu_ly(ctx, "POST", "/xuat", {
                        "ma_mau": kq["mau"]["ma"], "dinh_dang": loai, "bang_gia_tri": {"ky_bao_cao": "THANG_12"},
                    })
                    self.assertEqual(st, 200, kq)
                    self.assertEqual(kq["ten_tep"], f"mau_ket_qua.{loai}")
                    with ZipFile(io.BytesIO(base64.b64decode(kq["noi_dung_b64"]))) as goi:
                        self.assertIn(b"THANG_12", goi.read(phan))

    def test_che_do_ai_dung_ai_agent_nhan_ca_agent_va_ma_ai_va_tu_choi_kieu_la(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            phien = goc / "phien" / "module-abc" / "lap_bao_cao"
            phien.mkdir(parents=True)
            ctx = NguCanh(
                phien=phien,
                cau_hinh={
                    "ai_agent": {
                        "codex": {"bat": True, "model": "gpt-5", "thoi_han_bang": 45, "thoi_han_ban_ve": 120},
                    }
                },
                trang_thai={},
            )
            mau_b64 = base64.b64encode(_tao_docx_mau_bytes()).decode("ascii")
            st, kq_mau = mod_lbc.xu_ly(ctx, "POST", "/mau", {"ten": "Mẫu AI", "ten_tep": "ai.docx", "noi_dung_b64": mau_b64})
            self.assertEqual(st, 200)
            ma_mau = kq_mau["mau"]["ma"]

            lenh_da_goi: list[list[str]] = []
            prompt_da_nhan: list[str] = []

            def _fake_chay_lenh(lenh, stdin, thu_muc, thoi_han, dung=None):
                lenh_da_goi.append(list(lenh))
                if stdin is not None and hasattr(stdin, "read"):
                    prompt_da_nhan.append(stdin.read().decode("utf-8"))
                # Trả về các kiểu không hợp lệ (null/bool/dict/list) xen kẽ chuỗi hợp lệ
                return json.dumps(
                    {
                        "ky_bao_cao": "Quý 4/2026",
                        "ten_cong_truong": None,
                        "khoi_luong_bt": True,
                        "hang_muc_thieu": {"sai": 1},
                        "tom_tat_nhat_ky": ["khong_hop_le"],
                    }
                ).encode("utf-8")

            with (
                patch.object(mod_lbc.ai_agent, "kiem_cai_dat", return_value=True),
                patch.object(mod_lbc.ai_agent, "chay_lenh", side_effect=_fake_chay_lenh),
            ):
                # Hỗ trợ cả payload["agent"] và payload["ma_ai"]
                for khoa_agent in ("agent", "ma_ai"):
                    st, kq = mod_lbc.xu_ly(
                        ctx,
                        "POST",
                        "/tong-hop",
                        {
                            "ma_mau": ma_mau,
                            "tep_nguon": [
                                {
                                    "ten": "ng.txt",
                                    "noi_dung_b64": base64.b64encode("noi dung co & calc.exe".encode("utf-8")).decode("ascii"),
                                }
                            ],
                            "che_do": "ai",
                            khoa_agent: "codex",
                        },
                    )
                    self.assertEqual(st, 200)
                    theo_the = {m["the"]: m for m in kq["muc"]}
                    self.assertEqual(theo_the["ky_bao_cao"]["gia_tri"], "Quý 4/2026")
                    self.assertEqual(theo_the["ky_bao_cao"]["nguon"], "AI (codex)")
                    # Tuyệt đối không nhận 'None', 'True', dict, list
                    for ten_the in ("ten_cong_truong", "khoi_luong_bt", "hang_muc_thieu", "tom_tat_nhat_ky"):
                        self.assertEqual(theo_the[ten_the]["gia_tri"], GIA_TRI_THIEU)

            # Văn bản nguồn không bao giờ lọt vào tham số CLI, mà đi qua PROMPT.md/stdin
            self.assertEqual(len(lenh_da_goi), 2)
            for cmd in lenh_da_goi:
                self.assertNotIn("calc.exe", " ".join(cmd))
            self.assertTrue(all("noi dung co & calc.exe" in p for p in prompt_da_nhan))

    def test_loi_500_khong_lo_raw_exception_va_thu_muc_tam_trong_phien(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            phien = goc / "phien" / "module-abc" / "lap_bao_cao"
            phien.mkdir(parents=True)
            ctx = NguCanh(phien=phien, cau_hinh={}, trang_thai={})
            mau_b64 = base64.b64encode(_tao_docx_mau_bytes()).decode("ascii")
            _, kq_mau = mod_lbc.xu_ly(ctx, "POST", "/mau", {"ten": "Mẫu", "ten_tep": "m.docx", "noi_dung_b64": mau_b64})
            ma_mau = kq_mau["mau"]["ma"]

            # Kiểm tra thư mục tạm nằm trong ctx.phien khi gọi doc_nhieu_nguon
            tmp_dirs_seen: list[Path] = []
            doc_goc = mod_lbc.doc_nhieu_nguon

            def _spy_doc_nguon(*, danh_sach_tep=None, **kw):
                for p in danh_sach_tep or ():
                    tmp_dirs_seen.append(Path(p))
                return doc_goc(danh_sach_tep=danh_sach_tep, **kw)

            with patch.object(mod_lbc, "doc_nhieu_nguon", side_effect=_spy_doc_nguon):
                st, _ = mod_lbc.xu_ly(
                    ctx,
                    "POST",
                    "/tong-hop",
                    {
                        "ma_mau": ma_mau,
                        "tep_nguon": [{"ten": "a.txt", "noi_dung_b64": base64.b64encode(b"ghi_chu: OK").decode("ascii")}],
                    },
                )
            self.assertEqual(st, 200)
            self.assertTrue(tmp_dirs_seen)
            self.assertTrue(all(p.resolve().is_relative_to(phien.resolve()) for p in tmp_dirs_seen))

            # Kiểm tra HTTP 500 không trả raw exception message
            with (
                self.assertLogs(mod_lbc.LOG, level="ERROR"),
                patch.object(mod_lbc, "liet_ke_mau", side_effect=RuntimeError("BI_MAT_LOI_NOI_BO_XYZ")),
            ):
                st, kq_500 = mod_lbc.xu_ly(ctx, "GET", "/mau", {})
            self.assertEqual(st, 500)
            self.assertNotIn("BI_MAT_LOI_NOI_BO_XYZ", kq_500["loi"])

    def test_ai_tay_soan_goi_va_nhan_tra_loi_cung_bo_kiem_voi_ai_tu_dong(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            phien = goc / "phien" / "module-abc" / "lap_bao_cao"
            phien.mkdir(parents=True)
            ctx = NguCanh(
                phien=phien,
                cau_hinh={
                    "ai_agent": {
                        "codex": {"bat": True, "model": "gpt-5", "thoi_han_bang": 45, "thoi_han_ban_ve": 120},
                    }
                },
                trang_thai={},
            )
            mau_b64 = base64.b64encode(_tao_docx_mau_bytes()).decode("ascii")
            st, kq_mau = mod_lbc.xu_ly(ctx, "POST", "/mau", {"ten": "Mẫu AI web", "ten_tep": "ai.docx", "noi_dung_b64": mau_b64})
            self.assertEqual(st, 200)
            ma_mau = kq_mau["mau"]["ma"]

            payload_nguon = {
                "ma_mau": ma_mau,
                "tep_nguon": [
                    {
                        "ten": "ng.txt",
                        "noi_dung_b64": base64.b64encode("Du lieu ky bao cao Q4".encode("utf-8")).decode("ascii"),
                    }
                ],
                "ghi_chu": "Ghi chu test",
            }
            st, goi = mod_lbc.xu_ly(ctx, "POST", "/ai-tay/soan-goi", payload_nguon)
            self.assertEqual(st, 200)
            ma_phien = goi["ma_phien"]
            self.assertTrue(ma_phien)
            self.assertIn(ma_phien, goi["cau_lenh"])
            self.assertIn("Du lieu ky bao cao Q4", goi["cau_lenh"])
            # Câu lệnh qua web yêu cầu khung ```json thì không được đồng thời cấm Markdown
            self.assertIn("```json", goi["cau_lenh"])
            self.assertNotIn("không Markdown", goi["cau_lenh"])

            du_lieu_gia = {
                "ky_bao_cao": "Quý 4/2026",
                "ten_cong_truong": None,
                "khoi_luong_bt": True,
                "hang_muc_thieu": {"sai": 1},
                "tom_tat_nhat_ky": ["khong_hop_le"],
            }

            # 1. Khớp mã phiên (kèm lời dẫn + ```json) -> cho cùng kết quả kiểm với đường AI tự động
            tra_loi_khop = (
                "Dưới đây là kết quả:\n```json\n"
                + json.dumps({"ma_phien": ma_phien, **du_lieu_gia}, ensure_ascii=False)
                + "\n```\nĐã xong."
            )
            st, kq_web = mod_lbc.xu_ly(
                ctx,
                "POST",
                "/ai-tay/nhan-tra-loi",
                {"ma_phien": ma_phien, "tra_loi": tra_loi_khop, "xac_nhan_khong_ma": False},
            )
            self.assertEqual(st, 200)
            self.assertTrue(kq_web["hop_le"])
            self.assertEqual(kq_web["trang_thai"], "khop")

            with (
                patch.object(mod_lbc.ai_agent, "kiem_cai_dat", return_value=True),
                patch.object(
                    mod_lbc.ai_agent,
                    "chay_lenh",
                    return_value=json.dumps(du_lieu_gia, ensure_ascii=False).encode("utf-8"),
                ),
            ):
                st_auto, kq_auto = mod_lbc.xu_ly(
                    ctx,
                    "POST",
                    "/tong-hop",
                    {**payload_nguon, "che_do": "ai", "agent": "codex"},
                )
            self.assertEqual(st_auto, 200)
            self.assertEqual(
                [(m["the"], m["gia_tri"], m["thieu"]) for m in kq_web["muc"]],
                [(m["the"], m["gia_tri"], m["thieu"]) for m in kq_auto["muc"]],
            )
            theo_the = {m["the"]: m for m in kq_web["muc"]}
            self.assertEqual(theo_the["ky_bao_cao"]["nguon"], "AI (web)")

            # 2. Mã phiên khác -> CHẶN HẲN kể cả khi xac_nhan_khong_ma=True
            tra_loi_khac = json.dumps({"ma_phien": "PHIENKHAC", "ky_bao_cao": "Sai"}, ensure_ascii=False)
            for xac_nhan in (False, True):
                st, kq_khac = mod_lbc.xu_ly(
                    ctx,
                    "POST",
                    "/ai-tay/nhan-tra-loi",
                    {"ma_phien": ma_phien, "tra_loi": tra_loi_khac, "xac_nhan_khong_ma": xac_nhan},
                )
                self.assertEqual(st, 200)
                self.assertFalse(kq_khac["hop_le"])
                self.assertEqual(kq_khac["trang_thai"], "phien_khac")
                self.assertFalse(kq_khac["can_xac_nhan"])
                self.assertNotIn("muc", kq_khac)

            # 3. Không có mã phiên -> cần xác nhận; xác nhận xong mới nhận
            tra_loi_khong_ma = json.dumps({"ky_bao_cao": "Tháng 12/2026"}, ensure_ascii=False)
            st, kq_chua_xn = mod_lbc.xu_ly(
                ctx,
                "POST",
                "/ai-tay/nhan-tra-loi",
                {"ma_phien": ma_phien, "tra_loi": tra_loi_khong_ma, "xac_nhan_khong_ma": False},
            )
            self.assertEqual(st, 200)
            self.assertFalse(kq_chua_xn["hop_le"])
            self.assertEqual(kq_chua_xn["trang_thai"], "khong_co_ma")
            self.assertTrue(kq_chua_xn["can_xac_nhan"])
            self.assertNotIn("muc", kq_chua_xn)

            st, kq_da_xn = mod_lbc.xu_ly(
                ctx,
                "POST",
                "/ai-tay/nhan-tra-loi",
                {"ma_phien": ma_phien, "tra_loi": tra_loi_khong_ma, "xac_nhan_khong_ma": True},
            )
            self.assertEqual(st, 200)
            self.assertTrue(kq_da_xn["hop_le"])
            self.assertEqual(kq_da_xn["trang_thai"], "khop")
            self.assertEqual(kq_da_xn["trang_thai_ma_phien"], "khong_co_ma")
            theo_the_xn = {m["the"]: m for m in kq_da_xn["muc"]}
            self.assertEqual(theo_the_xn["ky_bao_cao"]["gia_tri"], "Tháng 12/2026")

            # 4. JSON hỏng hoặc không phải đối tượng JSON -> sai_dang
            st, kq_hong = mod_lbc.xu_ly(
                ctx,
                "POST",
                "/ai-tay/nhan-tra-loi",
                {"ma_phien": ma_phien, "tra_loi": '{"ky_bao_cao": }', "xac_nhan_khong_ma": False},
            )
            self.assertEqual(st, 200)
            self.assertFalse(kq_hong["hop_le"])
            self.assertEqual(kq_hong["trang_thai"], "sai_dang")

            st, kq_mang = mod_lbc.xu_ly(
                ctx,
                "POST",
                "/ai-tay/nhan-tra-loi",
                {"ma_phien": ma_phien, "tra_loi": "[1, 2, 3]", "xac_nhan_khong_ma": True},
            )
            self.assertEqual(st, 200)
            self.assertFalse(kq_mang["hop_le"])
            self.assertEqual(kq_mang["trang_thai"], "sai_dang")

            # Đúng mã nhưng thẻ bị lồng sai chỗ (0 mục khớp) -> sai_dang, không ghi đè bảng
            st, kq_long = mod_lbc.xu_ly(
                ctx,
                "POST",
                "/ai-tay/nhan-tra-loi",
                {"ma_phien": ma_phien, "tra_loi": json.dumps({"ma_phien": ma_phien, "ket_qua": {"ky_bao_cao": "x"}})},
            )
            self.assertEqual(st, 200)
            self.assertFalse(kq_long["hop_le"])
            self.assertEqual(kq_long["trang_thai"], "sai_dang")
            self.assertNotIn("muc", kq_long)

            # 5. Mã phiên chưa từng phát hành -> 404
            st, kq_404 = mod_lbc.xu_ly(
                ctx,
                "POST",
                "/ai-tay/nhan-tra-loi",
                {"ma_phien": "KHONGTONTAI", "tra_loi": tra_loi_khop},
            )
            self.assertEqual(st, 404)
            self.assertIn("loi", kq_404)

    def test_ai_tay_soan_goi_bao_nguon_bi_cat_hoac_bi_bo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            phien = Path(tmp) / "phien" / "module-abc" / "lap_bao_cao"
            phien.mkdir(parents=True)
            ctx = NguCanh(phien=phien, cau_hinh={}, trang_thai={})
            mau_b64 = base64.b64encode(_tao_docx_mau_bytes()).decode("ascii")
            st, kq_mau = mod_lbc.xu_ly(ctx, "POST", "/mau", {"ten": "Mẫu", "ten_tep": "m.docx", "noi_dung_b64": mau_b64})
            self.assertEqual(st, 200)

            def tep(ten, noi_dung):
                return {"ten": ten, "noi_dung_b64": base64.b64encode(noi_dung.encode("utf-8")).decode("ascii")}

            ds = [tep("dai.txt", "a" * 3000), tep("rong.txt", "   ")]
            ds += [tep(f"n{i}.txt", f"nguon so {i}") for i in range(1, 7)]
            st, goi = mod_lbc.xu_ly(
                ctx,
                "POST",
                "/ai-tay/soan-goi",
                {"ma_mau": kq_mau["mau"]["ma"], "tep_nguon": ds, "ghi_chu": "ghi chu bi bo"},
            )
            self.assertEqual(st, 200)
            ghi_chu = "\n".join(goi["ghi_chu_nguon"])
            self.assertIn("dai.txt: bị cắt, chỉ gửi 2500/3000 ký tự đầu (83,33%)", ghi_chu)
            self.assertIn("rong.txt: không đọc được chữ nào, dùng 0%", ghi_chu)
            self.assertIn("n6.txt: bị bỏ, dùng 0%", ghi_chu)
            self.assertIn("Ghi chú của bạn: bị bỏ, dùng 0%", ghi_chu)
            self.assertIn("n5.txt: gửi đủ (100%)", ghi_chu)
            self.assertTrue(any("Câu lệnh dùng" in cb and "%" in cb for cb in goi["canh_bao"]))
            self.assertIn("dai.txt", [d.split(":")[0] for d in goi["ghi_chu_nguon"]])
            self.assertNotIn("nguon so 6", goi["cau_lenh"].split("Dữ liệu nguồn:")[1])

    def test_che_do_ai_bao_nguon_bi_cat_hoac_bi_bo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            phien = Path(tmp) / "phien" / "module-abc" / "lap_bao_cao"
            phien.mkdir(parents=True)
            ctx = NguCanh(phien=phien, cau_hinh={"ai_agent": {"codex": {"bat": True, "model": "gpt-5"}}}, trang_thai={})
            mau_b64 = base64.b64encode(_tao_docx_mau_bytes()).decode("ascii")
            st, kq_mau = mod_lbc.xu_ly(ctx, "POST", "/mau", {"ten": "Mẫu", "ten_tep": "m.docx", "noi_dung_b64": mau_b64})
            self.assertEqual(st, 200)

            def tep(ten, noi_dung):
                return {"ten": ten, "noi_dung_b64": base64.b64encode(noi_dung.encode("utf-8")).decode("ascii")}

            ds = [tep("dai.txt", "a" * 3000)] + [tep(f"n{i}.txt", f"nguon so {i}") for i in range(1, 7)]
            with (
                patch.object(mod_lbc.ai_agent, "kiem_cai_dat", return_value=True),
                patch.object(mod_lbc.ai_agent, "chay_agent", return_value={}),
            ):
                st, kq = mod_lbc.xu_ly(
                    ctx,
                    "POST",
                    "/tong-hop",
                    {"ma_mau": kq_mau["mau"]["ma"], "tep_nguon": ds, "che_do": "ai", "agent": "codex"},
                )
            self.assertEqual(st, 200)
            canh_bao = "\n".join(kq["canh_bao"])
            self.assertIn("dai.txt: bị cắt, chỉ gửi 2500/3000 ký tự", canh_bao)
            self.assertIn("n6.txt: bị bỏ", canh_bao)
            self.assertNotIn("gửi đủ", canh_bao)

    def test_http_phuc_vu_tinh_ai_tay_va_api_ai_tay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            goc = Path(tmp)
            cau_hinh_tep = goc / "cau_hinh.json"
            phien_dir = goc / "phien"
            cau_hinh_tep.write_text("{}", encoding="utf-8")

            srv = tao_may_chu(cong=0, cau_hinh=cau_hinh_tep, phien=phien_dir)
            luong = threading.Thread(target=srv.serve_forever, daemon=True)
            luong.start()
            try:
                cong = srv.server_port
                ma_token = srv.ung_dung.token

                for duong_dan, ky_vong_ct, ky_vong_chuoi in (
                    ("/ai_tay/hoi_ai_web.js", "text/javascript", "moHopThoaiHoiAi"),
                    ("/ai_tay/hoi_ai_web.css", "text/css", ".hai-overlay"),
                ):
                    with urllib.request.urlopen(f"http://127.0.0.1:{cong}{duong_dan}", timeout=10) as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertIn(ky_vong_ct, resp.headers.get("Content-Type", ""))
                        self.assertIn(ky_vong_chuoi, resp.read().decode("utf-8"))

                mau_b64 = base64.b64encode(_tao_docx_mau_bytes()).decode("ascii")
                st, kq_mau = self._http_json(
                    cong,
                    ma_token,
                    "/mau",
                    {"ten": "Mẫu HTTP AI web", "ten_tep": "m.docx", "noi_dung_b64": mau_b64},
                )
                self.assertEqual(st, 200)
                ma_mau = kq_mau["mau"]["ma"]

                st, goi = self._http_json(
                    cong,
                    ma_token,
                    "/ai-tay/soan-goi",
                    {"ma_mau": ma_mau, "ghi_chu": "Ghi chu HTTP"},
                )
                self.assertEqual(st, 200)
                tra_loi_gia = "```json\n" + json.dumps(
                    {"ma_phien": goi["ma_phien"], "ky_bao_cao": "Tháng 12/2026"},
                    ensure_ascii=False,
                ) + "\n```"
                st, kq_nhan = self._http_json(
                    cong,
                    ma_token,
                    "/ai-tay/nhan-tra-loi",
                    {"ma_phien": goi["ma_phien"], "tra_loi": tra_loi_gia},
                )
                self.assertEqual(st, 200)
                self.assertTrue(kq_nhan["hop_le"])
                self.assertEqual(kq_nhan["trang_thai"], "khop")
                theo_the = {m["the"]: m for m in kq_nhan["muc"]}
                self.assertEqual(theo_the["ky_bao_cao"]["gia_tri"], "Tháng 12/2026")
            finally:
                srv.shutdown()
                srv.server_close()

    def test_quet_goi_tang_sach_cho_module_moi(self) -> None:
        goc_repo = Path(__file__).resolve().parents[1]
        vi_pham, loi_doc = quet_repo(
            goc_repo / "modules" / "lap_bao_cao",
            bo_qua_thu_muc={"out", ".git", "__pycache__", "web"},
        )
        self.assertEqual(vi_pham, [])
        self.assertEqual(loi_doc, [])

        vi_pham_test, loi_doc_test = quet_repo(
            goc_repo / "tests",
            bo_qua_tep=[
                p for p in (goc_repo / "tests").rglob("*")
                if p.is_file() and p.name != "test_lap_bao_cao.py"
            ],
        )
        self.assertEqual(vi_pham_test, [])
        self.assertEqual(loi_doc_test, [])


class TestKhongDienNham(unittest.TestCase):
    def _muc(self, the: list[str], hang: list[list], ghi_chu: str | None = None) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            tep = Path(tmp) / "nguon.xlsx"
            wb = openpyxl.Workbook()
            for h in hang:
                wb.active.append(h)
            wb.save(tep)
            nguon = doc_nhieu_nguon([tep], ghi_chu=ghi_chu)
        return {m["the"]: m for m in tong_hop_cung(the, nguon)}

    def test_bang_ngang_hai_cot(self) -> None:
        dau = ["Tên dự án", "Ngày báo cáo"]
        for them in ([], [["Cầu B", "2026-12-10"]]):
            muc = self._muc(["ten_du_an"], [dau, ["Cầu A", "2026-12-09"], *them])
            self.assertEqual(muc["ten_du_an"]["gia_tri"], GIA_TRI_THIEU)

    def test_hai_bang_xep_doc(self) -> None:
        dau = ["Hạng mục", "Đơn vị", "Khối lượng"]
        cuoi = ["Người lập", "Kiểm tra", "Giám đốc"]
        for ngan in ([[]], []):
            muc = self._muc(
                ["Đào đất", "Người lập"],
                [dau, ["Đào đất", "m3", 100], *ngan, cuoi, ["An", "Bình", "Chi"]],
            )
            self.assertEqual(muc["Đào đất"]["gia_tri"], "100")
            self.assertEqual(muc["Người lập"]["gia_tri"], GIA_TRI_THIEU)

    def test_bang_ngang_nhieu_dong_khong_chac(self) -> None:
        dau = ["Mã cọc", "Chiều dài", "Ghi chú thêm"]
        for dong2 in (["C2", 12, None], [None, None, "x"]):
            muc = self._muc(["Chiều dài"], [dau, ["C1", None if dong2[1] else 10, "a"], dong2])
            self.assertEqual(muc["Chiều dài"]["gia_tri"], GIA_TRI_THIEU)

    def test_ghi_chu_co_cap_khong_de_len_the_ghi_chu(self) -> None:
        muc = self._muc(["ghi_chu", "thoi_tiet"], [["x"]], ghi_chu="Thời tiết: mưa")
        self.assertEqual(muc["ghi_chu"]["gia_tri"], "Thời tiết: mưa")
        self.assertFalse(muc["ghi_chu"]["thieu"])
        self.assertEqual(muc["thoi_tiet"]["gia_tri"], "mưa")
        muc = self._muc(["ghi_chu", "thoi_tiet"], [["x"]], ghi_chu="Thời tiết: mưa\nGhi chú: nghỉ chiều")
        self.assertEqual(muc["ghi_chu"]["gia_tri"], "nghỉ chiều")
        self.assertFalse(muc["ghi_chu"]["thieu"])
        self.assertEqual(muc["thoi_tiet"]["gia_tri"], "mưa")
        muc = self._muc(["ghi_chu"], [["Ghi chú", "từ tệp"]], ghi_chu="Ghi chú: gõ tay")
        self.assertTrue(muc["ghi_chu"]["thieu"])
        self.assertEqual(muc["ghi_chu"]["gia_tri"], "")
        muc = self._muc(["ghi_chu"], [["x"]], ghi_chu="trời mưa cả ngày")
        self.assertEqual(muc["ghi_chu"]["gia_tri"], "trời mưa cả ngày")

    def test_thieu_han_ra_dau_hoi_va_xung_dot_ra_rong(self) -> None:
        nguon = {
            "ung_vien_theo_khoa": {
                "khoi_luong": {"100": "a.xlsx, ô B1", "200": "b.xlsx, ô B1"},
            }
        }
        kq = {m["the"]: m for m in tong_hop_cung(["the_thieu", "khoi_luong"], nguon)}
        self.assertEqual(kq["the_thieu"]["gia_tri"], GIA_TRI_THIEU)
        self.assertTrue(kq["the_thieu"]["thieu"])
        self.assertEqual(kq["the_thieu"]["nguon"], "")
        self.assertEqual(kq["khoi_luong"]["gia_tri"], "")
        self.assertTrue(kq["khoi_luong"]["thieu"])
        self.assertIn("a.xlsx, ô B1", kq["khoi_luong"]["nguon"])
        self.assertIn("b.xlsx, ô B1", kq["khoi_luong"]["nguon"])

    def test_vi_tri_o_sau_dong_trong(self) -> None:
        muc = self._muc(["ten"], [[], [], [], [], ["ten", "A"]])
        self.assertIn("ô B5", muc["ten"]["nguon"])

    def test_the_o_cho_khong_dien_duoc_phai_bao_ro(self) -> None:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "{{ten_sheet}}"
        ws.oddHeader.center.text = "{{dau_trang}}"
        ws["A1"].comment = Comment("{{ghi_o}}", "a")
        buf = io.BytesIO()
        wb.save(buf)
        with tempfile.TemporaryDirectory() as tmp:
            ctx = NguCanh(phien=Path(tmp) / "phien" / "module" / "lap_bao_cao", cau_hinh={}, trang_thai={})
            ma, tl = mod_lbc.xu_ly(ctx, "POST", "/mau", {
                "ten_tep": "m.xlsx", "noi_dung_b64": base64.b64encode(buf.getvalue()).decode("ascii")})
            self.assertEqual(ma, 200)
            canh_bao = tl["mau"]["canh_bao"]
            for the in ("{{ten_sheet}}", "{{dau_trang}}", "{{ghi_o}}"):
                self.assertIn(the, canh_bao)
            ws["B1"] = "{{o_thuong}}"
            buf = io.BytesIO()
            wb.save(buf)
            ma, tl = mod_lbc.xu_ly(ctx, "POST", "/mau", {
                "ten_tep": "n.xlsx", "noi_dung_b64": base64.b64encode(buf.getvalue()).decode("ascii")})
            self.assertEqual(tl["mau"]["canh_bao"], "")
            ma, tl = mod_lbc.xu_ly(ctx, "POST", "/tong-hop", {"ma_mau": tl["mau"]["ma"]})
            self.assertEqual(ma, 200)
            self.assertTrue(any("{{dau_trang}}" in cb for cb in tl["canh_bao"]))

    def test_docx_footnote_duoc_dien_comment_duoc_bao(self) -> None:
        w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        phan = lambda goc, the: f'<w:{goc} xmlns:w="{w}"><w:p><w:r><w:t>{the[:3]}</w:t></w:r><w:r><w:t>{the[3:]}</w:t></w:r></w:p></w:{goc}>'
        with tempfile.TemporaryDirectory() as tmp:
            mau, dich = Path(tmp) / "m.docx", Path(tmp) / "d.docx"
            with ZipFile(mau, "w") as z:
                z.writestr("word/document.xml", phan("document", "{{than}}"))
                z.writestr("word/footnotes.xml", phan("footnotes", "{{chan_chu}}"))
                z.writestr("word/comments.xml", phan("comments", "{{binh_luan}}"))
            self.assertEqual(quet_the_mau(mau), ["than", "chan_chu"])
            self.assertEqual(quet_the_ngoai_vung(mau), ["{{binh_luan}} (bình luận)"])
            xuat_docx(mau, {"chan_chu": "X"}, dich)
            self.assertIn("X", _doc_toan_bo_text_docx(dich, "word/footnotes.xml"))

    def test_tep_khong_doc_khong_bao_la_du(self) -> None:
        _, gioi_han = mod_lbc._ghi_chu_nguon_ai(
            {"van_ban_nguon": [{"nguon": "a", "noi_dung": "abc"}], "co_tep_khong_doc": True})
        self.assertIn("chưa tính tệp không đọc được", gioi_han[0])


class TestNhanNguonDeHieu(unittest.TestCase):
    def test_nguon_trich_khong_hien_ma_noi_bo(self):
        muc = tong_hop_cung(["duong_kinh", "ky"], {"Đường kính": "1,2"}, {"ky": "T1"})
        self.assertEqual([m["nguon"] for m in muc], ["Tệp nguồn, mục Đường kính", "Tham số kỳ, mục ky"])

if __name__ == "__main__":
    unittest.main()
