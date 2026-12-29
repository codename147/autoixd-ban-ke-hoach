'use strict';

(() => {
  const el = id => document.getElementById('bcn-' + id);
  const haiTab = [el('tab-mau'), el('tab-ngay'), el('tab-thang'), el('tab-nam')];
  function chuyenTab(i, focus = false) {
    haiTab.forEach((nut, j) => {
      nut.setAttribute('aria-selected', i === j);
      nut.tabIndex = i === j ? 0 : -1;
      nut.classList.toggle('primary', i === j);
      nut.classList.toggle('ghost', i !== j);
      document.getElementById(nut.getAttribute('aria-controls')).hidden = i !== j;
    });
    if (focus) haiTab[i].focus();
    requestAnimationFrame(baoChieuCaoIframe);
  }
  haiTab.forEach((nut, i) => {
    nut.addEventListener('click', () => chuyenTab(i));
    nut.addEventListener('keydown', e => {
      const j = { ArrowLeft: (i + 3) % 4, ArrowRight: (i + 1) % 4, Home: 0, End: 3 }[e.key];
      if (j === undefined) return;
      e.preventDefault();
      chuyenTab(j, true);
    });
  });

  let ma = null, dl = null, ds = [], hien = new Set(), nhap = {}, dangBan = false;
  const dat = [' đất đắp', 'đổ thải'];
  const fmt = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });
  const inSo = v => v === null || v === undefined || v === '' ? '' : fmt.format(v);
  const ddmm = d => d ? d.slice(8, 10) + '/' + d.slice(5, 7) : 'ngày đã chọn';
  const ddmmyyyy = d => d ? d.split('-').reverse().join('/') : '';
  const dauNgay = d => d ? d.split('-').reverse().join('.') : '';
  const escape = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const timGon = t => String(t).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replaceAll('đ', 'd');
  const soNhap = v => {
    const s = String(v ?? '').trim().replace(',', '.');
    return /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(s) && Number.isFinite(Number(s)) ? Number(s) : null;
  };
  function ngayKe(iso) {
    const d = new Date(iso + 'T00:00:00Z');
    if (!Number.isFinite(+d)) return '';
    d.setUTCDate(d.getUTCDate() + 1);
    return d.toISOString().slice(0, 10);
  }
  function canhBao(id, s, loi = false) {
    el(id).textContent = s;
    el(id).dataset.loi = String(loi);
  }
  const api = (route, data) => goiApi('bao-cao-ngay/' + route, data);
  function khoaDieuKhien() {
    el('tep').disabled = dangBan;
    el('ngay').disabled = dangBan || !dl;
    el('tim').disabled = dangBan || !dl;
    el('xuat').disabled = dangBan || !dl || !el('ngay').value || !el('ngay').validity.valid;
  }
  function tieuDeBang() {
    const d = el('ngay').value;
    const bang = el('bang');
    const a = bang.querySelector('[data-hom-truoc]');
    if (a) {
      a.textContent = 'Lũy kế đến ' + ddmm(dl.ngay);
      bang.querySelector('[data-ngay-lam]').textContent = 'Làm ngày ' + ddmm(d);
      bang.querySelector('[data-ngay-kh]').textContent = 'Kế hoạch ' + ddmm(ngayKe(d));
    }
    el('xuat').textContent = d ? 'Xuất báo cáo ' + dauNgay(d) : 'Xuất báo cáo';
    khoaDieuKhien();
  }
  function veBang() {
    const bang = el('bang');
    if (!dl || !hien.size) {
      bang.innerHTML = '<p class="m-mo">' + (dl ? 'Chưa có hạng mục đang thi công. Dùng ô tìm để thêm.' : 'Nạp báo cáo hôm trước để nhập khối lượng.') + '</p>';
    } else {
      let nhom;
      const rows = ds.flatMap(([k, m], i) => {
        if (!hien.has(i)) return [];
        let dau = '';
        if (m.nhom !== nhom && m.nhom) dau = '<tr class="m-nhom"><td colspan="7">' + escape(m.nhom) + '</td></tr>';
        nhom = m.nhom;
        const v = nhap.muc[k] || {};
        return [dau + '<tr><td>' + escape(m.ten) + '</td><td>' + escape(m.dvt) +
          '</td><td class="r">' + inSo(m.k) + '</td><td class="r">' + inSo(m.l) +
          '</td><td><input class="input m-so" inputmode="decimal" aria-label="Khối lượng ngày: ' + escape(m.ten) +
          '" data-i="' + i + '" data-cot="lam" value="' + escape(v.lam) + '"></td>' +
          '<td><input class="input m-so" inputmode="decimal" aria-label="Kế hoạch ngày sau: ' + escape(m.ten) +
          '" data-i="' + i + '" data-cot="kh" value="' + escape(v.kh) + '"></td>' +
          '<td class="r" data-lk>' + inSo(m.k + (soNhap(v.lam) ?? 0)) + '</td></tr>'];
      });
      bang.innerHTML = '<table class="m-bang"><thead><tr><th>Hạng mục</th><th>ĐVT</th><th class="r" data-hom-truoc></th>' +
        '<th class="r">Kế hoạch hôm nay</th><th data-ngay-lam></th><th data-ngay-kh></th><th class="r">Lũy kế mới</th>' +
        '</tr></thead><tbody>' + rows.join('') + '</tbody></table>';
    }
    tieuDeBang();
    requestAnimationFrame(baoChieuCaoIframe);
  }
  function veDat() {
    el('dat').innerHTML = dat.map((k, i) => {
      const d = dl.dat[k], ten = i ? 'Đổ thải' : 'Đất đắp';
      return '<div class="m-dat"><b>' + ten + '</b><label>Số chuyến<input class="input m-so" inputmode="numeric" data-dat="' +
        i + '" data-cot="chuyen" aria-label="Số chuyến ' + ten + '"></label><label>Khối lượng m³' +
        '<input class="input m-so" inputmode="decimal" data-dat="' + i + '" data-cot="kl" aria-label="Khối lượng ' +
        ten + '"' + (i ? ' readonly placeholder="Chuyến × 15"' : '') + '></label>' +
        '<span class="m-mo">' + ddmm(d.ngay) + ': ' + inSo(d.chuyen) + ' chuyến · ' + inSo(d.kl) + ' m³</span></div>';
    }).join('');
  }
  function tongNguoi() {
    const tong = dl.nhan_su.reduce((acc, x, i) => acc + (soNhap(nhap.nhan_su[i]) ?? x.so), 0);
    el('tong-ns').textContent = 'Tổng ' + inSo(tong) + ' người. Giữ theo ' + ddmm(dl.ngay) + ', chỉ sửa khi có thay đổi.';
  }
  function veNhanSu() {
    el('nhan-su').innerHTML = '<div class="m-ns">' + dl.nhan_su.map((x, i) => '<label>' + escape(x.ten.toLowerCase()) +
      '<input class="input m-so" inputmode="numeric" data-ns="' + i + '" value="' + x.so + '"></label>').join('') +
      '</div><span class="m-mo" id="bcn-tong-ns"></span>';
    tongNguoi();
  }
  function veCanhBao() {
    const a = dl.lech.map(x => ddmmyyyy(x.ngay) + ' · ' + (x.nhom ? x.nhom + ' › ' : '') + x.ten +
      ': lũy kế hôm trước ' + inSo(x.hom_truoc) + ', hôm sau ghi ' + inSo(x.ghi));
    if (dl.thieu.length) a.push('Thiếu báo cáo ngày: ' + dl.thieu.map(([d, c]) => ddmmyyyy(d) +
      (d === c ? '' : ' đến ' + ddmmyyyy(c))).join(', '));
    a.push(...dl.ghi_chu);
    const box = el('canh-bao');
    box.hidden = a.length === 0;
    box.innerHTML = a.length ? '<b>Cần xem lại (' + a.length + ')</b><ul>' + a.map(s => '<li>' + escape(s) + '</li>').join('') + '</ul>' : '';
  }

  // Tệp có hai sheet sản lượng ngày: không tự đoán, cho người dùng chọn kèm gợi ý ngày D3 và số hạng mục có khối lượng.
  function chonSheet(x, moc, baoTrangThai) {
    return new Promise((xong, huy) => {
      const hop = document.createElement('div');
      hop.className = 'm-chon-sheet';
      hop.setAttribute('role', 'group');
      const ten = 'chon-sheet-' + Math.random().toString(36).slice(2);
      hop.innerHTML = '<p><b>' + escape(x.tep) + '</b> có ' + x.ds.length + ' sheet sản lượng ngày. Chọn sheet dùng làm báo cáo:</p>' +
        x.ds.map((s, i) => '<label><input type="radio" name="' + ten + '" value="' + i + '"' + (i ? '' : ' checked') + '> “' +
          escape(s.ten) + '” · ngày ở D3: ' + (s.d3 ? ddmmyyyy(s.d3) : 'trống') + ' · ' + inSo(s.so_j) +
          ' hạng mục có khối lượng ngày</label>').join('<br>') +
        '<p><button type="button" class="btn primary" data-dung>Dùng sheet đã chọn</button> ' +
        '<button type="button" class="btn ghost" data-huy>Huỷ</button></p>';
      moc.after(hop);
      baoTrangThai('Cần chọn sheet sản lượng.');
      requestAnimationFrame(baoChieuCaoIframe);
      const dong = () => { hop.remove(); requestAnimationFrame(baoChieuCaoIframe); };
      hop.querySelector('[data-dung]').addEventListener('click', () => {
        const i = Number(hop.querySelector('input[name="' + ten + '"]:checked').value);
        dong();
        xong(x.ds[i].ten);
      });
      hop.querySelector('[data-huy]').addEventListener('click', () => { dong(); huy(new Error('Đã huỷ chọn sheet.')); });
    });
  }

  window.bcnChonSheet = chonSheet;  // dùng chung cho tab Báo cáo tháng

  el('tep').addEventListener('change', async () => {
    const files = Array.from(el('tep').files);
    if (!files.length) return;
    let maMoi;
    dangBan = true;
    khoaDieuKhien();
    try {
      const res = await api('khoi-tao', { tep: files.map(f => ({ ten: f.name, kich_thuoc: f.size })) });
      maMoi = res.ma;
      for (const [i, f] of files.entries()) {
        for (let offset = 0; offset < f.size; offset += res.khoi) {
          canhBao('tinh-trang', 'Đang nạp ' + (i + 1) + '/' + files.length + ': ' + f.name + ' (' + Math.floor(offset * 100 / f.size) + '%)');
          const noi_dung_b64 = await docFileBase64(f.slice(offset, offset + res.khoi));
          await api('khoi', { ma: maMoi, i, offset, noi_dung_b64 });
        }
      }
      canhBao('tinh-trang', 'Đang đọc workbook và đối chiếu lũy kế…');
      const chon = {};
      let moi = await api('phan-tich', { ma: maMoi });
      while (moi.chon_sheet) {
        chon[moi.chon_sheet.tep] = await chonSheet(moi.chon_sheet, el('tinh-trang'), s => canhBao('tinh-trang', s));
        canhBao('tinh-trang', 'Đang đọc workbook và đối chiếu lũy kế…');
        moi = await api('phan-tich', { ma: maMoi, sheet: chon });
      }
      const cu = ma;
      dl = moi;
      ma = maMoi;
      maMoi = null;
      if (cu) api('huy', { ma: cu }).catch(() => {});
      nhap = { muc: {}, dat: {}, nhan_su: {} };
      ds = Object.entries(dl.muc);
      hien = new Set(ds.flatMap(([, m], i) => m.hoat_dong ? [i] : []));
      el('hom-truoc').value = dl.ten;
      el('ngay').value = dl.ngay_xuat;
      el('ngay').min = dl.ngay_xuat;
      el('tim').value = '';
      el('tim').placeholder = 'Thêm hạng mục khác: gõ tên để tìm trong ' + inSo(ds.length) + ' dòng…';
      el('ket-qua').hidden = true;
      canhBao('tinh-trang', 'Đã nạp. Bản hôm trước: ' + ddmmyyyy(dl.ngay) + '.');
      canhBao('xuat-trang-thai', '');
      veDat(); veNhanSu(); veCanhBao(); veBang();
    } catch (e) {
      if (maMoi) api('huy', { ma: maMoi }).catch(() => {});
      canhBao('tinh-trang', e.message + (dl ? ' Vẫn giữ lượt nạp trước.' : ''), true);
    } finally {
      el('tep').value = '';
      dangBan = false;
      khoaDieuKhien();
      requestAnimationFrame(baoChieuCaoIframe);
    }
  });
  el('ngay').addEventListener('input', tieuDeBang);
  el('tim').addEventListener('input', () => {
    const q = timGon(el('tim').value.trim());
    const kq = el('ket-qua');
    kq.hidden = !q;
    if (!q) { kq.replaceChildren(); return; }
    const rows = [];
    ds.some(([, m], i) => {
      if (!hien.has(i) && timGon(m.ten + ' ' + m.nhom).includes(q)) rows.push([i, m]);
      return rows.length === 40;
    });
    kq.innerHTML = rows.length ? rows.map(([i, m]) => '<button type="button" class="btn compact ghost" data-them="' + i + '">' +
      escape((m.nhom ? m.nhom + ' › ' : '') + m.ten + ' · ' + m.dvt) + '</button>').join('') :
      '<span class="m-mo">Không tìm thấy hạng mục chưa hiển thị.</span>';
  });
  el('ket-qua').addEventListener('click', e => {
    const nut = e.target.closest('[data-them]');
    if (!nut) return;
    hien.add(Number(nut.dataset.them));
    el('tim').value = '';
    el('ket-qua').hidden = true;
    veBang();
    el('bang').querySelector('input[data-i="' + nut.dataset.them + '"][data-cot="lam"]')?.focus();
  });
  el('bang').addEventListener('input', e => {
    const { i, cot } = e.target.dataset;
    if (i === undefined) return;
    const [k, m] = ds[i];
    (nhap.muc[k] ||= {})[cot] = e.target.value;
    if (cot === 'lam') e.target.closest('tr').querySelector('[data-lk]').textContent = inSo(m.k + (soNhap(e.target.value) ?? 0));
  });
  el('dat').addEventListener('input', e => {
    const { dat: i, cot } = e.target.dataset;
    if (i === undefined || e.target.readOnly) return;
    (nhap.dat[dat[i]] ||= {})[cot] = e.target.value;
    if (i === '1') {
      const so = soNhap(e.target.value);
      el('dat').querySelector('[data-dat="1"][data-cot="kl"]').value = Number.isInteger(so) && so >= 0 ? String(so * 15) : '';
    }
  });
  el('nhan-su').addEventListener('input', e => {
    if (e.target.dataset.ns === undefined) return;
    nhap.nhan_su[e.target.dataset.ns] = e.target.value;
    tongNguoi();
  });
  el('xuat').addEventListener('click', async () => {
    if (!ma || !dl || dangBan) return;
    dangBan = true;
    khoaDieuKhien();
    canhBao('xuat-trang-thai', 'Đang tạo tệp Excel mới…');
    try {
      const r = await api('xuat', { ma, ngay: el('ngay').value, ...nhap });
      taiBase64VeMay(r.noi_dung_b64, r.ten_tep, r.mime);
      canhBao('xuat-trang-thai', 'Đã xuất ' + r.ten_tep);
    } catch (e) {
      canhBao('xuat-trang-thai', e.message, true);
    } finally {
      dangBan = false;
      khoaDieuKhien();
    }
  });
})();
