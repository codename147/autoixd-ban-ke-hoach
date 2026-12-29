"""Kiểm hợp đồng dữ liệu: ví dụ phải đạt, 12 bản ghi hỏng phải bị bắt hết.
Chạy: python -I -u -m unittest discover -s tests   (từ gốc repo)
"""
import copy
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GOC))
from core.contract import validate


def doc(ten):
    return json.loads((GOC / "core" / "contract" / "vi_du" / ten).read_text(encoding="utf-8"))


def sua(d, fn):
    d = copy.deepcopy(d)
    fn(d)
    return d


class TestContract(unittest.TestCase):
    def test_vi_du_dat(self):
        for ten in ("k95_nen_duong.json", "coc_khoan_nhoi.json"):
            self.assertEqual(validate.kiem(doc(ten)), [], ten)

    def test_ban_ghi_hong_bi_bat(self):
        g = doc("coc_khoan_nhoi.json")
        hong = {
            "thieu id": lambda d: d["hang_muc"][0].pop("id"),
            "don_vi la": lambda d: d["hang_muc"][0].update(don_vi="lit"),
            "khoi_luong la chuoi": lambda d: d["hang_muc"][0].update(khoi_luong="12.3"),
            "nguon rong": lambda d: d["hang_muc"][0].update(nguon=[]),
            "ban_ve thieu trang": lambda d: d["hang_muc"][0]["nguon"][0].pop("trang"),
            "zalo thieu thoi_diem": lambda d: d["hang_muc"][1]["nguon"][1].pop("thoi_diem"),
            "do_tin_cay la": lambda d: d["hang_muc"][0].update(do_tin_cay="rat cao"),
            "trang_thai la": lambda d: d["hang_muc"][0].update(trang_thai="xong"),
            "truong thua": lambda d: d["hang_muc"][0].update(gia_tien=1),
            "id trung": lambda d: d["hang_muc"][1].update(id=d["hang_muc"][0]["id"]),
            "sai phien ban": lambda d: d.update(schema_version="2.0"),
            "qd_ref sai dang": lambda d: d["hang_muc"][0].update(qd_ref=["QD7"]),
            "cong_thuc lech khoi_luong": lambda d: d["hang_muc"][0].update(khoi_luong=15.0),
            "cong_thuc nguy hiem": lambda d: d["hang_muc"][0].update(cong_thuc="__import__('os').getcwd()"),
        }
        for ten, fn in hong.items():
            self.assertTrue(validate.kiem(sua(g, fn)), f"không bắt được: {ten}")

    def test_tinh_cong_thuc(self):
        self.assertAlmostEqual(validate.tinh("5,2277*20"), 104.554)
        self.assertAlmostEqual(validate.tinh("2^3"), 8)

    def test_gioi_han_cong_thuc(self):
        for ct in ("2^100000", "9^9^3", "1+" * 200 + "1", "1e300*1e300", "0*(1e-300*1e-300)"):
            with self.subTest(ct=ct[:32]), self.assertRaises(ValueError):
                validate.tinh(ct)

    def test_json_hop_dong_giu_so_thap_phan(self):
        khoi_luong = Decimal("104.55400000000000000001")
        du_lieu = doc("k95_nen_duong.json")
        hang = du_lieu["hang_muc"][0]
        hang.update(khoi_luong=khoi_luong, cong_thuc="104.55400000000000000001")
        noi_dung = validate.xuat_json(du_lieu, indent=2)
        self.assertIn('"khoi_luong": 104.55400000000000000001', noi_dung)
        ket_qua = validate.doc_json(noi_dung)
        self.assertEqual(ket_qua["hang_muc"][0]["khoi_luong"], khoi_luong)
        self.assertEqual(validate.kiem(ket_qua), [])
        ket_qua["hang_muc"][0]["cong_thuc"] = "103"
        self.assertTrue(validate.kiem(ket_qua))


if __name__ == "__main__":
    unittest.main()
