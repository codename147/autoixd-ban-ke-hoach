'use strict';

const API_BASE = '/api/module/lap_bao_cao';
const TOI_DA_BYTE_MAU = 20 * 1024 * 1024;
const TOI_DA_TONG_NGUON = 25 * 1024 * 1024;
const DUOI_MAU_HOP_LE = ['.docx', '.docm', '.dotx', '.dotm', '.doc', '.rtf', '.odt', '.xlsx', '.xlsm', '.xls', '.xlsb', '.xltx', '.xltm'];
const DUOI_NGUON_HOP_LE = [...DUOI_MAU_HOP_LE, '.csv', '.md', '.txt'];

const byId = id => document.getElementById(id);

let token = '';
let daNapBanDau = false;

let dsMau = [];
let maMauDangChon = '';
let dsTepNguon = []; // [{ id, ten, kich_thuoc, noi_dung_b64 }]
let dsCongTruong = [];
let cheDo = 'tu_dong';
let tabDangXem = 'tbl';

let ketQuaTongHop = null; // { muc: [{the, gia_tri, nguon, thieu}], tom_tat, canh_bao }
let hanhDongXacNhan = null;

// --- Chủ đề & Token phiên ---
function apDungChuDe(chuDe) {
  if (chuDe === 'light' || chuDe === 'dark') {
    document.documentElement.dataset.theme = chuDe;
  }
}

function docThamSoBanDau() {
  try {
    const query = new URLSearchParams(location.search);
    apDungChuDe(query.get('theme'));
    const qToken = query.get('phien') || query.get('token');
    if (qToken) token = qToken;

    if (location.hash && location.hash.length > 1) {
      const hash = new URLSearchParams(location.hash.slice(1));
      const hTheme = hash.get('theme');
      if (hTheme) apDungChuDe(hTheme);
      const hToken = hash.get('phien') || hash.get('token');
      if (hToken) token = hToken;
    }
  } catch {
    // Bỏ qua nếu URL không có tham số hợp lệ.
  }
}

let chieuCaoDaGui = 0;

function baoChieuCaoIframe() {
  try {
    if (window.parent && window.parent !== window) {
      const main = document.querySelector('main.lbc-page');
      const h = Math.ceil(main ? main.getBoundingClientRect().height : (document.body.scrollHeight || 0));
      if (h > 0 && h !== chieuCaoDaGui) {
        chieuCaoDaGui = h;
        window.parent.postMessage(
          { loai: 'autoixd-module-height', module: 'lap_bao_cao', height: h },
          location.origin
        );
      }
    }
  } catch {
    // Bỏ qua nếu không gửi được tới cửa sổ cha.
  }
}

function khoiTaoTheoDoiChieuCao() {
  if (typeof ResizeObserver !== 'undefined') {
    const target = document.querySelector('main.lbc-page') || document.body;
    const ro = new ResizeObserver(() => baoChieuCaoIframe());
    ro.observe(target);
  }
  window.addEventListener('resize', baoChieuCaoIframe);
}

// --- Tiện ích chung ---
function datLoi(id, thongBao) {
  const el = byId(id);
  if (!el) return;
  if (thongBao) {
    el.textContent = thongBao;
    el.hidden = false;
  } else {
    el.textContent = '';
    el.hidden = true;
  }
}

function datThongBao(id, thongBao) {
  const el = byId(id);
  if (el) el.textContent = thongBao || '';
}

function dinhDangKichThuoc(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function duoiTep(ten) {
  const idx = String(ten || '').lastIndexOf('.');
  return idx >= 0 ? String(ten).slice(idx).toLowerCase() : '';
}

function boDuoiTep(ten) {
  const idx = String(ten || '').lastIndexOf('.');
  return idx > 0 ? String(ten).slice(0, idx) : String(ten || '');
}

function docFileBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || '');
      const comma = result.indexOf(',');
      resolve(comma >= 0 ? result.slice(comma + 1) : result);
    };
    reader.onerror = () => reject(new Error(`Không đọc được tệp "${file.name}".`));
    reader.readAsDataURL(file);
  });
}

function taiBase64VeMay(b64, tenTep, mime) {
  const binary = atob(b64);
  const len = binary.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  const blob = new Blob([bytes], { type: mime || 'application/octet-stream' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = tenTep || 'bao_cao';
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ngayIso(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function khoiTaoKhoangNgayMacDinh() {
  const homNay = new Date();
  const dauThang = new Date(homNay.getFullYear(), homNay.getMonth(), 1);
  const elTu = byId('lbc-tu-ngay');
  const elDen = byId('lbc-den-ngay');
  if (elTu && !elTu.value) elTu.value = ngayIso(dauThang);
  if (elDen && !elDen.value) elDen.value = ngayIso(homNay);
}

function tenHienThiThe(the) {
  const sach = String(the || '').replace(/^\{+|\}+$/g, '').trim();
  if (!sach) return 'Mục không tên';
  const nhan = sach.replace(/[_-]+/g, ' ');
  return nhan.charAt(0).toUpperCase() + nhan.slice(1);
}

function mucCoThieu(muc) {
  if (!muc) return true;
  const val = String(muc.gia_tri ?? '').trim();
  if (!val) return true;
  if (val.includes('[?]')) return true;
  return Boolean(muc.thieu) && val === String(muc.gia_tri_goc ?? '').trim();
}

// --- Gọi API ---
async function goiApi(duongDan, duLieu) {
  const headers = {};
  if (token) {
    headers['X-Phien'] = token;
    headers['X-Bo-Token'] = token;
  }
  const opts = {
    signal: AbortSignal.timeout(180000),
    headers,
  };
  if (duLieu !== undefined) {
    opts.method = 'POST';
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(duLieu);
  }

  let res;
  try {
    res = await fetch(`${API_BASE}/${duongDan}`, opts);
  } catch (err) {
    throw new Error(
      err.name === 'TimeoutError'
        ? 'Máy chủ phản hồi quá lâu.'
        : 'Không kết nối được máy chủ cục bộ.'
    );
  }

  const json = await res.json().catch(() => null);
  if (!res.ok || !json || json.ok === false) {
    throw new Error(json?.loi || json?.error || `Lỗi máy chủ (${res.status}).`);
  }
  return json;
}

// --- 1. Mẫu báo cáo ---
function mauDangChon() {
  return dsMau.find(m => m.id === maMauDangChon) || null;
}

function dinhDangMauDangChon() {
  return String(mauDangChon()?.loai || '').toLowerCase().replace(/^\./, '');
}

function capNhatNutXuat() {
  const btnDocx = byId('lbc-export-docx');
  const btnXlsx = byId('lbc-export-xlsx');
  const canhBaoMau = mauDangChon()?.canh_bao || '';
  const coKetQua = Boolean(!canhBaoMau && ketQuaTongHop?.muc?.length && maMauDangChon);
  const loai = dinhDangMauDangChon();
  const laWord = loai === 'docx' || loai === 'docm';
  const laExcel = loai === 'xlsx' || loai === 'xlsm';
  btnDocx.disabled = !coKetQua || !laWord;
  btnXlsx.disabled = !coKetQua || !laExcel;
  btnDocx.textContent = `Xuất Word (.${laWord ? loai : 'docx'})`;
  btnXlsx.textContent = `Xuất Excel (.${laExcel ? loai : 'xlsx'})`;
  if (laWord) {
    btnDocx.className = 'btn primary';
    btnXlsx.className = 'btn';
  } else {
    btnDocx.className = 'btn';
    btnXlsx.className = 'btn primary';
  }
}

function veDanhSachMau() {
  const box = byId('lbc-tpl-list');
  box.textContent = '';
  const canhBaoMau = mauDangChon()?.canh_bao || '';
  const canhBao = byId('lbc-tpl-warn');
  canhBao.textContent = canhBaoMau;
  canhBao.hidden = !canhBaoMau;
  if (byId('lbc-synth-btn').dataset.busy !== 'true') byId('lbc-synth-btn').disabled = Boolean(canhBaoMau);
  if (byId('lbc-web-ai-btn').dataset.busy !== 'true') byId('lbc-web-ai-btn').disabled = Boolean(canhBaoMau);

  if (!dsMau.length) {
    const empty = document.createElement('div');
    empty.className = 'lbc-empty';
    empty.textContent = 'Chưa có mẫu báo cáo nào. Bấm "+ Tải mẫu mới (Word / Excel)" để thêm.';
    box.appendChild(empty);
    capNhatNutXuat();
    return;
  }

  for (const m of dsMau) {
    const item = document.createElement('div');
    item.className = 'lbc-tpl-item' + (m.id === maMauDangChon ? ' active' : '');
    item.setAttribute('role', 'option');
    item.setAttribute('aria-selected', m.id === maMauDangChon ? 'true' : 'false');
    item.tabIndex = 0;

    const info = document.createElement('div');
    info.className = 'lbc-tpl-info';

    const name = document.createElement('div');
    name.className = 'lbc-tpl-name';
    name.textContent = m.ten || m.id;

    const meta = document.createElement('div');
    meta.className = 'lbc-tpl-meta';
    const soThe = Array.isArray(m.the_giu_cho) ? m.the_giu_cho.length : Number(m.so_the || 0);
    meta.textContent = soThe > 0 ? `${soThe} thẻ giữ chỗ` : 'Không có thẻ giữ chỗ {{...}}';

    info.appendChild(name);
    info.appendChild(meta);

    const actions = document.createElement('div');
    actions.className = 'lbc-tpl-actions';

    const loaiSach = String(m.loai || '').toLowerCase().replace(/^\./, '');
    const pill = document.createElement('span');
    pill.className = 'lbc-pill ' + (loaiSach === 'docx' ? 'docx' : loaiSach === 'xlsx' ? 'xlsx' : '');
    pill.textContent = loaiSach ? `.${loaiSach}` : 'mẫu';

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'lbc-icon-btn';
    delBtn.title = `Xóa mẫu "${m.ten || m.id}"`;
    delBtn.setAttribute('aria-label', `Xóa mẫu ${m.ten || m.id}`);
    delBtn.textContent = '×';
    delBtn.addEventListener('click', ev => {
      ev.stopPropagation();
      moXacNhan(`Xóa mẫu "${m.ten || m.id}" khỏi danh sách?`, () => xoaMau(m.id));
    });

    actions.appendChild(pill);
    actions.appendChild(delBtn);

    item.appendChild(info);
    item.appendChild(actions);

    const chonMau = () => {
      if (maMauDangChon === m.id) return;
      maMauDangChon = m.id;
      datLaiXemTruoc();
      veDanhSachMau();
    };
    item.addEventListener('click', chonMau);
    item.addEventListener('keydown', ev => {
      if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        chonMau();
      }
    });

    box.appendChild(item);
  }

  capNhatNutXuat();
  baoChieuCaoIframe();
}

async function napDanhSachMau() {
  datLoi('lbc-tpl-err', '');
  try {
    const kq = await goiApi('mau');
    dsMau = Array.isArray(kq.mau) ? kq.mau : [];
    if (dsMau.length && !dsMau.some(m => m.id === maMauDangChon)) {
      maMauDangChon = dsMau[0].id;
    } else if (!dsMau.length) {
      maMauDangChon = '';
    }
    veDanhSachMau();
  } catch (err) {
    dsMau = [];
    maMauDangChon = '';
    veDanhSachMau();
    datLoi('lbc-tpl-err', err.message);
  }
}

async function taiLenMauMoi(file) {
  datLoi('lbc-tpl-err', '');
  datThongBao('lbc-tpl-msg', '');
  if (!file) return;

  const duoi = duoiTep(file.name);
  if (!DUOI_MAU_HOP_LE.includes(duoi)) {
    datLoi('lbc-tpl-err', 'Mẫu báo cáo phải là tệp Word hoặc Excel.');
    return;
  }
  if (file.size > TOI_DA_BYTE_MAU) {
    datLoi('lbc-tpl-err', `Tệp mẫu vượt quá giới hạn ${dinhDangKichThuoc(TOI_DA_BYTE_MAU)}.`);
    return;
  }

  const btn = byId('lbc-tpl-upload-btn');
  btn.disabled = true;
  datThongBao('lbc-tpl-msg', `Đang tải lên mẫu "${file.name}"…`);
  try {
    const noiDungB64 = await docFileBase64(file);
    const kq = await goiApi('mau', {
      ten: boDuoiTep(file.name),
      ten_tep: file.name,
      noi_dung_b64: noiDungB64,
    });
    const mauMoi = kq.mau;
    await napDanhSachMau();
    if (mauMoi?.id) {
      maMauDangChon = mauMoi.id;
      datLaiXemTruoc();
      veDanhSachMau();
    }
    datThongBao('lbc-tpl-msg', mauMoi?.canh_bao ? '' : `Đã lưu mẫu "${mauMoi?.ten || file.name}".`);
  } catch (err) {
    datThongBao('lbc-tpl-msg', '');
    datLoi('lbc-tpl-err', err.message);
  } finally {
    btn.disabled = false;
  }
}

async function xoaMau(id) {
  datLoi('lbc-tpl-err', '');
  datThongBao('lbc-tpl-msg', 'Đang xóa mẫu…');
  const maTruoc = maMauDangChon;
  try {
    await goiApi('mau/xoa', { id });
    if (maMauDangChon === id) maMauDangChon = '';
    await napDanhSachMau();
    if (maMauDangChon !== maTruoc || maTruoc === id) {
      datLaiXemTruoc();
    }
    datThongBao('lbc-tpl-msg', 'Đã xóa mẫu.');
  } catch (err) {
    datThongBao('lbc-tpl-msg', '');
    datLoi('lbc-tpl-err', err.message);
  }
}

// --- 2. Nguồn dữ liệu ---
function veChipTepNguon() {
  const box = byId('lbc-file-chips');
  box.textContent = '';

  for (const tep of dsTepNguon) {
    const chip = document.createElement('span');
    chip.className = 'lbc-chip';

    const name = document.createElement('span');
    name.className = 'lbc-chip-name';
    name.title = tep.ten;
    name.textContent = tep.ten;

    const size = document.createElement('span');
    size.className = 'lbc-chip-size';
    size.textContent = dinhDangKichThuoc(tep.kich_thuoc);

    const del = document.createElement('button');
    del.type = 'button';
    del.className = 'lbc-chip-del';
    del.title = `Bỏ tệp ${tep.ten}`;
    del.setAttribute('aria-label', `Bỏ tệp ${tep.ten}`);
    del.textContent = '×';
    del.addEventListener('click', () => {
      dsTepNguon = dsTepNguon.filter(x => x.id !== tep.id);
      veChipTepNguon();
    });

    chip.appendChild(name);
    if (size.textContent) chip.appendChild(size);
    chip.appendChild(del);
    box.appendChild(chip);
  }

  baoChieuCaoIframe();
}

async function themTepNguon(fileList) {
  datLoi('lbc-src-err', '');
  const files = Array.from(fileList || []);
  if (!files.length) return;

  const loiDanhSach = [];
  let tongHienTai = dsTepNguon.reduce((s, x) => s + Number(x.kich_thuoc || 0), 0);
  for (const file of files) {
    const duoi = duoiTep(file.name);
    if (!DUOI_NGUON_HOP_LE.includes(duoi)) {
      loiDanhSach.push(`${file.name} (không hỗ trợ định dạng ${duoi || 'này'})`);
      continue;
    }
    const daTonTai = dsTepNguon.findIndex(x => x.ten === file.name);
    const kichThuocCu = daTonTai >= 0 ? Number(dsTepNguon[daTonTai].kich_thuoc || 0) : 0;
    const tongSau = tongHienTai - kichThuocCu + file.size;
    if (file.size > TOI_DA_TONG_NGUON || tongSau > TOI_DA_TONG_NGUON) {
      loiDanhSach.push(`${file.name} (tổng dung lượng nguồn vượt quá ${dinhDangKichThuoc(TOI_DA_TONG_NGUON)})`);
      continue;
    }
    try {
      const b64 = await docFileBase64(file);
      const item = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        ten: file.name,
        kich_thuoc: file.size,
        noi_dung_b64: b64,
      };
      if (daTonTai >= 0) {
        dsTepNguon[daTonTai] = item;
      } else {
        dsTepNguon.push(item);
      }
      tongHienTai = tongSau;
    } catch (err) {
      loiDanhSach.push(err.message);
    }
  }

  veChipTepNguon();
  if (loiDanhSach.length) {
    datLoi('lbc-src-err', `Bỏ qua tệp không hợp lệ: ${loiDanhSach.join('; ')}.`);
  }
}

async function napNguonZalo() {
  const sel = byId('lbc-zalo-site');
  try {
    const kq = await goiApi('nguon-zalo');
    dsCongTruong = Array.isArray(kq.cong_truong) ? kq.cong_truong : [];
  } catch {
    dsCongTruong = [];
  }

  sel.textContent = '';
  const optAll = document.createElement('option');
  optAll.value = '';
  optAll.textContent = dsCongTruong.length
    ? 'Tất cả công trường'
    : 'Chưa có công trường trong Zalo Sync';
  sel.appendChild(optAll);

  for (const ct of dsCongTruong) {
    const opt = document.createElement('option');
    opt.value = ct.id;
    const soTin = Number(ct.so_tin || 0);
    opt.textContent = `${ct.ten} (${soTin} tin)`;
    sel.appendChild(opt);
  }
}

// --- 3. Chế độ tổng hợp ---
// Làm mới trạng thái agent khi người dùng quay lại từ Cấu hình AI (module nằm trong iframe nên không tự nạp lại).
let agentDangTai = false;
let agentTaiLuc = 0;
async function lamMoiAgent(ep = false) {
  if (agentDangTai || byId('lbc-agent-row').hidden) return;
  if (!ep && Date.now() - agentTaiLuc < 3000) return;
  agentDangTai = true;
  try {
    await napTrangThaiAgent();
  } finally {
    agentDangTai = false;
    agentTaiLuc = Date.now();
  }
}

async function napTrangThaiAgent() {
  const sel = byId('lbc-agent-select');
  const statusEl = byId('lbc-agent-status');
  if (!sel || !statusEl) return;
  try {
    const headers = {};
    if (token) {
      headers['X-Phien'] = token;
      headers['X-Bo-Token'] = token;
    }
    const res = await fetch('/api/ai-agent', {
      headers,
      signal: AbortSignal.timeout(10000),
    });
    const json = await res.json().catch(() => null);
    if (!res.ok || !json || json.ok === false || !Array.isArray(json.agents)) {
      throw new Error(json?.loi || 'Không lấy được trạng thái AI agent.');
    }
    const agents = json.agents;
    const cu = sel.value;
    sel.textContent = '';

    const optAuto = document.createElement('option');
    optAuto.value = '';
    optAuto.textContent = 'Tự động chọn agent mặc định';
    sel.appendChild(optAuto);

    const sanSang = [];
    const daCai = [];
    for (const a of agents) {
      if (!a || !a.ma) continue;
      const opt = document.createElement('option');
      opt.value = a.ma;
      const nhanTT = a.bat ? 'sẵn sàng' : a.co ? 'chưa bật' : 'chưa cài';
      opt.textContent = `${a.ten || a.ma} (${nhanTT})`;
      sel.appendChild(opt);
      if (a.bat) sanSang.push(a.ten || a.ma);
      else if (a.co) daCai.push(a.ten || a.ma);
    }

    if (cu && agents.some(a => a.ma === cu)) {
      sel.value = cu;
    }

    if (sanSang.length) {
      statusEl.textContent = `Sẵn sàng: ${sanSang.join(', ')}.`;
    } else if (daCai.length) {
      statusEl.textContent = `Đã cài (${daCai.join(', ')}) nhưng chưa bật trong Cấu hình AI; sẽ tự chuyển về tổng hợp cứng nếu chưa bật.`;
    } else {
      statusEl.textContent = 'Chưa có AI agent nào được cài hoặc bật trên máy.';
    }
  } catch {
    statusEl.textContent = 'Không kiểm tra được trạng thái AI agent từ máy chủ.';
  }
  baoChieuCaoIframe();
}

function datCheDo(cheDoMoi) {
  cheDo = cheDoMoi === 'ai' ? 'ai' : 'tu_dong';
  const buttons = document.querySelectorAll('#lbc-mode-seg .lbc-seg-opt');
  buttons.forEach(btn => {
    const active = btn.dataset.mode === cheDo;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-checked', active ? 'true' : 'false');
  });
  byId('lbc-agent-row').hidden = cheDo !== 'ai';
  if (cheDo === 'ai') {
    napTrangThaiAgent();
  }
  baoChieuCaoIframe();
}

// --- 4. Xem trước & Đối chiếu ---
function datLaiXemTruoc() {
  ketQuaTongHop = null;
  veCanhBao([]);
  veBangDoiChieu();
  veTomTatVanBan('');
  datThongBao('lbc-export-msg', '');
  datLoi('lbc-export-err', '');
  capNhatNutXuat();
}
function chuyenTabXemTruoc(tab) {
  tabDangXem = tab === 'doc' ? 'doc' : 'tbl';
  const laBang = tabDangXem === 'tbl';
  byId('lbc-pane-tbl').hidden = !laBang;
  byId('lbc-pane-doc').hidden = laBang;

  const btnTbl = byId('lbc-tab-tbl');
  const btnDoc = byId('lbc-tab-doc');
  btnTbl.className = 'btn compact ' + (laBang ? 'primary' : 'ghost');
  btnTbl.setAttribute('aria-selected', laBang ? 'true' : 'false');
  btnDoc.className = 'btn compact ' + (!laBang ? 'primary' : 'ghost');
  btnDoc.setAttribute('aria-selected', !laBang ? 'true' : 'false');
  if (!laBang && ketQuaTongHop) {
    veTomTatVanBan(taoTomTatHienTai());
  }
  baoChieuCaoIframe();
}

function capNhatThongKeXemTruoc() {
  const metaEl = byId('lbc-preview-meta');
  const badgeEl = byId('lbc-missing-badge');

  if (!ketQuaTongHop || !Array.isArray(ketQuaTongHop.muc)) {
    metaEl.textContent = 'Chưa có dữ liệu xem trước. Chọn mẫu, nạp nguồn và bấm Tổng hợp xem trước.';
    badgeEl.hidden = true;
    return;
  }

  const tong = ketQuaTongHop.muc.length;
  const soThieu = ketQuaTongHop.muc.filter(mucCoThieu).length;
  const soDu = tong - soThieu;
  const mau = mauDangChon();
  const tenMau = mau ? `${mau.ten}${mau.loai ? '.' + String(mau.loai).replace(/^\./, '') : ''}` : 'mẫu đã chọn';

  metaEl.textContent = '';
  const bTen = document.createElement('strong');
  bTen.textContent = tenMau;
  metaEl.append('Mẫu đang chọn: ', bTen, ` · ${soDu}/${tong} mục đủ số liệu`);

  if (soThieu > 0) {
    const spanThieu = document.createElement('span');
    spanThieu.style.color = 'var(--orange)';
    spanThieu.textContent = ` · ${soThieu} mục cần kiểm`;
    metaEl.appendChild(spanThieu);

    badgeEl.className = 'lbc-pill warn';
    badgeEl.textContent = `${soThieu} ô thiếu`;
    badgeEl.hidden = false;
  } else {
    badgeEl.className = 'lbc-pill ok';
    badgeEl.textContent = tong > 0 ? 'Đủ số liệu' : '0 mục';
    badgeEl.hidden = false;
  }
}

function taoTomTatHienTai() {
  if (!ketQuaTongHop) return '';
  const dsMuc = Array.isArray(ketQuaTongHop.muc) ? ketQuaTongHop.muc : [];
  const goc = String(ketQuaTongHop.tom_tat || '').trim();
  if (!dsMuc.length) return goc;

  const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  let ketQua = goc;
  const mucChuaCoTrongVanBan = [];

  for (const muc of dsMuc) {
    const theSach = String(muc.the || '').replace(/^\{+|\}+$/g, '').trim();
    if (!theSach) continue;
    const giaTri = String(muc.gia_tri ?? '').trim();
    const daSua = String(muc.gia_tri ?? '') !== String(muc.gia_tri_goc ?? '');
    const nhanNguon = daSua
      ? ' (đã sửa tay)'
      : muc.nguon && muc.nguon !== 'Cần nhập tay'
        ? ` (${muc.nguon})`
        : '';
    const dongMoi = `• ${theSach}: ${giaTri}${nhanNguon}`;
    const re = new RegExp(`^([•\\-*]\\s*${esc(theSach)}\\s*:).*$`, 'm');
    if (ketQua && re.test(ketQua)) {
      ketQua = ketQua.replace(re, () => dongMoi);
    } else if (daSua) {
      mucChuaCoTrongVanBan.push(dongMoi);
    }
  }

  if (!ketQua) {
    return dsMuc
      .map(m => {
        const theSach = String(m.the || '').replace(/^\{+|\}+$/g, '').trim();
        const giaTri = String(m.gia_tri ?? '').trim();
        return `• ${theSach}: ${giaTri}`;
      })
      .join('\n');
  }
  if (mucChuaCoTrongVanBan.length) {
    ketQua += '\n\nĐã chỉnh sửa trực tiếp:\n' + mucChuaCoTrongVanBan.join('\n');
  }
  return ketQua;
}

function veTomTatVanBan(vanBan) {
  const box = byId('lbc-pane-doc');
  box.textContent = '';

  const text = String(vanBan || '').trim();
  if (!text) {
    const empty = document.createElement('div');
    empty.className = 'lbc-empty';
    empty.textContent = ketQuaTongHop
      ? 'Không có nội dung tóm tắt văn bản.'
      : 'Chưa có nội dung tóm tắt văn bản.';
    box.appendChild(empty);
    return;
  }

  // Làm nổi bật các vị trí [?] mà không dùng innerHTML
  const parts = text.split(/(\[\?\])/g);
  for (const part of parts) {
    if (part === '[?]') {
      const mark = document.createElement('span');
      mark.className = 'lbc-mark-missing';
      mark.textContent = '[?]';
      box.appendChild(mark);
    } else if (part) {
      box.appendChild(document.createTextNode(part));
    }
  }
}

function veCanhBao(canhBao) {
  const box = byId('lbc-warn-box');
  box.textContent = '';

  const ds = Array.isArray(canhBao)
    ? canhBao.filter(Boolean)
    : canhBao
      ? [String(canhBao)]
      : [];

  if (!ds.length) {
    box.hidden = true;
    return;
  }

  if (ds.length === 1) {
    box.textContent = ds[0];
  } else {
    const title = document.createElement('strong');
    title.textContent = 'Lưu ý khi tổng hợp:';
    const ul = document.createElement('ul');
    for (const item of ds) {
      const li = document.createElement('li');
      li.textContent = String(item);
      ul.appendChild(li);
    }
    box.appendChild(title);
    box.appendChild(ul);
  }
  box.hidden = false;
}

function veBangDoiChieu() {
  const tbody = byId('lbc-preview-rows');
  tbody.textContent = '';

  const dsMuc = ketQuaTongHop?.muc;
  if (!Array.isArray(dsMuc) || !dsMuc.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 3;
    td.className = 'lbc-empty';
    td.textContent = ketQuaTongHop
      ? 'Mẫu không có thẻ giữ chỗ nào để đối chiếu.'
      : 'Chưa có mục đối chiếu. Hãy chọn mẫu báo cáo bên trái và bấm Tổng hợp xem trước.';
    tr.appendChild(td);
    tbody.appendChild(tr);
    capNhatThongKeXemTruoc();
    capNhatNutXuat();
    return;
  }

  dsMuc.forEach((muc, idx) => {
    const tr = document.createElement('tr');

    // Cột 1: Mục trong mẫu
    const tdField = document.createElement('td');
    const title = document.createElement('div');
    title.className = 'lbc-field-title';
    title.textContent = tenHienThiThe(muc.the);

    const tag = document.createElement('div');
    tag.className = 'lbc-field-tag';
    const theText = String(muc.the || '');
    tag.textContent = theText.startsWith('{{') ? theText : `{{${theText}}}`;

    tdField.appendChild(title);
    tdField.appendChild(tag);

    // Cột 2: Giá trị dự kiến (sửa trực tiếp)
    const tdVal = document.createElement('td');
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'lbc-val-edit';
    input.value = String(muc.gia_tri ?? '');
    input.setAttribute('aria-label', `Giá trị cho mục ${muc.the}`);

    // Cột 3: Nguồn trích
    const tdSrc = document.createElement('td');
    tdSrc.className = 'lbc-src-cell';

    const capNhatTrangThaiDong = () => {
      const thieu = mucCoThieu(dsMuc[idx]);
      tdSrc.textContent = muc.nguon || (thieu ? 'Cần nhập tay' : '—');
      input.classList.toggle('missing', thieu);
      tdSrc.classList.toggle('missing', thieu);
    };
    capNhatTrangThaiDong();

    input.addEventListener('input', () => {
      dsMuc[idx].gia_tri = input.value;
      muc.nguon = input.value === muc.gia_tri_goc ? muc.nguon_goc : (input.value.trim() ? 'Nhập tay' : '');
      if (!input.value.includes('[?]') && input.value.trim() !== '') {
        dsMuc[idx].thieu = false;
      }
      capNhatTrangThaiDong();
      capNhatThongKeXemTruoc();
      veTomTatVanBan(taoTomTatHienTai());
    });

    tdVal.appendChild(input);

    tr.appendChild(tdField);
    tr.appendChild(tdVal);
    tr.appendChild(tdSrc);
    tbody.appendChild(tr);
  });

  capNhatThongKeXemTruoc();
  capNhatNutXuat();
  baoChieuCaoIframe();
}

function thuThapDauVaoTongHop() {
  datLoi('lbc-synth-err', '');
  datLoi('lbc-export-err', '');
  datThongBao('lbc-export-msg', '');

  if (!maMauDangChon) {
    datLoi('lbc-synth-err', 'Vui lòng chọn hoặc tải lên một mẫu báo cáo trước.');
    return null;
  }
  if (mauDangChon()?.canh_bao) {
    datLoi('lbc-synth-err', mauDangChon().canh_bao);
    return null;
  }

  const kemZalo = byId('lbc-zalo-check').checked;
  const ghiChu = byId('lbc-ghi-chu').value.trim();
  if (!dsTepNguon.length && !kemZalo && !ghiChu) {
    datLoi('lbc-synth-err', 'Hãy nạp ít nhất 1 tệp nguồn, bật Sổ tin công trường (Zalo Sync), hoặc nhập ghi chú.');
    return null;
  }
  const tongNguon = dsTepNguon.reduce((s, x) => s + Number(x.kich_thuoc || 0), 0);
  if (tongNguon > TOI_DA_TONG_NGUON) {
    datLoi('lbc-synth-err', `Tổng dung lượng tệp nguồn vượt quá ${dinhDangKichThuoc(TOI_DA_TONG_NGUON)}.`);
    return null;
  }

  return {
    ma_mau: maMauDangChon,
    tep_nguon: dsTepNguon.map(t => ({ ten: t.ten, noi_dung_b64: t.noi_dung_b64 })),
    kem_zalo: kemZalo,
    ma_cong_truong: kemZalo ? byId('lbc-zalo-site').value : '',
    tu_ngay: kemZalo ? byId('lbc-tu-ngay').value : '',
    den_ngay: kemZalo ? byId('lbc-den-ngay').value : '',
    ghi_chu: ghiChu,
  };
}

function apDungKetQuaTongHop(kq, thongBaoTrangThai) {
  const dsMuc = Array.isArray(kq.muc)
    ? kq.muc.map(m => ({
        the: String(m.the ?? ''),
        gia_tri: String(m.gia_tri ?? ''),
        gia_tri_goc: String(m.gia_tri ?? ''),
        nguon: String(m.nguon ?? ''),
        nguon_goc: String(m.nguon ?? ''),
        thieu: Boolean(m.thieu),
      }))
    : [];

  ketQuaTongHop = {
    muc: dsMuc,
    tom_tat: kq.tom_tat || '',
    canh_bao: kq.canh_bao || [],
  };

  veCanhBao(ketQuaTongHop.canh_bao);
  veBangDoiChieu();
  veTomTatVanBan(ketQuaTongHop.tom_tat);
  datThongBao('lbc-global-status', thongBaoTrangThai || 'Đã tổng hợp xem trước.');
}

async function chayTongHop() {
  const dauVao = thuThapDauVaoTongHop();
  if (!dauVao) return;

  const btn = byId('lbc-synth-btn');
  const nhanCu = btn.textContent;
  btn.dataset.busy = 'true';
  btn.disabled = true;
  btn.textContent = cheDo === 'ai' ? 'Đang tổng hợp bằng AI…' : 'Đang tổng hợp…';
  datThongBao('lbc-global-status', 'Đang xử lý nguồn dữ liệu…');

  try {
    const payload = { ...dauVao, che_do: cheDo };
    if (cheDo === 'ai') {
      const agent = byId('lbc-agent-select').value;
      if (agent) payload.agent = agent;
    }

    const kq = await goiApi('tong-hop', payload);
    if (dauVao.ma_mau === maMauDangChon) apDungKetQuaTongHop(kq, 'Đã tổng hợp xem trước.');
  } catch (err) {
    datLoi('lbc-synth-err', err.message);
    datThongBao('lbc-global-status', '');
  } finally {
    delete btn.dataset.busy;
    btn.disabled = Boolean(mauDangChon()?.canh_bao);
    btn.textContent = nhanCu;
    baoChieuCaoIframe();
  }
}

async function moHoiAiQuaWeb() {
  const dauVao = thuThapDauVaoTongHop();
  if (!dauVao) return;

  if (typeof window.moHopThoaiHoiAi !== 'function') {
    datLoi('lbc-synth-err', 'Chưa tải được hộp thoại Hỏi AI qua web.');
    return;
  }

  const btn = byId('lbc-web-ai-btn');
  const nhanCu = btn.textContent;
  btn.dataset.busy = 'true';
  btn.disabled = true;
  btn.textContent = 'Đang soạn gói…';
  datThongBao('lbc-global-status', 'Đang soạn câu lệnh Hỏi AI qua web…');

  try {
    const goi = await goiApi('ai-tay/soan-goi', dauVao);
    datThongBao('lbc-global-status', '');
    if (dauVao.ma_mau !== maMauDangChon) return;
    window.moHopThoaiHoiAi({
      tieuDe: goi.ten_mau ? `Lập báo cáo · ${goi.ten_mau}` : 'Lập báo cáo',
      maPhien: goi.ma_phien,
      cauLenh: goi.cau_lenh,
      danhSachTep: Array.isArray(goi.danh_sach_tep) ? goi.danh_sach_tep : [],
      ghiChuNguon: goi.ghi_chu_nguon,
      canhBaoNguon: goi.canh_bao,
      kiem: async (vanBan, daXacNhanKhongMa) => {
        const kqNhan = await goiApi('ai-tay/nhan-tra-loi', {
          ma_phien: goi.ma_phien,
          tra_loi: vanBan,
          xac_nhan_khong_ma: Boolean(daXacNhanKhongMa),
        });
        if (kqNhan.hop_le && kqNhan.trang_thai === 'khop') {
          return {
            trang_thai: 'khop',
            thong_bao: `${kqNhan.thong_bao} Bảng chưa đổi; bấm Nhận sẽ thay cả bảng, kể cả ô đã sửa tay.`,
            nhan: () => {
              if (dauVao.ma_mau === maMauDangChon) apDungKetQuaTongHop(kqNhan, 'Đã tổng hợp xem trước từ AI qua web.');
            },
          };
        }
        return {
          trang_thai: kqNhan.trang_thai || 'sai_dang',
          thong_bao: kqNhan.thong_bao || '',
        };
      },
    });
  } catch (err) {
    datLoi('lbc-synth-err', err.message);
    datThongBao('lbc-global-status', '');
  } finally {
    delete btn.dataset.busy;
    btn.disabled = Boolean(mauDangChon()?.canh_bao);
    btn.textContent = nhanCu;
    baoChieuCaoIframe();
  }
}

async function xuatBaoCao(loaiNut) {
  const dinhDang = dinhDangMauDangChon();
  if (loaiNut !== dinhDang.replace(/m$/, 'x')) return;
  datLoi('lbc-export-err', '');
  datThongBao('lbc-export-msg', '');

  if (mauDangChon()?.canh_bao) {
    datLoi('lbc-export-err', mauDangChon().canh_bao);
    return;
  }
  if (!maMauDangChon || !ketQuaTongHop) {
    datLoi('lbc-export-err', 'Hãy bấm Tổng hợp xem trước trước khi xuất file.');
    return;
  }

  const bangGiaTri = {};
  for (const muc of ketQuaTongHop.muc || []) {
    bangGiaTri[muc.the] = String(muc.gia_tri ?? '');
  }

  const btnDocx = byId('lbc-export-docx');
  const btnXlsx = byId('lbc-export-xlsx');
  btnDocx.disabled = true;
  btnXlsx.disabled = true;
  datThongBao('lbc-export-msg', `Đang xuất tệp .${dinhDang}…`);

  try {
    const kq = await goiApi('xuat', {
      ma_mau: maMauDangChon,
      bang_gia_tri: bangGiaTri,
      dinh_dang: dinhDang,
    });
    if (!kq.noi_dung_b64) {
      throw new Error('Máy chủ không trả về nội dung tệp xuất.');
    }
    taiBase64VeMay(kq.noi_dung_b64, kq.ten_tep || `bao_cao.${dinhDang}`, kq.mime);
    datThongBao('lbc-export-msg', `Đã tải xuống tệp "${kq.ten_tep || `bao_cao.${dinhDang}`}".`);
  } catch (err) {
    datThongBao('lbc-export-msg', '');
    datLoi('lbc-export-err', err.message);
  } finally {
    capNhatNutXuat();
  }
}

// --- Dialog xác nhận ---
const confirmDialog = byId('lbc-confirm-dialog');

function moXacNhan(noiDung, callback) {
  byId('lbc-confirm-body').textContent = noiDung;
  hanhDongXacNhan = callback;
  if (confirmDialog && typeof confirmDialog.showModal === 'function') {
    confirmDialog.showModal();
    byId('lbc-confirm-cancel').focus();
  } else if (window.confirm(noiDung)) {
    callback();
  }
}

byId('lbc-confirm-cancel').addEventListener('click', () => {
  hanhDongXacNhan = null;
  confirmDialog.close();
});

byId('lbc-confirm-ok').addEventListener('click', async () => {
  const fn = hanhDongXacNhan;
  hanhDongXacNhan = null;
  confirmDialog.close();
  if (fn) await fn();
});

// --- Gắn sự kiện giao diện ---
byId('lbc-tpl-upload-btn').addEventListener('click', () => {
  const inp = byId('lbc-tpl-input');
  inp.value = '';
  inp.click();
});

byId('lbc-tpl-input').addEventListener('change', ev => {
  const file = ev.target.files?.[0];
  if (file) taiLenMauMoi(file);
});

const dropzone = byId('lbc-dropzone');
const srcInput = byId('lbc-src-input');

byId('lbc-src-pick-btn').addEventListener('click', ev => {
  ev.stopPropagation();
  srcInput.value = '';
  srcInput.click();
});

dropzone.addEventListener('click', () => {
  srcInput.value = '';
  srcInput.click();
});

dropzone.addEventListener('keydown', ev => {
  if (ev.key === 'Enter' || ev.key === ' ') {
    ev.preventDefault();
    srcInput.value = '';
    srcInput.click();
  }
});

dropzone.addEventListener('dragover', ev => {
  ev.preventDefault();
  dropzone.classList.add('drag-over');
});

dropzone.addEventListener('dragleave', () => {
  dropzone.classList.remove('drag-over');
});

dropzone.addEventListener('drop', ev => {
  ev.preventDefault();
  dropzone.classList.remove('drag-over');
  if (ev.dataTransfer?.files?.length) {
    themTepNguon(ev.dataTransfer.files);
  }
});

srcInput.addEventListener('change', ev => {
  if (ev.target.files?.length) {
    themTepNguon(ev.target.files);
  }
});

byId('lbc-zalo-check').addEventListener('change', ev => {
  byId('lbc-zalo-box').hidden = !ev.target.checked;
  baoChieuCaoIframe();
});

document.querySelectorAll('#lbc-mode-seg .lbc-seg-opt').forEach(btn => {
  btn.addEventListener('click', () => datCheDo(btn.dataset.mode));
});

byId('lbc-tab-tbl').addEventListener('click', () => chuyenTabXemTruoc('tbl'));
byId('lbc-tab-doc').addEventListener('click', () => chuyenTabXemTruoc('doc'));

byId('lbc-agent-row').addEventListener('pointerenter', () => lamMoiAgent());
byId('lbc-agent-row').addEventListener('focusin', () => lamMoiAgent());
window.addEventListener('focus', () => lamMoiAgent());
document.addEventListener('visibilitychange', () => { if (!document.hidden) lamMoiAgent(); });

byId('lbc-synth-btn').addEventListener('click', chayTongHop);
byId('lbc-web-ai-btn').addEventListener('click', moHoiAiQuaWeb);
byId('lbc-export-docx').addEventListener('click', () => xuatBaoCao('docx'));
byId('lbc-export-xlsx').addEventListener('click', () => xuatBaoCao('xlsx'));

// --- Khởi tạo & Giao tiếp với app cha AutoIXD ---
async function napDuLieuBanDau() {
  if (daNapBanDau) return;
  daNapBanDau = true;
  await Promise.all([napDanhSachMau(), napNguonZalo(), napTrangThaiAgent()]);
  baoChieuCaoIframe();
}

window.addEventListener('message', event => {
  if (event.origin !== location.origin || event.source !== window.parent) return;
  const data = event.data;
  if (!data || data.loai !== 'autoixd-module') return;
  if (data.theme) apDungChuDe(data.theme);
  const newToken = data.token || data.phien;
  if (newToken) {
    token = newToken;
    const laLanDau = !daNapBanDau;
    napDuLieuBanDau();
    // App cha gửi tin này mỗi lần người dùng quay lại module (iframe được giữ nguyên): nạp lại trạng thái AI.
    if (!laLanDau) lamMoiAgent(true);
  }
});

docThamSoBanDau();
khoiTaoKhoangNgayMacDinh();
khoiTaoTheoDoiChieuCao();
capNhatNutXuat();

// Nếu mở có sẵn token từ URL/hash hoặc chạy độc lập không nằm trong iframe thì nạp luôn
if (token || window.parent === window) {
  napDuLieuBanDau();
}
