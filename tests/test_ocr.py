import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import ocr


class KiemOCR(unittest.TestCase):
    def setUp(self):
        tam = tempfile.TemporaryDirectory()
        self.addCleanup(tam.cleanup)
        self.tep = Path(tam.name) / "hợp đồng giả.pdf"
        with pymupdf.open() as tl:
            tl.new_page().insert_text((72, 72), "Dieu 1. Gia tri hop dong gia dinh de kiem thu")
            anh = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 50, 50))
            anh.clear_with(200)
            tl.new_page().insert_image(pymupdf.Rect(0, 0, 200, 200), pixmap=anh)
            tl.new_page()
            tl.save(self.tep)

    def test_chi_ocr_trang_anh(self):
        with patch.object(ocr, "ocr_anh", return_value=" chữ scan \n") as gia:
            kq = ocr.doc_pdf(self.tep)
        self.assertEqual(gia.call_count, 1)
        self.assertEqual([t["nguon"] for t in kq], ["lop_chu", "ocr", "lop_chu"])
        self.assertIn("Dieu 1", kq[0]["chu"])
        self.assertEqual(kq[1]["chu"], "chữ scan")

    def test_thieu_tesseract_bao_loi(self):
        with patch.object(ocr, "tim_tesseract", return_value=None):
            with self.assertRaisesRegex(ocr.LoiOCR, "Tesseract"):
                ocr.doc_pdf(self.tep)


if __name__ == "__main__":
    unittest.main()
