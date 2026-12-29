'use strict';

const API = '/api/module/du_lieu_gia';
const byId = id => document.getElementById(id);
let token = '';
let daNap = false;
let the = '';
let luot = 0;
let cho = 0;

function tao(tag, chu, lop) {
  const el = document.createElement(tag);
  if (chu !== undefined && chu !== null) el.textContent = chu;
  if (lop) el.className = lop;
  return el;
}
const tien = v => v === null || v === undefined ? '—' : Number(v).toLocaleString('vi-VN', { maximumFractionDigits: 2 });
const ngayVn = s => /^\d{4}-\d\d-\d\d$/.test(s) ? s.split('-').reverse().join('/') : s;

async function goi(duong, duLieu) {
  const headers = token ? { 'X-Phien': token, 'X-Bo-Token': token } : {};
  const opts = { headers, signal: AbortSignal.timeout(660000) };
  if (duLieu !== undefined) {
    opts.method = 'POST';
    headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(duLieu);
  }
  let res;
  try {
    res = await fetch(`${API}/${duong}`, opts);
  } catch {
    throw new Error('Không kết nối được máy chủ cục bộ.');
  }
  const json = await res.json().catch(() => null);
  if (!res.ok || !json || json.ok === false) throw new Error(json?.loi || `Lỗi máy chủ (${res.status}).`);
  return json;
}

function bao(chu, loi) {
  const el = byId('bao');
  el.textContent = chu;
  el.hidden = !chu;
  el.classList.toggle('loi', !!loi);
}

const boLoc = () => ({ tim: byId('tim').value, loai: byId('loai').value, tu: byId('tu').value, den: byId('den').value, chac: byId('chac').checked });

function veTep(kq) {
  const t = kq.tep;
  byId('tep').textContent = t ? `Đang dùng: ${t.ten} · ${t.so_dong.toLocaleString('vi-VN')} dòng · cập nhật ${t.cap_nhat}` : 'Chưa chọn tệp dữ liệu (CSV hoặc Excel).';
  byId('tep').title = t ? t.duong_dan : '';
  for (const id of ['mo-tep', 'doc-lai', 'them', 'xuat']) byId(id).disabled = !t;
  const cu = byId('loai').value;
  byId('loai').replaceChildren(new Option('Tất cả', ''), ...kq.loai_gia.map(x => new Option(x, x)));
  byId('loai').value = kq.loai_gia.includes(cu) ? cu : '';
}

function veTongHop(ds) {
  byId('tong-hop').replaceChildren(...ds.map(x => {
    const tr = tao('tr', null, x.chenh > 10 ? 'chenh' : '');
    const moi = tao('td', tien(x.moi), 'so');
    if (x.moi !== null) moi.append(tao('span', `${ngayVn(x.ngay_moi)} · ${x.ncc_moi}`, 'nguon'));
    const chenh = tao('td', null, 'so');
    const chu = `${x.chenh.toLocaleString('vi-VN', { maximumFractionDigits: 1 })}%`;
    chenh.append(x.chenh > 10 ? tao('span', chu, 'nhan do') : document.createTextNode(chu));
    tr.append(tao('td', x.mat_hang), tao('td', x.quy_cach), tao('td', x.dvt), tao('td', tien(x.thap), 'so'),
      tao('td', tien(x.cao), 'so'), moi, tao('td', x.so_lan, 'so'), tao('td', x.ncc), chenh);
    return tr;
  }));
}

function veChiTiet(ds) {
  byId('chi-tiet').replaceChildren(...ds.map(d => {
    const tr = tao('tr');
    const docTu = tao('td');
    if (d.doc_tu) docTu.append(tao('span', d.doc_tu, `nhan ${/^(OCR|Ảnh)/.test(d.doc_tu) ? 'cam' : 'lam'}`), ' ');
    if (d.mo_ho) docTu.append(tao('span', '[?]', 'nhan do'));
    const nguon = tao('td');
    if (d.mo_duoc) {
      const nut = tao('button', d.nguon, 'nguon-mo');
      nut.type = 'button';
      nut.onclick = () => goi('mo-nguon', { i: d.i, the }).catch(e => bao(e.message, true));
      nguon.append(nut);
    } else {
      nguon.append(d.nguon);
    }
    nguon.append(tao('span', d.vi_tri, 'nguon'));
    tr.append(tao('td', ngayVn(d.ngay), 'mono'), tao('td', d.ncc), tao('td', d.mat_hang), tao('td', d.quy_cach), tao('td', d.dvt),
      tao('td', tien(d.gia), 'so'), tao('td', d.loai), docTu, nguon);
    return tr;
  }));
}

async function loc() {
  const lan = ++luot;
  if (byId('xuat').disabled) {
    veTongHop([]);
    veChiTiet([]);
    byId('dem').replaceChildren();
    byId('dang-hien').textContent = '';
    return;
  }
  try {
    const kq = await goi('loc', boLoc());
    if (lan !== luot) return; // đã gõ tiếp, bỏ kết quả cũ
    the = kq.the;
    veTongHop(kq.tong_hop);
    veChiTiet(kq.chi_tiet);
    byId('dem').replaceChildren(tao('span', `Chênh >10%: ${kq.so_chenh}`, 'nhan do'),
      tao('span', `${kq.so_nhom.toLocaleString('vi-VN')} mặt hàng`, 'nhan lam'));
    byId('dang-hien').textContent = `Hiện ${kq.chi_tiet.length} trên ${kq.so_khop.toLocaleString('vi-VN')} dòng khớp bộ lọc ` +
      '(bảng trên màn hình tối đa 300 dòng; Xuất Excel lấy đủ). Dòng OCR, Ảnh: mở tệp gốc kiểm lại số.';
  } catch (e) {
    if (lan === luot) bao(e.message, true);
  }
}

async function lenh(duong, dangLam) {
  const nut = document.querySelectorAll('.the .hang button');
  nut.forEach(b => { b.disabled = true; });
  bao(dangLam);
  try {
    const kq = await goi(duong, {});
    byId('chon-tep').disabled = false;
    veTep(kq);
    bao(kq.bao || '');
    await loc();
  } catch (e) {
    bao(e.message, true);
    byId('chon-tep').disabled = false;
    for (const id of ['mo-tep', 'doc-lai', 'them', 'xuat']) byId(id).disabled = !byId('tep').title;
  }
}

async function xuat() {
  try {
    const kq = await goi('xuat', boLoc());
    const a = tao('a');
    a.href = URL.createObjectURL(new Blob([Uint8Array.from(atob(kq.noi_dung_b64), c => c.charCodeAt(0))]));
    a.download = kq.ten_tep;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } catch (e) {
    bao(e.message, true);
  }
}

byId('chon-tep').onclick = () => lenh('chon-tep', 'Đang chờ anh chọn tệp trong hộp thoại Windows…');
byId('them').onclick = () => lenh('them', 'Đang chờ anh chọn tệp cần gộp thêm…');
byId('doc-lai').onclick = () => lenh('doc-lai', 'Đang đọc lại…');
byId('mo-tep').onclick = () => goi('mo-tep', {}).catch(e => bao(e.message, true));
byId('xuat').onclick = xuat;
byId('tim').oninput = () => { clearTimeout(cho); cho = setTimeout(loc, 300); };
for (const id of ['loai', 'tu', 'den', 'chac']) byId(id).onchange = loc;

// --- Chủ đề, token, chiều cao khung ---
const chuDe = c => { if (c === 'light' || c === 'dark') document.documentElement.dataset.theme = c; };
async function khoiDong() {
  daNap = true;
  try {
    veTep(await goi('trang-thai'));
    await loc();
  } catch (e) {
    daNap = false;
    bao(e.message, true);
  }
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
  if (token && !daNap) khoiDong();
});
new ResizeObserver(() => {
  if (window.parent === window) return;
  const height = Math.ceil(document.querySelector('main').getBoundingClientRect().height);
  if (height > 0) window.parent.postMessage({ loai: 'autoixd-module-height', module: 'du_lieu_gia', height }, location.origin);
}).observe(document.querySelector('main'));
if (token || window.parent === window) khoiDong();
