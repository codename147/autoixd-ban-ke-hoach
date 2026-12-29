"""Kiểm thử Phase 2: hộp thoại duyệt thư mục Base Request & redesign Sổ tin công trường."""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from openpyxl import load_workbook

GOC = Path(__file__).resolve().parents[1]
if str(GOC) not in sys.path:
    sys.path.insert(0, str(GOC))

from app.may_chu import tao_may_chu
from tools import nhat_ky_cong_truong as nk


def _bao_cao_zalo_mau(ngay: str) -> str:
    d = "/".join(reversed(ngay.split("-")))
    return "\n".join(
        [
            f"# Báo cáo tổng hợp ngày {ngay}",
            "",
            "#### 📌 [nhom_a] Nhóm Cầu Km19",
            f'- `08:15 {d}` **NGUOI_A**: "Đổ bê tông bệ trụ T1 đạt 25 m3"',
            f'- `09:40 {d}` **NGUOI_B**: "Nghiệm thu cốt thép xà mũ T1 với TVGS"',
            "",
            "#### 📌 [nhom_b] Nhóm Hầm Km51",
            f'- `08:55 {d}` **NGUOI_C**: "Nhập vật tư 15 tấn thép D16 về kho"',
            "",
            "#### 📌 [nhom_chua_gan] Nhóm Chưa Gán",
            f'- `09:12 {d}` **NGUOI_D**: "Cảnh báo an toàn lao động sạt lở taluy Km21"',
            f'- `10:05 {d}` **NGUOI_E**: "Báo cáo tình hình thời tiết mưa nhẹ"',
        ]
    ) + "\n"


class TestPhase2(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_phase2_{uuid4().hex}"
        self.goc.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.goc, True)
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
            return kq

    # --- Việc 1: Endpoint duyệt thư mục ---

    def test_viec1_duyet_thu_muc_hop_le_va_chi_liet_ke_thu_muc_con(self):
        with tempfile.TemporaryDirectory() as tam:
            goc_tam = Path(tam).resolve()
            (goc_tam / "ThuMuc_B").mkdir()
            (goc_tam / "thu_muc_a").mkdir()
            (goc_tam / ".an_di").mkdir()
            (goc_tam / "tep_khong_hien.json").write_text("{}", encoding="utf-8")
            (goc_tam / "ghi_chu.txt").write_text("hello", encoding="utf-8")

            # Duyệt thư mục ngoài gốc dự án hoạt động bình thường
            kq = self.api(f"thu-muc/duyet?duong_dan={quote(str(goc_tam))}")
            self.assertEqual(Path(kq["duong_dan"]), goc_tam)
            self.assertEqual(Path(kq["cha"]), goc_tam.parent)
            # Chỉ trả tên thư mục con (đã lọc file và thư mục ẩn), sắp xếp không phân biệt hoa thường
            self.assertEqual(kq["thu_muc"], ["thu_muc_a", "ThuMuc_B"])
            self.assertIsInstance(kq.get("o_dia"), list)
            self.assertTrue(len(kq["o_dia"]) >= 1)

            # Đường dẫn rỗng -> trả về thư mục mặc định hợp lệ
            kq_mac_dinh = self.api("thu-muc/duyet")
            self.assertTrue(Path(kq_mac_dinh["duong_dan"]).is_dir())
            self.assertIsInstance(kq_mac_dinh["thu_muc"], list)

            # Gốc ổ đĩa -> cha là None
            goc_o = str(Path(goc_tam.anchor))
            kq_goc = self.api(f"thu-muc/duyet?duong_dan={quote(goc_o)}")
            self.assertEqual(kq_goc["duong_dan"], goc_o)
            self.assertIsNone(kq_goc["cha"])

    def test_duyet_mac_dinh_bo_qua_thu_muc_khong_doc_duoc(self):
        ho_so = self.goc / "ho_so"
        ho_so.mkdir()
        scandir = os.scandir

        def doc_thu_muc(duong_dan):
            if Path(duong_dan) == ho_so:
                raise PermissionError
            return scandir(duong_dan)

        with patch.object(Path, "home", return_value=ho_so), patch.object(os, "scandir", doc_thu_muc):
            kq = self.api("thu-muc/duyet")
            self.assertNotEqual(Path(kq["duong_dan"]), ho_so)
            self.api(f"thu-muc/duyet?duong_dan={quote(str(ho_so))}", trang_thai=400)

    def test_viec1_duyet_thu_muc_bao_loi_khong_ton_tai_tep_va_bao_mat(self):
        with tempfile.TemporaryDirectory() as tam:
            goc_tam = Path(tam).resolve()
            tep = goc_tam / "base_request_mau.json"
            tep.write_text("{}", encoding="utf-8")

            # 1. Đường dẫn không tồn tại -> HTTP 400 rõ ràng
            khong_co = goc_tam / "thu_muc_khong_ton_tai"
            kq_404 = self.api(f"thu-muc/duyet?duong_dan={quote(str(khong_co))}", trang_thai=400)
            self.assertIn("Không tìm thấy thư mục", kq_404["loi"])

            # 2. Đường dẫn là tệp (không phải thư mục) -> HTTP 400 rõ ràng
            kq_tep = self.api(f"thu-muc/duyet?duong_dan={quote(str(tep))}", trang_thai=400)
            self.assertIn("không phải thư mục", kq_tep["loi"])

            # 3. Chặn '..' và kiểm tra token/Origin
            kq_dotdot = self.api(
                f"thu-muc/duyet?duong_dan={quote(str(goc_tam) + os.sep + '..')}", trang_thai=400
            )
            self.assertIn("..", kq_dotdot["loi"])
            self.api("thu-muc/duyet", token=False, trang_thai=403)
            self.api("thu-muc/duyet", headers={"Origin": "http://evil.invalid"}, trang_thai=403)

            # 4. Chặn junction/symlink (nếu hệ thống cho tạo)
            dich_that = goc_tam / "dich_that"
            dich_that.mkdir()
            lien_ket = goc_tam / "lien_ket_ngoai"
            tao_duoc = False
            if os.name == "nt":
                r = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(lien_ket), str(dich_that)],
                    capture_output=True,
                )
                tao_duoc = r.returncode == 0
            else:
                try:
                    os.symlink(dich_that, lien_ket)
                    tao_duoc = True
                except OSError:
                    tao_duoc = False
            if tao_duoc:
                try:
                    kq_cha = self.api(f"thu-muc/duyet?duong_dan={quote(str(goc_tam))}")
                    self.assertNotIn("lien_ket_ngoai", kq_cha["thu_muc"])
                    self.api(f"thu-muc/duyet?duong_dan={quote(str(lien_ket))}", trang_thai=400)
                finally:
                    if os.name == "nt":
                        subprocess.run(["cmd", "/c", "rmdir", str(lien_ket)], capture_output=True)
                    else:
                        lien_ket.unlink(missing_ok=True)

    # --- Việc 2: Ma trận & Xuất Excel Bảng tổng hợp ---

    def test_viec2_dung_ma_tran_tong_hop_dung_tong_hang_va_cot(self):
        cong_truong = [
            {"id": "ct_cau", "ten": "Cầu Km19", "bat": True},
            {"id": "ct_ham", "ten": "Hầm Km51", "bat": True},
            {"id": "ct_tat", "ten": "Công trường tắt", "bat": False},
            {"id": "chua_phan", "ten": "Chưa phân công trường", "bat": True},
        ]
        nhat_ky = [
            {"ngay": "2026-12-07", "gio": "08:00", "nhom": "concrete", "cong_truong": "ct_cau", "nguon": "zalo"},
            {"ngay": "2026-12-07", "gio": "08:30", "nhom": "concrete", "cong_truong": "ct_cau", "nguon": "tay"},
            {"ngay": "2026-12-07", "gio": "09:00", "nhom": "accept", "cong_truong": "ct_cau", "nguon": "zalo"},
            {"ngay": "2026-12-07", "gio": "09:15", "nhom": "material", "cong_truong": "ct_ham", "nguon": "zalo"},
            {"ngay": "2026-12-07", "gio": "09:40", "nhom": "safety", "cong_truong": "chua_phan", "nguon": "zalo"},
            {"ngay": "2026-12-07", "gio": "10:00", "nhom": "other", "cong_truong": "chua_phan", "nguon": "tay"},
        ]

        mt = nk.dung_ma_tran_tong_hop(nhat_ky, cong_truong)
        self.assertEqual([h["id"] for h in mt["hang"]], ["ct_cau", "ct_ham", "chua_phan"])

        theo_id = {h["id"]: h for h in mt["hang"]}
        self.assertEqual(theo_id["ct_cau"]["dem"], {"concrete": 2, "accept": 1, "material": 0, "safety": 0, "other": 0})
        self.assertEqual(theo_id["ct_cau"]["tong"], 3)
        self.assertEqual(theo_id["ct_ham"]["dem"], {"concrete": 0, "accept": 0, "material": 1, "safety": 0, "other": 0})
        self.assertEqual(theo_id["ct_ham"]["tong"], 1)
        self.assertEqual(theo_id["chua_phan"]["dem"], {"concrete": 0, "accept": 0, "material": 0, "safety": 1, "other": 1})
        self.assertEqual(theo_id["chua_phan"]["tong"], 2)

        self.assertEqual(mt["tong_cot"], {"concrete": 2, "accept": 1, "material": 1, "safety": 1, "other": 1})
        self.assertEqual(mt["tong_cong"], 6)
        self.assertEqual(sum(h["tong"] for h in mt["hang"]), mt["tong_cong"])
        self.assertEqual(sum(mt["tong_cot"].values()), mt["tong_cong"])

    def test_viec2_xuat_excel_so_cong_truong_doc_lai_bang_openpyxl(self):
        thu_muc_zalo = self.goc / "zalo_nguon"
        thu_muc_zalo.mkdir()
        ngay = "2026-12-07"
        (thu_muc_zalo / "DAILY_REPORT_20261207.md").write_text(
            _bao_cao_zalo_mau(ngay), encoding="utf-8"
        )

        self.api("cau-hinh", {"du_lieu": str(self.goc), "nhat_ky_zalo": str(thu_muc_zalo)})
        cfg = self.api(
            "cau-hinh",
            {
                "cong_truong": [
                    {"ten": "Cầu Km19", "bat": True},
                    {"ten": "Hầm Km51", "bat": True},
                ]
            },
        )["cau_hinh"]
        id_cau, id_ham = cfg["cong_truong"][0]["id"], cfg["cong_truong"][1]["id"]
        self.api("cau-hinh", {"nhom_cong_truong": {"nhom_a": id_cau, "nhom_b": id_ham}})

        # Thêm 1 mục ghi tay cho Cầu Km19 (nhóm Đổ BT)
        self.api(
            "so-cong-truong/ghi-tay/tao",
            {
                "ngay": ngay,
                "gio": "11:30",
                "cong_truong": id_cau,
                "nhom_viec": "do_bt",
                "noi_dung": "Đổ bê tông thân trụ T2 bổ sung",
            },
        )

        # Tải dữ liệu qua GET trước (giống trình duyệt nạp vào bộ nhớ)
        da_tai = self.api("so-cong-truong")

        kq = self.api(
            "so-cong-truong/xuat-excel",
            {
                "ngay": ngay,
                "nhat_ky": da_tai["nhat_ky"],
                "cong_truong": da_tai["cong_truong"],
            },
        )
        self.assertEqual(
            kq["loai_noi_dung"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertEqual(kq["ten_tep"], f"so-cong-truong-tong-hop-{ngay}.xlsx")

        raw = base64.b64decode(kq["noi_dung_base64"], validate=True)
        wb = load_workbook(io.BytesIO(raw))
        try:
            ws = wb.active
            self.assertEqual(ws.title, "Bảng tổng hợp")
            rows = list(ws.iter_rows(values_only=True))
            self.assertEqual(rows[0][:2], ("Ngày", ngay))
            self.assertEqual(
                rows[1],
                ("Công trường", "Đổ BT", "Nghiệm thu", "Vật tư", "An toàn", "Khác", "Tổng"),
            )
            # Cầu Km19: 2 Đổ BT (1 Zalo + 1 tay), 1 Nghiệm thu -> Tổng 3
            self.assertEqual(rows[2], ("Cầu Km19", 2, 1, 0, 0, 0, 3))
            # Hầm Km51: 1 Vật tư -> Tổng 1
            self.assertEqual(rows[3], ("Hầm Km51", 0, 0, 1, 0, 0, 1))
            # Chưa phân công trường: 1 An toàn, 1 Khác -> Tổng 2
            self.assertEqual(rows[4], ("Chưa phân công trường", 0, 0, 0, 1, 1, 2))
            # Dòng tổng
            self.assertEqual(rows[5], ("Tổng", 2, 1, 1, 1, 1, 6))
        finally:
            wb.close()

        # Lọc riêng Cầu Km19 -> chỉ còn dòng Cầu Km19 và tổng = 3
        kq_loc = self.api(
            "so-cong-truong/xuat-excel",
            {
                "ngay": ngay,
                "nhat_ky": da_tai["nhat_ky"],
                "cong_truong": da_tai["cong_truong"],
                "ct": [id_cau],
            },
        )
        raw_loc = base64.b64decode(kq_loc["noi_dung_base64"], validate=True)
        wb_loc = load_workbook(io.BytesIO(raw_loc))
        try:
            rows_loc = list(wb_loc.active.iter_rows(values_only=True))
            self.assertEqual(len(rows_loc), 4)
            self.assertEqual(rows_loc[2], ("Cầu Km19", 2, 1, 0, 0, 0, 3))
            self.assertEqual(rows_loc[3], ("Tổng", 2, 1, 0, 0, 0, 3))
        finally:
            wb_loc.close()

        # Ngày sai định dạng -> 400; thiếu dữ liệu snapshot (ma_tran/nhat_ky) -> 400
        self.api(
            "so-cong-truong/xuat-excel",
            {"ngay": "khong-hop-le", "nhat_ky": []},
            trang_thai=400,
        )
        self.api("so-cong-truong/xuat-excel", {"ngay": ngay}, trang_thai=400)

    def test_viec2_vong2_excel_khong_lech_khi_nguon_doi_sau_get(self):
        thu_muc_zalo = self.goc / "zalo_nguon"
        thu_muc_zalo.mkdir()
        ngay = "2026-12-07"
        tep_zalo = thu_muc_zalo / "DAILY_REPORT_20261207.md"
        tep_zalo.write_text(_bao_cao_zalo_mau(ngay), encoding="utf-8")

        self.api("cau-hinh", {"du_lieu": str(self.goc), "nhat_ky_zalo": str(thu_muc_zalo)})
        cfg = self.api(
            "cau-hinh",
            {
                "cong_truong": [
                    {"ten": "Cầu Km19", "bat": True},
                    {"ten": "Hầm Km51", "bat": True},
                ]
            },
        )["cau_hinh"]
        id_cau, id_ham = cfg["cong_truong"][0]["id"], cfg["cong_truong"][1]["id"]
        self.api("cau-hinh", {"nhom_cong_truong": {"nhom_a": id_cau, "nhom_b": id_ham}})

        # 1. Load dữ liệu ban đầu qua GET (giả lập trạng thái đang hiển thị trên bảng)
        da_tai = self.api("so-cong-truong")
        self.assertEqual(len(da_tai["nhat_ky"]), 5)
        ma_tran_ban_dau = nk.dung_ma_tran_tong_hop(
            da_tai["nhat_ky"], da_tai["cong_truong"], ngay_loc=ngay
        )

        # 2. Thay đổi nguồn SAU GET: thêm 1 tin Zalo mới + 1 tin ghi tay mới
        tep_zalo.write_text(
            tep_zalo.read_text(encoding="utf-8")
            + '\n#### 📌 [nhom_a] Nhóm Cầu Km19\n'
            + '- `14:20 07/12/2026` **NGUOI_MOI**: "Đổ bê tông dầm ngang bổ sung 10 m3"\n',
            encoding="utf-8",
        )
        self.api(
            "so-cong-truong/ghi-tay/tao",
            {
                "ngay": ngay,
                "gio": "15:00",
                "cong_truong": id_ham,
                "nhom_viec": "an_toan",
                "noi_dung": "Cảnh báo an toàn mới sau khi người dùng mở trang",
            },
        )

        # Xác nhận nguồn mới thực sự đã tăng lên 7 mục nếu GET lại
        sau_doi = self.api("so-cong-truong")
        self.assertEqual(len(sau_doi["nhat_ky"]), 7)

        # 3a. Xuất Excel bằng payload nhat_ky đã load trước đó -> KHÔNG đổi theo tin mới
        kq_nk = self.api(
            "so-cong-truong/xuat-excel",
            {
                "ngay": ngay,
                "nhat_ky": da_tai["nhat_ky"],
                "cong_truong": da_tai["cong_truong"],
            },
        )
        wb_nk = load_workbook(io.BytesIO(base64.b64decode(kq_nk["noi_dung_base64"], validate=True)))
        try:
            rows_nk = list(wb_nk.active.iter_rows(values_only=True))
            self.assertEqual(rows_nk[2], ("Cầu Km19", 1, 1, 0, 0, 0, 2))
            self.assertEqual(rows_nk[3], ("Hầm Km51", 0, 0, 1, 0, 0, 1))
            self.assertEqual(rows_nk[4], ("Chưa phân công trường", 0, 0, 0, 1, 1, 2))
            self.assertEqual(rows_nk[5], ("Tổng", 1, 1, 1, 1, 1, 5))
        finally:
            wb_nk.close()

        # 3b. Xuất Excel bằng ma_tran dựng từ bản đã load trước đó -> khớp 100%
        kq_mt = self.api(
            "so-cong-truong/xuat-excel",
            {"ngay": ngay, "ma_tran": ma_tran_ban_dau},
        )
        wb_mt = load_workbook(io.BytesIO(base64.b64decode(kq_mt["noi_dung_base64"], validate=True)))
        try:
            rows_mt = list(wb_mt.active.iter_rows(values_only=True))
            self.assertEqual(rows_mt, rows_nk)
        finally:
            wb_mt.close()

        # Bảo toàn kiểm tra xác thực trên endpoint xuất Excel
        self.api(
            "so-cong-truong/xuat-excel",
            {"ngay": ngay, "ma_tran": ma_tran_ban_dau},
            token=False,
            trang_thai=403,
        )
        self.api(
            "so-cong-truong/xuat-excel",
            {"ngay": ngay, "ma_tran": ma_tran_ban_dau},
            headers={"Origin": "http://evil.invalid"},
            trang_thai=403,
        )

    @unittest.skipUnless(shutil.which("node"), "Cần Node để đối chiếu JS/PDF/Excel Vòng 2.")
    def test_viec2_vong2_dong_bo_bang_pdf_excel_khi_chon_rong_va_kpi_loc_cong_truong(self):
        js_script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const appDir = path.resolve(process.argv[1]);
const elements = new Map();
function makeNode(tag = 'div', id = '') {
  const attrs = new Map();
  const listeners = new Map();
  const children = [];
  let html = '';
  const node = {
    tagName: tag.toUpperCase(),
    id, value: '', textContent: '', hidden: false, disabled: false, checked: false, open: false,
    dataset: {}, style: {}, validity: { valid: true }, valueAsNumber: 0, files: [],
    options: [{}],
    className: '', firstElementChild: null, lastElementChild: { dataset: {}, textContent: '' },
    children,
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener() {},
    dispatch(type, event = {}) {
      for (const fn of (listeners.get(type) || [])) fn({ target: node, preventDefault() {}, stopPropagation() {}, ...event });
    },
    querySelector(sel) {
      const tagSel = sel.toLowerCase();
      function walk(n) {
        for (const c of (n.children || [])) {
          if (c.tagName && c.tagName.toLowerCase() === tagSel) return c;
          const sub = walk(c);
          if (sub) return sub;
        }
        return null;
      }
      return walk(node) || makeNode();
    },
    querySelectorAll(sel) {
      if (sel === '.metric-link') return [makeNode(), makeNode(), makeNode(), makeNode()];
      if (sel === '.task-list') return [makeNode(), makeNode()];
      return [];
    },
    closest() { return null; }, contains() { return false; },
    append(...items) { children.push(...items); },
    replaceChildren(...items) { children.length = 0; children.push(...items); },
    insertAdjacentHTML() {},
    reset() {}, focus() {}, click() { node.dispatch('click'); }, remove() {},
    showModal() { node.open = true; },
    close() { node.open = false; }
  };
  if (id) elements.set(id, node);
  return node;
}

const bodyNode = makeNode('body');
const doc = {
  documentElement: makeNode('html', 'html'),
  body: bodyNode,
  querySelector: () => makeNode(),
  querySelectorAll: () => [],
  getElementById: id => elements.get(id) || makeNode('div', id),
  createElement: tag => makeNode(tag),
  createDocumentFragment: () => ({ append() {} }),
  addEventListener() {},
  activeElement: null
};
const exportedPayloads = [];
const ctx = {
  document: doc,
  window: { addEventListener() {}, napCauHinhAI: null, printCalled: 0, print() { this.printCalled += 1; } },
  location: { hash: '', protocol: 'file:', origin: 'null' },
  history: { state: null, replaceState() {}, pushState() {}, back() {} },
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  localStorage: { getItem: () => null, setItem() {} },
  sessionStorage: { getItem: () => null, setItem() {} },
  AbortSignal: { timeout: () => ({}) },
  Option: function Option(text, value) { return { text, value }; },
  Blob: function Blob(parts, opts) { this.parts = parts; this.opts = opts; },
  URL: { createObjectURL: () => 'blob:test', revokeObjectURL() {} },
  atob: s => Buffer.from(s, 'base64').toString('binary'),
  Intl, Map, Set, Symbol, Number, String, Boolean, Array, Object, Date, Math, JSON,
  Promise, Error, setTimeout, clearTimeout, queueMicrotask, encodeURIComponent, Uint8Array
};
vm.createContext(ctx);
vm.runInContext(
  fs.readFileSync(path.join(appDir, 'dinh_tuyen_module.js'), 'utf8') + '\n' +
  fs.readFileSync(path.join(appDir, 'giao_dien.js'), 'utf8'),
  ctx
);

function readTableNode(tbody, tfoot) {
  const bodyRows = (tbody.children || []).map(tr => (tr.children || []).map(td => td.textContent));
  const footRows = (tfoot.children || []).map(tr => (tr.children || []).map(td => td.textContent));
  return { bodyRows, footRows };
}

function readPrintTable() {
  const area = doc.getElementById('log-print-area');
  const tbl = area.children.find(c => c.tagName === 'TABLE');
  assert.ok(tbl, 'Vùng in PDF phải có bảng tổng hợp');
  const tbody = tbl.children.find(c => c.tagName === 'TBODY');
  const tfoot = tbl.children.find(c => c.tagName === 'TFOOT');
  return readTableNode(tbody, tfoot);
}

(async () => {
  ctx.api = async (endpoint, data) => {
    if (endpoint === 'so-cong-truong/xuat-excel') {
      exportedPayloads.push(JSON.parse(JSON.stringify(data)));
      return {
        ten_tep: 'so-cong-truong-tong-hop.xlsx',
        loai_noi_dung: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        noi_dung_base64: Buffer.from('PK').toString('base64')
      };
    }
    return {};
  };

  const sites = [
    { id: 'ct_a', ten: 'Cầu Km19', bat: true },
    { id: 'ct_b', ten: 'Hầm Km51', bat: true }
  ];
  const fullJournal = [
    { ngay: '2026-12-07', gio: '08:10', nguon: 'zalo', nhom: 'concrete', cong_truong: 'ct_a', noi_dung: 'Đổ BT trụ T1' },
    { ngay: '2026-12-07', gio: '08:40', nguon: 'zalo', nhom: 'safety', cong_truong: 'ct_b', noi_dung: 'Cảnh báo sạt lở Hầm Km51' },
    { ngay: '2026-12-07', gio: '09:05', nguon: 'tay', nhom: 'material', cong_truong: 'ct_b', noi_dung: 'Nhập thép Hầm Km51' },
    { ngay: '2026-12-07', gio: '09:30', nguon: 'zalo', nhom: 'other', cong_truong: 'chua_phan', noi_dung: 'Báo cáo chưa phân công' }
  ];

  vm.runInContext('live = true;', ctx);
  ctx.__initData = { sites, fullJournal };
  vm.runInContext(`
    liveSites = __initData.sites;
    journal = __initData.fullJournal;
    liveHasUnassigned = true;
    selectedSiteIds = ['ct_a', 'ct_b', 'chua_phan'];
    activeLogGroup = '';
    logViewMode = 'summary';
  `, ctx);
  doc.getElementById('log-date').value = '2026-12-07';

  // --- Ca 1: Đầy đủ công trường + có mục chưa phân ---
  ctx.filterLog();
  ctx.printLogSummaryPdf();
  await ctx.exportLogSummaryExcel();
  const fullTable = readTableNode(doc.getElementById('log-summary-body'), doc.getElementById('log-summary-foot'));
  const fullPdf = readPrintTable();
  assert.deepEqual(fullTable, fullPdf);
  const payloadFull = exportedPayloads.pop();

  // --- Ca 2: Chọn rỗng công trường (bỏ chọn hết trong dropdown) ---
  vm.runInContext('selectedSiteIds = [];', ctx);
  ctx.filterLog();
  ctx.printLogSummaryPdf();
  await ctx.exportLogSummaryExcel();
  const emptyTable = readTableNode(doc.getElementById('log-summary-body'), doc.getElementById('log-summary-foot'));
  const emptyPdf = readPrintTable();
  assert.deepEqual(emptyTable, emptyPdf);
  // Không xuất hiện hàng "Chưa phân công trường" bằng 0 trong bảng hay PDF
  assert.equal(emptyTable.bodyRows.length, 1);
  assert.equal(emptyTable.bodyRows[0][0], 'Không có dữ liệu phù hợp.');
  assert.deepEqual(emptyTable.footRows[0], ['Tổng', '0', '0', '0', '0', '0', '0']);
  const payloadEmpty = exportedPayloads.pop();
  assert.deepEqual(payloadEmpty.ma_tran.hang, []);
  assert.equal(payloadEmpty.ma_tran.tong_cong, 0);

  // --- Ca 3: Tất cả mục đều đã phân vào ct_a/ct_b (0 mục chưa phân) dù dropdown vẫn có chua_phan ---
  ctx.__assignedOnly = fullJournal.filter(x => x.cong_truong !== 'chua_phan');
  vm.runInContext(`
    journal = __assignedOnly;
    selectedSiteIds = ['ct_a', 'ct_b', 'chua_phan'];
  `, ctx);
  ctx.filterLog();
  ctx.printLogSummaryPdf();
  await ctx.exportLogSummaryExcel();
  const noUnassignedTable = readTableNode(doc.getElementById('log-summary-body'), doc.getElementById('log-summary-foot'));
  const noUnassignedPdf = readPrintTable();
  assert.deepEqual(noUnassignedTable, noUnassignedPdf);
  assert.deepEqual(noUnassignedTable.bodyRows.map(r => r[0]), ['Cầu Km19', 'Hầm Km51']);
  const payloadNoUnassigned = exportedPayloads.pop();
  assert.deepEqual(payloadNoUnassigned.ma_tran.hang.map(h => h.id), ['ct_a', 'ct_b']);

  // --- Ca 4: Không khai báo công trường nào (opts rỗng) nhưng có mục chưa phân ---
  vm.runInContext(`
    liveSites = [];
    liveHasUnassigned = false;
    journal = [
      { ngay: '2026-12-07', gio: '08:00', nguon: 'zalo', nhom: 'safety', noi_dung: 'Tin không gán' },
      { ngay: '2026-12-07', gio: '09:00', nguon: 'zalo', nhom: 'other', noi_dung: 'Tin khác không gán' }
    ];
    selectedSiteIds = [];
  `, ctx);
  ctx.filterLog();
  ctx.printLogSummaryPdf();
  await ctx.exportLogSummaryExcel();
  const legacyTable = readTableNode(doc.getElementById('log-summary-body'), doc.getElementById('log-summary-foot'));
  const legacyPdf = readPrintTable();
  assert.deepEqual(legacyTable, legacyPdf);
  assert.deepEqual(legacyTable.bodyRows.map(r => r[0]), ['Chưa phân công trường']);
  const payloadLegacy = exportedPayloads.pop();
  assert.deepEqual(payloadLegacy.ma_tran.hang.map(h => h.id), ['chua_phan']);

  // --- Ca 5: Kiểm tra phạm vi KPI khi bấm (Điểm 3) ---
  vm.runInContext(`
    liveSites = __initData.sites;
    journal = __initData.fullJournal;
    liveHasUnassigned = true;
    selectedSiteIds = ['ct_a'];
    activeLogGroup = '';
    logViewMode = 'summary';
  `, ctx);
  ctx.filterLog();
  // KPI An toàn đếm toàn ngày = 1 (nằm ở ct_b), dù đang lọc riêng ct_a
  assert.equal(doc.getElementById('log-kpi-safety-val').textContent, '1');
  // Bấm KPI An toàn -> phải mở rộng công trường về Tất cả, lọc safety, chuyển timeline, KHÔNG rỗng
  doc.getElementById('log-kpi-safety').click();
  assert.equal(vm.runInContext('activeLogGroup', ctx), 'safety');
  assert.equal(vm.runInContext('logViewMode', ctx), 'timeline');
  assert.deepEqual(
    JSON.parse(JSON.stringify(vm.runInContext('selectedSiteIds', ctx))),
    ['ct_a', 'ct_b', 'chua_phan']
  );
  const safetyTimelineItems = doc.getElementById('timeline').children;
  assert.equal(safetyTimelineItems.length, 1);
  assert.notEqual(safetyTimelineItems[0].textContent, 'Không có mục nhật ký khớp bộ lọc.');

  // Đặt lại lọc đơn lẻ ct_a và nhóm concrete, rồi bấm KPI Công trường hoạt động
  vm.runInContext(`
    selectedSiteIds = ['ct_a'];
    activeLogGroup = 'concrete';
    logViewMode = 'summary';
  `, ctx);
  ctx.filterLog();
  assert.equal(doc.getElementById('log-kpi-sites-val').textContent, '2/2');
  doc.getElementById('log-kpi-sites').click();
  assert.equal(vm.runInContext('activeLogGroup', ctx), '');
  assert.equal(vm.runInContext('logViewMode', ctx), 'sites');
  assert.deepEqual(
    JSON.parse(JSON.stringify(vm.runInContext('selectedSiteIds', ctx))),
    ['ct_a', 'ct_b', 'chua_phan']
  );
  const siteCardIds = doc.getElementById('log-site-cards').children.map(c => c.dataset.siteId);
  assert.ok(siteCardIds.includes('ct_a'), 'Phải có card ct_a');
  assert.ok(siteCardIds.includes('ct_b'), 'Phải có card ct_b khi mở rộng từ lọc đơn lẻ ct_a');

  process.stdout.write(JSON.stringify({
    fullTable,
    payloadFull,
    emptyTable,
    payloadEmpty,
    noUnassignedTable,
    payloadNoUnassigned,
    legacyTable,
    payloadLegacy
  }));
})().catch(err => {
  console.error(err);
  process.exit(1);
});
"""
        kq = subprocess.run(
            [shutil.which("node"), "-e", js_script, str(GOC / "app")],
            capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(kq.returncode, 0, kq.stderr)
        js_out = json.loads(kq.stdout)

        def doc_excel_tu_payload(payload):
            res = self.api("so-cong-truong/xuat-excel", payload)
            wb = load_workbook(io.BytesIO(base64.b64decode(res["noi_dung_base64"], validate=True)))
            try:
                rows = list(wb.active.iter_rows(values_only=True))
                return rows
            finally:
                wb.close()

        # 1. Đối chiếu trực tiếp từng ô giữa bảng JS/PDF và Excel thực (ca đầy đủ)
        rows_full = doc_excel_tu_payload(js_out["payloadFull"])
        self.assertEqual(
            [[str(x) for x in r] for r in rows_full[2:-1]],
            js_out["fullTable"]["bodyRows"],
        )
        self.assertEqual(
            [str(x) for x in rows_full[-1]],
            js_out["fullTable"]["footRows"][0],
        )

        # 2. Ca chọn rỗng công trường: bảng, PDF và Excel (cả qua ma_tran lẫn qua nhat_ky + ct=[]) đều KHÔNG có hàng "Chưa phân công trường"
        rows_empty = doc_excel_tu_payload(js_out["payloadEmpty"])
        self.assertEqual(len(rows_empty), 3)  # Ngày, tiêu đề, Tổng
        self.assertEqual(rows_empty[2], ("Tổng", 0, 0, 0, 0, 0, 0))

        rows_empty_py = doc_excel_tu_payload(
            {
                "ngay": "2026-12-07",
                "nhat_ky": [
                    {"ngay": "2026-12-07", "nhom": "concrete", "cong_truong": "ct_a"},
                    {"ngay": "2026-12-07", "nhom": "other", "cong_truong": "chua_phan"},
                ],
                "cong_truong": [
                    {"id": "ct_a", "ten": "Cầu Km19", "bat": True},
                    {"id": "chua_phan", "ten": "Chưa phân công trường", "bat": True},
                ],
                "ct": [],
            }
        )
        self.assertEqual(rows_empty_py, rows_empty)

        # 3. Ca không có mục chưa phân: bảng, PDF và Excel đều bỏ hàng "Chưa phân công trường"
        rows_no_unassigned = doc_excel_tu_payload(js_out["payloadNoUnassigned"])
        self.assertEqual([r[0] for r in rows_no_unassigned[2:-1]], ["Cầu Km19", "Hầm Km51"])
        self.assertEqual(
            [[str(x) for x in r] for r in rows_no_unassigned[2:-1]],
            js_out["noUnassignedTable"]["bodyRows"],
        )

        # 4. Ca không khai báo công trường nhưng có 2 mục chưa phân: bảng, PDF và Excel đều có hàng "Chưa phân công trường"
        rows_legacy = doc_excel_tu_payload(js_out["payloadLegacy"])
        self.assertEqual(rows_legacy[2], ("Chưa phân công trường", 0, 0, 0, 1, 1, 2))
        self.assertEqual(rows_legacy[3], ("Tổng", 0, 0, 0, 1, 1, 2))

    # --- Kiểm thử JS thật trong Node VM cho cả Việc 1 và Việc 2 ---

    @unittest.skipUnless(shutil.which("node"), "Cần Node để kiểm thử hàm JS Phase 2.")
    def test_viec1_va_viec2_ham_js_kpi_ma_tran_va_hop_thoai_duyet(self):
        js_script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const appDir = path.resolve(process.argv[1]);
const elements = new Map();
function makeNode(id = '') {
  const attrs = new Map();
  const listeners = new Map();
  const children = [];
  let html = '';
  const node = {
    id, value: '', textContent: '', hidden: false, disabled: false, checked: false, open: false,
    dataset: {}, style: {}, validity: { valid: true }, valueAsNumber: 0, files: [],
    options: [{}],
    className: '', firstElementChild: null, lastElementChild: { dataset: {}, textContent: '' },
    children,
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener() {},
    dispatch(type, event = {}) {
      for (const fn of (listeners.get(type) || [])) fn({ target: node, preventDefault() {}, stopPropagation() {}, ...event });
    },
    querySelector() { return makeNode(); },
    querySelectorAll(sel) {
      if (sel === '.metric-link') return [makeNode(), makeNode(), makeNode(), makeNode()];
      if (sel === '.task-list') return [makeNode(), makeNode()];
      return [];
    },
    closest() { return null; }, contains() { return false; },
    append(...items) { children.push(...items); },
    replaceChildren(...items) { children.length = 0; children.push(...items); },
    insertAdjacentHTML() {},
    reset() {}, focus() {}, click() { node.dispatch('click'); }, remove() {},
    showModal() { node.open = true; },
    close() { node.open = false; }
  };
  if (id) elements.set(id, node);
  return node;
}
const doc = {
  documentElement: makeNode('html'),
  querySelector: () => makeNode(),
  querySelectorAll: () => [],
  getElementById: id => elements.get(id) || makeNode(id),
  createElement: () => makeNode(),
  createDocumentFragment: () => ({ append() {} }),
  addEventListener() {},
  activeElement: null
};
const ctx = {
  document: doc,
  window: { addEventListener() {}, napCauHinhAI: null, printCalled: 0, print() { this.printCalled += 1; } },
  location: { hash: '', protocol: 'file:', origin: 'null' },
  history: { state: null, replaceState() {}, pushState() {}, back() {} },
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  localStorage: { getItem: () => null, setItem() {} },
  sessionStorage: { getItem: () => null, setItem() {} },
  AbortSignal: { timeout: () => ({}) },
  Option: function Option(text, value) { return { text, value }; },
  Intl, Map, Set, Symbol, Number, String, Boolean, Array, Object, Date, Math, JSON,
  Promise, Error, setTimeout, clearTimeout, queueMicrotask, encodeURIComponent
};
vm.createContext(ctx);
vm.runInContext(
  fs.readFileSync(path.join(appDir, 'dinh_tuyen_module.js'), 'utf8') + '\n' +
  fs.readFileSync(path.join(appDir, 'giao_dien.js'), 'utf8'),
  ctx
);

(async () => {
  // --- Phần A: 4 hàm KPI và ma trận Sổ tin công trường ---
  const sites = [
    { id: 'ct_1', ten: 'Cầu Km19', bat: true },
    { id: 'ct_2', ten: 'Hầm Km51', bat: true },
    { id: 'ct_3', ten: 'Nút giao Km60', bat: true },
    { id: 'ct_off', ten: 'Công trường tắt', bat: false },
    { id: 'chua_phan', ten: 'Chưa phân công trường', bat: true }
  ];
  const dayItems = [
    { ngay: '2026-12-07', gio: '08:10', nguon: 'zalo', nhom: 'concrete', cong_truong: 'ct_1', noi_dung: 'Đổ BT cọc' },
    { ngay: '2026-12-07', gio: '08:40', nguon: 'tay', nhom: 'concrete', cong_truong: 'ct_1', noi_dung: 'Bổ sung đổ BT' },
    { ngay: '2026-12-07', gio: '09:00', nguon: 'zalo', nhom: 'accept', cong_truong: 'ct_2', noi_dung: 'Nghiệm thu K95' },
    { ngay: '2026-12-07', gio: '09:12', nguon: 'zalo', nhom: 'safety', cong_truong: 'chua_phan', noi_dung: 'Cảnh báo sạt lở' },
    { ngay: '2026-12-07', gio: '09:40', nguon: 'tay', nhom: 'safety', cong_truong: 'chua_phan', noi_dung: 'Nhắc đeo dây an toàn' },
    { ngay: '2026-12-07', gio: '07:50', nguon: 'zalo', nhom: 'material', cong_truong: 'ct_1', noi_dung: 'Nhập thép D18' },
    { ngay: '2026-12-07', gio: '10:05', nguon: 'zalo', nhom: 'other', cong_truong: 'ct_2', noi_dung: 'Họp giao ban' }
  ];

  // KPI 1: Tổng + Zalo / ghi tay
  const kpiTotal = ctx.calcLogKpiTotal(dayItems);
  assert.equal(kpiTotal.total, 7);
  assert.equal(kpiTotal.zalo, 5);
  assert.equal(kpiTotal.manual, 2);

  // KPI 2: An toàn / Cảnh báo
  const kpiSafety = ctx.calcLogKpiSafety(dayItems);
  assert.equal(kpiSafety.count, 2);

  // KPI 3: Công trường hoạt động (ct_1 và ct_2 có mục / 3 công trường đang bật; bỏ qua ct_off và chua_phan)
  const kpiSites = ctx.calcLogKpiActiveSites(dayItems, sites);
  assert.equal(kpiSites.active, 2);
  assert.equal(kpiSites.total, 3);
  assert.equal(kpiSites.percent, 67);

  // KPI 4: Chưa phân công trường + giờ mới nhất
  const kpiUnassigned = ctx.calcLogKpiUnassigned(dayItems);
  assert.equal(kpiUnassigned.count, 2);
  assert.equal(kpiUnassigned.latestTime, '09:40');

  // Ma trận Công trường x Nhóm việc
  const matrix = ctx.buildLogSummaryMatrix(
    dayItems,
    sites.filter(s => s.bat !== false)
  );
  assert.equal(matrix.columns.length, 5);
  assert.equal(matrix.rows.length, 4); // ct_1, ct_2, ct_3, chua_phan
  const byId = new Map(matrix.rows.map(r => [r.id, r]));
  assert.equal(byId.get('ct_1').counts.concrete, 2);
  assert.equal(byId.get('ct_1').counts.material, 1);
  assert.equal(byId.get('ct_1').total, 3);
  assert.equal(byId.get('ct_2').counts.accept, 1);
  assert.equal(byId.get('ct_2').counts.other, 1);
  assert.equal(byId.get('ct_2').total, 2);
  assert.equal(byId.get('ct_3').total, 0);
  assert.equal(byId.get('chua_phan').counts.safety, 2);
  assert.equal(byId.get('chua_phan').total, 2);
  assert.equal(matrix.colTotals.concrete, 2);
  assert.equal(matrix.colTotals.accept, 1);
  assert.equal(matrix.colTotals.material, 1);
  assert.equal(matrix.colTotals.safety, 2);
  assert.equal(matrix.colTotals.other, 1);
  assert.equal(matrix.grandTotal, 7);

  // Mặc định chế độ xem Sổ tin công trường là 'summary' (Bảng tổng hợp)
  assert.equal(vm.runInContext('logViewMode', ctx), 'summary');

  // Bấm KPI An toàn -> lọc nhóm 'safety' và chuyển sang 'timeline'
  doc.getElementById('log-kpi-safety').click();
  assert.equal(vm.runInContext('activeLogGroup', ctx), 'safety');
  assert.equal(vm.runInContext('logViewMode', ctx), 'timeline');

  // Bấm nút In / Lưu PDF -> gọi window.print()
  doc.getElementById('log-export-pdf').click();
  assert.equal(ctx.window.printCalled, 1);

  // --- Phần B: Hộp thoại duyệt thư mục (Việc 1) ---
  const crumbs = ctx.splitPathBreadcrumbs('F:\\A\\B_C\\autoixd_work');
  assert.deepEqual(
    JSON.parse(JSON.stringify(crumbs.map(c => [c.label, c.path]))),
    [
      ['F:\\', 'F:\\'],
      ['A', 'F:\\A'],
      ['B_C', 'F:\\A\\B_C'],
      ['autoixd_work', 'F:\\A\\B_C\\autoixd_work']
    ]
  );

  const apiCalls = [];
  ctx.api = async (endpoint, data) => {
    apiCalls.push({ endpoint, data });
    if (endpoint.startsWith('thu-muc/duyet')) {
      return {
        duong_dan: 'F:\\DuAn\\BaseJSON',
        cha: 'F:\\DuAn',
        thu_muc: ['SubA', 'SubB'],
        o_dia: ['C:\\', 'F:\\']
      };
    }
    return {};
  };

  vm.runInContext('live = true;', ctx);
  doc.getElementById('base-auto-dir').value = '';
  doc.getElementById('base-auto-browse').click();
  await new Promise(r => setTimeout(r, 10));
  assert.equal(doc.getElementById('folder-dialog').open, true);
  assert.equal(doc.getElementById('folder-selected-path').textContent, 'F:\\DuAn\\BaseJSON');
  assert.equal(doc.getElementById('folder-dialog-choose').disabled, false);

  // Bấm "Chọn thư mục này": điền vào #base-auto-dir, đóng hộp thoại, KHÔNG tự gọi lưu cấu hình
  doc.getElementById('folder-dialog-choose').click();
  assert.equal(doc.getElementById('folder-dialog').open, false);
  assert.equal(doc.getElementById('base-auto-dir').value, 'F:\\DuAn\\BaseJSON');
  assert.equal(apiCalls.filter(c => c.endpoint === 'cau-hinh').length, 0);

  // Mở lại rồi bấm "Huỷ": giữ nguyên #base-auto-dir
  doc.getElementById('base-auto-dir').value = 'F:\\GiuNguyen';
  doc.getElementById('base-auto-browse').click();
  await new Promise(r => setTimeout(r, 10));
  doc.getElementById('folder-dialog-cancel').click();
  assert.equal(doc.getElementById('folder-dialog').open, false);
  assert.equal(doc.getElementById('base-auto-dir').value, 'F:\\GiuNguyen');
})().catch(err => {
  console.error(err);
  process.exit(1);
});
"""
        kq = subprocess.run(
            [shutil.which("node"), "-e", js_script, str(GOC / "app")],
            capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(kq.returncode, 0, kq.stderr)

    def test_kiem_tinh_html_css_js_phase2(self):
        html = (GOC / "app" / "index.html").read_text(encoding="utf-8")
        css = (GOC / "app" / "giao_dien.css").read_text(encoding="utf-8")
        js = (GOC / "app" / "giao_dien.js").read_text(encoding="utf-8")

        self.assertIn('id="folder-dialog"', html)
        self.assertIn('class="print-only-table"', html)
        self.assertIn("@media print", css)
        self.assertIn(".print-only-table", css)
        self.assertIn("base-auto-browse", js)
        self.assertIn("Duyệt...", js)
        self.assertIn("log-group-chips", js)
        self.assertIn("log-export-xlsx", js)
        self.assertIn("log-export-pdf", js)
        self.assertIn("Sổ tin công trường", js)
        self.assertIn("In / Lưu PDF", js)
        self.assertIn("so-cong-truong/xuat-excel", js)
        self.assertNotIn('id="log-group"', js)
        self.assertIn("CHỈ ĐỌC", js)


if __name__ == "__main__":
    unittest.main()
