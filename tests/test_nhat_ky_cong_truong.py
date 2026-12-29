"""Kiểm thử lõi nhật ký theo công trường (thuần + HTTP API + bảo mật)."""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))
from app.may_chu import tao_may_chu
from tools import nhat_ky_cong_truong as nk


def _bao_cao_that(ngay_1: str, ngay_2: str | None = None) -> str:
    """Tạo báo cáo giả lập theo định dạng Zalo Sync thật."""
    d1 = "/".join(reversed(ngay_1.split("-")))
    dong = [
        f"# Báo cáo tổng hợp ngày {ngay_1}",
        "",
        "#### 📌 [nhom_a] Nhóm A",
        f'- `08:00 {d1}` **NGUOI_A**: "Đổ bê tông móng công trường A đạt 30 m3"',
        f'- `09:30 {d1}` **NGUOI_B**: "Nghiệm thu cốt thép cột với TVGS"',
        "",
        "#### 📌 [nhom_b] Nhóm B",
        f'- `10:15 {d1}` **NGUOI_C**: "Nhập vật tư 10 tấn thép thanh về bãi"',
        "",
        "#### 📌 [nhom_c] Nhóm C",
        f'- `11:00 {d1}` **NGUOI_D**: "Nhắc nhở an toàn lao động đeo dây an toàn"',
    ]
    if ngay_2:
        d2 = "/".join(reversed(ngay_2.split("-")))
        dong.extend(
            [
                "",
                "#### 📌 [nhom_a] Nhóm A",
                f'- `14:00 {d2}` **NGUOI_A**: "Đổ bê tông dầm sàn đợt mới"',
            ]
        )
    return "\n".join(dong) + "\n"


def _tao_zip(thanh_vien: list[tuple[str, bytes]], nen: int = ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with ZipFile(buf, "w", compression=nen) as zf:
        for ten, data in thanh_vien:
            zf.writestr(ten, data)
    return buf.getvalue()


class TestNhatKyCongTruongThuan(unittest.TestCase):
    """Kiểm thử trực tiếp các hàm thuần trong tools/nhat_ky_cong_truong.py."""

    def setUp(self):
        self.goc = GOC / "out" / f"test_nk_thuan_{uuid4().hex}"
        self.goc.mkdir(parents=True)

    def test_chuan_hoa_cong_truong_va_nhom(self):
        # Đủ 20 mục hợp lệ
        ds_20 = [{"ten": f"Công trường {i}"} for i in range(1, 21)]
        kq = nk.chuan_hoa_cong_truong(ds_20)
        self.assertEqual(len(kq), 20)
        self.assertEqual(len({c["id"] for c in kq}), 20)
        self.assertTrue(all(c["bat"] is True for c in kq))

        # 21 mục bị từ chối
        with self.assertRaises(nk.LoiNhatKy):
            nk.chuan_hoa_cong_truong([{"ten": f"Công trường {i}"} for i in range(1, 22)])

        # Tên rỗng, quá dài, ký tự điều khiển, trùng không phân biệt dấu/hoa thường
        for sai in (
            [{"ten": "   "}],
            [{"ten": "A" * 61}],
            [{"ten": "Công trường\x00A"}],
            [{"ten": "Công trường A"}, {"ten": "cong truong a"}],
            [{"id": "chua_phan", "ten": "Công trường A"}],
            [{"id": "CT-SAI!", "ten": "Công trường A"}],
            [{"ten": "Công trường A", "bat": "true"}],
        ):
            with self.subTest(sai=sai), self.assertRaises(nk.LoiNhatKy):
                nk.chuan_hoa_cong_truong(sai)

        # Giữ nguyên id khi đổi tên
        id_dau = kq[0]["id"]
        doi_ten = nk.chuan_hoa_cong_truong(
            [{"id": id_dau, "ten": "Công trường A mới", "bat": False}], ds_cu=kq
        )
        self.assertEqual(doi_ten[0]["id"], id_dau)
        self.assertFalse(doi_ten[0]["bat"])

        # Kiểm nhom_cong_truong
        hop_le = {id_dau}
        anh_xa = nk.chuan_hoa_nhom_cong_truong(
            {"nhom_a": id_dau, "nhom_b": "", "nhom_c": "chua_phan"}, hop_le
        )
        self.assertEqual(anh_xa, {"nhom_a": id_dau})
        # Mã nhóm lấy từ tên nhóm Zalo: có dấu tiếng Việt, ngoặc, khoảng trắng
        co_dau = {"01_CONG_TRUONG_-_A": id_dau, "CT-A_Thuê_xe_(đất)": id_dau, "Nhóm vật tư": id_dau}
        self.assertEqual(nk.chuan_hoa_nhom_cong_truong(co_dau, hop_le), co_dau)

        with self.assertRaises(nk.LoiNhatKy):
            nk.chuan_hoa_nhom_cong_truong({"nhom_a": "id_la"}, hop_le)
        with self.assertRaises(nk.LoiNhatKy):
            nk.chuan_hoa_nhom_cong_truong({"nhom/sai": id_dau}, hop_le)
        with self.assertRaises(nk.LoiNhatKy):
            nk.chuan_hoa_nhom_cong_truong(
                {f"nhom_{i}": id_dau for i in range(201)}, hop_le
            )

        # Xoá công trường trả nhóm về chưa phân
        self.assertEqual(nk.don_nhom_theo_cong_truong(anh_xa, set()), {})

    def test_zip_vuot_400_va_zip_bomb_60mb(self):
        thu_muc_luu = self.goc / "zalo"

        # Vượt 400 thành viên
        zip_401 = _tao_zip([(f"muc_{i}.txt", b"x") for i in range(401)])
        with self.assertRaises(nk.LoiNhatKy) as ctx:
            nk.tai_len_bao_cao("qua_nhieu.zip", zip_401, thu_muc_luu)
        self.assertIn("400", str(ctx.exception))

        # Vượt 60 MB giải nén tổng (3 tệp x 25 MB dữ liệu lặp nén rất nhỏ -> dừng sớm)
        du_lieu_25m = b"A" * (25 * 1024 * 1024)
        zip_bomb = _tao_zip(
            [
                ("DAILY_REPORT_20260401.md", du_lieu_25m),
                ("DAILY_REPORT_20260402.md", du_lieu_25m),
                ("DAILY_REPORT_20260403.md", du_lieu_25m),
            ]
        )
        self.assertLess(len(zip_bomb), 1024 * 1024)
        with self.assertRaises(nk.LoiNhatKy) as ctx2:
            nk.tai_len_bao_cao("bomb.zip", zip_bomb, thu_muc_luu)
        self.assertIn("60 MB", str(ctx2.exception))
        # Không lưu sót tệp nào khi bị chặn
        self.assertFalse(thu_muc_luu.exists() and any(thu_muc_luu.iterdir()))

    def test_ghi_tay_nguyen_tu_va_xoa_mem(self):
        thu_muc = self.goc / "ghi_tay"
        hom_nay = date(2026, 4, 10)
        ct_ids = {"ct_a"}

        # Ngày tương lai quá 1 ngày bị từ chối
        with self.assertRaises(nk.LoiNhatKy):
            nk.tao_ghi_tay(
                thu_muc,
                {"ngay": "2026-04-12", "gio": "08:00", "noi_dung": "Tin tương lai"},
                ct_ids,
                hom_nay=hom_nay,
            )

        # Ngày +1 hợp lệ, nội dung có ký tự điều khiển được làm sạch, tự gắn nhãn
        muc = nk.tao_ghi_tay(
            thu_muc,
            {
                "ngay": "2026-04-11",
                "gio": "7:05",
                "cong_truong": "ct_a",
                "noi_dung": "Đổ bê tông\x00 dầm\x07 sàn\tđợt 1",
            },
            ct_ids,
            hom_nay=hom_nay,
        )
        self.assertEqual(muc["gio"], "07:05")
        self.assertEqual(muc["nhom_viec"], "do_bt")
        self.assertNotIn("\x00", muc["noi_dung"])
        self.assertNotIn("\x07", muc["noi_dung"])

        # Không còn tệp .tmp sau khi ghi nguyên tử
        self.assertEqual(list(thu_muc.glob("*.tmp")), [])
        tep_ngay = thu_muc / "ghi_tay_20260411.json"
        self.assertTrue(tep_ngay.is_file())

        # Nội dung > 2000 ký tự bị từ chối
        with self.assertRaises(nk.LoiNhatKy):
            nk.tao_ghi_tay(
                thu_muc,
                {"ngay": "2026-04-10", "gio": "08:00", "noi_dung": "X" * 2001},
                ct_ids,
                hom_nay=hom_nay,
            )

        # Xoá mềm giữ bản ghi trong file JSON với da_xoa=True
        nk.xoa_ghi_tay(thu_muc, muc["id"])
        self.assertEqual(nk.liet_ke_ghi_tay(thu_muc), [])
        raw = json.loads(tep_ngay.read_text(encoding="utf-8"))
        self.assertEqual(len(raw["muc"]), 1)
        self.assertTrue(raw["muc"][0]["da_xoa"])

    def test_gioi_han_dung_luong_theo_tung_tep(self):
        thu_muc = self.goc / "lich_su"
        thu_muc.mkdir()
        nd1 = _bao_cao_that("2026-04-01").encode("utf-8")
        nd2 = _bao_cao_that("2026-04-02").encode("utf-8")
        (thu_muc / "DAILY_REPORT_20260401.md").write_bytes(nd1)
        (thu_muc / "DAILY_REPORT_20260402.md").write_bytes(nd2)

        # Mỗi tệp < ngưỡng, nhưng tổng 2 tệp > ngưỡng -> vẫn đọc bình thường
        nguong = max(len(nd1), len(nd2)) + 10
        self.assertGreater(len(nd1) + len(nd2), nguong)
        kq = nk.doc_va_gop_nhat_ky([thu_muc], toi_da_byte=nguong)
        self.assertEqual(len(kq["nhat_ky"]), 8)

        # Một tệp vượt ngưỡng -> báo lỗi
        with self.assertRaises(nk.LoiNhatKy):
            nk.doc_va_gop_nhat_ky([thu_muc], toi_da_byte=len(nd1) - 1)


class TestNhatKyCongTruongAPI(unittest.TestCase):
    """Kiểm thử toàn diện qua HTTP server thật (cấu hình, lọc, tải lên, ghi tay, bảo mật)."""

    def setUp(self):
        self.goc = GOC / "out" / f"test_nk_api_{uuid4().hex}"
        self.goc.mkdir(parents=True)
        self.thu_muc_zalo = self.goc / "zalo_nguon"
        self.thu_muc_zalo.mkdir()
        self.tep_cau_hinh = self.goc / "cau_hinh.json"
        self.phien = self.goc / "phien"
        self.may_chu = tao_may_chu(0, cau_hinh=self.tep_cau_hinh, phien=self.phien)
        self.addCleanup(self.may_chu.server_close)
        self.thread = Thread(
            target=self.may_chu.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread.start()
        self.addCleanup(self.dung_may_chu)
        self.host = f"127.0.0.1:{self.may_chu.server_port}"
        self.http = build_opener(ProxyHandler({}))
        self.token = self.may_chu.ung_dung.token

    def dung_may_chu(self):
        self.may_chu.shutdown()
        self.thread.join(2)

    def api(self, dia_chi, du_lieu=None, *, trang_thai=200, headers=None, token=True):
        data = None
        tieu_de = {}
        if du_lieu is not None:
            data = json.dumps(du_lieu, ensure_ascii=False).encode("utf-8")
            tieu_de["Content-Type"] = "application/json"
        if token:
            tieu_de["X-Bo-Token"] = self.token
        tieu_de.update(headers or {})
        req = Request(f"http://{self.host}/api/{dia_chi}", data=data, headers=tieu_de)
        try:
            res = self.http.open(req, timeout=15)
        except HTTPError as exc:
            res = exc
        with res:
            kq = json.loads(res.read().decode("utf-8"))
            self.assertEqual(res.code, trang_thai, kq)
            self.assertIs(kq["ok"], trang_thai == 200)
            if trang_thai != 200:
                self.assertRegex(kq["loi"], r"[À-ỹ]")
            return kq

    def tai_len_payload(self, ten: str, data: bytes) -> dict:
        return {"tai_len": {"ten": ten, "base64": base64.b64encode(data).decode("ascii")}}

    def test_cau_hinh_cu_thieu_khoa_va_xoa_cong_truong(self):
        # Cấu hình cũ không có cong_truong và nhom_cong_truong vẫn nạp được
        self.tep_cau_hinh.write_text(
            json.dumps({"du_lieu": str(self.goc), "mo_cung_windows": False}),
            encoding="utf-8",
        )
        cfg = self.api("cau-hinh")["cau_hinh"]
        self.assertEqual(cfg["cong_truong"], [])
        self.assertEqual(cfg["nhom_cong_truong"], {})

        # Tạo 2 công trường và gắn nhóm
        luu1 = self.api(
            "cau-hinh",
            {"cong_truong": [{"ten": "Công trường A"}, {"ten": "Công trường B"}]},
        )["cau_hinh"]
        id_a, id_b = luu1["cong_truong"][0]["id"], luu1["cong_truong"][1]["id"]
        self.api(
            "cau-hinh",
            {"nhom_cong_truong": {"nhom_a": id_a, "nhom_b": id_b}},
        )

        # Id lạ trong nhom_cong_truong bị từ chối
        self.api("cau-hinh", {"nhom_cong_truong": {"nhom_a": "id_khong_co"}}, trang_thai=400)

        # Xoá Công trường A -> nhom_a trở về chưa phân (không còn trong nhom_cong_truong)
        luu2 = self.api(
            "cau-hinh",
            {"cong_truong": [{"id": id_b, "ten": "Công trường B", "bat": True}]},
        )["cau_hinh"]
        self.assertEqual(luu2["nhom_cong_truong"], {"nhom_b": id_b})

    def test_loc_cong_truong_gop_luy_ke_va_ghi_tay(self):
        self.api("cau-hinh", {"du_lieu": str(self.goc), "nhat_ky_zalo": str(self.thu_muc_zalo)})

        # Ghi 2 file báo cáo lũy kế: file 2 chứa trọn tin của file 1 + 1 tin mới ngày sau
        (self.thu_muc_zalo / "DAILY_REPORT_20260409.md").write_text(
            _bao_cao_that("2026-04-09"), encoding="utf-8"
        )
        (self.thu_muc_zalo / "DAILY_REPORT_20260410.md").write_text(
            _bao_cao_that("2026-04-09", "2026-04-10"), encoding="utf-8"
        )

        # Khi chưa khai báo công trường: cong_truong == [] và hành vi như cũ (5 tin sau loại trùng)
        chua_ct = self.api("so-cong-truong")
        self.assertEqual(chua_ct["cong_truong"], [])
        self.assertEqual(len(chua_ct["nhat_ky"]), 5)
        self.assertNotIn("nguon", chua_ct["nhat_ky"][0])

        # Khai báo 3 công trường (A bật, B tắt, C bật) và gắn nhóm
        cfg = self.api(
            "cau-hinh",
            {
                "cong_truong": [
                    {"ten": "Công trường A", "bat": True},
                    {"ten": "Công trường B", "bat": False},
                    {"ten": "Công trường C", "bat": True},
                ]
            },
        )["cau_hinh"]
        id_a, id_b, id_c = [c["id"] for c in cfg["cong_truong"]]
        self.api(
            "cau-hinh",
            {"nhom_cong_truong": {"nhom_a": id_a, "nhom_b": id_b}},
        )

        # Thêm 1 tin ghi tay vào Công trường C
        hom_nay_str = date.today().isoformat()
        tao = self.api(
            "so-cong-truong/ghi-tay/tao",
            {
                "ngay": hom_nay_str,
                "gio": "15:30",
                "cong_truong": id_c,
                "nhom_viec": "",
                "noi_dung": "Nghiệm thu K95 lớp 2 tại Công trường C",
            },
        )["muc"]
        self.assertEqual(tao["nhom_viec"], "nghiem_thu")
        self.assertEqual(tao["nguon"], "tay")

        # Mặc định: chỉ gồm các công trường đang Bật (A, C) và chua_phan (nhom_c); KHÔNG gồm B (tắt)
        mac_dinh = self.api("so-cong-truong")
        ct_trong_kq = {m["cong_truong"] for m in mac_dinh["nhat_ky"]}
        self.assertEqual(ct_trong_kq, {id_a, id_c, "chua_phan"})
        self.assertNotIn(id_b, ct_trong_kq)

        # Số tin từng công trường (A=3, B=1, C=1, chua_phan=1)
        dem = {c["id"]: c["so_tin"] for c in mac_dinh["cong_truong"]}
        self.assertEqual(dem, {id_a: 3, id_b: 1, id_c: 1, "chua_phan": 1})

        # Danh sách nhom có trường cong_truong
        nhom_ct = {n["ma_nhom"]: n["cong_truong"] for n in mac_dinh["nhom"]}
        self.assertEqual(nhom_ct, {"nhom_a": id_a, "nhom_b": id_b, "nhom_c": "chua_phan"})

        # Tin ghi tay có id + nguon="tay"; tin Zalo có nguon="zalo" và không có id
        tin_tay = [m for m in mac_dinh["nhat_ky"] if m["nguon"] == "tay"]
        tin_zalo = [m for m in mac_dinh["nhat_ky"] if m["nguon"] == "zalo"]
        self.assertEqual(len(tin_tay), 1)
        self.assertEqual(tin_tay[0]["id"], tao["id"])
        self.assertTrue(all("id" not in m for m in tin_zalo))

        # Lọc 1 công trường
        loc_a = self.api(f"so-cong-truong?ct={id_a}")
        self.assertEqual(len(loc_a["nhat_ky"]), 3)
        self.assertTrue(all(m["cong_truong"] == id_a for m in loc_a["nhat_ky"]))

        # Lọc nhiều công trường (dấu phẩy và lặp tham số), id lạ bị bỏ qua
        loc_phay = self.api(f"so-cong-truong?ct={id_a},chua_phan,id_la")
        self.assertEqual(len(loc_phay["nhat_ky"]), 4)
        loc_lap = self.api(f"so-cong-truong?ct={id_a}&ct={id_c}")
        self.assertEqual(len(loc_lap["nhat_ky"]), 4)
        loc_la = self.api("so-cong-truong?ct=id_la_hoan_toan")
        self.assertEqual(loc_la["nhat_ky"], [])

        # Sửa và xoá tin ghi tay
        sua = self.api(
            "so-cong-truong/ghi-tay/sua",
            {"id": tao["id"], "noi_dung": "Cập nhật nghiệm thu K98", "gio": "16:00"},
        )["muc"]
        self.assertEqual(sua["gio"], "16:00")
        self.assertEqual(len(self.api("so-cong-truong/ghi-tay")["muc"]), 1)

        self.api("so-cong-truong/ghi-tay/xoa", {"id": tao["id"]})
        self.assertEqual(self.api("so-cong-truong/ghi-tay")["muc"], [])
        sau_xoa = self.api(f"so-cong-truong?ct={id_c}")
        self.assertEqual(sau_xoa["nhat_ky"], [])

    def test_tai_len_md_zip_zip_slip_va_luu_ban_cu(self):
        self.api("cau-hinh", {"du_lieu": str(self.goc)})

        # 1. Tải .md hợp lệ
        nd1 = _bao_cao_that("2026-04-09").encode("utf-8")
        kq1 = self.api(
            "so-cong-truong/tai-len",
            self.tai_len_payload("DAILY_REPORT_20260409.md", nd1),
        )
        self.assertEqual(kq1["so_tep_nhan"], 1)
        self.assertEqual(kq1["so_bo_qua"], 0)
        self.assertEqual(kq1["so_tin_moi"], 4)

        # 2. Tải .md trùng tên có thêm tin mới -> bản cũ chuyển vào _cu
        nd2 = _bao_cao_that("2026-04-09", "2026-04-10").encode("utf-8")
        kq2 = self.api(
            "so-cong-truong/tai-len",
            self.tai_len_payload("DAILY_REPORT_20260409.md", nd2),
        )
        self.assertEqual(kq2["so_tep_nhan"], 1)
        self.assertEqual(kq2["so_tin_moi"], 1)
        thu_muc_cu = self.goc / "du_lieu_nhat_ky" / "zalo" / "_cu"
        ban_cu = list(thu_muc_cu.glob("DAILY_REPORT_20260409.md.*"))
        self.assertEqual(len(ban_cu), 1)
        self.assertEqual(ban_cu[0].read_bytes(), nd1)

        # 3. Tải .md hỏng -> bị bỏ qua kèm lý do, không in nội dung
        bi_mat = "NOI_DUNG_KHONG_DUOC_IN_RA"
        kq_hong = self.api(
            "so-cong-truong/tai-len",
            self.tai_len_payload("DAILY_REPORT_20260411.md", bi_mat.encode("utf-8")),
        )
        self.assertEqual(kq_hong["so_tep_nhan"], 0)
        self.assertEqual(kq_hong["so_bo_qua"], 1)
        self.assertNotIn(bi_mat, json.dumps(kq_hong, ensure_ascii=False))

        # 4. Tải .zip gồm: tệp hợp lệ trong thư mục con + zip-slip + thành viên lạ
        zip_bytes = _tao_zip(
            [
                ("thu_muc_con/DAILY_REPORT_20260412.md", _bao_cao_that("2026-04-12").encode("utf-8")),
                ("..\\x.md", b"noi dung zip slip"),
                ("../DAILY_REPORT_20260413.md", _bao_cao_that("2026-04-13").encode("utf-8")),
                ("ghi_chu.txt", b"tep la"),
            ]
        )
        kq_zip = self.api(
            "so-cong-truong/tai-len",
            self.tai_len_payload("goi_bao_cao.zip", zip_bytes),
        )
        self.assertEqual(kq_zip["so_tep_nhan"], 1)
        self.assertEqual(kq_zip["tep_nhan"], ["DAILY_REPORT_20260412.md"])
        self.assertEqual(kq_zip["so_bo_qua"], 3)
        # Không có tệp nào bị giải nén thoát ra ngoài thư mục lưu
        self.assertFalse((self.goc / "du_lieu_nhat_ky" / "x.md").exists())
        self.assertFalse((self.goc / "du_lieu_nhat_ky" / "zalo" / "DAILY_REPORT_20260413.md").exists())

        # 5. Vượt giới hạn kích thước (patch TOI_DA_TEP=10) bị từ chối
        with patch("app.may_chu.TOI_DA_TEP", 10):
            self.api(
                "so-cong-truong/tai-len",
                self.tai_len_payload("DAILY_REPORT_20260415.md", b"A" * 20),
                trang_thai=400,
            )

    def test_trang_thai_cap_nhat_luc_theo_gio_sua_tep(self):
        with TemporaryDirectory() as tam:
            nguon, tay = Path(tam) / "zalo", Path(tam) / "ghi_tay"
            nguon.mkdir()
            tay.mkdir()
            tep = nguon / "DAILY_REPORT_20260408.md"
            tep.write_text(_bao_cao_that("2026-04-04"), encoding="utf-8")
            luc = datetime(2026, 4, 9, 5, 34).timestamp()
            os.utime(tep, (luc, luc))
            doc = lambda: nk.trang_thai_zalo_sync([nguon], thu_muc_ghi_tay=tay, hom_nay=date(2026, 4, 9))
            tt = doc()
            self.assertEqual(tt["cap_nhat_luc"], "2026-04-09T05:34:00")
            self.assertEqual((tt["ngay_moi_nhat"], tt["so_ngay_cach_hom_nay"]), ("2026-04-04", 5))

            ghi = tay / "ghi_tay_20260401.json"
            ghi.write_text('{"muc": []}', encoding="utf-8")
            sau = datetime(2026, 4, 9, 7, 0).timestamp()
            os.utime(ghi, (sau, sau))
            self.assertEqual(doc()["cap_nhat_luc"], "2026-04-09T07:00:00")
            self.assertEqual(nk.trang_thai_zalo_sync([])["cap_nhat_luc"], "")

    def test_zalo_sync_trang_thai_goi_y_va_mo_cong_cu(self):
        self.api("cau-hinh", {"du_lieu": str(self.goc), "nhat_ky_zalo": str(self.thu_muc_zalo)})
        ngay_cu = (date.today() - timedelta(days=2)).isoformat()
        (self.thu_muc_zalo / f"DAILY_REPORT_{ngay_cu.replace('-', '')}.md").write_text(
            _bao_cao_that(ngay_cu), encoding="utf-8"
        )

        # Tạo thư mục giả lập USERPROFILE\Documents\ZaloSync\baocao với 1 tệp KHÔNG được tự đọc
        ho_so_gia = self.goc / "user_gia"
        goi_y_dir = ho_so_gia / "Documents" / "ZaloSync" / "baocao"
        goi_y_dir.mkdir(parents=True)
        (goi_y_dir / "DAILY_REPORT_20260420.md").write_text(
            _bao_cao_that("2026-04-20"), encoding="utf-8"
        )

        with patch.dict(os.environ, {"USERPROFILE": str(ho_so_gia)}):
            tt = self.api("zalo-sync/trang-thai")
        self.assertEqual(tt["so_tep"], 1)
        self.assertEqual(tt["so_tin"], 4)
        self.assertEqual(tt["so_nhom"], 3)
        self.assertEqual(tt["ngay_moi_nhat"], ngay_cu)
        self.assertEqual(tt["so_ngay_cach_hom_nay"], 2)
        self.assertTrue(tt["thu_muc_ton_tai"])
        self.assertEqual(tt["goi_y_thu_muc"], str(goi_y_dir))

        # Mở zalo_sync: luôn giả lập os.startfile, không bao giờ chạy phần mềm thật khi test.
        # Có ngoai\ZaloSync\ZaloSync.exe thì gọi mở đúng tệp đó; chưa có thì lỗi tiếng Việt rõ.
        exe = Path(__file__).resolve().parent.parent / "ngoai" / "ZaloSync" / "ZaloSync.exe"
        with patch.object(os, "startfile", create=True) as mo_gia:
            if exe.is_file():
                self.api("mo-cong-cu", {"module": "zalo_sync"})
                mo_gia.assert_called_once()
                self.assertTrue(str(mo_gia.call_args[0][0]).lower().endswith("zalosync.exe"))
            else:
                kq_mo = self.api("mo-cong-cu", {"module": "zalo_sync"}, trang_thai=400)
                self.assertIn("Chưa có Zalo Sync trong thư mục ngoai", kq_mo["loi"])
                mo_gia.assert_not_called()

    def test_bao_mat_token_origin_va_duong_dan(self):
        for dia_chi in ("so-cong-truong/ghi-tay", "zalo-sync/trang-thai"):
            self.api(dia_chi, token=False, trang_thai=403)
            self.api(dia_chi, headers={"X-Bo-Token": "sai"}, trang_thai=403)
            self.api(dia_chi, headers={"Origin": "http://evil.invalid"}, trang_thai=403)

        for dia_chi, body in (
            ("so-cong-truong/tai-len", self.tai_len_payload("DAILY_REPORT_20260410.md", b"x")),
            ("so-cong-truong/ghi-tay/tao", {"ngay": "2026-04-10", "gio": "08:00", "noi_dung": "A"}),
            ("so-cong-truong/ghi-tay/sua", {"id": "gt_1", "noi_dung": "B"}),
            ("so-cong-truong/ghi-tay/xoa", {"id": "gt_1"}),
        ):
            self.api(dia_chi, body, token=False, trang_thai=403)
            self.api(dia_chi, body, headers={"X-Bo-Token": "sai"}, trang_thai=403)
            self.api(dia_chi, body, headers={"Origin": "http://evil.invalid"}, trang_thai=403)

        # Đường dẫn thoát vùng bị từ chối
        self.api("cau-hinh", {"nhat_ky_zalo": "..\\ngoai_vung"}, trang_thai=400)
        self.api(
            "so-cong-truong/tai-len",
            self.tai_len_payload("..\\DAILY_REPORT_20260410.md", b"x"),
            trang_thai=400,
        )

    def test_thu_muc_zalo_nguoi_dung_tu_chon(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tam_ngoai:
            goc = Path(tam_ngoai).resolve()
            chon = goc / "Zalo report"
            chon.mkdir()
            (chon / "DAILY_REPORT_20260418.md").write_text(
                _bao_cao_that("2026-04-18"), encoding="utf-8"
            )
            # Thư mục tạm nằm dưới C:\Users (bị cấm chọn), nên dời hồ sơ và ổ hệ thống đi chỗ khác.
            with patch.dict(os.environ, {"USERPROFILE": str(goc / "ho_so"), "SystemDrive": "Q:"}):
                kq = self.api("cau-hinh", {"nhat_ky_zalo": str(chon)})
                self.assertEqual(kq["cau_hinh"]["nhat_ky_zalo"], str(chon))
                self.assertEqual(len(self.api("so-cong-truong")["nhat_ky"]), 4)
                tt = self.api("zalo-sync/trang-thai")
                self.assertEqual(tt["so_tep"], 1)
                self.assertTrue(tt["thu_muc_ton_tai"])
                # Chỉ mục nhật ký Zalo được đọc thư mục này, mục khác không được hưởng theo.
                self.api("cau-hinh", {"dung_de": str(chon)}, trang_thai=400)
                # Thư mục đã chọn bị đổi tên: trang Sổ công trường vẫn mở được, vẫn tải tay được.
                chon.rename(goc / "doi_ten")
                self.api("so-cong-truong")
                self.assertFalse(self.api("zalo-sync/trang-thai")["thu_muc_ton_tai"])
                self.api("so-cong-truong/tai-len", self.tai_len_payload(
                    "DAILY_REPORT_20260419.md", _bao_cao_that("2026-04-19").encode("utf-8")))

    def test_thu_muc_tin_cay_zalo_sync(self):
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as tam_ngoai:
            ho_so = Path(tam_ngoai).resolve()
            baocao = ho_so / "Documents" / "ZaloSync" / "baocao"
            baocao.mkdir(parents=True)
            con = baocao / "con_phu"
            con.mkdir()
            (baocao / "DAILY_REPORT_20260418.md").write_text(
                _bao_cao_that("2026-04-18"), encoding="utf-8"
            )
            (baocao / "ghi_chu_khac.txt").write_text("khong doc", encoding="utf-8")

            with patch.dict(os.environ, {"USERPROFILE": str(ho_so)}):
                # 1. Đúng đường dẫn (khác hoa/thường và dấu gạch) được chấp nhận cho nhat_ky_zalo
                duong_dan_chuan = str(ho_so / "documents" / "zalosync" / "BAOCAO").replace("\\", "/")
                kq_cfg = self.api("cau-hinh", {"nhat_ky_zalo": duong_dan_chuan})
                self.assertEqual(
                    os.path.normcase(kq_cfg["cau_hinh"]["nhat_ky_zalo"]),
                    os.path.normcase(str(baocao)),
                )
                kq_so = self.api("so-cong-truong")
                self.assertEqual(len(kq_so["nhat_ky"]), 4)
                tt = self.api("zalo-sync/trang-thai")
                self.assertEqual(tt["so_tep"], 1)
                self.assertTrue(tt["thu_muc_ton_tai"])
                # Chỉ đọc: không tạo thêm tệp trong thư mục tin cậy
                self.assertEqual(
                    sorted(p.name for p in baocao.iterdir()),
                    ["DAILY_REPORT_20260418.md", "con_phu", "ghi_chu_khac.txt"],
                )

                # 2. Thư mục cha, con, khác hoặc chứa .. bị từ chối
                for duong_sai in (
                    str(ho_so / "Documents" / "ZaloSync"),
                    str(ho_so / "Documents"),
                    str(con),
                    str(ho_so / "Documents" / "ZaloSync" / "baocao2"),
                    str(baocao) + "\\..\\baocao",
                ):
                    with self.subTest(duong_sai=duong_sai):
                        self.api("cau-hinh", {"nhat_ky_zalo": duong_sai}, trang_thai=400)

                # 3. Các khoá khác vẫn bị giới hạn như cũ
                for khoa in ("du_lieu", "tra_cuu", "cad", "dung_de"):
                    with self.subTest(khoa=khoa):
                        self.api("cau-hinh", {khoa: str(baocao)}, trang_thai=400)

            # 4. Junction / symlink tại baocao hoặc thư mục cha dưới USERPROFILE bị từ chối
            ho_so_link = Path(tam_ngoai).resolve() / "link_profile"
            dich_that = Path(tam_ngoai).resolve() / "dich_that"
            dich_that.mkdir(parents=True)
            cha_zalo = ho_so_link / "Documents" / "ZaloSync"
            cha_zalo.mkdir(parents=True)
            link_baocao = cha_zalo / "baocao"
            tao_duoc = False
            if os.name == "nt":
                r = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link_baocao), str(dich_that)],
                    capture_output=True,
                )
                tao_duoc = r.returncode == 0
            else:
                try:
                    os.symlink(dich_that, link_baocao)
                    tao_duoc = True
                except OSError:
                    tao_duoc = False
            if tao_duoc:
                with patch.dict(os.environ, {"USERPROFILE": str(ho_so_link)}):
                    self.api("cau-hinh", {"nhat_ky_zalo": str(link_baocao)}, trang_thai=400)
                if os.name == "nt":
                    subprocess.run(["cmd", "/c", "rmdir", str(link_baocao)], capture_output=True)
                else:
                    link_baocao.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
