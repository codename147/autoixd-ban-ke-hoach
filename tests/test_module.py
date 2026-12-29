import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from shutil import copytree, ignore_patterns, rmtree, which
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from jsonschema import Draft202012Validator


GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from app import may_chu, quan_ly_module


class KiemModule(unittest.TestCase):
    def setUp(self):
        self.tam = GOC / "out" / f"test_module_{uuid4().hex}"
        self.tam.mkdir(parents=True)
        self.addCleanup(rmtree, self.tam)

    def tao_module_mau(self, goc):
        """Module mẫu bật sẵn, thay cho module nghiệp vụ trong các ca hợp đồng host."""
        mau = goc / "mau_bat"
        copytree(GOC / "docs" / "vi_du_module" / "xin_chao", mau, ignore=ignore_patterns("__pycache__"))
        tep = mau / "module.json"
        manifest = json.loads(tep.read_text(encoding="utf-8")) | {"id": "mau_bat", "bat_mac_dinh": True}
        tep.write_text(json.dumps(manifest), encoding="utf-8")
        (mau / "module.py").write_text("def xu_ly(*args):\n    return 200, {}\n", encoding="utf-8")

    def bat_may_chu(self, thu_muc_module=None):
        server = may_chu.tao_may_chu(
            0, cau_hinh=self.tam / "cau_hinh.json", phien=self.tam / "phien",
            thu_muc_module=thu_muc_module,
        )
        luong = Thread(target=server.serve_forever, daemon=True)
        luong.start()
        self.addCleanup(server.server_close)
        self.addCleanup(luong.join, 5)
        self.addCleanup(server.shutdown)
        self.token = server.ung_dung.token
        self.goc_http = f"http://127.0.0.1:{server.server_port}"
        self.http = build_opener(ProxyHandler({}))
        return server

    def gui(self, duong_dan, noi_dung=None, *, token=None, origin=None, method=None):
        headers = {"X-Bo-Token": self.token if token is None else token}
        if origin is not None:
            headers["Origin"] = origin
        if noi_dung is not None:
            headers["Content-Type"] = "application/json"
            noi_dung = json.dumps(noi_dung).encode("utf-8")
        req = Request(self.goc_http + duong_dan, noi_dung, headers, method=method)
        try:
            phan_hoi = self.http.open(req, timeout=10)
        except HTTPError as exc:
            phan_hoi = exc
        with phan_hoi:
            mime = phan_hoi.headers.get_content_type()
            du_lieu = phan_hoi.read()
            return phan_hoi.code, json.loads(du_lieu) if du_lieu and mime == "application/json" else du_lieu, mime

    def test_manifest_hop_le_va_loi(self):
        goc = self.tam
        manifest = (GOC / "docs" / "vi_du_module" / "xin_chao" / "module.json").read_text(encoding="utf-8")
        for ma in ("xin_chao", "nhom_sai", "json_sai", "web_sai", "thieu_ham", "tu_khoa_sai"):
            dich = goc / ma
            (dich / "web").mkdir(parents=True)
            (dich / "web" / "index.html").touch()
            noi_dung = json.loads(manifest) | {"id": ma, "bat_mac_dinh": True}
            if ma == "nhom_sai":
                noi_dung["nhom"] = []
            if ma == "web_sai":
                noi_dung["web"] = "web/../index.html"
            if ma == "tu_khoa_sai":
                noi_dung["bat_mac_dinh"] = "true"
            (dich / "module.json").write_text(
                "{" if ma == "json_sai" else json.dumps(noi_dung), encoding="utf-8"
            )
            if ma != "thieu_ham":
                (dich / "module.py").write_text(
                    "def xu_ly(*args):\n    return 200, {}\n", encoding="utf-8"
                )
            else:
                (dich / "module.py").touch()
        danh_sach = quan_ly_module.quet(goc)
        self.assertEqual(danh_sach["xin_chao"].loi, "")
        self.assertEqual(danh_sach["xin_chao"].the({})["web"], "/module/xin_chao/web/index.html")
        for ma in danh_sach.keys() - {"xin_chao"}:
            with self.subTest(ma=ma):
                self.assertTrue(danh_sach[ma].loi)
                self.assertFalse(danh_sach[ma].bat({ma: True}))

    def test_thieu_manifest(self):
        (self.tam / "thieu_manifest").mkdir()
        muc = quan_ly_module.quet(self.tam)["thieu_manifest"]
        self.assertIn("module.json", muc.the({})["loi"])
        self.assertFalse(muc.bat({"thieu_manifest": True}))

    def tao_manifest(self, thu_muc, ma, **them):
        thu_muc.mkdir(parents=True, exist_ok=True)
        manifest = dict(id=ma, ten=ma, phien_ban="1", mo_ta="Module thử",
                        nhom="QS", bat_mac_dinh=True) | them
        (thu_muc / "module.json").write_text(json.dumps(manifest), encoding="utf-8")
        return manifest

    def test_quet_chi_import_module_bat_khong_trung_id(self):
        goc = self.tam / "modules"
        tat, trung, ngoai, hop_le = (goc / "tat", goc / "trung", self.tam / "ban-sao",
                                     self.tam / "thu-muc-da-doi-ten")
        for thu_muc, ma in ((tat, "tat"), (trung, "trung"), (ngoai, "trung"), (hop_le, "hop_le")):
            self.tao_manifest(thu_muc, ma, web="index.html")
            (thu_muc / "index.html").touch()
            (thu_muc / "module.py").write_text(
                "from pathlib import Path\nPath(__file__).with_name('da_import').touch()\n"
                "def xu_ly(*args):\n    return 200, {'da_nap': True}\n", encoding="utf-8",
            )
        (self.tam / "cau_hinh.json").write_text(json.dumps({
            "module_bat": {"tat": False}, "thu_muc_module_them": [str(ngoai), str(hop_le)],
        }), encoding="utf-8")
        self.bat_may_chu(goc)
        the = {m["id"]: m for m in self.gui("/api/modules")[1]["modules"]}
        for thu_muc in (tat, trung, ngoai):
            self.assertFalse((thu_muc / "da_import").exists())
        self.assertIn("trùng id", the["trung"]["loi"])
        self.assertIn(str(ngoai), the["trung"]["loi"])
        self.assertTrue((hop_le / "da_import").exists())
        self.assertEqual(the["hop_le"]["duong_dan_nguon"], str(hop_le))
        self.assertEqual(the["hop_le"]["kieu"], "a")
        self.assertTrue(self.gui("/api/module/hop_le/thu")[1]["da_nap"])
        self.assertEqual(self.gui("/api/cau-hinh", {"thu_muc_module_them": "sai"})[0], 400)
        self.assertEqual(self.gui("/api/cau-hinh", {"thu_muc_module_them": []})[0], 200)

    def test_manifest_chay_tu_choi_dia_chi_sai(self):
        schema = json.loads((GOC / "modules" / "module.schema.json").read_text(encoding="utf-8"))
        kiem_schema = Draft202012Validator(schema)
        for dia_chi in ("http://example.com:9010/", "http://localhost:9010/", "file:///app",
                        "http://127.0.0.1/", "http://127.0.0.1:8765/",
                        "http://nguoi" "@127.0.0.1:9010/", "http://127.0.0.1:65536/",
                        "http://127.0.0.1:9010/\n", "http://127.0.0.1:9010/\\test"):
            with self.subTest(dia_chi=dia_chi):
                manifest = self.tao_manifest(
                    self.tam / "app", "app", chay={"lenh": ["python"], "dia_chi": dia_chi},
                )
                self.assertFalse(kiem_schema.is_valid(manifest))
                self.assertTrue(quan_ly_module.quet(self.tam)["app"].loi)
        manifest = self.tao_manifest(self.tam / "app", "app",
                                     chay={"lenh": ["python"], "dia_chi": "http://127.0.0.1:9010/?mau=1"})
        kiem_schema.validate(manifest)
        self.assertFalse(quan_ly_module.quet(self.tam)["app"].loi)
        self.assertTrue(quan_ly_module.quet(self.tam, cong_may_chu=9010)["app"].loi)

    def test_api_app_ngoai_va_csp(self):
        with socket.socket() as sock, socket.socket() as sock_tat:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            sock_tat.bind(("127.0.0.1", 0))
            cong = sock.getsockname()[1]
            goc = self.tam / "modules"
            thu_muc = goc / "app"
            url = f"http://127.0.0.1:{cong}/?mau=1"
            lenh = [sys.executable, "-I", "-B", "chay.py", str(cong)]
            self.tao_manifest(thu_muc, "app", chay={"dia_chi": url, "lenh": lenh})
            self.tao_manifest(goc / "trung_cong", "trung_cong", chay={"dia_chi": url, "lenh": lenh})
            self.tao_manifest(goc / "tat", "tat", bat_mac_dinh=False, chay={
                "dia_chi": f"http://127.0.0.1:{sock_tat.getsockname()[1]}/", "lenh": lenh,
            })
            tep_chay = thu_muc / "chay.py"
            tep_chay.write_text("raise AssertionError('Chua bam Mo')", encoding="utf-8")
            server = self.bat_may_chu(goc)
            api = "/api/app-ngoai/app"
            self.assertEqual(self.gui(api)[1]["trang_thai"], "da_dung")
            self.assertEqual(self.gui(api + "/mo", {}, token="sai")[0], 403)
            self.assertEqual(self.gui(api + "/mo", {}, origin="http://localhost")[0], 403)
            self.assertEqual(self.gui(api + "/mo")[0], 405)
            self.assertEqual(self.gui("/api/app-ngoai/tat/mo", {})[0], 404)
            the = self.gui("/api/modules")[1]["modules"][0]
            self.assertEqual((the["kieu"], the["lenh"], the["duong_dan_nguon"]), ("b", lenh, str(thu_muc)))
            self.assertIsNone(the["commit"])
            # Cổng khai báo đang bận: app được chạy ở cổng trống khác.
            self.assertEqual(self.gui(api + "/mo", {})[1]["trang_thai"], "dang_cho")
            self.gui(api + "/dung", {})
            with self.http.open(self.goc_http + "/", timeout=10) as resp:
                csp = resp.headers["Content-Security-Policy"]
            self.assertIn(f"frame-src 'self' http://127.0.0.1:{cong}", csp)
            self.assertNotIn(f"http://127.0.0.1:{sock_tat.getsockname()[1]}", csp)

        tep_chay.write_text(
            "import sys\nprint('dong dau\\ndong loi cuoi', file=sys.stderr)\nsys.exit(7)\n",
            encoding="utf-8",
        )
        self.gui(api + "/mo", {})
        kq = self.cho_trang_thai_app(api, "thoat_som")
        self.assertEqual((kq["ma_thoat"], kq["dong_loi_cuoi"]), (7, "dong loi cuoi"))

        tep_chay.write_text(
            "import os, socket, sys, time\nfrom pathlib import Path\n"
            "while not Path('cho_mo_cong').exists(): time.sleep(0.05)\n"
            "Path('ma_phien').write_text(os.environ['AUTOIXD_MA_PHIEN'])\n"
            "s = socket.socket()\ns.bind(('127.0.0.1', int(sys.argv[1])))\ns.listen()\ntime.sleep(60)\n",
            encoding="utf-8",
        )
        self.assertEqual(self.gui(api + "/mo", {})[1]["trang_thai"], "dang_cho")
        self.assertEqual(self.gui(api)[1]["trang_thai"], "dang_cho")
        api_trung = "/api/app-ngoai/trung_cong"
        self.assertEqual(self.gui(api_trung + "/mo", {})[1]["trang_thai"], "cong_bi_chiem")
        self.assertEqual(self.gui(api_trung)[1]["trang_thai"], "cong_bi_chiem")
        self.assertEqual(self.gui("/api/cau-hinh", {"module_bat": {"trung_cong": False}})[0], 200)
        (thu_muc / "cho_mo_cong").touch()
        kq = self.cho_trang_thai_app(api, "san_sang")
        self.assertEqual(kq["url"], url)
        self.assertEqual(kq["ma_phien"], (thu_muc / "ma_phien").read_text())
        self.assertEqual(self.gui(api + "/mo", {})[1]["ma_phien"], kq["ma_phien"])
        self.assertEqual(self.gui(api + "/dung", {})[1]["trang_thai"], "da_dung")
        self.assertEqual(self.gui(api)[1]["trang_thai"], "da_dung")
        self.gui(api + "/mo", {})
        self.cho_trang_thai_app(api, "san_sang")
        self.assertEqual(self.gui("/api/cau-hinh", {"module_bat": {"app": False}})[0], 200)
        self.assertEqual(self.gui(api + "/mo", {})[0], 404)
        with self.http.open(self.goc_http + "/", timeout=10) as resp:
            self.assertNotIn(f"http://127.0.0.1:{cong}", resp.headers["Content-Security-Policy"])
        self.assert_cong_dong(cong)
        self.assertEqual(self.gui("/api/cau-hinh", {"module_bat": {"app": True}})[0], 200)
        self.gui(api + "/mo", {})
        self.cho_trang_thai_app(api, "san_sang")
        server.shutdown()
        server.server_close()
        self.assert_cong_dong(cong)

    def cho_trang_thai_app(self, api, trang_thai):
        han = time.monotonic() + 5
        while time.monotonic() < han:
            ma, kq, _ = self.gui(api)
            self.assertEqual(ma, 200, kq)
            if kq["trang_thai"] != "dang_cho":
                self.assertEqual(kq["trang_thai"], trang_thai, kq)
                return kq
            time.sleep(0.02)
        self.fail(f"App vẫn đang chờ, cần trạng thái {trang_thai}.")

    def assert_cong_dong(self, cong):
        with socket.socket() as sock:
            sock.settimeout(0.1)
            self.assertNotEqual(sock.connect_ex(("127.0.0.1", cong)), 0)

    def test_phien_ban_hop_dong(self):
        mau = GOC / "docs" / "vi_du_module" / "xin_chao"
        for ma, phien_ban in (("mac_dinh", None), ("phien_mot", "1"), ("phien_hai", "2"),
                              ("sai_kieu", 1)):
            dich = self.tam / ma
            copytree(mau, dich)
            tep = dich / "module.json"
            manifest = json.loads(tep.read_text(encoding="utf-8")) | {"id": ma}
            manifest.pop("api", None)
            manifest.pop("hop_dong", None)
            if phien_ban is not None:
                manifest["hop_dong"] = phien_ban
            tep.write_text(json.dumps(manifest), encoding="utf-8")

        danh_sach = quan_ly_module.quet(self.tam)
        for ma in ("mac_dinh", "phien_mot"):
            with self.subTest(ma=ma):
                self.assertEqual(danh_sach[ma].manifest["hop_dong"], "1")
                self.assertEqual(danh_sach[ma].the({ma: True})["loi"], "")
        for ma in ("phien_hai", "sai_kieu"):
            with self.subTest(ma=ma):
                the = danh_sach[ma].the({ma: True})
                self.assertIn("hop_dong", the["loi"])
                self.assertFalse(the["bat"])
                self.assertIsNone(the["web"])
        self.assertIn("2", danh_sach["phien_hai"].the({})["loi"])

    @unittest.skipUnless(which("node"), "Cần Node để kiểm thử JavaScript.")
    def test_the_them_module_trong_giao_dien(self):
        js = """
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
    id, value: '', textContent: '', hidden: false, disabled: false, checked: false,
    dataset: {}, style: {}, validity: { valid: true }, valueAsNumber: 0, files: [],
    className: '', firstElementChild: null, lastElementChild: { dataset: {} },
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    addEventListener() {}, removeEventListener() {},
    querySelector() { return makeNode(); }, querySelectorAll() { return []; },
    closest() { return null; }, append() {}, replaceChildren() {},
    insertAdjacentHTML() {}, focus() {}, click() {}, remove() {}, showModal() {}, close() {}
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
  Intl, Map, Set, Number, String, Boolean, Array, Object, Date, Math, JSON,
  Promise, Error, setTimeout, clearTimeout, encodeURIComponent
};
vm.createContext(ctx);
vm.runInContext(
  fs.readFileSync(path.join(appDir, 'dinh_tuyen_module.js'), 'utf8') + '\\n' +
  fs.readFileSync(path.join(appDir, 'giao_dien.js'), 'utf8') + `\\n
  catalog = [{
    id: 'cat_thep', ten: 'Cắt thép tối ưu', nhom: 'QS', phien_ban: '1.0',
    mo_ta: 'Tính cắt thép.', bat: true, loi: ''
  }];
  catalogStatus.textContent = '';
  veTheModule();
`,
  ctx
);
const cards = elements.get('module-cards');
const group = elements.get('module-nhom');
assert.ok(cards.innerHTML.includes('Thêm module'));
assert.ok(cards.innerHTML.includes('data-them-module'));
assert.ok(cards.innerHTML.includes('Module ngoài'));
assert.ok(!cards.innerHTML.includes('Cập nhật'));
assert.ok(!cards.innerHTML.includes('Sắp có'));
assert.ok(!cards.innerHTML.includes('module-bat-them_module'));
assert.ok(!cards.innerHTML.includes('module-mo-them_module'));
assert.ok(cards.innerHTML.includes('module-bat-cat_thep'));
group.value = 'QS';
ctx.veTheModule();
assert.ok(cards.innerHTML.includes('Thêm module'));  // thẻ Thêm module hiện ở mọi nhóm
group.value = 'Khác';
ctx.veTheModule();
assert.ok(cards.innerHTML.includes('Thêm module'));
"""
        kq = subprocess.run(
            [which("node"), "-e", js, str(GOC / "app")],
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(kq.returncode, 0, kq.stderr)

    @unittest.skipUnless(which("node"), "Cần Node để kiểm thử JavaScript.")
    def test_the_module_nhac_mo_lai_khi_can_khoi_dong_lai(self):
        js = """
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
    id, value: '', textContent: '', hidden: false, disabled: false, checked: false,
    dataset: {}, style: {}, validity: { valid: true }, valueAsNumber: 0, files: [],
    className: '', firstElementChild: null, lastElementChild: { dataset: {} },
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    addEventListener() {}, removeEventListener() {},
    querySelector() { return makeNode(); }, querySelectorAll() { return []; },
    closest() { return null; }, append() {}, replaceChildren() {},
    insertAdjacentHTML() {}, focus() {}, click() {}, remove() {}, showModal() {}, close() {}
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
  Intl, Map, Set, Number, String, Boolean, Array, Object, Date, Math, JSON,
  Promise, Error, setTimeout, clearTimeout, encodeURIComponent
};
vm.createContext(ctx);
vm.runInContext(
  fs.readFileSync(path.join(appDir, 'dinh_tuyen_module.js'), 'utf8') + '\\n' +
  fs.readFileSync(path.join(appDir, 'giao_dien.js'), 'utf8'),
  ctx
);

const nhac = 'Mở lại AutoIXD để module này hoạt động.';
const theCanKhoiDongLai = ctx.renderModuleCard({
  id: 'xin_chao', ten: 'Xin chào', nhom: 'Khác', phien_ban: '1.0',
  mo_ta: 'Module mẫu.', kieu: 'a', bat: true, loi: '', can_khoi_dong_lai: true
});
assert.ok(theCanKhoiDongLai.includes('<p class="evidence" role="status">' + nhac + '</p>'));
assert.ok(!theCanKhoiDongLai.includes('<button'));
assert.ok(!theCanKhoiDongLai.includes('data-mo'));

const theDaNap = ctx.renderModuleCard({
  id: 'cat_thep', ten: 'Cắt thép tối ưu', nhom: 'QS', phien_ban: '1.0',
  mo_ta: 'Tính cắt thép.', kieu: 'a', bat: true, loi: '', can_khoi_dong_lai: false
});
assert.ok(!theDaNap.includes(nhac));

const theDangTat = ctx.renderModuleCard({
  id: 'xin_chao', ten: 'Xin chào', nhom: 'Khác', phien_ban: '1.0',
  mo_ta: 'Module mẫu.', kieu: 'a', bat: false, loi: '', can_khoi_dong_lai: true
});
assert.ok(!theDangTat.includes(nhac));

const theKieuB = ctx.renderModuleCard({
  id: 'app_ngoai', ten: 'App ngoài', nhom: 'Khác', phien_ban: '1.0',
  mo_ta: 'App kiểu b.', kieu: 'b', bat: true, loi: '', can_khoi_dong_lai: true
});
assert.ok(!theKieuB.includes(nhac));

const theLoi = ctx.renderModuleCard({
  id: 'loi_mod', ten: 'Lỗi', nhom: 'Khác', phien_ban: '1.0',
  mo_ta: 'Module lỗi.', kieu: 'a', bat: true, loi: 'Thiếu module.py.', can_khoi_dong_lai: true
});
assert.ok(!theLoi.includes(nhac));
"""
        kq = subprocess.run(
            [which("node"), "-e", js, str(GOC / "app")],
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(kq.returncode, 0, kq.stderr)

    @unittest.skipUnless(which("node"), "Cần Node để kiểm thử JavaScript.")
    def test_doi_module_giu_khung_va_tat_thi_bo(self):
        js = """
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
    id, value: '', textContent: '', hidden: false, disabled: false, checked: false,
    dataset: {}, style: {}, validity: { valid: true }, valueAsNumber: 0, files: [],
    className: '', firstElementChild: null, lastElementChild: { dataset: {} },
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    addEventListener() {}, removeEventListener() {},
    querySelector() { return makeNode(); }, querySelectorAll() { return []; },
    closest() { return null; }, append() {}, replaceChildren() {},
    insertAdjacentHTML() {}, focus() {}, click() {}, remove() {}, showModal() {}, close() {}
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
  Intl, Map, Set, Number, String, Boolean, Array, Object, Date, Math, JSON,
  Promise, Error, setTimeout, clearTimeout, encodeURIComponent
};
function khungGia() {
  const n = makeNode();
  n.parentNode = null;
  n.remove = () => {
    if (!n.parentNode) return;
    n.parentNode.children.splice(n.parentNode.children.indexOf(n), 1);
    n.parentNode = null;
  };
  n.replaceWith = moi => {
    const cha = n.parentNode;
    cha.children[cha.children.indexOf(n)] = moi;
    moi.parentNode = cha;
    n.parentNode = null;
  };
  return n;
}
doc.createElement = khungGia;
vm.createContext(ctx);
vm.runInContext(
  fs.readFileSync(path.join(appDir, 'dinh_tuyen_module.js'), 'utf8') + '\\n' +
  fs.readFileSync(path.join(appDir, 'giao_dien.js'), 'utf8'),
  ctx
);
const panel = makeNode();
panel.children = [];
Object.defineProperty(panel, 'firstElementChild', { get: () => panel.children[0] ?? null });
panel.append = n => { n.parentNode = panel; panel.children.push(n); };
panel.replaceChildren = (...ds) => { panel.children.length = 0; ds.forEach(panel.append); };
const muc = id => ({ id, ten: id, kieu: 'a', web: '/module/' + id + '/web/index.html' });
const hien = () => panel.children.filter(n => !n.hidden).map(n => n.dataset.module);

ctx.moModule(panel, muc('mot'));
const khungMot = panel.children[0];
ctx.moModule(panel, muc('hai'));
assert.deepEqual(hien(), ['hai']);
ctx.moModule(panel, muc('mot'));
assert.deepEqual(hien(), ['mot']);
assert.equal(panel.children.length, 2);
assert.equal(panel.children[0], khungMot);

// Máy chủ vẽ lại trạng thái app đang ẩn thì không được chiếm màn hình.
ctx.moModule(panel, { id: 'ngoai', ten: 'ngoai', kieu: 'b', cong: 1 });
ctx.moModule(panel, muc('mot'));
ctx.veAppNgoai(panel, { id: 'ngoai', ten: 'ngoai', cong: 1 }, { trang_thai: 'loi', loi: 'x' });
assert.deepEqual(hien(), ['mot']);
assert.equal(panel.children.length, 3);

(async () => {
  const bang = new Map([['view-qs-module-mo', panel]]);
  doc.getElementById = id => bang.get(id) || elements.get(id) || makeNode(id);
  ctx.api = async () => ({ modules: [
    { id: 'mot', ten: 'mot', nhom: 'QS', bat: true, kieu: 'a' },
    { id: 'hai', ten: 'hai', nhom: 'QS', bat: false, kieu: 'a' },
    { id: 'moi', ten: 'moi', nhom: 'QS', bat: true, kieu: 'a', can_khoi_dong_lai: true },
  ] });
  await ctx.napDanhSachModule();
  assert.deepEqual(panel.children.map(n => n.dataset.module), ['mot']);
  assert.equal(vm.runInContext("moduleHashes.has('mot')", ctx), true);
  assert.equal(vm.runInContext("moduleHashes.has('moi')", ctx), false);
})().catch(error => { console.error(error); process.exit(1); });
"""
        kq = subprocess.run(
            [which("node"), "-e", js, str(GOC / "app")],
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(kq.returncode, 0, kq.stderr)

    def test_mac_dinh_khong_nap_xin_chao(self):
        self.bat_may_chu()
        _, du_lieu, _ = self.gui("/api/modules")
        self.assertEqual(
            {muc["id"]: muc["bat"] for muc in du_lieu["modules"]},
            {"lap_bao_cao": True, "tra_cuu_ho_so": True},
        )

    def test_bo_loc_cong_truong_ham_thuan(self):
        js_path = GOC / "app" / "giao_dien.js"
        source = js_path.read_text(encoding="utf-8")
        for ten_ham in ("siteColorClass", "filterValidSiteIds", "summarizeSiteSelection", "shouldShowSiteBadges"):
            self.assertIn(f"function {ten_ham}(", source)
        self.assertIn("log-site-btn", source)
        self.assertIn("aria-haspopup", source)
        self.assertIn("aria-expanded", source)

        node = which("node")
        if not node:
            return
        js = """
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
    id, value: '', textContent: '', hidden: false, disabled: false, checked: false,
    dataset: {}, style: {}, validity: { valid: true }, valueAsNumber: 0, files: [],
    className: '', firstElementChild: null, lastElementChild: { dataset: {} },
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    addEventListener() {}, removeEventListener() {},
    querySelector() { return makeNode(); }, querySelectorAll() { return []; },
    closest() { return null; }, contains() { return false; },
    append() {}, replaceChildren() {}, insertAdjacentHTML() {},
    focus() {}, click() {}, remove() {}, showModal() {}, close() {}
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
  Intl, Map, Set, Number, String, Boolean, Array, Object, Date, Math, JSON,
  Promise, Error, setTimeout, clearTimeout, encodeURIComponent
};
vm.createContext(ctx);
vm.runInContext(
  fs.readFileSync(path.join(appDir, 'dinh_tuyen_module.js'), 'utf8') + '\\n' +
  fs.readFileSync(path.join(appDir, 'giao_dien.js'), 'utf8'),
  ctx
);

const sites = [
  { id: 'ct1', ten: 'Công trường A' },
  { id: 'ct2', ten: 'Công trường B' },
  { id: 'ct3', ten: 'Công trường C' },
  { id: 'ct4', ten: 'Công trường D' },
  { id: 'ct5', ten: 'Công trường E' },
  { id: 'ct6', ten: 'Công trường F' },
  { id: 'ct7', ten: 'Công trường G' }
];
assert.equal(ctx.summarizeSiteSelection([], sites), 'Chưa chọn công trường');
assert.equal(ctx.summarizeSiteSelection(['ct1'], sites), 'Công trường A');
assert.equal(ctx.summarizeSiteSelection(['ct1', 'ct2'], sites), '2 công trường');
assert.equal(ctx.summarizeSiteSelection(sites.map(s => s.id), sites), 'Tất cả công trường');

assert.equal(ctx.siteColorClass('ct1', sites), 'site-c-a');
assert.equal(ctx.siteColorClass('ct6', sites), 'site-c-f');
assert.equal(ctx.siteColorClass('ct7', sites), 'site-c-a');
assert.equal(ctx.siteColorClass('chua_phan', sites), 'site-c-none');

assert.deepEqual(
  Array.from(ctx.filterValidSiteIds(['ct1', 'da_xoa', 'ct1', 'ct3', 123], ['ct1', 'ct2', 'ct3'])),
  ['ct1', 'ct3']
);
assert.equal(ctx.shouldShowSiteBadges([], sites), false);
assert.equal(ctx.shouldShowSiteBadges(['ct1'], sites), false);
assert.equal(ctx.shouldShowSiteBadges(['ct1', 'ct2'], sites), true);
"""
        kq = subprocess.run(
            [node, "-e", js, str(GOC / "app")],
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(kq.returncode, 0, kq.stderr)

    def test_cong_tac_luu_va_module_tat_tra_404(self):
        tam_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tam_dir.cleanup)
        tam_module = Path(tam_dir.name).resolve()
        copytree(GOC / "docs" / "vi_du_module" / "xin_chao", tam_module / "xin_chao", ignore=ignore_patterns("__pycache__"))
        self.tao_module_mau(tam_module)
        server = self.bat_may_chu(thu_muc_module=tam_module)
        _, du_lieu, _ = self.gui("/api/modules")
        self.assertEqual({muc["id"]: muc["bat"] for muc in du_lieu["modules"]},
                         {"mau_bat": True, "xin_chao": False})
        self.assertEqual(self.gui("/api/module/xin_chao/chao")[0], 404)
        self.assertEqual(self.gui("/api/cau-hinh", {"module_bat": {"xin_chao": True}})[0], 200)
        self.assertEqual(self.gui("/api/module/xin_chao/chao")[0], 404)
        _, the, _ = self.gui("/api/modules")
        self.assertTrue(next(m for m in the["modules"] if m["id"] == "xin_chao")["can_khoi_dong_lai"])
        self.bat_may_chu(thu_muc_module=tam_module)
        self.assertEqual(self.gui("/api/module/xin_chao/chao")[1]["loi_chao"], "Xin chào từ AutoIXD!")
        self.assertEqual(self.gui("/module/xin_chao/web/index.html")[0], 200)
        self.assertEqual(self.gui("/api/cau-hinh", {"module_bat": {"mau_bat": False}})[0], 200)
        self.assertEqual(self.gui("/api/cau-hinh", {"module_bat": {"mau_bat": "true"}})[0], 400)
        self.assertEqual(self.gui("/api/module/mau_bat/chao")[0], 404)
        self.assertEqual(self.gui("/module/mau_bat/web/index.html")[0], 404)
        app_moi = may_chu.UngDung(server.ung_dung.tep_cau_hinh, self.tam / "phien")
        self.assertEqual(app_moi.doc_cau_hinh()["module_bat"], {"xin_chao": True, "mau_bat": False})

    def test_gop_vao_tra_qua_api_va_cha_khong_co_van_hien(self):
        tam_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tam_dir.cleanup)
        tam_module = Path(tam_dir.name).resolve()
        self.tao_module_mau(tam_module)
        for ma, them in (("con", {"gop_vao": "mau_bat", "ten_tab_con": "Tab con"}),
                         ("mo_coi", {"gop_vao": "khong_co"}),
                         ("tu_gop", {"gop_vao": "tu_gop"}),
                         ("ten_rong", {"gop_vao": "mau_bat", "ten_tab_con": " "})):
            copytree(tam_module / "mau_bat", tam_module / ma)
            tep = tam_module / ma / "module.json"
            tep.write_text(json.dumps(json.loads(tep.read_text(encoding="utf-8")) | {"id": ma} | them),
                           encoding="utf-8")
        self.bat_may_chu(thu_muc_module=tam_module)
        _, du_lieu, _ = self.gui("/api/modules")
        the = {muc["id"]: muc for muc in du_lieu["modules"]}
        self.assertEqual((the["con"]["gop_vao"], the["con"]["ten_tab_con"]), ("mau_bat", "Tab con"))
        self.assertNotIn("gop_vao", the["mau_bat"])
        # Cha không tồn tại: module vẫn bật, không lỗi (giao diện hiện như module thường).
        self.assertTrue(the["mo_coi"]["bat"])
        self.assertEqual(the["mo_coi"]["loi"], "")
        for ma in ("tu_gop", "ten_rong"):
            with self.subTest(ma=ma):
                self.assertFalse(the[ma]["bat"])
                self.assertTrue(the[ma]["loi"])

    def test_tep_tinh_va_duong_dan(self):
        self.tao_module_mau(self.tam / "modules")
        self.bat_may_chu(self.tam / "modules")
        self.assertEqual(self.gui("/module/mau_bat/web/index.html?theme=light")[2], "text/html")
        self.assertEqual(self.gui("/module/mau_bat/web/chao.js")[2], "text/javascript")
        for duong_dan in ("../module.py", "%2e%2e/module.py", "%2E%2E%5Cmodule.py"):
            with self.subTest(duong_dan=duong_dan):
                self.assertEqual(self.gui("/module/mau_bat/web/" + duong_dan)[0], 400)
        self.assertEqual(self.gui("/api/module/mau_bat/%2e%2e/chao", {})[0], 400)
        self.assertEqual(self.gui("/module/mau_bat/module.py")[0], 404)
        self.assertEqual(self.gui("/module/mau_bat/web/index.html", method="HEAD")[0], 405)
        self.assertEqual(self.gui("/module/mau_bat/web/index.html", {})[0], 405)

    def test_xac_thuc_api_module(self):
        self.tao_module_mau(self.tam / "modules")
        self.bat_may_chu(self.tam / "modules")
        self.assertEqual(self.gui("/api/module/mau_bat/chao", token="sai")[0], 403)
        self.assertEqual(self.gui("/api/module/mau_bat/chao", origin="http://localhost")[0], 403)
        self.assertEqual(self.gui("/api/module/mau_bat/chao", {}, origin=self.goc_http)[0], 200)

    def test_khong_luu_thu_muc_module_them_khong_ton_tai(self):
        self.bat_may_chu(self.tam / "modules_trong")
        hop_le = self.tam / "module_hop_le"
        hop_le.mkdir()
        self.assertEqual(self.gui("/api/cau-hinh", {"thu_muc_module_them": [str(hop_le)]})[0], 200)
        khong_co = self.tam / "module_khong_ton_tai"
        trang_thai, kq, *_ = self.gui("/api/cau-hinh", {"thu_muc_module_them": [str(hop_le), str(khong_co)]})
        self.assertEqual(trang_thai, 400)
        self.assertIn("Không tìm thấy thư mục", kq["loi"])
        self.assertEqual(self.gui("/api/cau-hinh")[1]["cau_hinh"]["thu_muc_module_them"], [str(hop_le)])
        tuong_doi = khong_co.relative_to(GOC)
        trang_thai, kq, _ = self.gui("/api/cau-hinh", {"thu_muc_module_them": [str(tuong_doi)]})
        self.assertEqual(trang_thai, 400)
        self.assertNotIn(str(GOC), kq["loi"])

    def test_thu_muc_module_them_da_mat_khong_chan_them_bo(self):
        self.bat_may_chu(self.tam / "modules_trong")
        da_mat, se_bo, moi = [self.tam / ten for ten in ("da_mat", "se_bo", "moi")]
        for d in (da_mat, se_bo, moi):
            d.mkdir()
        self.assertEqual(self.gui("/api/cau-hinh", {"thu_muc_module_them": [str(da_mat), str(se_bo)]})[0], 200)
        da_mat.rmdir()
        for ds in ([da_mat, se_bo, moi], [da_mat, moi]):
            duong_dan = [str(d) for d in ds]
            trang_thai, kq, _ = self.gui("/api/cau-hinh", {"thu_muc_module_them": duong_dan})
            self.assertEqual(trang_thai, 200, kq)
            self.assertEqual(kq["cau_hinh"]["thu_muc_module_them"], duong_dan)

    def test_thu_muc_module_them_chan_o_mang_va_thu_muc_bao_ve(self):
        self.bat_may_chu(self.tam / "modules_trong")
        self.assertEqual(
            self.gui("/api/cau-hinh", {"thu_muc_module_them": [str(Path(self.tam.anchor))]})[0],
            400,
        )
        mod_mang = self.tam / "mod_mang"
        self.tao_manifest(mod_mang, "mod_mang", web="index.html")
        (mod_mang / "index.html").touch()
        (mod_mang / "module.py").write_text("def xu_ly(*args):\n    return 200, {}\n", encoding="utf-8")
        with patch.object(may_chu, "_GET_DRIVE_TYPE", lambda _goc: 4):
            self.assertEqual(
                self.gui("/api/cau-hinh", {"thu_muc_module_them": [str(mod_mang)]})[0],
                400,
            )
        with patch.object(quan_ly_module, "_GET_DRIVE_TYPE", lambda _goc: 4):
            ds = quan_ly_module.quet(self.tam / "modules_trong", thu_muc_them=[mod_mang])
        self.assertIn("ổ đĩa cục bộ", ds["mod_mang"].loi)
        self.assertFalse(ds["mod_mang"].bat({"mod_mang": True}))

    def test_thu_muc_module_them_cho_thu_muc_con_trong_ho_so(self):
        self.bat_may_chu(self.tam / "modules_trong")
        o_dia = self.tam / "o"
        ho_so = o_dia / "Users" / "nguoi"
        duoc = [ho_so / t / "mod" for t in ("Downloads", "Desktop", "Documents")]
        cam = [ho_so, ho_so.parent, ho_so.parent / "nguoi_khac" / "Downloads",
               *(d.parent for d in duoc), ho_so / "OneDrive", ho_so / "OneDrive" / "mod",
               ho_so / "AppData" / "mod", ho_so / ".ssh" / "mod"]
        for thu_muc in (*duoc, *cam):
            thu_muc.mkdir(parents=True, exist_ok=True)
        moi_truong = {"USERPROFILE": str(ho_so), "SystemDrive": str(o_dia)}
        with patch.dict(may_chu.os.environ, moi_truong):
            for thu_muc, ma in [(d, 200) for d in duoc] + [(d, 400) for d in cam]:
                with self.subTest(thu_muc=thu_muc):
                    self.assertEqual(
                        self.gui("/api/cau-hinh", {"thu_muc_module_them": [str(thu_muc)]})[0], ma)

    def test_index_html_co_csp_frame_src_nhu_trang_goc(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cong = sock.getsockname()[1]
        goc = self.tam / "modules"
        self.tao_manifest(goc / "app", "app", chay={
            "dia_chi": f"http://127.0.0.1:{cong}/",
            "lenh": [sys.executable, "-I", "-B", "chay.py"],
        })
        self.bat_may_chu(goc)
        for duong_dan in ("/", "/index.html"):
            with self.subTest(duong_dan=duong_dan):
                with self.http.open(self.goc_http + duong_dan, timeout=10) as resp:
                    csp = resp.headers["Content-Security-Policy"]
                self.assertIn(f"frame-src 'self' http://127.0.0.1:{cong}", csp)

    def test_module_noi_bo_sai_id_khong_lam_hong_module_hop_le(self):
        goc = self.tam / "modules"
        hop_le = goc / "hop_le"
        self.tao_manifest(hop_le, "hop_le", web="index.html")
        (hop_le / "index.html").touch()
        (hop_le / "module.py").write_text("def xu_ly(*args):\n    return 200, {}\n", encoding="utf-8")
        for ten_sai in ("aaa_gia", "zzz_gia"):
            sai = goc / ten_sai
            self.tao_manifest(sai, "hop_le", web="index.html")
            (sai / "index.html").touch()
            (sai / "module.py").write_text("raise AssertionError('Khong duoc nap')\n", encoding="utf-8")
        ds = quan_ly_module.quet(goc)
        self.assertEqual(ds["hop_le"].loi, "")
        self.assertTrue(ds["hop_le"].bat({}))
        self.assertIsNotNone(ds["hop_le"].xu_ly)
        for ten_sai in ("aaa_gia", "zzz_gia"):
            self.assertTrue(ds[ten_sai].loi)
            self.assertFalse(ds[ten_sai].bat({ten_sai: True}))
