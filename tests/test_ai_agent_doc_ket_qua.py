"""doc_ket_qua nhận JSON agent bọc trong khung ```json (agy làm vậy)."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import ai_agent


class TestDocKetQua(unittest.TestCase):
    def test_json_thuan(self):
        self.assertEqual(ai_agent.doc_ket_qua(b'{"a": 1}\n'), {"a": 1})

    def test_json_boc_khung_json(self):
        out = '```json\n{\n  "tra_loi": "Còn 2 cọc [NK-1].",\n  "the_su_dung": ["NK-1"]\n}\n```\n'.encode("utf-8")
        self.assertEqual(ai_agent.doc_ket_qua(out)["the_su_dung"], ["NK-1"])

    def test_khung_khong_nhan(self):
        self.assertEqual(ai_agent.doc_ket_qua(b'```\n{"a": 1}\n```'), {"a": 1})

    def test_van_tu_choi_chu_tu_do(self):
        with self.assertRaises(ai_agent.LoiAI):
            ai_agent.doc_ket_qua(b'Day la cau tra loi {"a": 1}')


class TestDanhSachModel(unittest.TestCase):
    def test_tach_ma_va_bo_dong_thong_bao(self):
        raw = "Fetching available models...\nmodel-a\tModel A\nmodel-b  Model B\nError: ignored\n".encode()
        self.assertEqual(ai_agent.doc_models_cli(raw), ["model-a", "model-b"])

    def test_khong_co_lenh_liet_ke_bao_loi_ro(self):
        with self.assertRaisesRegex(ai_agent.LoiAI, "không có lệnh liệt kê"):
            ai_agent.lay_models_cli("claude")

    def test_route_luu_va_agent_doc_danh_sach_da_luu(self):
        from app import may_chu

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "cau_hinh.json"

            class App:
                tep_cau_hinh = cfg_path

                @staticmethod
                def doc_cau_hinh():
                    return {"ai_agent": {"agy": {"bat": True, "model": ""}}}

            with mock.patch.object(ai_agent, "lay_models_cli", return_value=["gemini-new"]), \
                    mock.patch.object(ai_agent, "kiem_cai_dat", return_value=True):
                result = may_chu.cap_nhat_model_agent(App(), {"ma": "agy"})
                self.assertEqual(result["agents"][0]["models"][0], "gemini-new")
                saved = may_chu._doc_models_luu(App())
                self.assertEqual(saved["agy"]["models"], ["gemini-new"])
                agent = ai_agent.the_agent(App.doc_cau_hinh(), "agy", models_luu=saved)
                self.assertEqual(agent["models"][0], "gemini-new")


if __name__ == "__main__":
    unittest.main()
