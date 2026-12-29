"""Kiểm làm tròn và định dạng VND."""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.money import chu_so, cong, lam_tron, nhan, ty_le, vat, vnd


class TestMoney(unittest.TestCase):
    def test_lam_tron(self):
        cac_ca = [
            (2.5, 0, "3"),
            (-2.5, 0, "-3"),
            (1.005, 2, "1.01"),
            (Decimal("-1.005"), 2, "-1.01"),
            (0, 0, "0"),
            ("1,5", 0, "2"),
            (" 1,004 ", 2, "1.00"),
            (125, -1, "130"),
            (-125, -1, "-130"),
            ("123456789012345678901234567890.5", 0, "123456789012345678901234567891"),
        ]
        for so, n, kq in cac_ca:
            with self.subTest(so=so, n=n):
                self.assertEqual(lam_tron(so, n), Decimal(kq))

    def test_vnd(self):
        self.assertEqual(vnd("-12,5"), -13)
        self.assertIsInstance(vnd(0), int)

    def test_chu_so(self):
        self.assertEqual(chu_so(1234567), "1.234.567")
        self.assertEqual(chu_so("-1234567,5"), "-1.234.568")
        self.assertEqual(chu_so(0), "0")

    def test_loi(self):
        for so in ("rác", "", "1.234,5", "NaN", "Infinity"):
            with self.subTest(so=so), self.assertRaises(ValueError):
                lam_tron(so)

    def test_phep_tinh_giu_chinh_xac(self):
        self.assertEqual(cong("9" * 35, 1), Decimal("1" + "0" * 35))
        self.assertEqual(cong("1e35", "0.001"), Decimal("1" + "0" * 35 + ".001"))
        self.assertEqual(nhan("100000000000000000000000000001", "1.01"),
                         Decimal("101000000000000000000000000001.01"))
        self.assertEqual(ty_le("9,5", 20), Decimal("0.475"))
        self.assertEqual(vat("103.125", "0.1"), Decimal("10.3125"))
        with self.assertRaises(ArithmeticError):
            ty_le(1, 0)

    def test_tu_choi_so_vuot_mien_tinh_toan(self):
        for so in ("1e100000", "1e-100000", "0e-100000", "9" * 10000):
            with self.subTest(so=so[:20]), self.assertRaises(ValueError):
                cong(so, 1)


if __name__ == "__main__":
    unittest.main()
