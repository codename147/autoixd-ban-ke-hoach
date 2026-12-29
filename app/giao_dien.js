'use strict';

const dialog = document.querySelector('#dialog');
const toast = document.querySelector('#toast');
let live = false;
let config = {};
let modules = {};
let baseRequestData = null;
let baseRequestScript = '';
let baseRequestLoad = null;
let baseRequestLoadPromise = null;
let baseRequestState = 'unloaded';
let baseDisplayedMtime = '';
let baseAutoScanning = false;
let baseSortKey = 'ngay_tao';
let baseSortOrder = -1;
const baseColumns = [
  ['ma', 'Mã'], ['tieu_de', 'Tiêu đề'], ['nhom', 'Nhóm'], ['nguoi_tao', 'Người tạo'],
  ['ngay_tao', 'Ngày tạo'], ['han', 'Hạn'], ['trang_thai', 'Trạng thái'],
  ['ti_le', 'Tiến độ duyệt'], ['dang_cho', 'Đang chờ ai'], ['gio_duyet_xong', 'Giờ duyệt xong'],
  ['gio_xu_ly', 'Thời gian xử lý'], ['gio_da_cho', 'Đã chờ'], ['qua_han', 'Quá hạn'],
  ['so_thao_luan', 'Thảo luận'], ['so_tep', 'Tệp']
];
const baseFilters = [
  ['trang_thai', 'Trạng thái', 'Tất cả trạng thái'],
  ['nhom', 'Nhóm đề xuất', 'Tất cả nhóm'],
  ['nguoi_tao', 'Người tạo', 'Tất cả người tạo']
];
const baseMetrics = [
  ['tong', 'Tổng đề xuất', ''], ['cho_duyet', 'Chờ duyệt', 'warn'],
  ['da_chap_thuan', 'Đã chấp thuận', 'good'], ['qua_han', 'Quá hạn', 'bad'],
  ['gio_xu_ly_tb', 'Thời gian xử lý trung bình', 'base-duration'],
  ['cho_lau_nhat', 'Chờ lâu nhất', 'base-duration']
];
const baseCollator = new Intl.Collator('vi', { numeric: true, sensitivity: 'base' });
const baseHours = new Intl.NumberFormat('vi-VN', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const basePercent = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 });
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const pill = (label, tone = '') => `<span class="pill ${tone}">${label}</span>`;
const tile = (symbol, tone = '') => `<span class="icon-tile ${tone}">${icon(symbol)}</span>`;
const button = (label, id, classes = '', symbol = '') =>
  `<button type="button" class="btn ${classes}" id="${id}">${symbol ? icon(symbol) : ''}${label}</button>`;
const metric = (label, value, tone = '') =>
  `<div class="metric ${tone}"><span>${label}</span><strong>${value}</strong></div>`;
const statusLine = id => `<p class="evidence" id="${id}" role="status" data-live hidden></p>`;
const fileSource = (id, label, accept) => `<div class="controls">
  <label class="input-label grow">${label}<input class="input mono" id="${id}-path"></label>
  <label class="input-label">Hoặc tải tệp<input class="input" id="${id}-file" type="file" accept="${accept}"></label>
</div>`;
const integer = new Intl.NumberFormat('vi-VN');
const fold = value => value.toLocaleLowerCase('vi').normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd');
let folderBrowserPath = '';
let folderBrowserTargetInput = null;
let folderBrowserSeq = 0;

function showToast(message) {
  clearTimeout(showToast.timer);
  toast.textContent = message;
  showToast.timer = setTimeout(() => { toast.textContent = ''; }, 3800);
}

function switchControl(id, label, checked = false, disabled = false) {
  return `<label class="switch"><input id="${id}" type="checkbox" role="switch" aria-label="${label}"
    ${checked ? 'checked' : ''} ${disabled ? 'disabled' : ''}><span class="track" aria-hidden="true"></span></label>`;
}

function table(label, columns, body, options = {}) {
  const { style = '', id = '', footer = '' } = options;
  return `<div class="table-scroll" tabindex="0" role="region" aria-label="${label}">
    <table class="${style}" aria-label="${label}">
      <thead><tr>${columns.map(column => `<th scope="col">${column}</th>`).join('')}</tr></thead>
      <tbody${id ? ` id="${id}"` : ''}>${body}</tbody>${footer}
    </table>
  </div>`;
}

function renderBaseRequest() {
  return `<section class="panel card quiet-panel" id="base-request-head"><div class="card-head">${tile('terminal')}<div class="card-main">
    <div class="card-title"><h2>Base Request</h2><span class="pill neutral" id="base-request-pill">TẮT</span></div>
    <p class="evidence" id="base-request-note">Tắt mặc định</p></div>${switchControl('base-request', 'Base Request', false, true)}</div></section>
  <div id="base-request-body" hidden>
    <details class="panel base-guide" id="base-request-guide" open>
      <summary>Nhập JSON thu thập</summary>
      <div class="base-buoc">
        <div class="base-o-buoc"><b><span class="base-so">1</span>Cài nút (một lần)</b>
          <p>Kéo nút lên thanh dấu trang Chrome (Ctrl+Shift+B để hiện thanh):</p>
          <div class="base-hang-nut">
            <a class="base-keo" id="base-bm-nhanh" href="#" draggable="true">⚡ Base nhanh</a>
            <a class="base-keo" id="base-bm-day-du" href="#" draggable="true">📋 Base đầy đủ</a>
          </div>
          <p class="evidence">Nhanh: vài giây, chỉ danh sách. Đầy đủ: vài phút, kèm thảo luận và tệp.</p>
          ${button('Sao chép script thu thập', 'base-copy-script', 'ghost compact', 'terminal')}
        </div>
        <div class="base-o-buoc"><b><span class="base-so">2</span>Bấm nút trên trang Base</b>
          <p>Mở danh sách Base Request đã đăng nhập, bấm nút trên thanh dấu trang. File <code>base_request_&lt;ngày&gt;.json</code> tự tải về thư mục Downloads.</p>
        </div>
        <div class="base-o-buoc base-import"><b><span class="base-so">3</span>Nhập vào đây</b>
          ${fileSource('base', 'Chọn file vừa tải', '.json')}
          <div>${button('Nhập JSON', 'base-import', 'primary compact', 'check')}</div>
        </div>
        <div class="base-o-buoc"><b><span class="base-so">4</span>Tải tệp đính kèm</b>
          <p>Kéo nút lên thanh dấu trang, bấm trên trang Base, chờ Chrome tải xong rồi bấm <b>Xếp tệp</b>:</p>
          <div class="base-hang-nut">
            <a class="base-keo" id="base-bm-tep" href="#" draggable="true">📎 Base tệp đính kèm</a>
          </div>
          <p class="evidence">Gồm tệp chính và tệp trong thảo luận. Nếu Chrome hỏi tải nhiều tệp, chọn Cho phép.</p>
          <label class="input-label">Thư mục lưu (để trống: thư mục dữ liệu của app)
            <input class="input mono" id="base-tep-dir">
          </label>
          <div class="controls">
            ${button('Duyệt...', 'base-tep-browse', 'ghost compact', 'folder')}
            ${button('Xếp tệp vào thư mục', 'base-tep-xep', 'primary compact', 'check')}
          </div>
          <p class="evidence" id="base-tep-status" role="status"></p>
        </div>
      </div>
      <div class="base-import base-them">
        <label class="input-label">Hoặc dán chuỗi JSON (v1 hoặc v2)
          <textarea class="input mono" id="base-json-paste" rows="2" spellcheck="false"></textarea>
        </label>
        <div class="controls">
          <label class="input-label grow">Thư mục tự động dò file JSON (dán đường dẫn)
            <input class="input mono" id="base-auto-dir" placeholder="Dán đường dẫn thư mục (để trống để tắt tự động dò)">
          </label>
          ${button('Duyệt...', 'base-auto-browse', 'ghost compact', 'folder')}
          ${button('Lưu đường dẫn', 'base-auto-save', 'ghost compact', 'check')}
        </div>
      </div>
    </details>
    <div class="controls" id="base-auto-row" hidden>
      ${button('Dò file mới', 'base-auto-scan', 'ghost compact', 'search')}
      <p class="evidence" id="base-auto-status" role="status"></p>
    </div>
    <p class="evidence base-feedback" id="base-status" role="status"></p>
    <section class="panel stats base-stats" aria-label="Thống kê đề xuất">
      ${baseMetrics.map(([key, label, tone]) =>
        `<div class="metric ${tone}"><span>${label}</span><strong id="base-stat-${key}">—</strong></div>`).join('')}
    </section>
    <div class="base-report">
      <section class="panel card" aria-labelledby="base-table-heading">
        <div class="section-head">
          <div>
            <h2 class="section-title" id="base-table-heading">Tất cả đề xuất</h2>
            <p class="evidence" id="base-source"></p>
          </div>
          <button type="button" class="btn primary compact" id="base-export-xlsx" disabled>${icon('sheet')}Tải Excel (tất cả)</button>
        </div>
        <form class="base-filters" id="base-filters" aria-label="Bộ lọc đề xuất">
          <label class="input-label base-search">Tìm đề xuất
            <input class="input" id="base-search" type="search" placeholder="Mã, tiêu đề hoặc người tạo">
          </label>
          ${baseFilters.map(([key, label, all]) => `<label class="input-label">${label}
            <select class="input" id="base-filter-${key}"><option value="">${all}</option></select>
          </label>`).join('')}
          <label class="input-label">Ngày tạo từ<input class="input" id="base-date-from" type="date"></label>
          <label class="input-label">Ngày tạo đến<input class="input" id="base-date-to" type="date"></label>
          <button type="reset" class="btn ghost compact">Xoá lọc</button>
        </form>
        <p class="evidence" id="base-table-hint" hidden>Bấm tiêu đề cột để sắp xếp. Cuộn ngang để xem đủ 15 cột.</p>
        <div class="table-scroll base-table-scroll" id="base-table-scroll" tabindex="0" role="region"
          aria-labelledby="base-table-heading" aria-describedby="base-table-hint" hidden>
          <table class="base-table" aria-label="Bảng tổng hợp tiến độ Base Request">
            <thead><tr>${baseColumns.map(([key, label]) => `<th scope="col">
              <button type="button" class="base-sort" data-base-sort="${key}">${label}<span aria-hidden="true">↕</span></button>
            </th>`).join('')}</tr></thead>
            <tbody id="base-rows"></tbody>
          </table>
        </div>
        <div class="table-scroll empty base-empty" id="base-empty">
          <strong id="base-empty-title">Chưa nhập dữ liệu</strong>
          <span id="base-empty-note">Chọn tệp JSON hoặc dán chuỗi JSON ở phần nhập liệu.</span>
        </div>
        <footer class="base-count" role="status">
          <span id="base-count-visible">Hiển thị 0 đề xuất</span><strong id="base-count-total">Tổng đề xuất 0</strong>
        </footer>
      </section>
      <aside class="panel card base-summary" aria-label="Tóm tắt đề xuất">
        <section aria-labelledby="base-group-title">
          <h3 id="base-group-title">Tóm tắt theo nhóm đề xuất</h3>
          <p class="evidence">Số đề xuất · Xử lý trung bình</p>
          <ul id="base-summary-nhom"><li class="evidence">—</li></ul>
        </section>
        <section aria-labelledby="base-creator-title">
          <h3 id="base-creator-title">Theo người tạo</h3>
          <p class="evidence">Số đề xuất · Xử lý trung bình</p>
          <ul id="base-summary-nguoi_tao"><li class="evidence">—</li></ul>
        </section>
      </aside>
    </div>
  </div>`;
}

function applyResolvedTheme() {
  const resolved = theme === 'system' ? (systemTheme.matches ? 'dark' : 'light') : theme;
  if (root.dataset.theme !== resolved) root.dataset.theme = resolved;
  content.querySelectorAll('.module-frame').forEach(frame => guiNguCanhModule(frame, false));
}

function updateThemeControls() {
  themeControls.forEach(control => {
    const pressed = String(control.dataset.themeChoice === theme);
    if (control.getAttribute('aria-pressed') !== pressed) control.setAttribute('aria-pressed', pressed);
  });
}

function setTheme(choice) {
  if (theme === choice) return;
  theme = choice;
  applyResolvedTheme();
  updateThemeControls();
  try { localStorage.setItem(themeKey, theme); } catch {}
}

function guiNguCanhModule(frame, coMa) {
  const src = frame.getAttribute('src');
  if (!src) return;
  const appNgoai = frame.dataset.kieu === 'b';
  frame.contentWindow?.postMessage({
    loai: 'autoixd-module',
    theme: root.dataset.theme,
    ...(coMa && !appNgoai ? { token: sessionToken } : {})
  }, appNgoai ? new URL(src).origin : location.origin);
}

function openDialog(title, message) {
  byId('dialog-title').textContent = title;
  const body = byId('dialog-body');
  body.replaceChildren();
  const paragraph = document.createElement('p');
  paragraph.textContent = message;
  body.append(paragraph);
  return body;
}

async function api(path, data) {
  const options = {
    signal: AbortSignal.timeout(110000),
    headers: { 'X-Bo-Token': sessionToken }
  };
  if (data !== undefined) {
    options.method = 'POST';
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(data);
  }
  let response;
  try {
    response = await fetch('/api/' + path, options);
  } catch (error) {
    throw new Error(error.name === 'TimeoutError' ? 'Máy chủ mất quá nhiều thời gian để phản hồi.'
      : 'Không kết nối được máy chủ cục bộ.');
  }
  const result = await response.json().catch(() => null);
  if (!response.ok || !result?.ok) throw new Error(result?.loi || 'Máy chủ trả về dữ liệu không hợp lệ.');
  return result;
}

async function run(buttonId, statusId, work) {
  const control = typeof buttonId === 'string' ? byId(buttonId) : buttonId;
  const status = typeof statusId === 'string' ? byId(statusId) : statusId;
  if (control.disabled) return;
  control.disabled = true;
  if (status) status.textContent = 'Đang xử lý…';
  else showToast('Đang xử lý…');
  try {
    const message = await work();
    if (status) status.textContent = message || 'Đã xử lý.';
    else showToast(message || 'Đã xử lý.');
  } catch (error) {
    const message = 'Lỗi · ' + error.message;
    if (status) status.textContent = message;
    else showToast(message);
  } finally {
    control.disabled = false;
  }
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function selectedFile(id, maxMb = 30) {
  const file = byId(id + '-file').files[0];
  const path = byId(id + '-path').value.trim();
  if (file && path) throw new Error('Chỉ nhập đường dẫn hoặc tải tệp lên.');
  if (path) return { duong_dan: path };
  if (!file) throw new Error('Hãy nhập đường dẫn hoặc chọn tệp.');
  return filePayload(file, maxMb);
}

async function filePayload(file, maxMb) {
  if (file.size > maxMb * 1024 * 1024) throw new Error(`Tệp tải lên vượt quá ${maxMb} MB.`);
  const encoded = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',', 2)[1]);
    reader.onerror = () => reject(new Error('Không đọc được tệp đã chọn.'));
    reader.onabort = reader.onerror;
    reader.readAsDataURL(file);
  });
  return { tai_len: { ten: file.name, base64: encoded } };
}

function baseDate(value) {
  if (!value) return '—';
  const [year, month, day] = value.slice(0, 10).split('-');
  return `${day}/${month}/${year} ${value.slice(11, 16)}`;
}

function baseDuration(hours) {
  return hours == null ? '—' : `${baseHours.format(hours)} giờ (${baseHours.format(hours / 24)} ngày)`;
}

function baseBar(percent) {
  const bar = element('span', undefined, 'base-bar');
  const fill = element('span');
  fill.style.width = `${percent}%`;
  bar.setAttribute('aria-hidden', 'true');
  bar.append(fill);
  return bar;
}

function baseText(value, fallback = '—') {
  return value == null || value === '' || value === '[?]' ? fallback : value;
}

function baseCell(row, key, status) {
  const value = row[key];
  const cell = element(key === 'ma' ? 'th' : 'td');
  const approved = status === 'đã chấp thuận';
  if (key === 'ma') cell.scope = 'row';
  switch (key) {
    case 'ngay_tao':
    case 'han':
      cell.textContent = baseDate(value);
      break;
    case 'gio_duyet_xong':
      cell.textContent = value ? baseDate(value) : '';
      break;
    case 'trang_thai': {
      const tone = row.tu_choi ? 'bad' : approved ? 'good'
        : ['chờ duyệt', 'đang chờ duyệt', 'quá hạn', 'pending'].includes(status) ? 'warn' : 'neutral';
      cell.append(element('span', baseText(value), 'pill ' + tone));
      break;
    }
    case 'ti_le': {
      if (row.tu_choi) {
        cell.append(element('span', 'Từ chối', 'pill bad'));
        break;
      }
      const percent = value ?? 0;
      const progress = element('span', undefined, approved ? 'base-progress good' : 'base-progress');
      const ratio = `${row.so_da_duyet}/${row.tong_nguoi_duyet} (${basePercent.format(percent)}%)`;
      progress.append(baseBar(percent), element('span', approved ? '100%' : ratio));
      cell.append(progress);
      break;
    }
    case 'dang_cho':
      cell.textContent = row.tu_choi ? '' : value.join(', ');
      break;
    case 'gio_xu_ly':
    case 'gio_da_cho':
      cell.textContent = value == null ? '' : baseDuration(value);
      if (key === 'gio_da_cho' && row.cho_lau) cell.classList.add('base-long-wait');
      break;
    case 'qua_han':
      if (value) cell.append(element('span', 'Có', 'pill bad'));
      else cell.textContent = value === false ? 'Không' : '—';
      break;
    default:
      cell.textContent = baseText(value);
  }
  return cell;
}

function compareBaseRows(a, b) {
  const sortValue = row => baseSortKey === 'ti_le'
    ? (row.tu_choi ? null : row.ti_le ?? 0) : row[baseSortKey];
  const left = sortValue(a);
  const right = sortValue(b);
  const leftEmpty = baseText(left, '') === '' || (Array.isArray(left) && !left.length);
  const rightEmpty = baseText(right, '') === '' || (Array.isArray(right) && !right.length);
  if (leftEmpty || rightEmpty) return Number(leftEmpty) - Number(rightEmpty);
  const order = typeof left === 'number' || typeof left === 'boolean'
    ? Number(left) - Number(right) : baseCollator.compare(String(left), String(right));
  return order * baseSortOrder;
}

function renderBaseRows() {
  const all = baseRequestData?.tien_do.dong ?? [];
  const query = fold(byId('base-search').value.trim());
  const from = byId('base-date-from').value;
  const to = byId('base-date-to').value;
  const selected = baseFilters.map(([key]) => [key, byId('base-filter-' + key).value]);
  const rows = all.filter(row => {
    const date = row.ngay_tao?.slice(0, 10);
    return (!query || [row.ma, row.tieu_de, row.nguoi_tao].some(value => fold(value).includes(query)))
      && selected.every(([key, value]) => !value || row[key] === value)
      && (!from || (date && date >= from))
      && (!to || (date && date <= to));
  }).sort(compareBaseRows);
  const fragment = document.createDocumentFragment();
  for (const row of rows) {
    const tr = element('tr');
    const status = row.trang_thai.normalize('NFC').trim().replace(/\s+/g, ' ').toLocaleLowerCase('vi');
    tr.append(...baseColumns.map(([key]) => baseCell(row, key, status)));
    fragment.append(tr);
  }
  byId('base-rows').replaceChildren(fragment);
  byId('base-table-scroll').hidden = rows.length === 0;
  byId('base-table-hint').hidden = rows.length === 0;
  byId('base-empty').hidden = rows.length > 0;
  byId('base-empty-title').textContent = all.length ? 'Không có đề xuất phù hợp'
    : baseRequestData ? 'Dữ liệu không có đề xuất' : 'Chưa nhập dữ liệu';
  byId('base-empty-note').textContent = all.length ? 'Đổi bộ lọc hoặc bấm Xoá lọc.'
    : baseRequestData ? '' : 'Chọn tệp JSON hoặc dán chuỗi JSON ở phần nhập liệu.';
  byId('base-count-visible').textContent = `Hiển thị ${integer.format(rows.length)} đề xuất`;
  byId('base-count-total').textContent = `Tổng đề xuất: ${integer.format(all.length)}`;

  for (const control of byId('base-table-scroll').querySelectorAll('[data-base-sort]')) {
    const heading = control.parentElement;
    const active = control.dataset.baseSort === baseSortKey;
    if (active) heading.setAttribute('aria-sort', baseSortOrder === 1 ? 'ascending' : 'descending');
    else heading.removeAttribute('aria-sort');
    control.lastElementChild.textContent = active ? (baseSortOrder === 1 ? '↑' : '↓') : '↕';
  }
  for (const [key, value] of selected) {
    byId('base-summary-' + key)?.querySelectorAll('button').forEach(control => {
      control.setAttribute('aria-pressed', String(control.value === value));
    });
  }
}

function renderBaseSummary(key, stats) {
  const list = byId('base-summary-' + key);
  const entries = Object.entries(stats ?? {}).sort(([a, x], [b, y]) =>
    y.so_luong - x.so_luong || baseCollator.compare(a, b));
  if (!entries.length) {
    list.replaceChildren(element('li', '—', 'evidence'));
    return;
  }
  const max = entries[0][1].so_luong;
  const select = byId('base-filter-' + key);
  const fragment = document.createDocumentFragment();
  for (const [name, summary] of entries) {
    const li = element('li');
    const control = element('button', undefined, 'base-summary-button');
    control.type = 'button';
    control.value = name;
    const label = element('span', undefined, 'base-summary-label');
    label.append(element('strong', baseText(name, 'Chưa rõ')), element('b', integer.format(summary.so_luong)));
    control.append(label, baseBar(summary.so_luong / max * 100),
      element('span', baseDuration(summary.gio_xu_ly_tb), 'evidence'));
    control.addEventListener('click', () => {
      select.value = select.value === name ? '' : name;
      renderBaseRows();
    });
    li.append(control);
    fragment.append(li);
  }
  list.replaceChildren(fragment);
}

function parseIsoTimeMs(value) {
  if (typeof value !== 'string' || !value.trim()) return null;
  const ms = Date.parse(value);
  return Number.isFinite(ms) ? ms : null;
}

function extractSubMsNanos(value) {
  const match = /\.(\d+)/.exec(String(value));
  if (!match) return 0;
  return Number(match[1].padEnd(9, '0').slice(3, 9));
}

function isNewerMtime(candidateIso, currentIso) {
  if (!candidateIso) return false;
  if (!currentIso) return true;
  const candMs = parseIsoTimeMs(candidateIso);
  const currMs = parseIsoTimeMs(currentIso);
  if (candMs !== null && currMs !== null) {
    if (candMs !== currMs) return candMs > currMs;
    return extractSubMsNanos(candidateIso) > extractSubMsNanos(currentIso);
  }
  return String(candidateIso) > String(currentIso);
}

function displayBaseData(result) {
  baseRequestData = result?.co_du_lieu ? result : null;
  baseDisplayedMtime = baseRequestData ? (result.thoi_diem_sua || '') : '';
  const progress = baseRequestData?.tien_do;
  const rows = progress?.dong ?? [];
  const stats = progress?.thong_ke;
  byId('base-filters').reset();
  baseSortKey = 'ngay_tao';
  baseSortOrder = -1;
  for (const [key] of baseFilters) {
    const select = byId('base-filter-' + key);
    const values = [...new Set(rows.map(row => row[key]))].sort(baseCollator.compare);
    select.replaceChildren(select.options[0], ...values.map(value => new Option(baseText(value, 'Chưa rõ'), value)));
  }
  for (const [key, , tone] of baseMetrics) {
    const value = stats?.[key];
    byId('base-stat-' + key).textContent = tone === 'base-duration' ? baseDuration(value)
      : value == null ? '—' : integer.format(value);
  }
  byId('base-source').textContent = baseRequestData
    ? `${result.ten_tep} · Mốc báo cáo ${baseDate(result.bay_gio)}` : '';
  byId('base-export-xlsx').disabled = rows.length === 0;
  renderBaseSummary('nhom', stats?.theo_nhom);
  renderBaseSummary('nguoi_tao', stats?.theo_nguoi_tao);
  renderBaseRows();
}

function displayBaseToggle() {
  const bat = Boolean(config.base_request_bat);
  const autoDir = config.base_request_thu_muc_tu_dong || '';
  byId('base-request').checked = bat;
  byId('base-request-head').className = bat ? 'panel card' : 'panel card quiet-panel';
  const badge = byId('base-request-pill');
  badge.textContent = bat ? 'BẬT' : 'TẮT';
  badge.className = 'pill ' + (bat ? 'good' : 'neutral');
  const note = byId('base-request-note');
  if (note && live) {
    note.textContent = (bat ? 'Đang bật. ' : 'Đang tắt (tắt mặc định). ')
      + 'Chỉ đọc tệp JSON thu thập từ trình duyệt, không đăng nhập hay lưu mật khẩu/cookie hay gửi thông tin nội bộ lên mạng.';
  }
  byId('base-request-body').hidden = !live || !bat;
  byId('base-auto-dir').value = autoDir;
  byId('base-tep-dir').value = config.base_request_thu_muc_tep || '';
  byId('base-auto-row').hidden = !live || !bat || !autoDir;
  if (!bat) {
    baseRequestLoad = null;
    baseRequestLoadPromise = null;
    baseRequestState = 'unloaded';
    baseDisplayedMtime = '';
    if (baseRequestData) displayBaseData(null);
  }
}

async function checkBaseRequestAutoJson(manual = false) {
  if (!live || !config.base_request_bat || !config.base_request_thu_muc_tu_dong) {
    byId('base-auto-row').hidden = true;
    return;
  }
  byId('base-auto-row').hidden = false;
  if (baseAutoScanning) return;
  baseAutoScanning = true;
  const status = byId('base-auto-status');
  const btn = byId('base-auto-scan');
  btn.disabled = true;
  if (manual) status.textContent = 'Đang dò tệp JSON mới…';
  try {
    if (baseRequestLoadPromise) {
      await baseRequestLoadPromise;
    } else if (baseRequestState !== 'verified') {
      await loadBaseRequest();
    }
    if (baseRequestState !== 'verified') {
      status.textContent = 'Chưa xác minh được dữ liệu hiện tại, tạm dừng tự nạp.';
      return;
    }
    const found = await api('base-request/tu-tim');
    if (!found.tep) {
      status.textContent = 'Chưa có tệp base_request_*.json trong thư mục cấu hình.';
      return;
    }
    if (isNewerMtime(found.thoi_diem_sua, baseDisplayedMtime)) {
      const outcome = await importBaseRequest(found);
      if (outcome.ok) {
        status.textContent = `Đã tự nạp ${found.tep}.`;
        showToast(`Đã tự nạp ${found.tep}.`);
      } else if (outcome.skipped) {
        status.textContent = outcome.reason === 'tep_khong_on_dinh'
          ? `Tệp ${found.tep} đang thay đổi chưa ổn định, tạm bỏ qua tự nạp.`
          : `Dữ liệu đang hiển thị mới hơn hoặc đã nạp ${found.tep}.`;
      } else if (outcome.busy) {
        status.textContent = 'Đang có lượt nhập thủ công, tạm bỏ qua tự nạp.';
      } else {
        status.textContent = 'Lỗi · ' + (outcome.error || 'Không tự nạp được tệp JSON.');
      }
    } else {
      status.textContent = `Dữ liệu đang hiển thị mới hơn hoặc đã nạp ${found.tep}.`;
    }
  } catch (error) {
    status.textContent = 'Lỗi · ' + error.message;
  } finally {
    btn.disabled = false;
    baseAutoScanning = false;
  }
}

async function loadBaseRequest() {
  const request = Symbol();
  baseRequestLoad = request;
  const status = byId('base-status');
  status.textContent = 'Đang đọc bản chụp Base Request mới nhất…';
  const task = (async () => {
    try {
      const result = await api('base-request');
      baseRequestScript = result.script_thu_thap;
      ganNutBase(baseRequestScript);
      if (baseRequestLoad !== request) return;
      displayBaseData(result);
      baseRequestState = 'verified';
      byId('base-request-guide').open = !result.co_du_lieu;
      status.textContent = '';
    } catch (error) {
      if (baseRequestLoad !== request) return;
      baseRequestLoad = null;
      if (!baseDisplayedMtime) baseRequestState = 'error';
      status.textContent = 'Lỗi · ' + error.message;
    } finally {
      if (baseRequestLoadPromise === task) baseRequestLoadPromise = null;
    }
  })();
  baseRequestLoadPromise = task;
  return task;
}

async function importBaseRequest(autoSource = null) {
  const isAuto = Boolean(autoSource && typeof autoSource === 'object' && autoSource.duong_dan);
  if (byId('base-import').disabled) return { ok: false, busy: true, skipped: false, reason: '', error: '' };
  let succeeded = false;
  let skipped = false;
  let skipReason = '';
  let errorMessage = '';
  await run('base-import', 'base-status', async () => {
    let payload;
    if (isAuto) {
      payload = { duong_dan: autoSource.duong_dan };
      if (baseDisplayedMtime) payload.chi_nhap_neu_moi_hon = baseDisplayedMtime;
    } else {
      const paste = byId('base-json-paste').value.trim();
      const fileInput = byId('base-file');
      const pathValue = byId('base-path').value.trim();
      const hasFile = fileInput.files.length > 0 || Boolean(pathValue);
      if (paste && hasFile) throw new Error('Chỉ chọn tệp hoặc dán chuỗi JSON.');
      payload = paste ? { noi_dung_json: paste } : await selectedFile('base');
      if (!paste && payload.tai_len && fileInput.files.length > 0 && Number.isFinite(fileInput.files[0].lastModified)) {
        payload.tai_len.last_modified_ms = fileInput.files[0].lastModified;
      }
    }
    try {
      const result = await api('base-request/nhap', payload);
      if (result.da_bo_qua) {
        skipped = true;
        skipReason = result.ly_do || '';
        if (skipReason === 'tep_khong_on_dinh') {
          return 'Tệp nguồn đang thay đổi chưa ổn định, bỏ qua nhập và giữ nguyên bản chụp cũ.';
        }
        return 'Dữ liệu hiện tại đã mới hơn tệp nguồn, bỏ qua tự nạp.';
      }
      if (!isAuto) {
        byId('base-json-paste').value = '';
        byId('base-path').value = '';
        byId('base-file').value = '';
      }
      if (config.base_request_bat) {
        baseRequestLoad = Symbol();
        displayBaseData(result);
        baseRequestState = 'verified';
      }
      succeeded = true;
      return `Đã nhập ${result.ten_tep} · ${integer.format(result.tien_do.thong_ke.tong)} đề xuất.`;
    } catch (error) {
      errorMessage = error?.message || 'Không nhập được tệp JSON.';
      throw error;
    }
  });
  return { ok: succeeded, busy: false, skipped, reason: skipReason, error: errorMessage };
}

function downloadApiFile(result) {
  const bytes = Uint8Array.from(atob(result.noi_dung_base64), char => char.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: result.loai_noi_dung }));
  const link = element('a');
  link.href = url;
  link.download = result.ten_tep;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

function exportBaseRequest() {
  return run('base-export-xlsx', 'base-status', async () => {
    const result = await api('base-request/xuat', { dinh_dang: 'xlsx_tien_do' });
    downloadApiFile(result);
    return `Đã xuất ${result.ten_tep}.`;
  });
}

function ganNutBase(script) {
  for (const [id, cheDo] of [['base-bm-nhanh', 'nhanh'], ['base-bm-day-du', 'day_du'], ['base-bm-tep', 'tep']]) {
    const nut = byId(id);
    if (!nut || !script) continue;
    const ma = script.replace('const CHE_DO = "day_du"', `const CHE_DO = "${cheDo}"`);
    nut.href = 'javascript:' + encodeURIComponent(`(()=>{${ma}
})()`);
  }
}

function splitPathBreadcrumbs(pathStr) {
  if (typeof pathStr !== 'string' || !pathStr.trim()) return [];
  const raw = pathStr.trim();
  const winMatch = /^[A-Za-z]:[\\/]/.exec(raw);
  if (winMatch) {
    const anchor = raw.slice(0, 2) + '\\';
    const parts = raw.slice(3).split(/[\\/]+/).filter(Boolean);
    const out = [{ label: anchor, path: anchor }];
    let cur = anchor;
    for (const part of parts) {
      cur = cur.endsWith('\\') ? cur + part : cur + '\\' + part;
      out.push({ label: part, path: cur });
    }
    return out;
  }
  if (raw.startsWith('/')) {
    const parts = raw.slice(1).split('/').filter(Boolean);
    const out = [{ label: '/', path: '/' }];
    let cur = '/';
    for (const part of parts) {
      cur = cur === '/' ? '/' + part : cur + '/' + part;
      out.push({ label: part, path: cur });
    }
    return out;
  }
  return [{ label: raw, path: raw }];
}

function joinFolderPath(basePath, childName) {
  if (/^[A-Za-z]:/.test(basePath) || basePath.includes('\\')) {
    return basePath.endsWith('\\') ? basePath + childName : basePath + '\\' + childName;
  }
  return basePath.endsWith('/') ? basePath + childName : basePath + '/' + childName;
}

function renderFolderBrowser(data) {
  folderBrowserPath = data.duong_dan || '';
  byId('folder-selected-path').textContent = folderBrowserPath || '—';
  byId('folder-dialog-choose').disabled = !folderBrowserPath;

  const drivesWrap = byId('folder-drives');
  const drives = Array.isArray(data.o_dia) ? data.o_dia : [];
  drivesWrap.replaceChildren();
  if (drives.length > 1) {
    drivesWrap.hidden = false;
    const upperCur = folderBrowserPath.toUpperCase();
    for (const drv of drives) {
      const active = upperCur.startsWith(String(drv).toUpperCase());
      const btn = element('button', drv, 'chip' + (active ? ' active' : ''));
      btn.type = 'button';
      btn.addEventListener('click', () => loadFolderBrowser(drv));
      drivesWrap.append(btn);
    }
  } else {
    drivesWrap.hidden = true;
  }

  const crumb = byId('folder-breadcrumb');
  crumb.replaceChildren();
  const segments = splitPathBreadcrumbs(folderBrowserPath);
  segments.forEach((seg, idx) => {
    if (idx > 0) crumb.append(element('span', '›', 'folder-sep'));
    const btn = element('button', seg.label, 'folder-crumb');
    btn.type = 'button';
    if (idx === segments.length - 1) btn.setAttribute('aria-current', 'location');
    btn.addEventListener('click', () => loadFolderBrowser(seg.path));
    crumb.append(btn);
  });

  const list = byId('folder-list');
  list.replaceChildren();
  if (data.cha) {
    const liUp = element('li');
    const btnUp = element('button', '.. (Thư mục cha)', 'folder-item folder-up');
    btnUp.type = 'button';
    btnUp.addEventListener('click', () => loadFolderBrowser(data.cha));
    liUp.append(btnUp);
    list.append(liUp);
  }
  const subdirs = Array.isArray(data.thu_muc) ? data.thu_muc : [];
  for (const name of subdirs) {
    const li = element('li');
    const btn = element('button', undefined, 'folder-item');
    btn.type = 'button';
    btn.innerHTML = icon('folder');
    btn.append(element('span', name));
    btn.addEventListener('click', () => loadFolderBrowser(joinFolderPath(folderBrowserPath, name)));
    li.append(btn);
    list.append(li);
  }
  if (!subdirs.length) {
    list.append(element('li', 'Không có thư mục con.', 'folder-empty'));
  }
}

async function loadFolderBrowser(targetPath, options = {}) {
  const { fallbackToDefault = false } = options;
  const seq = ++folderBrowserSeq;
  const status = byId('folder-dialog-status');
  status.textContent = 'Đang đọc danh sách thư mục…';
  try {
    const query = targetPath ? '?duong_dan=' + encodeURIComponent(targetPath) : '';
    const result = await api('thu-muc/duyet' + query);
    if (seq !== folderBrowserSeq) return;
    status.textContent = '';
    renderFolderBrowser(result);
  } catch (error) {
    if (seq !== folderBrowserSeq) return;
    if (fallbackToDefault && targetPath) {
      try {
        const result = await api('thu-muc/duyet');
        if (seq !== folderBrowserSeq) return;
        renderFolderBrowser(result);
        status.textContent = `Đường dẫn đang nhập chưa mở được (${error.message}). Đang hiển thị thư mục mặc định.`;
        return;
      } catch (fallbackErr) {
        if (seq !== folderBrowserSeq) return;
        status.textContent = 'Lỗi · ' + fallbackErr.message;
        return;
      }
    }
    status.textContent = 'Lỗi · ' + error.message;
  }
}

function openFolderBrowser(targetInputId) {
  if (!live) {
    showToast('Mở ứng dụng qua máy chủ để duyệt chọn thư mục.');
    return;
  }
  folderBrowserTargetInput = byId(targetInputId);
  folderBrowserPath = '';
  byId('folder-selected-path').textContent = '—';
  byId('folder-dialog-choose').disabled = true;
  byId('folder-drives').replaceChildren();
  byId('folder-drives').hidden = true;
  byId('folder-breadcrumb').replaceChildren();
  byId('folder-list').replaceChildren();
  byId('folder-dialog-status').textContent = '';
  byId('folder-dialog').showModal();
  const initial = folderBrowserTargetInput?.value?.trim() || '';
  loadFolderBrowser(initial, { fallbackToDefault: Boolean(initial) });
}

// Vỏ app: bốn mục ngang hàng và trang Cấu hình.
const trang = [
  ['base-request', 'Base Request', 'clipboard', 'Tổng hợp tiến độ duyệt và thời gian xử lý của tất cả đề xuất.', renderBaseRequest],
  ['lap-bao-cao', 'Lập báo cáo', 'draft', 'Lập báo cáo theo mẫu, báo cáo ngày, báo cáo tháng.', () => ''],
  ['soat-hop-dong', 'Soát hợp đồng', 'scan', 'Soát điều khoản, đơn giá hợp đồng và phụ lục.',
    () => '<section class="panel card quiet-panel"><h2>Sắp có</h2><p class="evidence">Module Soát hợp đồng sẽ được bổ sung sau.</p></section>'],
  ['gia-vat-tu', 'Dữ liệu giá vật tư', 'wallet', 'Dữ liệu giá vật tư dùng chung.',
    () => '<section class="panel card quiet-panel"><h2>Sắp có</h2><p class="evidence">Kho giá vật tư dùng chung phục vụ lập tờ trình, khảo sát giá (đầu việc 3).</p></section>']
];
const defaultHash = '#base-request';
const configHash = '#cau-hinh';
const byId = id => document.getElementById(id);
const content = byId('content');
const nav = byId('tabs');
const back = byId('back');
const pageTitle = byId('page-title');
const settingsLink = byId('settings-link');
const routes = new Map(trang.map(([id, title, , description]) => [`#${id}`, { id, title, description }]));
routes.set(configHash, { id: 'cau-hinh', title: 'Cấu hình', description: 'Cấu hình AI dùng cho việc lập báo cáo.' });

nav.innerHTML = trang.map(([id, title, symbol]) =>
  `<button type="button" role="tab" id="tab-${id}" aria-controls="view-${id}" aria-selected="false" data-route="#${id}">${icon(symbol)}<span>${title}</span></button>`).join('');
content.innerHTML = trang.map(([id, , , , render]) =>
  `<div class="content" role="tabpanel" id="view-${id}" aria-labelledby="tab-${id}" hidden>${render()}</div>`).join('')
  + `<section class="content" id="view-cau-hinh" aria-labelledby="page-title" hidden>${statusLine('config-status')}
    <section aria-labelledby="nhan-cau-hinh-ai">
      <h2 id="nhan-cau-hinh-ai" class="section-title">AI Agent</h2>
      <p class="evidence">Máy không cài Claude Code, Codex hay agy vẫn dùng AI được: trong Lập báo cáo bấm "Hỏi AI qua web".</p>
      <p id="trang-thai-cau-hinh-ai" class="evidence" role="status">Mở ứng dụng qua máy chủ để cấu hình agent.</p>
      <div id="the-ai" class="grid"></div>
      <details class="panel card" id="cau-hinh-mang-ai" hidden>
        <summary>Địa chỉ kiểm tra kết nối</summary>
        <form id="form-mang-ai" class="controls">
          <label class="input-label">Máy chủ <input class="input" name="may_chu" required maxlength="253"></label>
          <label class="input-label">Cổng TCP <input class="input" name="cong" required type="number" min="1" max="65535"></label>
          <button type="submit" class="btn ghost compact">Lưu địa chỉ</button>
          <p class="evidence" id="trang-thai-cau-hinh-mang-ai" role="status"></p>
        </form>
      </details>
    </section></section>`;

const root = document.documentElement;
const themeControls = document.querySelectorAll('[data-theme-choice]');
const systemTheme = matchMedia('(prefers-color-scheme: dark)');
const themeKey = 'bo-noi-nghiep-theme';
let theme = 'dark';
try {
  const saved = localStorage.getItem(themeKey);
  if (['light', 'dark', 'system'].includes(saved)) theme = saved;
} catch {
  // Trình duyệt có thể chặn lưu.
}
applyResolvedTheme();
updateThemeControls();
systemTheme.addEventListener('change', () => { if (theme === 'system') { applyResolvedTheme(); guiKhung(); } });
themeControls.forEach(control => control.addEventListener('click', () => setTheme(control.dataset.themeChoice)));

const historyKey = 'boNoiNghiepDepth';
let currentRoute;
let historyDepth = 0;
let sessionToken = '';
if (location.protocol === 'http:') {
  const storageKey = 'boNoiNghiepSession';
  const bootstrap = /^#phien=([A-Za-z0-9_-]{43})$/.exec(location.hash);
  if (bootstrap) {
    sessionToken = bootstrap[1];
    history.replaceState(history.state, '', defaultHash);
  }
  try {
    if (bootstrap) sessionStorage.setItem(storageKey, sessionToken);
    else sessionToken = sessionStorage.getItem(storageKey) ?? '';
  } catch {
    // Vẫn dùng được mã phiên trong bộ nhớ.
  }
}

let khungBaoCao = null;
let moduleBaoCao = null;

function guiKhung() {
  khungBaoCao?.contentWindow?.postMessage({ loai: 'autoixd-module', theme: root.dataset.theme, token: sessionToken }, location.origin);
}

function moBaoCao() {
  if (khungBaoCao || !moduleBaoCao) return;
  khungBaoCao = document.createElement('iframe');
  khungBaoCao.className = 'module-frame panel';
  khungBaoCao.title = moduleBaoCao.ten;
  khungBaoCao.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms allow-downloads allow-popups');
  khungBaoCao.addEventListener('load', guiKhung);
  khungBaoCao.src = moduleBaoCao.web + '?theme=' + encodeURIComponent(root.dataset.theme);
  byId('view-lap-bao-cao').append(khungBaoCao);
}

function readRoute() {
  const hash = routes.has(location.hash) ? location.hash : defaultHash;
  const depth = history.state?.[historyKey];
  historyDepth = depth ?? (currentRoute ? historyDepth + 1 : 0);
  if (hash !== location.hash || depth === undefined) {
    history.replaceState({ ...history.state, [historyKey]: historyDepth }, '', hash);
  }
  back.disabled = historyDepth === 0 && hash === defaultHash;
  const route = routes.get(hash);
  if (route === currentRoute) return;
  currentRoute = route;
  for (const panel of content.children) panel.hidden = panel.id !== `view-${route.id}`;
  nav.querySelectorAll('[role="tab"]').forEach(tab => tab.setAttribute('aria-selected', String(tab.id === `tab-${route.id}`)));
  if (hash === configHash) settingsLink.setAttribute('aria-current', 'page');
  else settingsLink.removeAttribute('aria-current');
  pageTitle.textContent = route.title;
  byId('page-description').textContent = route.description;
  if (live && route.id === 'cau-hinh') window.napCauHinhAI?.();
  if (live && route.id === 'lap-bao-cao') moBaoCao();
  if (live && route.id === 'base-request') checkBaseRequestAutoJson(false);
}

function navigate(hash) {
  if (hash === location.hash) return;
  history.pushState({ [historyKey]: historyDepth + 1 }, '', hash);
  readRoute();
}

nav.addEventListener('click', event => {
  const tab = event.target.closest('[role="tab"]');
  if (tab) navigate(tab.dataset.route);
});
settingsLink.addEventListener('click', event => { event.preventDefault(); navigate(configHash); });
window.addEventListener('popstate', readRoute);
window.addEventListener('hashchange', readRoute);
back.addEventListener('click', () => {
  if (historyDepth > 0) history.back();
  else navigate(defaultHash);
});
window.addEventListener('message', event => {
  if (event.origin !== location.origin || !khungBaoCao || event.source !== khungBaoCao.contentWindow) return;
  if (event.data?.loai === 'autoixd-mo-cau-hinh-ai') navigate(configHash);
  else if (event.data?.loai === 'autoixd-module-height') {
    const h = Number(event.data.height || 0);
    if (Number.isFinite(h) && h >= 300) khungBaoCao.style.height = Math.min(6000, Math.max(620, Math.ceil(h + 24))) + 'px';
  }
});
readRoute();

function displayConfig() {
  displayBaseToggle();
  if (live && config.base_request_bat && !baseRequestLoad) loadBaseRequest();
  if (live && config.base_request_bat && config.base_request_thu_muc_tu_dong && currentRoute?.id === 'base-request') {
    checkBaseRequestAutoJson(false);
  }
}

async function saveConfig(patch) {
  config = (await api('cau-hinh', patch)).cau_hinh;
  if (config.base_request_bat && ('du_lieu' in patch || 'base_request_mien' in patch)) {
    baseRequestLoad = null;
    baseRequestLoadPromise = null;
    baseRequestState = 'unloaded';
    displayBaseData(null);
  }
  displayConfig();
  return 'Đã lưu cấu hình.';
}

byId('base-request').addEventListener('change', event => {
  if (!live) return;
  const control = event.target;
  run(control, null, async () => {
    try {
      await saveConfig({ base_request_bat: control.checked });
    } finally {
      control.checked = Boolean(config.base_request_bat);
    }
    return config.base_request_bat ? 'Đã bật Base Request.' : 'Đã tắt Base Request.';
  });
});
for (const id of ['base-bm-nhanh', 'base-bm-day-du', 'base-bm-tep']) {
  byId(id).addEventListener('click', (e) => {
    e.preventDefault();
    showToast('Kéo nút này lên thanh dấu trang Chrome, rồi bấm nó khi đang mở trang Base Request.');
  });
}
byId('base-copy-script').addEventListener('click', async () => {
  const scriptText = baseRequestScript || '// Mở plugins/base_request/thu_thap.js để sao chép script thu thập.';
  if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    try {
      await navigator.clipboard.writeText(scriptText);
      showToast('Đã sao chép script thu thập vào bộ nhớ tạm.');
      return;
    } catch {}
  }
  const body = openDialog('Script thu thập Base Request (chỉ đọc)', 'Sao chép đoạn mã bên dưới rồi dán vào Console của trang Base Request:');
  const pre = element('pre', scriptText, 'mono');
  body.append(pre);
  dialog.showModal();
});
byId('base-import').addEventListener('click', () => importBaseRequest());
byId('base-tep-browse').addEventListener('click', () => openFolderBrowser('base-tep-dir'));
byId('base-tep-xep').addEventListener('click', () => run('base-tep-xep', 'base-tep-status', async () => {
  const dir = byId('base-tep-dir').value.trim();
  if (dir !== (config.base_request_thu_muc_tep || '')) await saveConfig({ base_request_thu_muc_tep: dir });
  const kq = await api('base-request/xep-tep', {});
  const thieu = kq.thieu.map(t => `${t.id}: ${t.ten} (${t.ly_do})`).join('; ');
  return `Có ${kq.da_xep + kq.da_co}/${kq.tong} tệp (${(kq.byte / 1048576).toFixed(1)} MB) trong ${kq.thu_muc}.`
    + (thieu ? ` Còn thiếu ${kq.thieu.length}: ${thieu}. Chờ Chrome tải xong rồi bấm lại.` : '')
    + (kq.canh_bao.length ? ` Cảnh báo khi đọc Base: ${kq.canh_bao.join(' ')}` : '');
}));
byId('base-auto-browse').addEventListener('click', () => openFolderBrowser('base-auto-dir'));
byId('folder-dialog-cancel').addEventListener('click', () => byId('folder-dialog').close());
byId('folder-dialog-choose').addEventListener('click', () => {
  if (folderBrowserPath && folderBrowserTargetInput) {
    folderBrowserTargetInput.value = folderBrowserPath;
  }
  byId('folder-dialog').close();
});
byId('base-auto-save').addEventListener('click', () => {
  if (!live) return;
  const dir = byId('base-auto-dir').value.trim();
  run('base-auto-save', 'base-status', async () => {
    const msg = await saveConfig({ base_request_thu_muc_tu_dong: dir });
    if (dir) checkBaseRequestAutoJson(false);
    return msg;
  });
});
byId('base-auto-scan').addEventListener('click', () => checkBaseRequestAutoJson(true));
byId('base-export-xlsx').addEventListener('click', exportBaseRequest);
byId('base-filters').addEventListener('submit', event => event.preventDefault());
byId('base-filters').addEventListener('input', renderBaseRows);
byId('base-filters').addEventListener('reset', () => setTimeout(renderBaseRows));
byId('base-table-scroll').addEventListener('click', event => {
  const control = event.target.closest('[data-base-sort]');
  if (!control) return;
  const key = control.dataset.baseSort;
  baseSortOrder = baseSortKey === key ? -baseSortOrder : 1;
  baseSortKey = key;
  renderBaseRows();
});
{
  const path = byId('base-path');
  const file = byId('base-file');
  path.addEventListener('input', () => { if (live && path.value.trim()) file.value = ''; });
  file.addEventListener('change', () => { if (live && file.files.length) path.value = ''; });
}

async function connect() {
  try {
    if (!sessionToken || typeof fetch !== 'function') throw new Error();
    await api('trang-thai');
  } catch {
    const status = byId('sample-mode');
    if (location.protocol === 'http:') {
      status.textContent = 'Chế độ xem mẫu · Mở địa chỉ do trình chạy cấp để kết nối máy chủ.';
    }
    status.hidden = false;
    return;
  }
  live = true;
  content.querySelectorAll('[data-live]').forEach(node => { node.hidden = false; });
  byId('base-request').disabled = false;
  byId('base-request-note').textContent = 'Tắt mặc định. Chỉ đọc tệp JSON thu thập từ trình duyệt, không đăng nhập hay lưu mật khẩu/cookie hay gửi thông tin nội bộ lên mạng.';
  if (currentRoute.id === 'cau-hinh') window.napCauHinhAI?.();
  api('modules').then(result => {
    moduleBaoCao = result.modules.find(muc => muc.id === 'lap_bao_cao' && muc.bat);
    if (currentRoute.id === 'lap-bao-cao') moBaoCao();
  }).catch(error => showToast(error.message));
  try {
    config = (await api('cau-hinh')).cau_hinh;
    displayConfig();
  } catch (error) {
    byId('config-status').textContent = 'Lỗi · ' + error.message;
  }
}

connect();
