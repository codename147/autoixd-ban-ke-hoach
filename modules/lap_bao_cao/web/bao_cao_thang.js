'use strict';

// Một mã cho hai tab: loai "thang" (bct-) và "nam" (bcy-).
function taoTrangKy(loai) {
  const nam = loai === 'nam';
  const el = id => document.getElementById((nam ? 'bcy-' : 'bct-') + id);
  const donVi = nam ? 'tháng' : 'ngày';
  const fmt = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });
  const inSo = v => v === null || v === undefined ? '' : fmt.format(v);
  const ddmm = d => d.slice(8, 10) + '/' + d.slice(5, 7);
  const ddmmyyyy = d => d.split('-').reverse().join('/');
  const escape = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const api = (route, data) => goiApi(route.startsWith('bao-cao-thang') ? route : 'bao-cao-ngay/' + route, data);
  let ma = null, dl = null, dangBan = false, tepDaChon = [], cho = 0;

  // Ghép chuỗi trực tiếp: toISOString lùi một ngày ở giờ Việt Nam.
  const iso = (y, m, d) => y + '-' + String(m).padStart(2, '0') + '-' + String(d).padStart(2, '0');
  function kyMacDinh() {
    const h = new Date(), y = h.getFullYear(), m = h.getMonth() + 1;
    if (nam) return [iso(y, 1, 1), iso(y, 12, 31)];
    return [iso(m === 1 ? y - 1 : y, m === 1 ? 12 : m - 1, 26), iso(y, m, 25)];
  }
  function kyHopLe() {
    const tu = el('tu').value, den = el('den').value;
    const dung = !!tu && !!den && tu <= den;
    el('ky-chon').textContent = dung ? 'Kỳ đang chọn: ' + ddmmyyyy(tu) + ' – ' + ddmmyyyy(den)
      : 'Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.';
    el('ky-chon').dataset.loi = String(!dung);
    return dung;
  }

  function trangThai(id, s, loi = false) {
    el(id).textContent = s;
    el(id).dataset.loi = String(loi);
  }
  const nhanCot = c => nam ? c.slice(5, 7) + '/' + c.slice(0, 4) : ddmm(c);
  function cotTrongKy() {
    const ds = [];
    for (let d = new Date(dl.dau + 'T00:00:00Z'), cuoi = new Date(dl.ngay_cuoi + 'T00:00:00Z'); d <= cuoi; d.setUTCDate(d.getUTCDate() + 1)) {
      ds.push(d.toISOString().slice(0, 10));
    }
    return nam ? [...new Set(ds.map(d => d.slice(0, 7)))] : ds;
  }
  function veKetQua() {
    const ngay = cotTrongKy(), thieu = new Set(dl.thieu);
    el('ky').textContent = 'Kỳ báo cáo ' + ddmmyyyy(dl.dau) + ' – ' + ddmmyyyy(dl.cuoi);
    el('tom-tat').textContent = 'Gom từ ' + dl.co.length + (nam ? ' báo cáo (ngày, tháng)' : ' báo cáo ngày') + ' (đến ' +
      ddmm(dl.ngay_cuoi) + '). Mẫu: ' + dl.mau + '. Cột màu cam là ' + donVi + ' thiếu báo cáo.';
    const lech = dl.muc.filter(m => Math.abs(m.chenh) > 1e-6);
    const canh = [];
    if (dl.thieu.length) canh.push('Thiếu báo cáo ' + donVi + ': ' + dl.thieu.map(nhanCot).join(', '));
    if (lech.length) canh.push(lech.length + ' hạng mục có số ' + (nam ? 'năm' : 'tháng') + ' khác tổng các ' + donVi + ' (lũy kế báo cáo bị sửa giữa kỳ). Đang lấy theo lũy kế chốt. Hàng màu cam trong bảng.');
    if (dl.muc.some(m => m.thang < 0)) canh.push('Có hạng mục số kỳ âm: lũy kế cuối kỳ nhỏ hơn đầu kỳ, cần xem lại báo cáo ngày.');
    (dl.canh_bao || []).forEach(s => canh.push(s));
    (dl.bo_qua || []).forEach(s => canh.push('Không dùng tệp: ' + s));
    el('canh-bao').hidden = !canh.length;
    el('canh-bao').innerHTML = canh.length ? '<ul>' + canh.map(s => '<li>' + escape(s) + '</li>').join('') + '</ul>' : '';
    const dau = '<tr><th>Hạng mục</th><th>ĐVT</th>' + ngay.map(d => '<th class="r' + (thieu.has(d) ? ' bct-cam' : '') + '">' + nhanCot(d) + '</th>').join('') +
      '<th class="r">Tổng các ' + donVi + '</th><th class="r">Số ' + (nam ? 'năm' : 'tháng') + '</th><th class="r">Chênh</th></tr>';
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

  async function nap(files) {
    if (!files.length || dangBan || !kyHopLe()) return;
    let maMoi;
    dangBan = true;
    el('tu').disabled = el('den').disabled = true;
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
      const yeuCau = { ma: maMoi, loai, tu: el('tu').value, den: el('den').value };
      let moi = await api('bao-cao-thang/phan-tich', yeuCau);
      while (moi.chon_sheet) {
        chon[moi.chon_sheet.tep] = await window.bcnChonSheet(moi.chon_sheet, el('tinh-trang'), s => trangThai('tinh-trang', s));
        moi = await api('bao-cao-thang/phan-tich', { ...yeuCau, sheet: chon });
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
      el('tu').disabled = el('den').disabled = false;
      dangBan = false;
      requestAnimationFrame(baoChieuCaoIframe);
    }
  }

  el('tep').addEventListener('change', () => {
    const files = Array.from(el('tep').files);
    if (!files.length) return;
    tepDaChon = files;
    nap(files);
  });
  // Đổi ngày sau khi đã nạp: máy chủ không giữ tệp gốc nên nạp lại; không cho xuất số của kỳ cũ.
  function doiKy() {
    dl = null;
    el('xuat').disabled = true;
    el('ket-qua').hidden = true;
    // Gõ ngày bằng bàn phím bắn "change" sau từng phím: chờ gõ xong mới nạp.
    clearTimeout(cho);
    if (kyHopLe()) cho = setTimeout(() => nap(tepDaChon), 800);
  }
  [el('tu').value, el('den').value] = kyMacDinh();
  kyHopLe();
  el('tu').addEventListener('change', doiKy);
  el('den').addEventListener('change', doiKy);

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
}

(() => {
  const goc = document.getElementById('bcn-trang-thang'), sec = document.getElementById('bcn-trang-nam');
  sec.innerHTML = goc.innerHTML.replaceAll('bct-', 'bcy-');
  const el = id => document.getElementById('bcy-' + id);
  sec.querySelector('h1').textContent = 'Lập báo cáo năm';
  el('tep').previousSibling.textContent = 'Chọn báo cáo năm trước (làm mẫu) cùng các báo cáo trong kỳ';
  el('tinh-trang').textContent = 'Chọn báo cáo năm trước (làm mẫu) cùng các báo cáo trong kỳ (báo cáo ngày hoặc báo cáo tháng, XLSX hoặc ZIP). ' +
    'Chưa có báo cáo năm thì chọn thêm báo cáo tháng làm mẫu. Mỗi lần nạp tối đa 100 tệp: nhiều báo cáo ngày quá thì dùng báo cáo tháng.';
  el('xuat').textContent = 'Xuất báo cáo năm';
  taoTrangKy('thang');
  taoTrangKy('nam');
})();
