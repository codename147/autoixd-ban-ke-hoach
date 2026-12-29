'use strict';

const nut = document.querySelector('#chao');
const ketQua = document.querySelector('#ket-qua');
let maPhien = '';

window.addEventListener('message', (suKien) => {
  if (suKien.origin !== location.origin || suKien.source !== parent ||
      suKien.data?.loai !== 'autoixd-module') return;
  const { theme, token } = suKien.data;
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
  if (typeof token === 'string' && token) {
    maPhien = token;
    nut.disabled = false;
  }
});

nut.addEventListener('click', async () => {
  nut.disabled = true;
  try {
    const phanHoi = await fetch('/api/module/xin_chao/chao', {
      headers: { 'X-Bo-Token': maPhien }
    });
    const noiDung = await phanHoi.json();
    ketQua.textContent = phanHoi.ok ? noiDung.loi_chao : noiDung.loi;
  } catch {
    ketQua.textContent = 'Không nhận được lời chào.';
  } finally {
    nut.disabled = false;
  }
});
