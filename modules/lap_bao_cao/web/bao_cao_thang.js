'use strict';

(() => {
  const el = id => document.getElementById('bct-' + id);
  const fmt = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });
  const inSo = v => v === null || v === undefined ? '' : fmt.format(v);
  const ddmm = d => d.slice(8, 10) + '/' + d.slice(5, 7);
  const ddmmyyyy = d => d.split('-').reverse().join('/');
  const escape = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const api = (route, data) => goiApi(route.startsWith('bao-cao-thang') ? route : 'bao-cao-ngay/' + route, data);
  let ma = null, dl = null, dangBan = false;

  function trangThai(id, s, loi = false) {
    el(id).textContent = s;
    el(id).dataset.loi = String(loi);
  }
  function ngayTrongKy() {
    const ds = [];
    for (let d = new Date(dl.dau + 'T00:00:00Z'), cuoi = new Date(dl.ngay_cuoi + 'T00:00:00Z'); d <= cuoi; d.setUTCDate(d.getUTCDate() + 1)) {
      ds.push(d.toISOString().slice(0, 10));
    }
    return ds;
  }
  function veKetQua() {
    const ngay = ngayTrongKy(), thieu = new Set(dl.thieu);
    el('ky').textContent = 'Kỳ báo cáo ' + ddmmyyyy(dl.dau) + ' – ' + ddmmyyyy(dl.cuoi);
    el('tom-tat').textContent = 'Gom từ ' + dl.co.length + ' báo cáo ngày (đến ' + ddmm(dl.ngay_cuoi) + '). Mẫu: ' + dl.mau +
      '. Cột màu cam là ngày thiếu báo cáo.';
    const lech = dl.muc.filter(m => Math.abs(m.chenh) > 1e-6);
    const canh = [];
    if (dl.thieu.length) canh.push('Thiếu báo cáo ngày: ' + dl.thieu.map(ddmm).join(', '));
    if (lech.length) canh.push(lech.length + ' hạng mục có số tháng khác tổng các ngày (lũy kế báo cáo ngày bị sửa giữa kỳ). Số tháng đang lấy theo lũy kế chốt. Hàng màu cam trong bảng.');
    if (dl.muc.some(m => m.thang < 0)) canh.push('Có hạng mục số tháng âm: lũy kế cuối kỳ nhỏ hơn đầu kỳ, cần xem lại báo cáo ngày.');
    (dl.canh_bao || []).forEach(s => canh.push(s));
    (dl.bo_qua || []).forEach(s => canh.push('Không dùng tệp: ' + s));
    el('canh-bao').hidden = !canh.length;
    el('canh-bao').innerHTML = canh.length ? '<ul>' + canh.map(s => '<li>' + escape(s) + '</li>').join('') + '</ul>' : '';
    const dau = '<tr><th>Hạng mục</th><th>ĐVT</th>' + ngay.map(d => '<th class="r' + (thieu.has(d) ? ' bct-cam' : '') + '">' + ddmm(d) + '</th>').join('') +
      '<th class="r">Tổng các ngày</th><th class="r">Số tháng</th><th class="r">Chênh</th></tr>';
    let nhom, rows = '';
    for (const m of dl.muc) {
      if (m.nhom !== nhom) rows += '<tr class="m-nhom"><td colspan="' + (ngay.length + 5) + '">' + escape(m.nhom) + '</td></tr>';
      nhom = m.nhom;
      rows += '<tr' + (Math.abs(m.chenh) > 1e-6 ? ' class="bct-lech"' : '') + '><td>' + escape(m.ten) + '</td><td>' + escape(m.dvt) + '</td>' +
        ngay.map(d => '<td class="r' + (thieu.has(d) ? ' bct-cam' : '') + '">' + inSo(m.theo_ngay[d]) + '</td>').join('') +
        '<td class="r">' + inSo(m.tong_ngay) + '</td><td class="r"><b>' + inSo(m.thang) + '</b></td><td class="r">' + inSo(Math.abs(m.chenh) > 1e-6 ? m.chenh : null) + '</td></tr>';
    }
    el('bang').innerHTML = '<table class="m-bang"><thead>' + dau + '</thead><tbody>' + rows + '</tbody></table>';
    el('ket-qua').hidden = false;
    el('xuat').disabled = false;
    requestAnimationFrame(baoChieuCaoIframe);
  }

  el('tep').addEventListener('change', async () => {
    const files = Array.from(el('tep').files);
    if (!files.length || dangBan) return;
    let maMoi;
    dangBan = true;
    el('xuat').disabled = true;
    try {
      const res = await api('khoi-tao', { tep: files.map(f => ({ ten: f.name, kich_thuoc: f.size })) });
      maMoi = res.ma;
      for (const [i, f] of files.entries()) {
        for (let offset = 0; offset < f.size; offset += res.khoi) {
          trangThai('tinh-trang', 'Đang nạp ' + (i + 1) + '/' + files.length + ': ' + f.name + ' (' + Math.floor(offset * 100 / f.size) + '%)');
          const noi_dung_b64 = await docFileBase64(f.slice(offset, offset + res.khoi));
          await api('khoi', { ma: maMoi, i, offset, noi_dung_b64 });
        }
      }
      trangThai('tinh-trang', 'Đang đọc các báo cáo và tính số tháng…');
      const chon = {};
      let moi = await api('bao-cao-thang/phan-tich', { ma: maMoi });
      while (moi.chon_sheet) {
        chon[moi.chon_sheet.tep] = await window.bcnChonSheet(moi.chon_sheet, el('tinh-trang'), s => trangThai('tinh-trang', s));
        moi = await api('bao-cao-thang/phan-tich', { ma: maMoi, sheet: chon });
      }
      const cu = ma;
      dl = moi;
      ma = maMoi;
      maMoi = null;
      if (cu) api('huy', { ma: cu }).catch(() => {});
      trangThai('tinh-trang', 'Đã nạp xong.');
      trangThai('xuat-trang-thai', '');
      veKetQua();
    } catch (e) {
      if (maMoi) api('huy', { ma: maMoi }).catch(() => {});
      trangThai('tinh-trang', e.message + (dl ? ' Vẫn giữ lượt nạp trước.' : ''), true);
      el('xuat').disabled = !dl;
    } finally {
      el('tep').value = '';
      dangBan = false;
      requestAnimationFrame(baoChieuCaoIframe);
    }
  });

  el('xuat').addEventListener('click', async () => {
    if (!ma || !dl || dangBan) return;
    dangBan = true;
    el('xuat').disabled = true;
    trangThai('xuat-trang-thai', 'Đang tạo tệp Excel mới…');
    try {
      const r = await api('bao-cao-thang/xuat', { ma });
      taiBase64VeMay(r.noi_dung_b64, r.ten_tep, r.mime);
      trangThai('xuat-trang-thai', 'Đã xuất ' + r.ten_tep);
    } catch (e) {
      trangThai('xuat-trang-thai', e.message, true);
    } finally {
      dangBan = false;
      el('xuat').disabled = false;
    }
  });
})();
