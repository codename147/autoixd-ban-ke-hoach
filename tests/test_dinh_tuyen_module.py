from pathlib import Path
from shutil import which
import subprocess
import unittest


NODE = which("node")
DINH_TUYEN = Path(__file__).resolve().parents[1] / "app" / "dinh_tuyen_module.js"


@unittest.skipUnless(NODE, "Cần Node để kiểm thử JavaScript.")
class DinhTuyenModuleTest(unittest.TestCase):
    def chay_node(self, noi_dung):
        ket_qua = subprocess.run(
            [NODE, "-e", noi_dung, str(DINH_TUYEN)],
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(ket_qua.returncode, 0, ket_qua.stderr)

    def test_nhom_quyet_dinh_tab_va_duong_dan(self):
        self.chay_node("""
const assert = require('node:assert/strict');
const { moduleDestination } = require(process.argv[1]);
const id = 'cat_thep';

for (const [nhom, workspace] of [
  ['QS', 'qs'],
  ['Nội nghiệp', 'noi-nghiep'],
  ['KCS', 'module'],
  ['Khác', 'module'],
  ['Chưa phân nhóm', 'module'],
  [undefined, 'module']
]) {
  assert.deepEqual(moduleDestination({ id, nhom }), {
    workspace,
    id: 'module-mo-cat_thep',
    hash: '#' + workspace + '/module-mo-cat_thep'
  });
}
""")

    def test_duong_dan_cu_va_lien_ket_truc_tiep(self):
        self.chay_node("""
const assert = require('node:assert/strict');
const { resolveModuleRoute } = require(process.argv[1]);
const cu = '#module/module-mo-cat_thep';
const moi = '#qs/module-mo-cat_thep';
const trangDau = workspace => ({qs: '#qs/boc-kl', module: '#module/module-danh-sach'})[workspace];
const trangChinh = '#bao-cao/tong-quan';
const dangBat = new Map([['cat_thep', moi]]);
const routes = new Map([[moi, {}]]);
assert.deepEqual(resolveModuleRoute(cu, routes, dangBat, trangDau, trangChinh, false),
  { hash: moi, entryHash: moi });
assert.deepEqual(resolveModuleRoute(moi, routes, dangBat, trangDau, trangChinh, false),
  { hash: moi, entryHash: moi });
assert.deepEqual(resolveModuleRoute(moi, new Map(), new Map(), trangDau, trangChinh, true),
  { hash: '#qs/boc-kl', entryHash: moi });
assert.deepEqual(resolveModuleRoute(moi, new Map(), new Map(), trangDau, trangChinh, false),
  { hash: '#qs/boc-kl', entryHash: '#qs/boc-kl' });
""")

    def test_gop_vao_chi_khi_cha_dang_hien_cung_tab(self):
        self.chay_node("""
const assert = require('node:assert/strict');
const { moduleParents } = require(process.argv[1]);
const ds = [
  { id: 'qlcl', nhom: 'QS' },
  { id: 'chin', nhom: 'QS', gop_vao: 'qlcl' },
  { id: 'mo_coi', nhom: 'QS', gop_vao: 'khong_co' },
  { id: 'khac_tab', nhom: 'KCS', gop_vao: 'qlcl' },
  { id: 'chau', nhom: 'QS', gop_vao: 'chin' },
  { id: 'tu_gop', nhom: 'QS', gop_vao: 'tu_gop' }
];
assert.deepEqual([...moduleParents(ds)], [['chin', 'qlcl']]);
// Cha tắt (không có trong danh sách đang hiện) thì con hiện như module thường.
assert.deepEqual([...moduleParents(ds.filter(m => m.id !== 'qlcl'))], []);
""")
