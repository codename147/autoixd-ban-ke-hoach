'use strict';

const API = '/api/module/soat_hop_dong';
const byId = id => document.getElementById(id);
const DUONG = { dk: [], goc: [], ct: [] }; // tệp đã đọc: {id, ten, ...}
const KET_QUA = { dk: null, dg: null };
const MAU_CO = { 'Khớp': 'xanh', 'Lệch giá': 'do', 'Thành tiền sai': 'do', 'Đổi đơn vị': 'lam' };
let token = '';
let daNap = false;
let coAi = false;
let maPhien = '';

function tao(the, chu, lop) {
  const el = document.createElement(the);
  if (chu !== undefined && chu !== null) el.textContent = chu;
  if (lop) el.className = lop;
  return el;
}
const tien = v => v === null || v === undefined ? '—' : Number(v).toLocaleString('vi-VN');
const ngayVn = s => s ? s.split('-').reverse().join('/') : '';

async function goi(duong, duLieu) {
  const headers = token ? { 'X-Phien': token, 'X-Bo-Token': token } : {};
  const opts = { headers, signal: AbortSignal.timeout(600000) };
  if (duLieu !== undefined) {
    opts.method = 'POST';
    headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(duLieu);
  }
  let res;
  try {
    res = await fetch(`${API}/${duong}`, opts);
  } catch {
    throw new Error('Không kết nối được máy chủ cục bộ hoặc đọc quá lâu.');
  }
  const json = await res.json().catch(() => null);
  if (!res.ok || !json || json.ok === false) throw new Error(json?.loi || `Lỗi máy chủ (${res.status}).`);
  return json;
}

const docB64 = tep => new Promise((ok, loi) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result).split(',')[1] || '');
  r.onerror = () => loi(new Error(`Không đọc được tệp "${tep.name}".`));
  r.readAsDataURL(tep);
});

function trangThai(id, chu, loi) {
  const el = byId(id);
  el.textContent = chu;
  el.classList.toggle('loi', !!loi);
}

async function napQuyTac(chon) {
  const kq = await goi('quy-tac');
  coAi = kq.ai;
  const sel = byId('quy-tac');
  sel.replaceChildren(...kq.quy_tac.map(q => {
    const o = tao('option', q.ten);
    o.value = q.id;
    o.dataset.so = q.so_dieu_khoan;
    return o;
  }));
  if (chon) sel.value = chon;
  moTaQuyTac();
  if (!kq.ocr) trangThai('tt-dk', kq.loi_ocr, true);
}
const moTaQuyTac = () => {
  byId('qt-mo').textContent = `${byId('quy-tac').selectedOptions[0]?.dataset.so || 0} điều khoản trong mẫu gốc.`;
};

// --- Tệp ---
function oNhap(tep, khoa, nhan, loai) {
  const l = tao('label', nhan);
  const i = tao('input', null, 'input');
  i.type = loai;
  if (loai === 'checkbox') {
    l.className = 'ngang';
    i.className = '';
    i.checked = !!tep[khoa];
    i.onchange = () => { tep[khoa] = i.checked; };
    l.prepend(i);
    return l;
  }
  i.value = tep[khoa] || '';
  i.onchange = () => { tep[khoa] = i.value; };
  l.append(i);
  return l;
}

function veTep(nhom) {
  byId(`ds-${nhom}`).replaceChildren(...DUONG[nhom].map((t, i) => {
    const the = tao('div', null, 'tep');
    const dau = tao('div', null, 'dau');
    const bo = tao('button', '×', 'btn ghost compact');
    bo.type = 'button';
    bo.setAttribute('aria-label', `Bỏ tệp ${t.ten}`);
    bo.onclick = () => { DUONG[nhom].splice(i, 1); veTep(nhom); };
    const phu = tao('span', `${t.trang_ocr ? 'bản scan · ' : ''}${t.so_trang} trang${nhom === 'dk' ? '' : ` · ${t.so_dong_gia} dòng giá`}`);
    dau.append(tao('b', t.ten), phu, bo);
    the.append(dau);
    if (nhom !== 'dk') {
      const o = tao('div', null, 'o');
      o.append(oNhap(t, 'ngay_hieu_luc', nhom === 'goc' ? 'Hiệu lực từ' : 'Ngày chứng từ', 'date'));
      if (nhom === 'goc' && byId('nguon').value === 'bao_gia') o.append(oNhap(t, 'ngay_het', 'Hết hạn', 'date'));
      o.append(oNhap(t, 'vat_gom', 'Giá đã gồm VAT', 'checkbox'), oNhap(t, 'vat_suat', 'VAT %', 'number'));
      the.append(o);
    }
    for (const c of t.canh_bao || []) the.append(tao('div', c, 'loi'));
    return the;
  }));
}

async function chonTep(nhom, input) {
  const tt = nhom === 'dk' ? 'tt-dk' : 'tt-dg';
  for (const f of [...input.files]) {
    try {
      trangThai(tt, `Đang đọc ${f.name}… bản scan có thể mất vài phút.`);
      const { tep } = await goi('tep', { ten: f.name, noi_dung_b64: await docB64(f) });
      DUONG[nhom] = DUONG[nhom].filter(x => x.id !== tep.id).concat(tep);
      veTep(nhom);
      const canhBao = tep.canh_bao.join(' ');
      trangThai(tt, `${f.name}: ${canhBao || 'đã đọc.'}`, Boolean(canhBao));
    } catch (e) {
      trangThai(tt, `${f.name}: ${e.message}`, true);
    }
  }
  input.value = '';
}

// --- Soát điều khoản ---
function oDoan(doan, the) {
  const td = tao('td');
  for (const [chu, khac] of doan) td.append(khac ? tao(the, chu) : document.createTextNode(chu), ' ');
  return td;
}

function veRuiRo(kq) {
  const lop = { 'Nặng': 'do', 'Vừa': 'cam', 'Nhẹ': 'lam' };
  byId('dong-rui-ro').replaceChildren(...kq.rui_ro.map(r => {
    const tr = tao('tr');
    tr.dataset.muc = r.muc;
    const muc = tao('td');
    muc.append(tao('span', r.muc, `nhan ${lop[r.muc]}`));
    const dk = tao('td', r.dieu_khoan);
    if (r.so_dieu) dk.append(tao('span', `Điều ${r.so_dieu}`, 'nguon'));
    const trang = tao('td', r.trang ? `tr. ${r.trang}` : '—');
    if (r.tep) trang.append(tao('span', r.tep, 'nguon'));
    const mau = oDoan(r.mau, 'b');
    mau.append(tao('span', r.tan_suat, 'nguon'));
    tr.append(muc, dk, trang, mau, oDoan(r.trong_hd, 'mark'), tao('td', r.de_xuat));
    return tr;
  }));
  document.querySelectorAll('[data-loc]').forEach(b => {
    const m = b.dataset.loc;
    b.textContent = `${m || 'Tất cả'} (${kq.rui_ro.filter(r => !m || r.muc === m).length})`;
  });
  document.querySelector('[data-loc=""]').click();
  byId('nho-ai').disabled = !kq.rui_ro.length;
}

async function soatDieuKhoan() {
  try {
    trangThai('tt-dk', 'Đang soát…');
    KET_QUA.dk = await goi('soat-dieu-khoan', { tep: DUONG.dk.map(t => t.id), quy_tac: byId('quy-tac').value });
    veRuiRo(KET_QUA.dk);
    const cb = KET_QUA.dk.canh_bao.join(' ');
    trangThai('tt-dk', `Lần soát gần nhất: ${new Date().toLocaleString('vi-VN')} · ${DUONG.dk.length} tệp · ${KET_QUA.dk.rui_ro.length} điểm cần xem. ${cb}`, !!cb);
    batXuat('dk');
  } catch (e) {
    trangThai('tt-dk', e.message, true);
  }
}

// --- Soát đơn giá ---
function veDonGia(kq) {
  byId('bang-don-gia').textContent = `Đối chiếu đơn giá tại ngày ${ngayVn(kq.ngay_chot)}`;
  byId('dem').replaceChildren(...Object.entries(kq.dem).map(([c, n]) => tao('span', `${c}: ${n}`, `nhan ${MAU_CO[c] || 'cam'}`)));
  const hop = byId('tai-lieu');
  const ds = [...kq.tai_lieu.map(t => `${t.muc} · ${t.tep}: ${t.noi_dung}`), ...kq.canh_bao];
  hop.replaceChildren(...ds.map(c => tao('div', c)));
  hop.hidden = !ds.length;
  byId('dong-don-gia').replaceChildren(...kq.dong.map(d => {
    const tr = tao('tr');
    const dvt = tao('td', d.dvt_goc ? `HĐ: ${d.dvt_goc}` : d.dvt);
    if (d.dvt_goc) dvt.append(tao('br'), tao('mark', `Chứng từ: ${d.dvt}`));
    const ten = tao('td', d.ten);
    ten.append(tao('span', d.trang ? `${d.tep} · tr. ${d.trang}` : d.tep, 'nguon'));
    const lech = d.lech === null ? '—' : `${d.lech > 0 ? '+' : d.lech < 0 ? '−' : ''}${Math.abs(d.lech).toLocaleString('vi-VN', { minimumFractionDigits: 1 })}%`;
    const co = tao('td');
    for (const c of d.co) co.append(tao('span', c, `nhan ${MAU_CO[c] || 'cam'}`), ' ');
    tr.append(tao('td', d.ma, 'mono'), ten, dvt, tao('td', tien(d.gia_goc), 'so'), tao('td', d.theo || '—'),
      tao('td', tien(d.gia_ct), 'so'), tao('td', lech, 'so'), co);
    return tr;
  }));
}

async function soatDonGia() {
  const goc = t => ({ id: t.id, ngay_hieu_luc: t.ngay_hieu_luc, ngay_het: t.ngay_het, vat_gom: t.vat_gom, vat_suat: t.vat_suat });
  try {
    trangThai('tt-dg', 'Đang soát…');
    KET_QUA.dg = await goi('soat-don-gia', {
      goc: DUONG.goc.map(goc), chung_tu: DUONG.ct.map(goc), hop_dong: DUONG.dk.map(t => t.id),
      nguon: byId('nguon').value, ngay_chot: byId('ngay-chot').value, nguong: byId('nguong').value,
    });
    veDonGia(KET_QUA.dg);
    trangThai('tt-dg', `Đã soát ${KET_QUA.dg.dong.length} dòng.`);
    batXuat('dg');
  } catch (e) {
    trangThai('tt-dg', e.message, true);
  }
}

// --- Xuất, AI ---
const batXuat = loai => document.querySelectorAll(`[data-xuat^="${loai}:"]`).forEach(b => { b.disabled = false; });

async function xuat(nut) {
  const [loai, dang] = nut.dataset.xuat.split(':');
  try {
    const kq = await goi('xuat', { loai, dang, ket_qua: KET_QUA[loai] });
    const a = tao('a');
    a.href = URL.createObjectURL(new Blob([Uint8Array.from(atob(kq.noi_dung_b64), c => c.charCodeAt(0))]));
    a.download = kq.ten_tep;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } catch (e) {
    trangThai(`tt-${loai}`, e.message, true);
  }
}

async function nhoAi() {
  if (!coAi) return hoiThuCong();
  byId('tom-tat').textContent = 'Đang nhờ AI tóm tắt…';
  try {
    byId('tom-tat').textContent = (await goi('ai-tom-tat', { rui_ro: KET_QUA.dk.rui_ro })).tom_tat;
  } catch (e) {
    byId('tom-tat').textContent = e.message;
    hoiThuCong(); // AI trên máy lỗi thì vẫn hỏi được qua web
  }
}

// Không có AI trên máy: người dùng chép câu lệnh sang AI web rồi dán câu trả lời về.
async function nhanTraLoi(vanBan, xacNhan) {
  const kq = await goi('ai-tay/nhan-tra-loi', { ma_phien: maPhien, tra_loi: vanBan, xac_nhan_khong_ma: !!xacNhan });
  if (kq.hop_le) byId('tom-tat').textContent = kq.tom_tat;
  return kq;
}

async function hoiThuCong() {
  try {
    const g = await goi('ai-tay/soan-goi', { rui_ro: KET_QUA.dk.rui_ro });
    maPhien = g.ma_phien;
    byId('tai-json').hidden = false;
    window.moHopThoaiHoiAi({ tieuDe: 'Soát hợp đồng', maPhien, cauLenh: g.cau_lenh, danhSachTep: [], kiem: nhanTraLoi });
  } catch (e) {
    byId('tom-tat').textContent = e.message;
  }
}

byId('chon-json').onchange = async e => {
  const f = e.target.files[0];
  if (!f) return;
  try {
    const kq = await nhanTraLoi(await f.text(), false);
    if (!kq.hop_le) byId('tom-tat').textContent = kq.thong_bao;
  } catch (err) {
    byId('tom-tat').textContent = err.message;
  }
  e.target.value = '';
};

// --- Giao diện ---
const chon = (nut, ds, thuoc) => ds.forEach(x => {
  x.setAttribute(thuoc, String(x === nut));
  x.classList.toggle('primary', x === nut);
  x.classList.toggle('ghost', x !== nut);
});
const tabs = document.querySelectorAll('[role=tab]');
tabs.forEach(t => t.onclick = () => {
  chon(t, tabs, 'aria-selected');
  tabs.forEach(x => { byId(x.getAttribute('aria-controls')).hidden = x !== t; });
});
const locs = document.querySelectorAll('[data-loc]');
locs.forEach(b => b.onclick = () => {
  chon(b, locs, 'aria-pressed');
  document.querySelectorAll('#dong-rui-ro tr').forEach(r => { r.hidden = !!b.dataset.loc && r.dataset.muc !== b.dataset.loc; });
});
document.querySelectorAll('[data-chon]').forEach(b => b.onclick = () => byId(`chon-${b.dataset.chon}`).click());
for (const n of ['dk', 'goc', 'ct']) byId(`chon-${n}`).onchange = e => chonTep(n, e.target);
byId('chon-qt').onchange = async e => {
  const f = e.target.files[0];
  if (!f) return;
  try {
    const kq = await goi('quy-tac', { noi_dung_b64: await docB64(f) });
    await napQuyTac(kq.id);
  } catch (err) {
    trangThai('tt-dk', err.message, true);
  }
  e.target.value = '';
};
byId('quy-tac').onchange = moTaQuyTac;
byId('nguon').onchange = () => veTep('goc');
byId('soat-dk').onclick = soatDieuKhoan;
byId('soat-dg').onclick = soatDonGia;
byId('nho-ai').onclick = nhoAi;
document.querySelectorAll('[data-xuat]').forEach(b => { b.onclick = () => xuat(b); });
byId('ngay-chot').value = new Date().toLocaleDateString('sv-SE');

// --- Chủ đề, token, chiều cao khung ---
const chuDe = c => { if (c === 'light' || c === 'dark') document.documentElement.dataset.theme = c; };
function khoiDong() {
  daNap = true;
  napQuyTac().catch(e => { daNap = false; trangThai('tt-dk', e.message, true); });
}
for (const phan of [location.search, location.hash.slice(1)]) {
  const q = new URLSearchParams(phan);
  chuDe(q.get('theme'));
  token = q.get('phien') || q.get('token') || token;
}
window.addEventListener('message', ev => {
  if (ev.origin !== location.origin || ev.source !== window.parent || ev.data?.loai !== 'autoixd-module') return;
  chuDe(ev.data.theme);
  token = ev.data.token || ev.data.phien || token;
  if (token && !daNap) khoiDong(); // tin chỉ có chủ đề thì chờ tin kèm token
});
new ResizeObserver(() => {
  if (window.parent === window) return;
  const height = Math.ceil(document.querySelector('main').getBoundingClientRect().height);
  if (height > 0) window.parent.postMessage({ loai: 'autoixd-module-height', module: 'soat_hop_dong', height }, location.origin);
}).observe(document.querySelector('main'));
if (token || window.parent === window) khoiDong();
