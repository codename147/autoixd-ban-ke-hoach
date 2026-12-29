"""Kiểm thử Phase 1: đọc bảng Excel/Word (Hạng mục, Thanh toán) và tự tìm JSON Base Request."""
import base64
import json
import os
import shutil
import subprocess
import sys
import unittest
from datetime import datetime
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4


GOC = Path(__file__).resolve().parents[1]
if str(GOC) not in sys.path:
    sys.path.insert(0, str(GOC))

from app.may_chu import LoiNguoiDung, UngDung, tao_may_chu

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


class TestPhase1(unittest.TestCase):
    def setUp(self):
        self.goc = GOC / "out" / f"test_phase1_{uuid4().hex}"
        self.goc.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.goc, True)
        self.tep_cau_hinh = self.goc / "cau_hinh.json"
        self.phien = self.goc / "phien"
        self.may_chu = tao_may_chu(0, cau_hinh=self.tep_cau_hinh, phien=self.phien)
        self.addCleanup(self.may_chu.server_close)
        self.thread = Thread(target=self.may_chu.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.dung_may_chu)
        self.host = f"127.0.0.1:{self.may_chu.server_port}"
        self.http = build_opener(ProxyHandler({}))
        self.token = self.may_chu.ung_dung.token

    def dung_may_chu(self):
        self.may_chu.shutdown()
        self.thread.join(2)

    def gui(self, dia_chi, du_lieu=None):
        data = None
        tieu_de = {"X-Bo-Token": self.token}
        if du_lieu is not None:
            data = json.dumps(du_lieu, ensure_ascii=False).encode("utf-8")
            tieu_de["Content-Type"] = "application/json"
        yeu_cau = Request(f"http://{self.host}{dia_chi}", data=data, headers=tieu_de)
        try:
            phan_hoi = self.http.open(yeu_cau, timeout=15)
        except HTTPError as exc:
            phan_hoi = exc
        with phan_hoi:
            text = phan_hoi.read().decode("utf-8")
            return phan_hoi.code, json.loads(text)

    def api(self, dia_chi, du_lieu=None, *, trang_thai=200):
        ma, kq = self.gui("/api/" + dia_chi, du_lieu)
        self.assertEqual(ma, trang_thai, kq)
        self.assertIs(kq["ok"], ma == 200)
        return kq

    def tai_len(self, ten: str, noi_dung: bytes):
        return {"tai_len": {"ten": ten, "base64": base64.b64encode(noi_dung).decode("ascii")}}

    # --- Mục 2: Hạng mục Excel / Word / JSON ---

    def test_base_request_xep_tep_dinh_kem(self):
        tai = self.goc / "tai"
        tai.mkdir()
        self.may_chu.ung_dung.thu_muc_tai_ve = tai
        self.api("base-request/xep-tep", {}, trang_thai=400)  # đang tắt
        self.api("cau-hinh", {"base_request_bat": True})
        self.api("base-request/xep-tep", {}, trang_thai=400)  # chưa có lượt tải
        ma = "BR_20301204080910_7_01.pdf"
        (tai / ma).write_bytes(b"abc")
        (tai / "base_tep_20301204080910.json").write_text(json.dumps({
            "schema": "base_tep.v1", "luot": "20301204080910", "canh_bao": [],
            "muc": [{"id": "7", "tieu_de": "Đề xuất", "tep": [{"ma": ma, "ten": "Tờ trình.pdf", "byte": 3}]}],
        }), encoding="utf-8")
        kq = self.api("base-request/xep-tep", {})
        self.assertEqual((kq["tong"], kq["da_xep"], kq["thieu"]), (1, 1, []))
        self.assertEqual((Path(kq["thu_muc"]) / "7 - Đề xuất" / "Tờ trình.pdf").read_bytes(), b"abc")
        self.api("cau-hinh", {"base_request_thu_muc_tep": str(self.goc / "khong_co")}, trang_thai=400)
        self.api("cau-hinh", {"base_request_thu_muc_tep": "C:\\Windows"}, trang_thai=400)

    def test_muc5_base_request_tu_tim_json(self):
        # 1. Chưa cấu hình -> {"tep": None}
        kq0 = self.api("base-request/tu-tim")
        self.assertIsNone(kq0["tep"])

        # 2. Thư mục có 2 file base_request_*.json + file khác + file trong thư mục con
        thu_muc = self.goc / "auto_base"
        thu_muc.mkdir()
        (thu_muc / "khac.json").write_text("{}", encoding="utf-8")
        sub = thu_muc / "con_phu"
        sub.mkdir()
        (sub / "base_request_con.json").write_text("{}", encoding="utf-8")

        cu = thu_muc / "base_request_cu.json"
        moi = thu_muc / "base_request_moi.json"
        mau_v2 = {
            "schema": "base_request.v2",
            "ngay_lay": "2030-01-04T10:00:00",
            "yeu_cau": [
                {
                    "id": "501",
                    "link": "https://request.base.vn/home?request=501",
                    "tieu_de": "Đề xuất tự nạp",
                    "nguoi_tao": "Người tạo mẫu",
                    "nhom": "Nhóm A",
                    "trang_thai": "Chờ duyệt",
                    "thoi_gian_tao": "2030-01-01T09:00:00",
                    "cap_nhat": "2030-01-02T10:00:00",
                    "han": "2030-01-10",
                    "noi_dung": "Nội dung mẫu",
                    "nguoi_xet_duyet": ["Người duyệt A"],
                    "so_thao_luan": 0,
                    "so_dinh_kem_thao_luan": 0,
                    "tep": [],
                    "thao_luan": [],
                    "moc": [],
                }
            ],
        }
        cu.write_text(json.dumps(mau_v2, ensure_ascii=False), encoding="utf-8")
        moi.write_text(json.dumps(mau_v2, ensure_ascii=False), encoding="utf-8")
        os.utime(cu, (1_700_000_000, 1_700_000_000))
        os.utime(moi, (1_700_001_000, 1_700_001_000))
        os.utime(sub / "base_request_con.json", (1_700_009_000, 1_700_009_000))

        self.api("cau-hinh", {"base_request_bat": True, "base_request_thu_muc_tu_dong": str(thu_muc)})
        kq = self.api("base-request/tu-tim")
        self.assertEqual(kq["tep"], "base_request_moi.json")
        self.assertEqual(Path(kq["duong_dan"]), moi.resolve())
        self.assertIsInstance(datetime.fromisoformat(kq["thoi_diem_sua"]), datetime)

        # Nạp trực tiếp file vừa tìm được bằng /api/base-request/nhap (tái dùng đường dẫn)
        nhap = self.api("base-request/nhap", {"duong_dan": kq["duong_dan"]})
        self.assertTrue(nhap["co_du_lieu"])
        self.assertEqual(nhap["tien_do"]["thong_ke"]["tong"], 1)
        self.assertIsInstance(datetime.fromisoformat(nhap["thoi_diem_sua"]), datetime)
        doc_lai = self.api("base-request")
        self.assertIsInstance(datetime.fromisoformat(doc_lai["thoi_diem_sua"]), datetime)

        # 3. Thư mục trống -> {"tep": None}
        trong = self.goc / "auto_trong"
        trong.mkdir()
        self.api("cau-hinh", {"base_request_thu_muc_tu_dong": str(trong)})
        self.assertIsNone(self.api("base-request/tu-tim")["tep"])

        # 4. Thư mục không tồn tại -> không văng 500, trả lỗi LoiNguoiDung (HTTP 400)
        khong_ton_tai = self.goc / "khong_ton_tai"
        self.api("cau-hinh", {"base_request_thu_muc_tu_dong": str(khong_ton_tai)})
        kq_400 = self.api("base-request/tu-tim", trang_thai=400)
        self.assertIn("Không tìm thấy thư mục", kq_400["loi"])
        ung_dung = UngDung(self.tep_cau_hinh, self.phien)
        with self.assertRaises(LoiNguoiDung):
            ung_dung.base_request_tu_tim_json()

        # 5. Từ chối đường dẫn chứa .. hoặc gốc ổ đĩa
        self.api("cau-hinh", {"base_request_thu_muc_tu_dong": str(self.goc.anchor)}, trang_thai=400)
        self.api("cau-hinh", {"base_request_thu_muc_tu_dong": str(self.goc / ".." / "khac")}, trang_thai=400)

    @unittest.skipUnless(shutil.which("node"), "Cần Node để kiểm thử hành vi giao diện Base Request.")
    def test_muc5_base_request_khong_tu_nap_de_du_lieu_moi_hon(self):
        js_script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const appDir = path.resolve(process.argv[1]);
const elements = new Map();
function makeNode(id = '') {
  const attrs = new Map();
  let html = '';
  const node = {
    id, value: '', textContent: '', hidden: false, disabled: false, checked: false, open: false,
    dataset: {}, style: {}, validity: { valid: true }, valueAsNumber: 0, files: [],
    options: [{}],
    className: '', firstElementChild: null, lastElementChild: { dataset: {}, textContent: '' },
    classList: { add() {}, remove() {} },
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    addEventListener() {}, removeEventListener() {},
    querySelector() { return makeNode(); },
    querySelectorAll(sel) {
      if (sel === '.metric-link') return [makeNode(), makeNode(), makeNode(), makeNode()];
      if (sel === '.task-list') return [makeNode(), makeNode()];
      return [];
    },
    closest() { return null; }, contains() { return false; },
    append() {}, replaceChildren() {}, insertAdjacentHTML() {},
    reset() {}, focus() {}, click() {}, remove() {}, showModal() {}, close() {}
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
  window: { addEventListener() {}, napCauHinhAI: null },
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

function makePayload(tenTep, mtimeIso, tong) {
  return {
    bat: true,
    mien: 'request.base.vn',
    co_du_lieu: true,
    ten_tep: tenTep,
    thoi_diem_sua: mtimeIso,
    bay_gio: '2026-12-07T12:00:00',
    script_thu_thap: '',
    tong_hop: { tong, qua_han: [] },
    tien_do: {
      dong: [],
      thong_ke: { tong, cho_duyet: tong, da_chap_thuan: 0, qua_han: 0, gio_xu_ly_tb: null, cho_lau_nhat: null, theo_nhom: {}, theo_nguoi_tao: {} }
    }
  };
}

(async () => {
  const apiCalls = [];
  let state = {
    docResp: makePayload('base_request_phien_truoc.json', '2026-12-07T10:00:00', 5),
    tuTimResp: { tep: 'base_request_cu.json', duong_dan: 'C:\\\\auto\\\\base_request_cu.json', thoi_diem_sua: '2026-12-07T09:00:00' },
    nhapResp: makePayload('base_request_tu_nap.json', '2026-12-07T13:00:00', 9)
  };
  ctx.api = async (endpoint, data) => {
    apiCalls.push({ endpoint, data });
    if (endpoint === 'base-request') return state.docResp;
    if (endpoint === 'base-request/tu-tim') return state.tuTimResp;
    if (endpoint === 'base-request/nhap') return state.nhapResp;
    return {};
  };

  vm.runInContext(`
    live = true;
    config = { base_request_bat: true, base_request_thu_muc_tu_dong: 'C:\\\\auto' };
    baseRequestLoad = null;
    baseRequestLoadPromise = null;
    baseRequestData = null;
    baseDisplayedMtime = '';
  `, ctx);

  // 1. Dữ liệu từ phiên trước (10:00) mới hơn tệp tự dò (09:00) -> KHÔNG được gọi base-request/nhap đè lên
  await ctx.checkBaseRequestAutoJson(false);
  assert.equal(apiCalls.filter(c => c.endpoint === 'base-request/nhap').length, 0);
  assert.equal(vm.runInContext('baseRequestData.ten_tep', ctx), 'base_request_phien_truoc.json');
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T10:00:00');

  // 2. Nhập tay bản mới hơn (12:00), sau đó tự dò gặp bản cũ hơn (11:00) -> KHÔNG được nạp đè
  state.nhapResp = makePayload('base_request_nhap_tay.json', '2026-12-07T12:00:00', 7);
  doc.getElementById('base-json-paste').value = '{"schema":"base_request.v2","ngay_lay":"2026-12-07T12:00:00","yeu_cau":[]}';
  const manualRes = await ctx.importBaseRequest();
  assert.equal(manualRes.ok, true);
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T12:00:00');

  apiCalls.length = 0;
  state.tuTimResp = { tep: 'base_request_11h.json', duong_dan: 'C:\\\\auto\\\\base_request_11h.json', thoi_diem_sua: '2026-12-07T11:00:00' };
  await ctx.checkBaseRequestAutoJson(true);
  assert.equal(apiCalls.filter(c => c.endpoint === 'base-request/nhap').length, 0);
  assert.equal(vm.runInContext('baseRequestData.ten_tep', ctx), 'base_request_nhap_tay.json');

  // 3. Đang có lượt nhập thủ công (base-import.disabled = true) -> tự dò không ghi đè mốc và không xóa ô dán
  state.tuTimResp = { tep: 'base_request_13h.json', duong_dan: 'C:\\\\auto\\\\base_request_13h.json', thoi_diem_sua: '2026-12-07T13:00:00' };
  doc.getElementById('base-import').disabled = true;
  doc.getElementById('base-json-paste').value = 'dang-go-tay';
  doc.getElementById('base-status').textContent = 'Đang xử lý…';
  await ctx.checkBaseRequestAutoJson(false);
  assert.equal(doc.getElementById('base-json-paste').value, 'dang-go-tay');
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T12:00:00');
  assert.ok(doc.getElementById('base-auto-status').textContent.includes('tạm bỏ qua'));
  doc.getElementById('base-import').disabled = false;

  // 4. Tệp tự dò thực sự mới hơn (13:00 > 12:00) -> tự nạp thành công và cập nhật mốc
  apiCalls.length = 0;
  state.nhapResp = makePayload('base_request_tu_nap_13h.json', '2026-12-07T13:00:00', 11);
  await ctx.checkBaseRequestAutoJson(false);
  assert.equal(apiCalls.filter(c => c.endpoint === 'base-request/nhap').length, 1);
  assert.equal(vm.runInContext('baseRequestData.ten_tep', ctx), 'base_request_tu_nap_13h.json');
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T13:00:00');
  assert.ok(doc.getElementById('base-auto-status').textContent.includes('Đã tự nạp base_request_13h.json'));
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

    def _mau_base_v2(self, ids: list[str]) -> dict:
        return {
            "schema": "base_request.v2",
            "ngay_lay": "2030-01-04T10:00:00",
            "yeu_cau": [
                {
                    "id": ma,
                    "link": f"https://request.base.vn/home?request={ma}",
                    "tieu_de": f"Đề xuất {ma}",
                    "nguoi_tao": "Người tạo mẫu",
                    "nhom": "Nhóm A",
                    "trang_thai": "Chờ duyệt",
                    "thoi_gian_tao": "2030-01-01T09:00:00",
                    "cap_nhat": "2030-01-02T10:00:00",
                    "han": "2030-01-10",
                    "noi_dung": f"Nội dung {ma}",
                    "nguoi_xet_duyet": ["Người duyệt A"],
                    "so_thao_luan": 0,
                    "so_dinh_kem_thao_luan": 0,
                    "tep": [],
                    "thao_luan": [],
                    "moc": [],
                }
                for ma in ids
            ],
        }

    def test_muc5_vong3_moc_post_va_get_nhat_quan_cho_tep_tuong_lai_qua_khu_va_dan_tay(self):
        thu_muc = self.goc / "auto_v3_moc"
        thu_muc.mkdir()
        self.api("cau-hinh", {"base_request_bat": True, "base_request_thu_muc_tu_dong": str(thu_muc)})

        # 1. Nhập tệp A có mtime giả lập LỚN (tương lai, vượt giờ server hiện tại)
        tep_a = thu_muc / "base_request_a.json"
        tep_a.write_text(json.dumps(self._mau_base_v2(["A1"]), ensure_ascii=False), encoding="utf-8")
        mtime_lon = 2_050_000_000  # ~ năm 2034
        os.utime(tep_a, (mtime_lon, mtime_lon))
        moc_a_ky_vong = datetime.fromtimestamp(tep_a.stat().st_mtime).isoformat()

        nhap_a = self.api("base-request/nhap", {"duong_dan": str(tep_a)})
        self.assertEqual(nhap_a["thoi_diem_sua"], moc_a_ky_vong)
        # Tải lại trang (gọi GET) -> mốc phải khớp ĐÚNG với POST, không bị tính lại theo mtime bản chụp
        doc_a = self.api("base-request")
        self.assertEqual(doc_a["thoi_diem_sua"], nhap_a["thoi_diem_sua"])
        self.assertEqual(doc_a["thoi_diem_sua"], moc_a_ky_vong)

        # 2. Nhập tệp B có mtime giả lập NHỎ HƠN giờ hiện tại -> KHÔNG bị mtime bản chụp vừa ghi lấn mốc
        tep_b = thu_muc / "base_request_b.json"
        tep_b.write_text(json.dumps(self._mau_base_v2(["B1", "B2"]), ensure_ascii=False), encoding="utf-8")
        mtime_nho = 1_700_000_000  # năm 2023
        os.utime(tep_b, (mtime_nho, mtime_nho))
        moc_b_ky_vong = datetime.fromtimestamp(tep_b.stat().st_mtime).isoformat()

        nhap_b = self.api("base-request/nhap", {"duong_dan": str(tep_b)})
        self.assertEqual(nhap_b["thoi_diem_sua"], moc_b_ky_vong)
        doc_b = self.api("base-request")
        self.assertEqual(doc_b["thoi_diem_sua"], nhap_b["thoi_diem_sua"])
        self.assertEqual(doc_b["thoi_diem_sua"], moc_b_ky_vong)

        # 3. Nhập tay bằng nội dung dán (noi_dung_json) -> dùng đúng giờ server lúc POST, khớp giữa POST và GET
        nhap_dan = self.api(
            "base-request/nhap",
            {"noi_dung_json": json.dumps(self._mau_base_v2(["D1"]), ensure_ascii=False)},
        )
        self.assertEqual(nhap_dan["thoi_diem_sua"], nhap_dan["bay_gio"])
        doc_dan = self.api("base-request")
        self.assertEqual(doc_dan["thoi_diem_sua"], nhap_dan["thoi_diem_sua"])

    def test_muc5_vong3_tep_bi_doi_giua_luot_do_va_luot_nhap(self):
        thu_muc = self.goc / "auto_v3_doi"
        thu_muc.mkdir()
        self.api("cau-hinh", {"base_request_bat": True, "base_request_thu_muc_tu_dong": str(thu_muc)})

        tep = thu_muc / "base_request_live.json"
        tep.write_text(json.dumps(self._mau_base_v2(["V1"]), ensure_ascii=False), encoding="utf-8")
        mtime_v1 = 1_700_001_000
        os.utime(tep, (mtime_v1, mtime_v1))

        # Lượt dò GET thấy phiên bản V1 với mtime_v1
        do_tim = self.api("base-request/tu-tim")
        self.assertEqual(do_tim["tep"], "base_request_live.json")
        moc_v1 = do_tim["thoi_diem_sua"]

        # Trước khi POST chạy, tệp trên đĩa đổi sang phiên bản V2 (2 đề xuất, mtime_v2 mới hơn)
        tep.write_text(json.dumps(self._mau_base_v2(["V2-1", "V2-2"]), ensure_ascii=False), encoding="utf-8")
        mtime_v2 = 1_700_005_000
        os.utime(tep, (mtime_v2, mtime_v2))
        moc_v2 = datetime.fromtimestamp(tep.stat().st_mtime).isoformat()
        self.assertNotEqual(moc_v1, moc_v2)

        # POST đọc lại đúng phiên bản V2 và lưu mốc thực tế moc_v2 (KHÔNG khớp moc_v1 của lượt dò)
        nhap = self.api("base-request/nhap", {"duong_dan": do_tim["duong_dan"]})
        self.assertEqual(nhap["tien_do"]["thong_ke"]["tong"], 2)
        self.assertEqual(nhap["thoi_diem_sua"], moc_v2)
        self.assertNotEqual(nhap["thoi_diem_sua"], moc_v1)

        doc_lai = self.api("base-request")
        self.assertEqual(doc_lai["thoi_diem_sua"], moc_v2)
        self.assertEqual(doc_lai["tien_do"]["thong_ke"]["tong"], 2)

        # Nếu giữa lượt dò và lượt nhập tệp bị thay bằng phiên bản CŨ HƠN mốc hiện tại (moc_v2)
        # thì auto-import (có chi_nhap_neu_moi_hon=moc_v2) phải bỏ qua, không ghi đè bản chụp V2
        tep.write_text(json.dumps(self._mau_base_v2(["CU"]), ensure_ascii=False), encoding="utf-8")
        mtime_cu = 1_700_000_500
        os.utime(tep, (mtime_cu, mtime_cu))
        bo_qua = self.api(
            "base-request/nhap",
            {"duong_dan": do_tim["duong_dan"], "chi_nhap_neu_moi_hon": moc_v2},
        )
        self.assertTrue(bo_qua.get("da_bo_qua"))
        doc_sau = self.api("base-request")
        self.assertEqual(doc_sau["thoi_diem_sua"], moc_v2)
        self.assertEqual(doc_sau["tien_do"]["thong_ke"]["tong"], 2)

    @unittest.skipUnless(shutil.which("node"), "Cần Node để kiểm thử hành vi giao diện Base Request.")
    def test_muc5_vong3_get_loi_tam_dung_tu_nap_va_khong_dung_moc_luot_do(self):
        # 1. Xác nhận backend trả HTTP 400 khi cấu hình hỏng -> GET /api/base-request báo lỗi
        self.tep_cau_hinh.write_text("{hong", encoding="utf-8")
        kq_loi = self.api("base-request", trang_thai=400)
        self.assertFalse(kq_loi["ok"])

        # 2. Kiểm hành vi giao diện thật trong VM Node
        js_script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const appDir = path.resolve(process.argv[1]);
const elements = new Map();
function makeNode(id = '') {
  const attrs = new Map();
  let html = '';
  const node = {
    id, value: '', textContent: '', hidden: false, disabled: false, checked: false, open: false,
    dataset: {}, style: {}, validity: { valid: true }, valueAsNumber: 0, files: [],
    options: [{}],
    className: '', firstElementChild: null, lastElementChild: { dataset: {}, textContent: '' },
    classList: { add() {}, remove() {} },
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    addEventListener() {}, removeEventListener() {},
    querySelector() { return makeNode(); },
    querySelectorAll(sel) {
      if (sel === '.metric-link') return [makeNode(), makeNode(), makeNode(), makeNode()];
      if (sel === '.task-list') return [makeNode(), makeNode()];
      return [];
    },
    closest() { return null; }, contains() { return false; },
    append() {}, replaceChildren() {}, insertAdjacentHTML() {},
    reset() {}, focus() {}, click() {}, remove() {}, showModal() {}, close() {}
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
  window: { addEventListener() {}, napCauHinhAI: null },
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

function makePayload(tenTep, mtimeIso, tong) {
  return {
    bat: true,
    mien: 'request.base.vn',
    co_du_lieu: true,
    ten_tep: tenTep,
    thoi_diem_sua: mtimeIso,
    bay_gio: '2026-12-07T12:00:00',
    script_thu_thap: '',
    tong_hop: { tong, qua_han: [] },
    tien_do: {
      dong: [],
      thong_ke: { tong, cho_duyet: tong, da_chap_thuan: 0, qua_han: 0, gio_xu_ly_tb: null, cho_lau_nhat: null, theo_nhom: {}, theo_nguoi_tao: {} }
    }
  };
}

(async () => {
  const apiCalls = [];
  let docShouldFail = true;
  let docResp = makePayload('base_request_da_co.json', '2026-12-07T12:00:00', 4);
  let tuTimResp = { tep: 'base_request_10h.json', duong_dan: 'C:\\\\auto\\\\base_request_10h.json', thoi_diem_sua: '2026-12-07T10:00:00' };
  let nhapResp = makePayload('base_request_nhap.json', '2026-12-07T12:30:00', 8);

  ctx.api = async (endpoint, data) => {
    apiCalls.push({ endpoint, data });
    if (endpoint === 'base-request') {
      if (docShouldFail) throw new Error('Không đọc được tệp cấu hình.');
      return docResp;
    }
    if (endpoint === 'base-request/tu-tim') return tuTimResp;
    if (endpoint === 'base-request/nhap') return nhapResp;
    return {};
  };

  vm.runInContext(`
    live = true;
    config = { base_request_bat: true, base_request_thu_muc_tu_dong: 'C:\\\\auto' };
    baseRequestLoad = null;
    baseRequestLoadPromise = null;
    baseRequestState = 'unloaded';
    baseRequestData = null;
    baseDisplayedMtime = '';
  `, ctx);

  // Ca 1: GET lỗi khi phiên chưa từng đọc được -> TẠM DỪNG tự nạp, KHÔNG gọi tu-tim hay nhap, có thông báo rõ
  await ctx.checkBaseRequestAutoJson(false);
  assert.equal(apiCalls.filter(c => c.endpoint === 'base-request/nhap').length, 0);
  assert.equal(apiCalls.filter(c => c.endpoint === 'base-request/tu-tim').length, 0);
  assert.equal(vm.runInContext('baseRequestState', ctx), 'error');
  assert.ok(doc.getElementById('base-auto-status').textContent.includes('Chưa xác minh được dữ liệu hiện tại, tạm dừng tự nạp'));

  // Ca 2: Đọc thành công lần đầu (12:00), sau đó GET lỗi lần sau -> GIỮ NGUYÊN mốc 12:00 trong bộ nhớ, KHÔNG tự nạp bản cũ hơn (11:00)
  apiCalls.length = 0;
  docShouldFail = false;
  await ctx.loadBaseRequest();
  assert.equal(vm.runInContext('baseRequestState', ctx), 'verified');
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T12:00:00');

  docShouldFail = true;
  await ctx.loadBaseRequest();
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T12:00:00');
  assert.equal(vm.runInContext('baseRequestState', ctx), 'verified');

  apiCalls.length = 0;
  tuTimResp = { tep: 'base_request_11h.json', duong_dan: 'C:\\\\auto\\\\base_request_11h.json', thoi_diem_sua: '2026-12-07T11:00:00' };
  await ctx.checkBaseRequestAutoJson(true);
  assert.equal(apiCalls.filter(c => c.endpoint === 'base-request/nhap').length, 0);
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T12:00:00');

  // Ca 3: Tệp đổi giữa lượt dò (14:00) và lượt nhập (POST đọc bản thực tế 13:30) -> UI lưu ĐÚNG mốc POST trả về (13:30), không lấy max với 14:00 của lượt dò
  apiCalls.length = 0;
  tuTimResp = { tep: 'base_request_live.json', duong_dan: 'C:\\\\auto\\\\base_request_live.json', thoi_diem_sua: '2026-12-07T14:00:00' };
  nhapResp = makePayload('base_request_thuc_te.json', '2026-12-07T13:30:00', 12);
  await ctx.checkBaseRequestAutoJson(false);
  const nhapCalls = apiCalls.filter(c => c.endpoint === 'base-request/nhap');
  assert.equal(nhapCalls.length, 1);
  assert.equal(nhapCalls[0].data.chi_nhap_neu_moi_hon, '2026-12-07T12:00:00');
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T13:30:00');

  // Ca 4: Backend bỏ qua tự nạp vì tệp đổi sang bản cũ hơn trước lúc POST -> UI giữ nguyên dữ liệu và mốc 13:30
  apiCalls.length = 0;
  tuTimResp = { tep: 'base_request_live.json', duong_dan: 'C:\\\\auto\\\\base_request_live.json', thoi_diem_sua: '2026-12-07T15:00:00' };
  nhapResp = { bat: true, mien: 'request.base.vn', co_du_lieu: false, da_bo_qua: true, ten_tep: null, thoi_diem_sua: '2026-12-07T11:00:00', bay_gio: '2026-12-07T15:01:00' };
  await ctx.checkBaseRequestAutoJson(false);
  assert.equal(vm.runInContext('baseRequestData.ten_tep', ctx), 'base_request_thuc_te.json');
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T13:30:00');
  assert.ok(doc.getElementById('base-auto-status').textContent.includes('mới hơn hoặc đã nạp'));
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

    # --- Kiểm tĩnh giao diện mục 1, 2b, 3, 4, 5 ---

    def test_kiem_tinh_giao_dien_phase1(self):
        js = (GOC / "app" / "giao_dien.js").read_text(encoding="utf-8")
        self.assertNotIn("hạng mục hợp đồng", js.lower())
        self.assertIn("refresh-journal", js)
        self.assertIn("base-request/tu-tim", js)
        self.assertIn("base_request_thu_muc_tu_dong", js)
        self.assertIn("baseDisplayedMtime", js)
        self.assertIn("dán đường dẫn", js.lower())

    def test_muc5_vong4_tep_thay_doi_lien_tuc_bo_qua_khong_ghep_sai_moc(self):
        thu_muc = self.goc / "auto_v4_khong_on_dinh"
        thu_muc.mkdir()
        self.api("cau-hinh", {"base_request_bat": True, "base_request_thu_muc_tu_dong": str(thu_muc)})

        # 1. Nạp bản chụp ổn định đang hiển thị: 7 đề xuất, mốc mtime = 1_700_000_003
        tep_ban_dau = thu_muc / "base_request_ban_dau.json"
        tep_ban_dau.write_text(
            json.dumps(self._mau_base_v2([f"OLD-{i}" for i in range(1, 8)]), ensure_ascii=False),
            encoding="utf-8",
        )
        mtime_hien_tai = 1_700_000_003
        os.utime(tep_ban_dau, (mtime_hien_tai, mtime_hien_tai))
        nhap_dau = self.api("base-request/nhap", {"duong_dan": str(tep_ban_dau)})
        ten_tep_cu = nhap_dau["ten_tep"]
        moc_hien_tai = nhap_dau["thoi_diem_sua"]
        self.assertEqual(nhap_dau["tien_do"]["thong_ke"]["tong"], 7)

        # 2. Chuẩn bị tệp nguồn thay đổi liên tục vượt quá số lượt retry (5 phiên bản nối tiếp)
        #    Tái hiện đúng ca Codex: lượt 3 đọc bản 3 đề xuất (mtime 03 == ngưỡng),
        #    sau khi đọc xong tệp bị ghi đè sang bản 4 đề xuất (mtime 04 > ngưỡng).
        tep_dong = thu_muc / "base_request_dong.json"
        cac_phien_ban = [
            ([f"V{k}-{i}" for i in range(1, k + 1)], 1_700_000_000 + k)
            for k in range(1, 7)
        ]

        def ghi_phien_ban(idx: int):
            ids, mtime = cac_phien_ban[idx]
            tep_dong.write_text(json.dumps(self._mau_base_v2(ids), ensure_ascii=False), encoding="utf-8")
            os.utime(tep_dong, (mtime, mtime))

        ghi_phien_ban(0)  # V1 (1 đề xuất, mtime = ...001)
        st_tep_dong = tep_dong.stat()
        fstat_goc = os.fstat
        dem_fstat = {"n": 0}
        chi_so_phien_ban = {"idx": 0}

        def fstat_doi_lien_tuc(fd):
            st = fstat_goc(fd)
            if st.st_dev == st_tep_dong.st_dev and st.st_ino == st_tep_dong.st_ino:
                dem_fstat["n"] += 1
                # Lần gọi chẵn là st_sau (ngay sau stream.read) -> thay nội dung + mtime trước khi trả fstat thật
                if dem_fstat["n"] % 2 == 0 and chi_so_phien_ban["idx"] + 1 < len(cac_phien_ban):
                    chi_so_phien_ban["idx"] += 1
                    ghi_phien_ban(chi_so_phien_ban["idx"])
                    return fstat_goc(fd)
            return st

        # 2a. Gọi auto-import (có chi_nhap_neu_moi_hon = moc_hien_tai) khi tệp đổi liên tục qua cả 3 lượt
        with patch("app.may_chu.os.fstat", side_effect=fstat_doi_lien_tuc):
            kq_tu_nap = self.api(
                "base-request/nhap",
                {"duong_dan": str(tep_dong), "chi_nhap_neu_moi_hon": moc_hien_tai},
            )
        self.assertTrue(kq_tu_nap["da_bo_qua"])
        self.assertFalse(kq_tu_nap["co_du_lieu"])
        self.assertEqual(kq_tu_nap["ly_do"], "tep_khong_on_dinh")
        self.assertIsNone(kq_tu_nap["ten_tep"])
        self.assertIsNone(kq_tu_nap["thoi_diem_sua"])
        self.assertEqual(dem_fstat["n"], 6)

        # Xác nhận bản chụp cũ (7 đề xuất, moc_hien_tai) KHÔNG bị ghi đè hay đổi mốc
        doc_sau_tu_nap = self.api("base-request")
        self.assertEqual(doc_sau_tu_nap["ten_tep"], ten_tep_cu)
        self.assertEqual(doc_sau_tu_nap["thoi_diem_sua"], moc_hien_tai)
        self.assertEqual(doc_sau_tu_nap["tien_do"]["thong_ke"]["tong"], 7)

        # 2b. Gọi nhập thủ công theo duong_dan (không kèm chi_nhap_neu_moi_hon) khi tệp đổi liên tục 4+ lần
        ghi_phien_ban(0)
        dem_fstat["n"] = 0
        chi_so_phien_ban["idx"] = 0
        with patch("app.may_chu.os.fstat", side_effect=fstat_doi_lien_tuc):
            kq_thu_cong = self.api("base-request/nhap", {"duong_dan": str(tep_dong)})
        self.assertTrue(kq_thu_cong["da_bo_qua"])
        self.assertFalse(kq_thu_cong["co_du_lieu"])
        self.assertEqual(kq_thu_cong["ly_do"], "tep_khong_on_dinh")
        self.assertIsNone(kq_thu_cong["ten_tep"])
        self.assertIsNone(kq_thu_cong["thoi_diem_sua"])

        doc_sau_thu_cong = self.api("base-request")
        self.assertEqual(doc_sau_thu_cong["ten_tep"], ten_tep_cu)
        self.assertEqual(doc_sau_thu_cong["thoi_diem_sua"], moc_hien_tai)
        self.assertEqual(doc_sau_thu_cong["tien_do"]["thong_ke"]["tong"], 7)

        # 3. Nếu tệp đổi ở lượt 1 và 2 nhưng ổn định ở lượt 3 -> nhập đúng nội dung & mốc khớp nhau của lượt 3
        ghi_phien_ban(2)  # V3 (3 đề xuất, mtime = ...003)
        dem_on_dinh = {"n": 0}

        def fstat_on_dinh_luot_3(fd):
            st = fstat_goc(fd)
            if st.st_dev == st_tep_dong.st_dev and st.st_ino == st_tep_dong.st_ino:
                dem_on_dinh["n"] += 1
                if dem_on_dinh["n"] == 2:
                    ghi_phien_ban(3)  # V4 (4 đề xuất, mtime = ...004)
                    return fstat_goc(fd)
                if dem_on_dinh["n"] == 4:
                    ghi_phien_ban(4)  # V5 (5 đề xuất, mtime = ...005)
                    return fstat_goc(fd)
            return st

        with patch("app.may_chu.os.fstat", side_effect=fstat_on_dinh_luot_3):
            kq_ok = self.api(
                "base-request/nhap",
                {"duong_dan": str(tep_dong), "chi_nhap_neu_moi_hon": moc_hien_tai},
            )
        moc_v5 = datetime.fromtimestamp(1_700_000_005).isoformat()
        self.assertFalse(kq_ok.get("da_bo_qua", False))
        self.assertTrue(kq_ok["co_du_lieu"])
        self.assertEqual(kq_ok["tien_do"]["thong_ke"]["tong"], 5)
        self.assertEqual(kq_ok["thoi_diem_sua"], moc_v5)

    @unittest.skipUnless(shutil.which("node"), "Cần Node để kiểm thử hành vi giao diện Base Request.")
    def test_muc5_vong4_giao_dien_hien_thi_ly_do_tep_khong_on_dinh(self):
        js_script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const appDir = path.resolve(process.argv[1]);
const elements = new Map();
function makeNode(id = '') {
  const attrs = new Map();
  let html = '';
  const node = {
    id, value: '', textContent: '', hidden: false, disabled: false, checked: false, open: false,
    dataset: {}, style: {}, validity: { valid: true }, valueAsNumber: 0, files: [],
    options: [{}],
    className: '', firstElementChild: null, lastElementChild: { dataset: {}, textContent: '' },
    classList: { add() {}, remove() {} },
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    addEventListener() {}, removeEventListener() {},
    querySelector() { return makeNode(); },
    querySelectorAll(sel) {
      if (sel === '.metric-link') return [makeNode(), makeNode(), makeNode(), makeNode()];
      if (sel === '.task-list') return [makeNode(), makeNode()];
      return [];
    },
    closest() { return null; }, contains() { return false; },
    append() {}, replaceChildren() {}, insertAdjacentHTML() {},
    reset() {}, focus() {}, click() {}, remove() {}, showModal() {}, close() {}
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
  window: { addEventListener() {}, napCauHinhAI: null },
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
  const existing = {
    bat: true,
    mien: 'request.base.vn',
    co_du_lieu: true,
    ten_tep: 'base_request_cu.json',
    thoi_diem_sua: '2026-12-07T12:00:00',
    bay_gio: '2026-12-07T12:00:00',
    script_thu_thap: '',
    tong_hop: { tong: 7, qua_han: [] },
    tien_do: {
      dong: [],
      thong_ke: { tong: 7, cho_duyet: 7, da_chap_thuan: 0, qua_han: 0, gio_xu_ly_tb: null, cho_lau_nhat: null, theo_nhom: {}, theo_nguoi_tao: {} }
    }
  };
  ctx.api = async (endpoint) => {
    if (endpoint === 'base-request') return existing;
    if (endpoint === 'base-request/tu-tim') {
      return { tep: 'base_request_dong.json', duong_dan: 'C:\\\\auto\\\\base_request_dong.json', thoi_diem_sua: '2026-12-07T13:00:00' };
    }
    if (endpoint === 'base-request/nhap') {
      return {
        bat: true,
        mien: 'request.base.vn',
        co_du_lieu: false,
        da_bo_qua: true,
        ly_do: 'tep_khong_on_dinh',
        ten_tep: null,
        thoi_diem_sua: null,
        bay_gio: '2026-12-07T13:00:01'
      };
    }
    return {};
  };

  vm.runInContext(`
    live = true;
    config = { base_request_bat: true, base_request_thu_muc_tu_dong: 'C:\\\\auto' };
    baseRequestLoad = null;
    baseRequestLoadPromise = null;
    baseRequestState = 'unloaded';
    baseRequestData = null;
    baseDisplayedMtime = '';
  `, ctx);

  await ctx.checkBaseRequestAutoJson(false);
  assert.equal(vm.runInContext('baseRequestData.ten_tep', ctx), 'base_request_cu.json');
  assert.equal(vm.runInContext('baseDisplayedMtime', ctx), '2026-12-07T12:00:00');
  assert.ok(doc.getElementById('base-auto-status').textContent.includes('chưa ổn định'));
  assert.ok(doc.getElementById('base-status').textContent.includes('chưa ổn định'));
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


if __name__ == "__main__":
    unittest.main()
