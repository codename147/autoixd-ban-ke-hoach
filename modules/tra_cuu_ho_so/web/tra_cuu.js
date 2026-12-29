(() => {
  const params = new URLSearchParams(location.search);
  let sessionToken = '';
  let lastResult = null;
  const applyTheme = theme => {
    if (theme === 'light' || theme === 'dark') {
      document.documentElement.setAttribute('data-theme', theme);
    }
  };
  applyTheme(params.get('theme'));

  const byId = id => document.getElementById(id);
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };

  async function goiApi(duongDan, duLieu = null, gocApi = '/api/module/tra_cuu_ho_so') {
    const headers = {};
    if (sessionToken) headers['X-Bo-Token'] = sessionToken;
    const opts = { method: duLieu === null ? 'GET' : 'POST', headers };
    if (duLieu !== null) {
      headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(duLieu);
    }
    const resp = await fetch(gocApi + duongDan, opts);
    const body = await resp.json();
    if (!resp.ok || !body.ok) {
      throw new Error(body.loi || 'Lỗi gọi máy chủ.');
    }
    return body;
  }

  async function taiTrangThai() {
    try {
      const kq = await goiApi('/trang-thai');
      const hs = byId('st-hs');
      if (kq.tra_cuu.san_sang && kq.tra_cuu.db_ton_tai) {
        const files = kq.tra_cuu.stats?.files ?? 0;
        const pages = kq.tra_cuu.stats?.pages ?? 0;
        hs.textContent = `Hồ sơ 1.2: sẵn sàng (${files} tệp · ${pages} trang)`;
        hs.className = 'pill good';
      } else {
        hs.textContent = 'Hồ sơ 1.2: ' + (kq.tra_cuu.loi || 'chưa có index.db');
        hs.className = 'pill warn';
      }
      const nk = byId('st-nk');
      nk.textContent = `Nhật ký Zalo: ${kq.nhat_ky.tong_ban_ghi} bản ghi`;
      nk.className = 'pill' + (kq.nhat_ky.tong_ban_ghi > 0 ? ' good' : '');
      const hd = byId('st-hd');
      hd.textContent = kq.hop_dong.so_hang_muc > 0
        ? `Hợp đồng: ${kq.hop_dong.so_hang_muc} hạng mục`
        : 'Hợp đồng: chưa có tệp hang_muc';
      hd.className = 'pill' + (kq.hop_dong.so_hang_muc > 0 ? ' good' : '');
    } catch (err) {
      byId('thong-bao').textContent = 'Không kiểm tra được nguồn: ' + err.message;
    }
  }

  async function xemTrang(m) {
    byId('thong-bao').textContent = 'Đang kết xuất ảnh trang…';
    try {
      const kq = await goiApi('/xem-trang', {
        file_id: m.file_id,
        page: m.page,
        line: m.line || 0,
        dpi: 150
      });
      byId('tieu-de-anh').textContent = `[${m.id_the}] ${m.tieu_de || ''}`;
      byId('anh-trang').src = `data:${kq.mime || 'image/png'};base64,${kq.base64}`;
      byId('khung-anh').hidden = false;
      byId('thong-bao').textContent = '';
    } catch (err) {
      byId('thong-bao').textContent = err.message;
    }
  }

  function veNguon(ds) {
    const hop = byId('danh-sach-nguon');
    hop.replaceChildren();
    if (!ds || !ds.length) {
      hop.append(el('p', 'Chưa có đoạn trích nào.', 'muted'));
      return;
    }
    for (const m of ds) {
      const the = el('div', undefined, 'source-item');
      const dau = el('div', undefined, 'source-head');
      dau.append(el('span', `[${m.id_the}] ${m.tieu_de || ''}`, 'source-tag'));
      if (m.loai_nguon === 'ho_so' && String(m.ext || '').toLowerCase() === '.pdf') {
        const nut = el('button', 'Xem trang', 'btn');
        nut.type = 'button';
        nut.addEventListener('click', () => xemTrang(m));
        dau.append(nut);
      }
      if (m.loai_nguon === 'base_request' && /^https:\/\//.test(m.link || '')) {
        const lk = el('a', 'Mở trên Base', 'btn');
        lk.href = m.link;
        lk.target = '_blank';
        lk.rel = 'noopener noreferrer';
        dau.append(lk);
      }
      the.append(dau, el('pre', m.doan_trich || m.tom_tat_dong || '', 'source-body'));
      hop.append(the);
    }
  }

  byId('form-hoi').addEventListener('submit', async event => {
    event.preventDefault();
    const cauHoi = byId('inp-hoi').value.trim();
    if (!cauHoi) {
      byId('thong-bao').textContent = 'Nhập câu hỏi để tra cứu.';
      byId('inp-hoi').focus();
      return;
    }
    const nguon = [...document.querySelectorAll('.chips input:checked')].map(x => x.value);
    if (!nguon.length) {
      byId('thong-bao').textContent = 'Chọn ít nhất một nguồn để tra cứu.';
      document.querySelector('.chips input').focus();
      return;
    }
    const cheDo = byId('sel-che-do').value;
    const nut = byId('btn-hoi');
    nut.disabled = true;
    byId('thong-bao').textContent = cheDo === 'ai' ? 'Đang truy hồi nguồn và hỏi AI…' : 'Đang tìm kiếm trên các nguồn…';
    try {
      const kq = await goiApi('/hoi', { cau_hoi: cauHoi, nguon, che_do: cheDo });
      byId('tra-loi').textContent = kq.tra_loi || '';
      const cb = byId('canh-bao');
      if (kq.canh_bao) {
        cb.textContent = kq.canh_bao;
        cb.hidden = false;
      } else {
        cb.hidden = true;
      }
      veNguon(kq.nguon || []);
      lastResult = kq;
      byId('btn-rfi-md').disabled = false;
      byId('btn-rfi-docx').disabled = false;
      byId('thong-bao').textContent = `Xong (${kq.che_do}) · ${(kq.nguon || []).length} nguồn khớp.`;
    } catch (err) {
      byId('thong-bao').textContent = 'Lỗi: ' + err.message;
    } finally {
      nut.disabled = false;
    }
  });

  async function xuatRfi(dinhDang) {
    if (!lastResult) return;
    byId('thong-bao').textContent = 'Đang tạo nháp RFI…';
    try {
      const kq = await goiApi('/tao-rfi', {
        tieu_de: lastResult.cau_hoi || byId('inp-hoi').value.trim(),
        noi_dung: lastResult.tra_loi || '',
        nguon: lastResult.nguon || [],
        loai: 'rfi',
        dinh_dang: dinhDang
      });
      if (dinhDang === 'docx' && kq.noi_dung_base64) {
        const bytes = Uint8Array.from(atob(kq.noi_dung_base64), c => c.charCodeAt(0));
        const blob = new Blob([bytes], { type: kq.mime || 'application/octet-stream' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = kq.ten_tep || 'rfi.docx';
        a.click();
        URL.revokeObjectURL(a.href);
      } else {
        const blob = new Blob([kq.markdown || ''], { type: 'text/markdown;charset=utf-8' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = kq.ten_tep || 'rfi.md';
        a.click();
        URL.revokeObjectURL(a.href);
      }
      const cl = kq.nhap?.checklist;
      const ghiChu = cl ? ` · Checklist: ${cl.so_dat}/${cl.tong_bat_buoc}` : '';
      byId('thong-bao').textContent = `Đã lưu và tải ${kq.ten_tep}${ghiChu}.`;
    } catch (err) {
      byId('thong-bao').textContent = 'Lỗi tạo RFI: ' + err.message;
    }
  }

  byId('btn-rfi-md').addEventListener('click', () => xuatRfi('md'));
  byId('btn-rfi-docx').addEventListener('click', () => xuatRfi('docx'));
  byId('btn-lam-moi').addEventListener('click', taiTrangThai);
  byId('btn-dong-anh').addEventListener('click', () => { byId('khung-anh').hidden = true; });
  byId('btn-mo-app').addEventListener('click', async () => {
    try {
      await goiApi('/mo-cong-cu', { module: 'tra_cuu' }, '/api');
      byId('thong-bao').textContent = 'Đã gửi lệnh mở Tra cứu hồ sơ 1.2.';
    } catch (err) {
      byId('thong-bao').textContent = err.message;
    }
  });

  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.source !== parent) return;
    const msg = event.data;
    if (!msg || msg.loai !== 'autoixd-module') return;
    applyTheme(msg.theme);
    if (typeof msg.token === 'string' && msg.token) {
      const moiNhan = !sessionToken;
      sessionToken = msg.token;
      if (moiNhan) taiTrangThai();
    }
  });
})();
