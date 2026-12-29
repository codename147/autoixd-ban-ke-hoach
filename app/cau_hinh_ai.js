'use strict';

(() => {
  const danhSach = document.getElementById('the-ai');
  const status = document.getElementById('trang-thai-cau-hinh-ai');
  const formMang = document.getElementById('form-mang-ai');
  const statusMang = document.getElementById('trang-thai-cau-hinh-mang-ai');
  const the = new Map();
  let dangTai = false;

  function tao(tag, chu = '', lop = '') {
    const o = document.createElement(tag);
    o.className = lop;
    o.textContent = chu;
    return o;
  }

  function nutThe(chu) {
    const nut = tao('button', chu, 'btn ghost compact');
    nut.type = 'button';
    return nut;
  }

  function oThoiHan(chu, giay, co) {
    const nhan = tao('label', chu, 'input-label');
    const input = tao('input', '', 'input');
    input.type = 'number';
    input.min = 1;
    input.max = 3600;
    input.required = true;
    input.value = giay;
    input.disabled = !co;
    nhan.append(input);
    return [nhan, input];
  }

  function ve(agent) {
    const form = tao('form', '', 'panel card');
    const dau = tao('div', '', 'card-head');
    const ten = tao('h3', agent.ten, 'card-main section-title');
    const nhanBat = tao('label', '', 'switch');
    const bat = tao('input');
    bat.type = 'checkbox';
    bat.setAttribute('role', 'switch');
    bat.setAttribute('aria-label', 'Bật hoặc tắt ' + agent.ten);
    bat.checked = agent.bat;
    bat.disabled = !agent.co;
    nhanBat.append(bat, tao('span', '', 'track'));
    dau.append(ten, nhanBat);
    const nhanModel = tao('label', 'Model', 'input-label');
    const model = tao('select', '', 'input');
    model.append(new Option('Mặc định', ''));
    for (const muc of agent.models) model.append(new Option(muc, muc));
    model.value = agent.model;
    model.disabled = !agent.co;
    nhanModel.append(model);
    const trangThai = tao('span', agent.co ? (agent.bat ? 'Bật' : 'Tắt') : 'Chưa cài',
      'status-btn' + (agent.bat ? ' good' : ''));
    const hanhDong = tao('div', '', 'actions');
    const luu = nutThe('Lưu');
    luu.type = 'submit';
    luu.disabled = !agent.co;
    const kiem = nutThe('Kiểm cài đặt');
    hanhDong.append(trangThai, luu, kiem);
    // Agent có lệnh liệt kê model (vd agy): lấy danh sách model mới nhất thay danh sách cũ.
    const capNhat = agent.cap_nhat_model ? nutThe('Cập nhật danh sách model') : null;
    if (capNhat) {
      capNhat.disabled = !agent.co;
      capNhat.title = agent.models_luc ? 'Lần cập nhật trước: ' + agent.models_luc : 'Chưa cập nhật lần nào';
      hanhDong.append(capNhat);
    }
    const bao = tao('p', '', 'evidence');
    bao.setAttribute('role', 'status');
    const them = tao('details');
    const [nhanBang, hanBang] = oThoiHan('Kiểm phương án (giây)', agent.thoi_han_bang, agent.co);
    const [nhanVe, hanVe] = oThoiHan('Kiểm bản vẽ (giây)', agent.thoi_han_ban_ve, agent.co);
    them.append(tao('summary', 'Thời hạn kiểm tra'), tao('div', '', 'controls'));
    them.lastElementChild.append(nhanBang, nhanVe);
    form.append(dau, nhanModel, them, hanhDong, bao);

    const thaoTac = async (viec, thanhCong) => {
      for (const o of form.elements) o.disabled = true;
      bao.textContent = 'Đang xử lý…';
      try {
        const moi = await viec();
        ve(moi).textContent = thanhCong;
      } catch (loi) {
        bao.textContent = loi.message;
        bat.disabled = model.disabled = luu.disabled = hanBang.disabled = hanVe.disabled = !agent.co;
        kiem.disabled = false;
        if (capNhat) capNhat.disabled = !agent.co;
      }
    };
    form.addEventListener('submit', event => {
      event.preventDefault();
      thaoTac(async () => {
        const {cau_hinh} = await api('cau-hinh', {ai_agent: {[agent.ma]: {
          bat: bat.checked, model: model.value,
          thoi_han_bang: hanBang.valueAsNumber, thoi_han_ban_ve: hanVe.valueAsNumber,
        }}});
        return {...agent, ...cau_hinh.ai_agent[agent.ma]};
      }, 'Đã lưu.');
    });
    kiem.addEventListener('click', () => thaoTac(async () =>
      (await api('ai-agent', {ma: agent.ma})).agents[0], 'Đã kiểm tra cài đặt.'));
    if (capNhat) capNhat.addEventListener('click', () => thaoTac(async () =>
      (await api('ai-agent/cap-nhat-model', {ma: agent.ma})).agents[0], 'Đã cập nhật danh sách model.'));

    const cu = the.get(agent.ma);
    if (cu) cu.replaceWith(form);
    else danhSach.append(form);
    the.set(agent.ma, form);
    return bao;
  }

  window.napCauHinhAI = async () => {
    if (dangTai) return;
    dangTai = true;
    if (!the.size) status.textContent = 'Đang kiểm tra agent trên máy…';
    try {
      const {agents, ai_mang} = await api('ai-agent');
      for (const agent of agents) ve(agent);
      formMang.elements.may_chu.value = ai_mang.may_chu;
      formMang.elements.cong.value = ai_mang.cong;
      document.getElementById('cau-hinh-mang-ai').hidden = false;
      status.textContent = 'Bật agent đã cài trên máy và chọn model để dùng trong Lập báo cáo và Hỏi đáp & Tra cứu hồ sơ.';
    } catch (loi) {
      status.textContent = loi.message;
    } finally {
      dangTai = false;
    }
  };
  formMang.addEventListener('submit', async event => {
    event.preventDefault();
    const nut = formMang.querySelector('button');
    nut.disabled = true;
    try {
      await api('cau-hinh', {ai_mang: {
        may_chu: formMang.elements.may_chu.value.trim(), cong: formMang.elements.cong.valueAsNumber,
      }});
      statusMang.textContent = 'Đã lưu địa chỉ kiểm tra kết nối.';
    } catch (loi) {
      statusMang.textContent = loi.message;
    } finally {
      nut.disabled = false;
    }
  });
  if (live && location.hash === configHash) window.napCauHinhAI();
})();
