"""Kiểm thử tĩnh cho hộp thoại dùng chung tools/ai_tay/web/hoi_ai_web.{js,css}."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

_GOC_DU_AN = Path(__file__).resolve().parent.parent
_TEP_JS = _GOC_DU_AN / "tools" / "ai_tay" / "web" / "hoi_ai_web.js"
_TEP_CSS = _GOC_DU_AN / "tools" / "ai_tay" / "web" / "hoi_ai_web.css"


def _bo_chu_thich_js(ma_nguon: str) -> str:
    """Loại bỏ chú thích /* ... */ và // ... để kiểm tĩnh chính xác trên mã thực thi."""
    khong_khoi = re.sub(r"/\*[\s\S]*?\*/", "", ma_nguon)
    return re.sub(r"//[^\n]*", "", khong_khoi)


def _lay_than_khoi_if(ma_nguon: str, trang_thai: str) -> str:
    """Lấy toàn bộ phần thân của nhánh if (trangThai === "<trang_thai>") { ... }."""
    khop = re.search(rf'if\s*\(\s*trangThai\s*===\s*"{trang_thai}"\s*\)\s*\{{', ma_nguon)
    if not khop:
        return ""
    bat_dau = khop.end()
    do_sau = 1
    vi_tri = bat_dau
    while vi_tri < len(ma_nguon) and do_sau > 0:
        ky_tu = ma_nguon[vi_tri]
        if ky_tu == "{":
            do_sau += 1
        elif ky_tu == "}":
            do_sau -= 1
        vi_tri += 1
    return ma_nguon[bat_dau : vi_tri - 1]


class TestHoiAiWebTinh(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.js_goc = _TEP_JS.read_text(encoding="utf-8")
        cls.js = _bo_chu_thich_js(cls.js_goc)
        cls.css = _TEP_CSS.read_text(encoding="utf-8")

    def test_tep_ton_tai_va_khong_rong(self) -> None:
        self.assertTrue(_TEP_JS.is_file(), "Thiếu tools/ai_tay/web/hoi_ai_web.js")
        self.assertTrue(_TEP_CSS.is_file(), "Thiếu tools/ai_tay/web/hoi_ai_web.css")
        self.assertTrue(self.js.strip())
        self.assertTrue(self.css.strip())

    def test_khong_dung_innerhtml_va_chi_dung_textcontent(self) -> None:
        cac_mau_cam = (
            r"\binnerHTML\b",
            r"\bouterHTML\b",
            r"\binsertAdjacentHTML\b",
            r"\bdocument\.write\s*\(",
        )
        for mau in cac_mau_cam:
            self.assertIsNone(
                re.search(mau, self.js),
                f"Phát hiện mẫu chèn HTML không an toàn: {mau}",
            )
        self.assertIn("textContent", self.js)

    def test_khong_dung_eval_hay_thuc_thi_chuoi(self) -> None:
        cac_mau_cam = (
            r"\beval\s*\(",
            r"\bnew\s+Function\b",
            r"\bFunction\s*\(",
            r"\bsetTimeout\s*\(\s*['\"]",
            r"\bsetInterval\s*\(\s*['\"]",
        )
        for mau in cac_mau_cam:
            self.assertIsNone(
                re.search(mau, self.js),
                f"Phát hiện mẫu thực thi mã động bị cấm: {mau}",
            )

    def test_tuan_thu_csp_khong_style_script_noi_tuyen(self) -> None:
        cac_mau_cam_js = (
            r"<script\b",
            r"<style\b",
            r"setAttribute\s*\(\s*['\"]style['\"]",
            r"\.style\.",
        )
        for mau in cac_mau_cam_js:
            self.assertIsNone(
                re.search(mau, self.js, re.IGNORECASE),
                f"Vi phạm CSP trong JS: {mau}",
            )

        cac_mau_cam_css = (
            r"javascript\s*:",
            r"expression\s*\(",
            r"@import\b",
        )
        for mau in cac_mau_cam_css:
            self.assertIsNone(
                re.search(mau, self.css, re.IGNORECASE),
                f"Phát hiện mẫu không an toàn trong CSS: {mau}",
            )

    def test_ham_toan_cuc_va_ten_hien_thi(self) -> None:
        self.assertIn("function moHopThoaiHoiAi", self.js)
        self.assertRegex(self.js, r"\bmoHopThoaiHoiAi\s*=\s*moHopThoaiHoiAi\b")
        self.assertIn("Hỏi AI qua web", self.js)

    def test_co_du_4_trang_thai_kiem(self) -> None:
        for trang_thai in ("khop", "phien_khac", "khong_co_ma", "sai_dang"):
            self.assertRegex(
                self.js,
                rf"""['"]{trang_thai}['"]""",
                f"Thiếu xử lý trạng thái '{trang_thai}' trong hoi_ai_web.js",
            )

    def test_phien_khac_khong_co_nut_cho_qua_va_khong_co_ma_co_xac_nhan(self) -> None:
        nhanh_phien_khac = _lay_than_khoi_if(self.js, "phien_khac")
        self.assertTrue(nhanh_phien_khac, "Không tìm thấy nhánh xử lý 'phien_khac'")
        self.assertNotIn("button", nhanh_phien_khac)
        self.assertNotIn("thucHienKiem", nhanh_phien_khac)

        nhanh_khong_co_ma = _lay_than_khoi_if(self.js, "khong_co_ma")
        self.assertTrue(nhanh_khong_co_ma, "Không tìm thấy nhánh xử lý 'khong_co_ma'")
        self.assertIn("button", nhanh_khong_co_ma)
        self.assertRegex(nhanh_khong_co_ma, r"thucHienKiem\s*\([^,]+,\s*true\s*\)")

    def test_kiem_dat_chi_ghi_khi_bam_nhan(self) -> None:
        nhanh_khop = _lay_than_khoi_if(self.js, "khop")
        self.assertIn("Nhận kết quả vào bảng", nhanh_khop)
        lbc = (_GOC_DU_AN / "modules" / "lap_bao_cao" / "web" / "lap_bao_cao.js").read_text(encoding="utf-8")
        self.assertRegex(lbc, r"nhan:\s*\(\)\s*=>\s*\{\s*if \(dauVao.ma_mau === maMauDangChon\) apDungKetQuaTongHop\(kqNhan")

    def test_buoc_1_co_canh_bao_du_lieu_roi_may_va_3_buoc_phuong_an_b(self) -> None:
        self.assertIn("rời máy", self.js)
        self.assertIn("rời khỏi máy", self.js)
        self.assertIn("Bước 1 / 3", self.js)
        self.assertIn("Quay lại", self.js)
        self.assertIn("Tiếp:", self.js)


if __name__ == "__main__":
    unittest.main()
