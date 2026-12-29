'use strict';

const workspaces = [
  ['bao-cao', 'Báo cáo tổng hợp', 'overview', [
    ['tong-quan', 'Tổng quan', 'Theo dõi công việc và cảnh báo của DU-AN-MAU · Dữ liệu minh họa.', renderOverview],
    ['so-cong-truong', 'Sổ tin công trường', 'Theo dõi nhật ký thi công, nghiệm thu và vật tư của DU-AN-MAU.', renderLog],
    ['base-request', 'Base Request', 'Tổng hợp tiến độ duyệt và thời gian xử lý của tất cả đề xuất.', renderBaseRequest]
  ]],
  ['qs', 'QS', 'ruler', [
    ['dung-de', 'Dựng đề', 'Chuẩn bị bản vẽ đề bóc khối lượng và mở app dựng đề.', renderDraft]
  ]],
  ['noi-nghiep', 'Nội nghiệp', 'clipboard', [
    ['nghiem-thu', 'Nghiệm thu', 'Đối chiếu thiết kế, thi công và nghiệm thu theo từng đoạn tuyến.', renderAcceptance],
    ['kiem-tra-file', 'Kiểm tra file', 'Làm sạch tệp, dò dấu vết và kiểm công thức trước khi bàn giao.', renderFileCheck]
  ]],
  ['module', 'Module', 'settings', [
    ['module-danh-sach', 'Danh sách', 'Quản lý các module trong AutoIXD.', renderModuleCatalog]
  ]]
];

const defaultHash = '#bao-cao/tong-quan';
const configHash = '#cau-hinh';
const moduleWorkspaces = ['qs', 'noi-nghiep', 'module'];
const modulePanelId = workspace => `view-${workspace}-module-mo`;
const duongDungDe = '#qs/dung-de';
// null: chưa đọc cấu hình, chưa ẩn đường dẫn Dựng đề.
let coDungDe = null;

const root = document.documentElement;
const content = document.querySelector('#content');
const nav = document.querySelector('#tabs');
const back = document.querySelector('#back');
const dialog = document.querySelector('#dialog');
const toast = document.querySelector('#toast');
let live = false;
let config = {};
let modules = {};
let journal = [];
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
const overviewCounts = { quantity: null, acceptance: null, payment: null };
const overviewWarnings = {};
let overviewServerData = null;
let overviewRequest = 0;
const sampleRoot = 'DU-AN-MAU';
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const pill = (label, tone = '') => `<span class="pill ${tone}">${label}</span>`;
const pathLine = path => `<div class="path">${icon('folder')}<span>${path}</span></div>`;
const tile = (symbol, tone = '') => `<span class="icon-tile ${tone}">${icon(symbol)}</span>`;
const button = (label, id, classes = '', symbol = '') =>
  `<button type="button" class="btn ${classes}" id="${id}">${symbol ? icon(symbol) : ''}${label}</button>`;
const metric = (label, value, tone = '') =>
  `<div class="metric ${tone}"><span>${label}</span><strong>${value}</strong></div>`;
const liveOnly = markup => `<div data-live hidden>${markup}</div>`;
const statusLine = id => `<p class="evidence" id="${id}" role="status" data-live hidden></p>`;
const fileSource = (id, label, accept) => `<div class="controls">
  <label class="input-label grow">${label}<input class="input mono" id="${id}-path"></label>
  <label class="input-label">Hoặc tải tệp<input class="input" id="${id}-file" type="file" accept="${accept}"></label>
</div>`;

const decimal = new Intl.NumberFormat('vi-VN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const integer = new Intl.NumberFormat('vi-VN');
const fold = value => value.toLocaleLowerCase('vi').normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd');

function showToast(message) {
  clearTimeout(showToast.timer);
  toast.textContent = message;
  showToast.timer = setTimeout(() => { toast.textContent = ''; }, 3800);
}

function switchControl(id, label, checked = false, disabled = false) {
  return `<label class="switch"><input id="${id}" type="checkbox" role="switch" aria-label="${label}"
    ${checked ? 'checked' : ''} ${disabled ? 'disabled' : ''}><span class="track" aria-hidden="true"></span></label>`;
}

function setting(title, description, controls) {
  return `<section class="panel setting">
    <div><h2>${title}</h2><p>${description}</p></div>
    <div class="setting-actions">${controls}</div>
  </section>`;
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

function metricLink(label, value, hash, tone = '') {
  return `<a class="metric metric-link ${tone}" href="${hash}"><span>${label}</span><strong>${value}</strong></a>`;
}

function moduleMetricLink(label, value, id) {
  return `<a class="metric metric-link" data-metric-module="${id}" href="#module/module-danh-sach"><span>${label}</span><strong>${value}</strong></a>`;
}

function overviewRow(hash, label, status, tone = '') {
  return `<li><a href="${hash}"><span>${label}</span>${pill(status, tone)}</a></li>`;
}

function renderOverview() {
  return `<section class="panel stats" aria-label="Số liệu dự án mẫu">
      ${moduleMetricLink('Hạng mục đã bóc', '10', 'boc_kl')}
      ${metricLink('Đã nghiệm thu', '04', '#noi-nghiep/nghiem-thu')}
      ${moduleMetricLink('Kỳ thanh toán', '01', 'thanh_toan')}
      ${metricLink('Cảnh báo', '03', '#noi-nghiep/kiem-tra-file', 'warn')}
    </section>
    <section class="panel card overview-sites-wrap" id="overview-sites-section" hidden>
      <h2 class="section-title">Trạng thái công trường</h2>
      <div class="overview-sites" id="overview-sites"></div>
    </section>
    <div class="grid">
      <section class="panel card">
        <h2 class="section-title">Việc cần làm hôm nay</h2>
        <ul class="task-list">
          ${overviewRow('#noi-nghiep/nghiem-thu', 'Kiểm tra hai đoạn đắp nền K95 có chênh lệch', 'Nội nghiệp')}
          ${overviewRow('#qs/module-mo-thanh_toan', 'Đối soát lũy kế thanh toán kỳ 01', 'QS')}
          ${overviewRow('#noi-nghiep/kiem-tra-file', 'Rà soát tệp bàn giao trước khi gửi', 'Nội nghiệp')}
        </ul>
      </section>
      <section class="panel card">
        <h2 class="section-title">Điểm nghẽn cần xử lý</h2>
        <ul class="task-list">
          ${overviewRow('#noi-nghiep/nghiem-thu', 'Hai đoạn đắp nền K95 vượt ngưỡng ±3%', 'Lệch', 'warn')}
          ${overviewRow('#qs/module-mo-thanh_toan', 'Lũy kế thanh toán lệch 450 đ', 'Lỗi CSV', 'bad')}
          ${overviewRow('#noi-nghiep/kiem-tra-file', 'Hai ô công thức lỗi tham chiếu', '#REF!', 'bad')}
        </ul>
      </section>
    </div>`;
}

function renderDraft() {
  return `${setting('App dựng đề bóc khối lượng',
    'Chuẩn bị bản vẽ đề và che số liệu cần bóc.',
    button('Mở app dựng đề', 'open-draft', 'primary', 'next'))}
    <div class="grid">
      <article class="panel card">
        <div class="card-head">${tile('draft', 'violet')}<div class="card-main">
          <h2 class="section-title">Trạng thái app dựng đề</h2>
          <div class="install good" id="draft-ready">${icon('check')} <span>Sẵn sàng</span></div>
          <div id="draft-path">${pathLine(`${sampleRoot}\\cong-cu\\dung-de`)}</div>
        </div></div>
        <div class="actions"><span class="status-btn good" id="draft-status-text">Có thể mở</span>${button('Kiểm tra trạng thái', 'draft-status')}</div>
      </article>
    </div>`;
}

const acceptanceSegments = [
  ['Cọc 01–02', 'K0+000 – K0+020', 8.20, 8.22, 8.15],
  ['Cọc 02–03', 'K0+020 – K0+040', 8.60, 8.64, 8.55],
  ['Cọc 03–04', 'K0+040 – K0+060', 8.10, 7.72, 7.55],
  ['Cọc 04–05', 'K0+060 – K0+080', 7.70, 7.69, 7.65],
  ['Cọc 05–06', 'K0+080 – K0+100', 8.20, 7.90, 7.75]
];
const segmentLength = 20;
const acceptanceSampleFile = 'Dap_nen_K95.xlsx';
const excelTypes = '.xlsx,.xlsm,.xls,.xlsb,.xltx,.xltm';
const wordTypes = '.docx,.docm,.dotx,.dotm,.doc,.rtf,.odt';
const acceptanceSampleRows = acceptanceSegments.map(([stake, chainage, design, built, accepted]) => {
  const delta = (accepted / design - 1) * 100;
  return { stake, chainage, design, built, accepted, delta, differs: Math.abs(delta) > 3 };
});
const acceptanceTotal = acceptanceSegments.reduce((sum, [, , , , accepted]) => sum + accepted * segmentLength, 0);
const acceptanceColumns = ['Cọc', 'Lý trình', 'TK (m²)', 'TC (m²)', 'NT (m²)', 'KL (m³)', '% lệch', 'Kết quả'];
const acceptanceTableLabel = 'Khối lượng đắp nền K95 theo đoạn';
const acceptanceCount = (count, bad) => `${count - bad} đoạn đạt · ${bad} đoạn lệch`;

function acceptanceTable() {
  const rows = acceptanceSampleRows.map(({ stake, chainage, design, built, accepted, delta, differs }) => {
    return `<tr class="${differs ? 'row-warn' : ''}"><th scope="row">${stake}</th><td class="mono">${chainage}</td>
      ${[design, built, accepted, accepted * segmentLength].map(value => `<td class="number">${decimal.format(value)}</td>`).join('')}
      <td class="number delta">${decimal.format(delta)}%</td><td>${differs ? pill('LỆCH', 'warn') : pill('ĐẠT', 'good')}</td></tr>`;
  }).join('');
  return table(acceptanceTableLabel, acceptanceColumns, rows, { style: 'table-acceptance' });
}

function renderAcceptance() {
  const count = acceptanceSampleRows.length;
  const bad = acceptanceSampleRows.filter(row => row.differs).length;
  const total = `${decimal.format(acceptanceTotal)} m³`;
  return `<div class="acceptance-grid">
    <div class="acceptance-col">
      <section class="panel card acceptance-card">
        <h2 class="section-title">1. Hạng mục và mẫu</h2>
        <select class="input" id="acceptance-kind" aria-label="Hạng mục">
          <option value="k95">Đắp nền K95</option>
          <option value="coc">Cọc khoan nhồi</option>
        </select>
        <div class="pile-controls" id="pile-templates" hidden>
          <select class="input" id="pile-template" aria-label="Mẫu biên bản"><option value="">Chưa có mẫu đã lưu</option></select>
          <input type="file" id="pile-template-file" accept="${wordTypes},${excelTypes}" hidden>
          ${button('+ Tải mẫu mới (Word / Excel)', 'pile-template-pick', 'ghost compact')}
          <p class="evidence" id="pile-template-count" role="status" hidden></p>
          <p class="evidence pile-message" id="pile-template-status" role="status"></p>
        </div>
      </section>
      <section class="panel card acceptance-card" id="acceptance-k95-source">
        <div class="section-head"><h2 class="section-title">1. Tệp Excel nghiệm thu</h2></div>
        <input class="input mono" id="acceptance-path" aria-label="Đường dẫn tệp Excel nghiệm thu" value="${sampleRoot}\\nghiem-thu\\${acceptanceSampleFile}" readonly>
        <input id="acceptance-file" type="file" accept="${excelTypes}" hidden>
        ${button('Chọn tệp', 'pick-acceptance', 'ghost compact')}
        ${button('Đọc khối lượng', 'read-acceptance', 'primary')}
        ${statusLine('acceptance-status')}
      </section>
      <section class="panel card acceptance-card" id="acceptance-k95-result">
        <h2 class="section-title">2. Kết quả</h2>
        <div class="tonal-summary"><span>Tổng khối lượng nghiệm thu</span><strong id="acceptance-total">${total}</strong></div>
        <p class="evidence" id="acceptance-count">${acceptanceCount(count, bad)}</p>
        <span class="pill warn" id="acceptance-total-warning" role="alert" hidden></span>
        <p class="evidence" id="acceptance-note">Mỗi đoạn dài ${segmentLength} m. % lệch so với diện tích thiết kế · Ngưỡng minh họa ±3%.</p>
      </section>
      <section class="panel card acceptance-card" id="pile-source" hidden>
        <h2 class="section-title">2. Số liệu</h2>
        <input class="input mono" id="pile-source-path" aria-label="Đường dẫn tệp số liệu" placeholder="Đường dẫn tệp Excel">
        <input type="file" id="pile-source-file" accept="${excelTypes}" hidden>
        ${button('Chọn tệp', 'pile-source-pick', 'ghost compact')}
        ${button('Đọc khối lượng', 'pile-source-read', 'primary')}
        <p class="evidence pile-message" id="pile-source-status" role="status"></p>
      </section>
      <button type="button" class="btn ghost pile-info-button" id="pile-info-open" disabled hidden>Thông tin chung: Chưa nhập · Sửa</button>
    </div>
    <section class="panel card acceptance-card" id="acceptance-k95-table">
      <div class="section-head">
        <div class="acceptance-table-head">
          <h2 class="section-title">Đối chiếu khối lượng đắp nền K95</h2>
          <p class="evidence" id="acceptance-meta">${acceptanceSampleFile} · ${count} đoạn</p>
        </div>
        <span class="pill warn" id="acceptance-badge"${bad ? '' : ' hidden'}>${bad} đoạn lệch</span>
      </div>
      <div id="acceptance-sample">${acceptanceTable()}</div>
      ${liveOnly(table(acceptanceTableLabel, acceptanceColumns, '', { style: 'table-acceptance', id: 'acceptance-rows' }))}
      <div class="acceptance-footer">
        <span class="evidence">Tổng khối lượng nghiệm thu</span><strong class="mono" id="acceptance-footer">${total}</strong>
      </div>
    </section>
    <section class="panel card acceptance-card" id="pile-results" hidden>
      <div class="section-head">
        <h2 class="section-title">Cấu kiện sẽ xuất biên bản</h2>
        <span class="pill warn" id="pile-warning" role="status" hidden></span>
      </div>
      <div class="table-scroll" role="region" aria-label="Cấu kiện sẽ xuất biên bản" tabindex="0">
        <table class="table-acceptance" aria-label="Cấu kiện sẽ xuất biên bản">
          <thead><tr id="pile-head"></tr></thead>
          <tbody id="pile-rows"><tr><td class="empty">Đọc tệp số liệu để xem cấu kiện.</td></tr></tbody>
        </table>
      </div>
      <div class="acceptance-footer">
        <span class="evidence">Mỗi cọc một file, không ghi đè file cũ.</span>
        <button type="button" class="btn primary" id="pile-export" disabled>Xuất 0 bộ biên bản</button>
      </div>
      <p class="evidence pile-message" id="pile-export-status" role="status"></p>
    </section>
    <dialog class="dialog panel" id="pile-info-dialog" aria-labelledby="pile-info-title">
      <h2 id="pile-info-title">Thông tin chung</h2>
      <p id="pile-info-scope"></p>
      <form id="pile-info-form">
        <div class="file-fields">
          <label>Dự án<input name="du_an" autofocus></label>
          <label>Gói thầu<input name="goi_thau"></label>
          <label>Nhà thầu<input name="nha_thau"></label>
          <label>Tư vấn giám sát<input name="tu_van_giam_sat"></label>
          <label>Người ký<input name="nguoi_ky"></label>
        </div>
        <p class="pile-message" id="pile-info-status" role="status"></p>
        <div class="actions">
          <button type="button" class="btn ghost" id="pile-info-cancel">Hủy</button>
          <button type="submit" class="btn primary" id="pile-info-save">Lưu thông tin</button>
        </div>
      </form>
    </dialog>
  </div>`;
}

const officeRows = [
  ['Tác giả', 'TAI-KHOAN-MAU', 'Tìm thấy', 'warn'],
  ['Người sửa cuối', 'TAI-KHOAN-MAU-02', 'Tìm thấy', 'warn'],
  ['Comment', '2 nhận xét', 'Tìm thấy', 'warn'],
  ['Liên kết ngoài', '0 liên kết', 'Sạch', 'good'],
  ['Hàng/cột ẩn', '0 hàng · 0 cột', 'Sạch', 'good']
];
const traces = [
  ['DU-AN-MAU-CU', 'Tổng hợp · B4'],
  ['DU-AN-MAU-CU', 'Bìa · A8'],
  ['GOI-MAU-CU', 'Chi tiết · G12']
];
const formulaErrors = [
  ['Tổng hợp', 'G18', 'Tham chiếu đến trang tính đã bỏ'],
  ['Khối lượng', 'J27', 'Tham chiếu đến dòng đã bỏ']
];

function traceRows(query) {
  const terms = query.split(/[,;\n]/).map(term => fold(term.trim())).filter(Boolean);
  return traces.filter(([name]) => terms.some(term => fold(name).includes(term)))
    .map(([name, location]) => `<tr><td class="mono">${name}</td><td>${location}</td></tr>`).join('')
    || '<tr><td class="empty" colspan="2">Không có dấu vết khớp.</td></tr>';
}

function renderFileCheck() {
  const traceQuery = 'DU-AN-MAU-CU, GOI-MAU-CU';
  return `${liveOnly(`<section class="panel card">${fileSource('office', 'Tệp cần kiểm', '.xlsx,.xlsm,.docx,.csv,.json')}</section>`)}
  <div class="grid file-tools">
    <section class="panel card">
      <div class="card-head">${tile('scan', 'orange')}<div class="card-main">
        <h2 class="section-title">Làm sạch tệp Office</h2><div id="office-sample-path">${pathLine('Ho_so_ban_giao_mau.xlsx')}</div></div></div>
      <ul class="result-list" id="office-results">${officeRows.map(([label, detail, status, tone]) =>
        `<li><span>${label}<small class="file-detail mono">${detail}</small></span>${pill(status, tone)}</li>`).join('')}</ul>
      <div class="actions">${button('Chỉ báo cáo', 'office-report', 'ghost')}${button('Ghi bản sạch', 'office-clean', '', 'check')}</div>
      ${statusLine('office-status')}
    </section>
    <section class="panel card">
      <div class="card-head">${tile('search', 'violet')}<h2 class="section-title">Dò dấu vết dự án khác</h2></div>
      <div class="controls">
        <label class="input-label grow">Dấu cần dò (cách nhau bằng dấu phẩy)
          <input class="input mono" id="trace-query" value="${traceQuery}"></label>
        ${button('Dò dấu vết', 'find-traces', 'ghost', 'search')}
      </div>
      ${table('Vị trí khớp', ['Dấu khớp', 'Vị trí'], traceRows(traceQuery), { style: 'table-compact', id: 'trace-rows' })}
      ${statusLine('trace-status')}
    </section>
    <section class="panel card">
      <div class="card-head">${tile('sheet', 'green')}<div class="card-main">
        <h2 class="section-title">Tính &amp; kiểm công thức</h2>
        <p class="evidence" id="formula-summary"><strong class="mono">128</strong> ô công thức · <strong class="mono">${formulaErrors.length}</strong> ô lỗi</p>
      </div></div>
      ${table('Ô công thức bị lỗi', ['Trang tính', 'Ô', 'Lỗi', 'Chi tiết'],
        formulaErrors.map(([sheet, cell, note]) => `<tr><td>${sheet}</td><td class="mono">${cell}</td><td>${pill('#REF!', 'bad')}</td><td>${note}</td></tr>`).join(''),
        { style: 'table-compact', id: 'formula-rows' })}
      ${liveOnly(button('Kiểm công thức', 'check-formula', 'ghost', 'sheet'))}
      ${statusLine('formula-status')}
    </section>
  </div>`;
}

const localDate = date => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
const today = new Date();
const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
const logGroups = { concrete: ['Đổ BT', ''], accept: ['Nghiệm thu', 'good'], material: ['Vật tư', 'warn'] };
const liveLogGroups = { ...logGroups, safety: ['An toàn', 'warn'], other: ['Khác', ''] };
const SITE_ID_UNASSIGNED = 'chua_phan';
const SITE_COLORS = ['a', 'b', 'c', 'd', 'e', 'f'];
const SITE_FILTER_KEY = 'bo-noi-nghiep-ct-loc';

function siteColorClass(siteId, sites) {
  if (!siteId || siteId === SITE_ID_UNASSIGNED) return 'site-c-none';
  const list = Array.isArray(sites) ? sites : [];
  const idx = list.findIndex(item => item && item.id === siteId);
  if (idx < 0) return 'site-c-none';
  return 'site-c-' + SITE_COLORS[idx % SITE_COLORS.length];
}

function filterValidSiteIds(savedIds, validIds) {
  if (!Array.isArray(savedIds)) return [];
  const allowed = new Set(Array.isArray(validIds) ? validIds : []);
  const seen = new Set();
  const out = [];
  for (const id of savedIds) {
    if (typeof id === 'string' && allowed.has(id) && !seen.has(id)) {
      seen.add(id);
      out.push(id);
    }
  }
  return out;
}

function summarizeSiteSelection(selectedIds, sites) {
  const list = Array.isArray(sites) ? sites : [];
  const chosen = Array.isArray(selectedIds) ? selectedIds : [];
  if (!chosen.length) return 'Chưa chọn công trường';
  if (list.length > 0 && chosen.length >= list.length) return 'Tất cả công trường';
  if (chosen.length === 1) {
    const found = list.find(item => item && item.id === chosen[0]);
    return found ? found.ten : '1 công trường';
  }
  return `${chosen.length} công trường`;
}

function shouldShowSiteBadges(selectedIds, sites) {
  const list = Array.isArray(sites) ? sites : [];
  const chosen = Array.isArray(selectedIds) ? selectedIds : [];
  return list.length > 0 && chosen.length >= 2;
}

const sampleSites = [
  { id: 'ct_a', ten: 'Công trường A', bat: true },
  { id: 'ct_b', ten: 'Công trường B', bat: true },
  { id: 'ct_c', ten: 'Công trường C', bat: true }
];
const siteEvents = [
  [localDate(today), '15:10', 'Zalo', 'Ghi nhận hoàn thành đổ bê tông lót rãnh tại K0+040.', 'concrete', 'ct_a'],
  [localDate(today), '13:30', 'Tay', 'Đối chiếu cao độ nền đoạn K0+040 – K0+060.', 'accept', 'ct_b'],
  [localDate(today), '10:20', 'Zalo', 'Nhận 12 m³ đá dăm tại bãi tập kết mẫu.', 'material', 'ct_a'],
  [localDate(today), '08:00', 'Tay', 'Kiểm tra ván khuôn trước khi đổ bê tông lót.', 'concrete', 'ct_b'],
  [localDate(yesterday), '16:00', 'Tay', 'Kiểm đếm vật tư trước ca thi công.', 'material', 'ct_c']
];

function renderLog() {
  return `<section class="panel card">
    <div class="log-top">
      <div class="log-head">
        <h2 class="section-title">Sổ tin công trường</h2>
        <span class="log-subtitle" id="log-site-subtitle" role="status"></span>
      </div>
      <span class="badge-source"><span class="pill good">CHỈ ĐỌC</span> Nguồn: Zalo Sync</span>
    </div>
    <p class="evidence log-source-note" id="log-source" role="status"></p>
    <div class="controls">
      <label class="input-label">Ngày<input class="input mono" id="log-date" type="date" value="${localDate(today)}"></label>
      <div class="site-dd" id="log-site-wrap">
        <span class="site-dd-label" id="log-site-label">Công trường</span>
        <button type="button" class="site-dd-btn" id="log-site-btn"
          aria-haspopup="true" aria-expanded="false" aria-labelledby="log-site-label log-site-summary">
          <span id="log-site-summary">Tất cả công trường</span>
          <span aria-hidden="true">▾</span>
        </button>
        <div class="site-dd-menu" id="log-site-menu" role="group" aria-label="Chọn công trường" hidden></div>
      </div>
      ${button('Làm mới', 'refresh-journal', 'ghost', 'scan')}
    </div>
    <section class="stats log-stats" id="log-kpis" aria-label="KPI Sổ tin công trường">
      <button type="button" class="metric clickable" id="log-kpi-total">
        <span>Mục nhật ký hôm nay</span>
        <strong id="log-kpi-total-val">0</strong>
        <span class="metric-sub" id="log-kpi-total-sub">0 Zalo · 0 ghi tay</span>
      </button>
      <button type="button" class="metric clickable" id="log-kpi-safety">
        <span>An toàn / Cảnh báo</span>
        <strong id="log-kpi-safety-val">0</strong>
        <span class="metric-sub" id="log-kpi-safety-sub">Bấm để lọc ngay</span>
      </button>
      <button type="button" class="metric clickable" id="log-kpi-sites">
        <span>Công trường hoạt động</span>
        <strong id="log-kpi-sites-val">0/0</strong>
        <span class="minibar" aria-hidden="true"><span id="log-kpi-sites-bar"></span></span>
      </button>
      <button type="button" class="metric clickable" id="log-kpi-unassigned">
        <span>Chưa phân công trường</span>
        <strong id="log-kpi-unassigned-val">0</strong>
        <span class="metric-sub" id="log-kpi-unassigned-sub">Chưa có mục nào</span>
      </button>
    </section>
    <div class="chip-row" id="log-group-chips" role="group" aria-label="Lọc theo nhóm việc"></div>
    <div class="tabs subtabs log-subtabs" id="log-view-tabs" role="tablist" aria-label="Chế độ xem Sổ tin công trường">
      <button type="button" role="tab" id="log-tab-timeline" data-log-view="timeline" aria-selected="false">Dòng thời gian</button>
      <button type="button" role="tab" id="log-tab-sites" data-log-view="sites" aria-selected="false">Theo công trường</button>
      <button type="button" role="tab" id="log-tab-summary" data-log-view="summary" aria-selected="true">Bảng tổng hợp</button>
    </div>
    <div class="log-view-panel" id="log-panel-timeline" hidden>
      <ol class="timeline" id="timeline"></ol>
    </div>
    <div class="log-view-panel" id="log-panel-sites" hidden>
      <div class="site-cards" id="log-site-cards"></div>
    </div>
    <div class="log-view-panel" id="log-panel-summary">
      <div class="log-top log-summary-head">
        <span class="evidence" id="log-summary-caption">Bảng tổng hợp Công trường × Nhóm việc</span>
        <div class="log-export-actions">
          <button type="button" class="btn ghost compact" id="log-export-xlsx">${icon('sheet')}Xuất Excel</button>
          <button type="button" class="btn ghost compact" id="log-export-pdf">${icon('clipboard')}In / Lưu PDF</button>
        </div>
      </div>
      <div class="table-scroll" tabindex="0" role="region" aria-label="Bảng tổng hợp Công trường theo nhóm việc">
        <table class="sum-table" id="log-summary-table" aria-label="Bảng tổng hợp Công trường theo nhóm việc">
          <thead><tr><th>Công trường</th>${Object.values(liveLogGroups).map(([label]) => `<th>${label}</th>`).join('')}<th>Tổng</th></tr></thead>
          <tbody id="log-summary-body"></tbody>
          <tfoot id="log-summary-foot"></tfoot>
        </table>
      </div>
    </div>
  </section>`;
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

const folders = [
  ['Dữ liệu', `${sampleRoot}\\du-lieu`],
  ['Tra cứu', `${sampleRoot}\\tra-cuu`],
  ['CAD', `${sampleRoot}\\CAD`],
  ['App dựng đề', ''],
  ['Nhật ký Zalo công trường', '']
];
const folderKeys = ['du_lieu', 'tra_cuu', 'cad', 'dung_de', 'nhat_ky_zalo'];

function renderConfig() {
  return `${statusLine('config-status')}
    ${liveOnly(setting('Tự tìm đường dẫn', '<span id="auto-find-note" role="status">Dò thư mục công cụ trên máy này.</span>', button('Tự tìm', 'auto-find', 'primary')))}
    <div class="grid">${folders.map(([label, path], index) => `<section class="panel card folder-card" ${index >= 3 ? 'data-live hidden' : ''}>
      <div class="card-head">${tile('folder')}<div class="card-main"><h2 class="section-title">${label}</h2>${pathLine(path)}</div></div>
      <div class="folder-suggest" data-suggest="${index}" hidden></div>
      <div class="actions"><button type="button" class="btn ghost" data-folder="${index}">${icon('folder')}Nhập đường dẫn</button></div>
    </section>`).join('')}</div>
    ${liveOnly(`<section class="panel card folder-card">
      <div class="card-head">${tile('folder')}<div class="card-main"><h2 class="section-title">Thư mục module thêm</h2>
        <p class="evidence">Mỗi thư mục chứa một module.json. Có hiệu lực sau khi khởi động lại AutoIXD.</p></div></div>
      <div id="module-dirs"></div>
      <p class="evidence" id="module-dirs-status" role="status"></p>
      <div class="actions"><button type="button" class="btn ghost" id="module-dir-add">${icon('folder')}Nhập đường dẫn</button></div>
    </section>`)}
    <section aria-labelledby="nhan-cau-hinh-ai">
      <h2 id="nhan-cau-hinh-ai" class="section-title">AI Agent</h2>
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
    </section>`;
}

function renderModuleCatalog() {
  return `<div class="controls">
      <label class="input-label">Nhóm
        <select class="input" id="module-nhom">
          <option value="">Tất cả</option><option>QS</option><option>KCS</option>
          <option>Nội nghiệp</option><option>Khác</option>
        </select>
      </label>
    </div>
    <p id="module-status" class="evidence" role="status">Mở ứng dụng qua máy chủ để quản lý module.</p>
    <div id="module-cards" class="grid"></div>`;
}

const byId = id => document.getElementById(id);
const pageTitle = byId('page-title');
const settingsLink = byId('settings-link');
const routes = new Map([
  [configHash, { id: 'cau-hinh', title: 'Cấu hình', description: 'Chọn thư mục làm việc và xem trước tùy chọn cài đặt.' }]
]);
const tabButton = (id, panel, hash, label) =>
  `<button type="button" role="tab" id="${id}" aria-controls="${panel}" aria-selected="false" tabindex="-1" data-route="${hash}">${label}</button>`;

nav.innerHTML = workspaces.map(([workspace, title, symbol, views]) =>
  tabButton(`tab-${workspace}`, `workspace-${workspace}`, `#${workspace}/${workspace === 'qs' ? 'trong' : views[0][0]}`, `${icon(symbol)}<span>${title}</span>`)).join('');

content.innerHTML = workspaces.map(([workspace, title, , views]) => {
  const buttons = views.map(([id, label]) =>
    tabButton(`tab-${id}`, `view-${id}`, `#${workspace}/${id}`, label)).join('');
  const panels = views.map(([id, title, description, render]) => {
    routes.set(`#${workspace}/${id}`, { workspace, id, title, description });
    return `<div class="content" role="tabpanel" id="view-${id}" aria-labelledby="tab-${id}" tabindex="0" hidden>${render()}</div>`;
  }).join('');
  if (moduleWorkspaces.includes(workspace)) {
    routes.set(`#${workspace}/trong`, { workspace, id: 'trong', title, description: '', panel: modulePanelId(workspace) });
  }
  return `<section class="workspace" role="tabpanel" id="workspace-${workspace}" aria-labelledby="tab-${workspace}" hidden>
    <div class="subtabs" role="tablist" aria-label="Các mục của ${title}">${buttons}</div>
    ${panels}
    ${moduleWorkspaces.includes(workspace) ? `<div class="tabs subtabs log-subtabs module-subtabs" role="tablist" id="thanh-tab-con-${workspace}" hidden></div>` : ''}
    ${moduleWorkspaces.includes(workspace) ? `<div class="content" role="tabpanel" id="${modulePanelId(workspace)}" hidden></div>` : ''}
  </section>`;
}).join('') + `<section class="content" id="view-cau-hinh" aria-labelledby="page-title" hidden>${renderConfig()}</section>`;

byId('tab-dung-de').hidden = true;

const themeControls = document.querySelectorAll('[data-theme-choice]');
const systemTheme = matchMedia('(prefers-color-scheme: dark)');
const themeKey = 'bo-noi-nghiep-theme';
let theme = 'dark';

try {
  const saved = localStorage.getItem(themeKey);
  if (['light', 'dark', 'system'].includes(saved)) theme = saved;
} catch {
  // The browser may block storage for local files in some profiles.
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

applyResolvedTheme();
updateThemeControls();
systemTheme.addEventListener('change', () => {
  if (theme === 'system') applyResolvedTheme();
});
themeControls.forEach(control => control.addEventListener('click', () => setTheme(control.dataset.themeChoice)));

const workspacePanels = [...content.querySelectorAll('.workspace')];
const viewPanels = [...content.querySelectorAll('.content')];
const tabLists = [nav, ...content.querySelectorAll('.workspace > .subtabs')];
const moduleMenus = new Map(moduleWorkspaces.map(workspace =>
  [workspace, byId(`workspace-${workspace}`).querySelector('.subtabs')]));
const catalogCards = byId('module-cards');
const catalogStatus = byId('module-status');
const catalogGroup = byId('module-nhom');
const moduleHashes = new Map();
const tabCon = new Map();  // id module cha -> [cha, ...module con]
let catalog = [];
let savingModule = false;
let yeuCauMo = '';
const appDangCho = new Set();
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
    // Vẫn dùng được mã phiên trong bộ nhớ nếu trình duyệt chặn lưu.
  }
}

let waitingForCatalog = !!sessionToken && typeof fetch === 'function';

function readRoute() {
  const focused = document.activeElement;
  const requested = location.hash;
  const trangDau = workspace => byId(`tab-${workspace}`).dataset.route;
  let { hash, entryHash } = resolveModuleRoute(requested, routes, moduleHashes,
    trangDau, defaultHash, waitingForCatalog);
  // Mục Dựng đề đang ẩn, hoặc trang rỗng cũ trong lịch sử, thì về mục QS đầu tiên.
  if (hash === duongDungDe && coDungDe === false || hash === '#qs/trong' && !waitingForCatalog) {
    hash = entryHash = trangDau('qs');
  }
  const entryDepth = history.state?.[historyKey];
  historyDepth = entryDepth ?? (currentRoute ? historyDepth + 1 : 0);
  if (entryHash !== requested || entryDepth === undefined) {
    history.replaceState({ ...history.state, [historyKey]: historyDepth }, '', entryHash);
  }
  back.disabled = historyDepth === 0 && hash === defaultHash;
  const route = routes.get(hash);
  if (route === currentRoute) {
    if (focused === back && back.disabled) pageTitle.focus();
    return;
  }
  currentRoute = route;
  for (const workspace of moduleWorkspaces) {
    const thanh = byId(`thanh-tab-con-${workspace}`);
    const goc = route.workspace === workspace && route.module ? route.cha || route.module.id : '';
    const nhom = tabCon.get(goc);
    thanh.hidden = !nhom;
    // Chỉ vẽ lại khi đổi nhóm, để phím mũi tên giữ được tiêu điểm.
    if (!nhom) thanh.replaceChildren();
    else if (thanh.dataset.goc !== goc) {
      thanh.setAttribute('aria-label', `Các mục của ${nhom[0].ten}`);
      thanh.innerHTML = nhom.map((muc, i) => tabButton(`tab-${i ? '' : 'con-'}${moduleDestination(muc).id}`,
        route.panel, moduleHashes.get(muc.id), thoatHtml(muc.ten_tab_con || muc.ten))).join('');
    }
    thanh.dataset.goc = nhom ? goc : '';
  }
  if (live && hash === configHash) window.napCauHinhAI?.();
  if (live && route.id === 'base-request') checkBaseRequestAutoJson(false);

  nav.hidden = !route.workspace;
  workspacePanels.forEach(panel => { panel.hidden = panel.id !== `workspace-${route.workspace}`; });
  viewPanels.forEach(panel => { panel.hidden = panel.id !== (route.panel ?? `view-${route.id}`); });
  tabLists.forEach(list => {
    list.querySelectorAll('[role="tab"]').forEach(tab => {
      const selected = tab.id === `tab-${route.workspace}` || tab.id === `tab-${route.id}`
        || tab.id === `tab-con-${route.id}` || (!!route.cha && tab.id === `tab-module-mo-${route.cha}`);
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
    });
  });
  if (hash === configHash) settingsLink.setAttribute('aria-current', 'page');
  else settingsLink.removeAttribute('aria-current');
  pageTitle.textContent = route.title;
  describeRoute();
  if (live && route.id === 'nghiem-thu' && byId('acceptance-kind').value === 'coc') loadPileInfo();
  if (route.module) {
    const panel = byId(route.panel);
    panel.setAttribute('aria-labelledby', `tab-${route.id}`);
    moModule(panel, route.module);
  } else if (route.id === 'trong') {
    byId(route.panel).innerHTML = tabTrong(route.title);
  }
  if (focused?.closest('[hidden]') || (focused === back && back.disabled)) {
    pageTitle.focus();
  }
}

function navigate(hash) {
  if (hash === location.hash) return;
  history.pushState({ [historyKey]: historyDepth + 1 }, '', hash);
  readRoute();
}

tabLists.forEach(list => {
  list.addEventListener('click', event => {
    const tab = event.target.closest('[role="tab"]');
    if (tab && tab.getAttribute('aria-selected') === 'false') navigate(tab.dataset.route);
  });
  list.addEventListener('keydown', event => {
    const tabs = [...list.querySelectorAll('[role="tab"]:not([hidden])')];
    const index = tabs.indexOf(event.target);
    if (index < 0) return;
    let next;
    switch (event.key) {
      case 'ArrowLeft': next = (index + tabs.length - 1) % tabs.length; break;
      case 'ArrowRight': next = (index + 1) % tabs.length; break;
      case 'Home': next = 0; break;
      case 'End': next = tabs.length - 1; break;
      default: return;
    }
    event.preventDefault();
    if (tabs[next].getAttribute('aria-selected') === 'false') navigate(tabs[next].dataset.route);
    tabs[next].focus();
  });
});

document.addEventListener('click', event => {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const link = event.target.closest('a[href^="#"]');
  if (!link || !routes.has(link.hash)) return;
  event.preventDefault();
  navigate(link.hash);
});
window.addEventListener('popstate', readRoute);
window.addEventListener('hashchange', readRoute);
back.addEventListener('click', () => {
  if (historyDepth > 0) {
    history.back();
  } else {
    history.replaceState(history.state, '', defaultHash);
    readRoute();
  }
});
readRoute();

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

window.addEventListener('message', event => {
  if (event.origin !== location.origin) return;
  if (event.data?.loai === 'autoixd-mo-cau-hinh-ai') {
    if ([...document.querySelectorAll('iframe.module-frame')].some(frame =>
      frame.contentWindow === event.source)) navigate(configHash);
  } else if (event.data?.loai === 'autoixd-zalo-sync-cap-nhat') {
    if ([...document.querySelectorAll('iframe.module-frame')].some(frame =>
      frame.dataset.module === 'zalo_sync' && frame.contentWindow === event.source)) {
      if (live) {
        loadJournal();
        loadOverview().catch(() => {});
        api('cau-hinh').then(result => { config = result.cau_hinh; displayConfig(); }).catch(() => {});
      }
    }
  } else if (event.data?.loai === 'autoixd-module-height') {
    const h = Number(event.data?.height || 0);
    if (Number.isFinite(h) && h >= 300) {
      const target = [...document.querySelectorAll('iframe.module-frame')].find(f => f.contentWindow === event.source);
      if (target) target.style.height = Math.min(6000, Math.max(620, Math.ceil(h + 24))) + 'px';
    }
  }
});

function tabTrong(nhom) {
  return `<section class="panel qs-frame"><div class="qs-frame-center"><div class="qs-frame-box">
    ${tile('ruler')}
    <h4>Tab ${nhom} chưa có module nào</h4>
    <p>Hiện chưa có module nhóm ${nhom} nào được bật. Vào mục <strong>Module → Danh sách</strong> để bật module ${nhom} bạn cần dùng.</p>
    <a class="btn primary compact" href="#module/module-danh-sach">Đi tới Module → Danh sách</a>
  </div></div></section>`;
}

function nguonModule(muc, coIcon = false) {
  if (!muc.duong_dan_nguon) return '';
  return `<div class="source-row">${coIcon ? icon('folder') : ''}<span>${thoatHtml(muc.duong_dan_nguon)}</span>
    ${muc.commit ? `<span class="commit-badge">commit ${thoatHtml(muc.commit.slice(0, 7))}</span>` : ''}</div>`;
}

// Khung trong tab cho app kiểu (b) theo trạng thái máy chủ trả về.
function veAppNgoai(panel, muc, ketQua) {
  const ten = thoatHtml(muc.ten);
  const cong = thoatHtml(String(muc.cong));
  const trangThai = ketQua.trang_thai;
  const nutMo = '<button type="button" class="btn primary compact">Mở</button>';
  const chiTiet = nguonModule(muc);
  let vien = '';
  let than;
  let trai = false;
  if (trangThai === 'dang_cho') {
    than = `<span class="pill"><span class="wait-dot" aria-hidden="true"></span> Đang chờ cổng mở</span>
      <h4>Đang khởi chạy ${ten}</h4>
      <p>Hệ thống đang chờ dịch vụ cục bộ mở cổng <strong class="mono">127.0.0.1:${cong}</strong>. Vui lòng đợi trong giây lát.</p>
      ${chiTiet}`;
  } else if (trangThai === 'cong_bi_chiem') {
    vien = 'card-warn-border';
    than = `${pill('Trùng cổng', 'warn')}
      <h4>Cổng ${cong} đã có dịch vụ khác</h4>
      <p>Không thể mở <strong>${ten}</strong> vì cổng <strong class="mono">127.0.0.1:${cong}</strong> đang được tiến trình khác sử dụng. Đóng ứng dụng đang chiếm cổng rồi mở lại.</p>
      ${chiTiet}`;
  } else if (trangThai === 'thoat_som' || trangThai === 'da_thoat') {
    vien = 'card-error-border';
    trai = true;
    const som = trangThai === 'thoat_som';
    than = `<div class="section-head"><h4>${ten} đã thoát${som ? ' sớm' : ''}</h4>${pill('Mã thoát: ' + thoatHtml(String(ketQua.ma_thoat)), 'bad')}</div>
      <p>${som ? `Tiến trình dừng trước khi mở cổng <strong class="mono">${cong}</strong>.` : 'Tiến trình đã dừng.'} Kiểm tra môi trường chạy theo dòng lỗi cuối bên dưới:</p>
      <div class="stderr-line"><span class="cmd-label">Dòng lỗi cuối</span>${thoatHtml(ketQua.dong_loi_cuoi || '(không có)')}</div>
      ${chiTiet}`;
  } else if (trangThai === 'da_dung') {
    than = `<h4>${ten}</h4>${chiTiet}${nutMo}`;
  } else {
    vien = 'card-error-border';
    than = `${pill('Lỗi', 'bad')}<h4>Không mở được ${ten}</h4><p>${thoatHtml(ketQua.loi || '')}</p>${chiTiet}`;
  }
  const khung = document.createElement('section');
  khung.className = `panel qs-frame ${vien}`;
  khung.dataset.module = muc.id;
  khung.innerHTML = `<div class="qs-frame-center"><div class="qs-frame-box ${trai ? 'left' : ''}">${than}</div></div>`;
  khung.querySelector('button')?.addEventListener('click', () => chayAppNgoai(panel, muc));
  datKhung(panel, khung);
  return khung;
}

// Mỗi module đang bật giữ một khung riêng trong panel; đổi mục chỉ ẩn/hiện.
function timKhung(panel, ma) {
  return [...panel.children ?? []].find(khung => khung.dataset.module === ma);
}

function datKhung(panel, khung) {
  const cu = timKhung(panel, khung.dataset.module);
  if (!cu) {
    panel.append(khung);
    return;
  }
  // Vẽ lại trạng thái của app đang ẩn thì vẫn giữ ẩn.
  khung.hidden = cu.hidden;
  cu.replaceWith(khung);
  cu.removeAttribute('src');
}

function hienKhung(panel, ma) {
  for (const khung of panel.children ?? []) khung.hidden = khung.dataset.module !== ma;
}

function datDangCho(ma, dang) {
  if (appDangCho.has(ma) === dang) return;
  if (dang) appDangCho.add(ma);
  else appDangCho.delete(ma);
  veTheModule();
}

async function chayAppNgoai(panel, muc) {
  let khung = veAppNgoai(panel, muc, { trang_thai: 'dang_cho' });
  const conDung = () => khung.parentNode === panel;
  const cho = ms => new Promise(xong => setTimeout(xong, ms));
  const duongDan = `app-ngoai/${muc.id}`;
  datDangCho(muc.id, true);
  try {
    let ketQua = await api(duongDan + '/mo', {});
    while (conDung() && ketQua.trang_thai === 'dang_cho') {
      await cho(500);
      ketQua = await api(duongDan);
    }
    // Lượt mở mới của chính module này tự quản trạng thái trên thẻ.
    if (conDung() || !timKhung(panel, muc.id)) datDangCho(muc.id, false);
    if (!conDung()) return;
    if (ketQua.trang_thai !== 'san_sang') {
      veAppNgoai(panel, muc, ketQua);
      return;
    }
    const url = new URL(ketQua.url);
    url.searchParams.set('k', ketQua.ma_phien);
    url.searchParams.set('theme', root.dataset.theme);
    const frame = taoKhungModule(muc);
    frame.dataset.kieu = 'b';
    frame.addEventListener('load', () => guiNguCanhModule(frame, false));
    frame.src = url.href;
    khung = frame;
    datKhung(panel, khung);
    while (conDung() && ketQua.trang_thai === 'san_sang') {
      await cho(3000);
      if (conDung()) ketQua = await api(duongDan);
    }
    if (conDung()) veAppNgoai(panel, muc, ketQua);
  } catch (error) {
    datDangCho(muc.id, false);
    if (conDung()) veAppNgoai(panel, muc, { trang_thai: 'loi', loi: error.message });
  }
}

function taoKhungModule(muc) {
  const frame = document.createElement('iframe');
  frame.className = 'module-frame panel';
  frame.dataset.module = muc.id;
  frame.title = muc.ten;
  frame.setAttribute('sandbox',
    'allow-scripts allow-same-origin allow-forms allow-downloads allow-popups');
  return frame;
}

function moModule(panel, muc) {
  const previousFrame = timKhung(panel, muc.id);
  hienKhung(panel, muc.id);
  if (muc.kieu === 'b') {
    // Chỉ chạy khi người dùng bấm Mở; khôi phục đường dẫn chỉ hiện nút Mở.
    const bamMo = yeuCauMo === muc.id;
    yeuCauMo = '';
    if (bamMo && previousFrame?.dataset.kieu !== 'b') chayAppNgoai(panel, muc);
    else if (!previousFrame) veAppNgoai(panel, muc, { trang_thai: 'da_dung' });
    return;
  }
  if (previousFrame) {
    guiNguCanhModule(previousFrame, true);
    return;
  }

  // Gán trang trước khi gắn iframe để nút Quay lại theo lịch sử của app.
  const frame = taoKhungModule(muc);
  frame.addEventListener('load', () => guiNguCanhModule(frame, true));
  frame.src = muc.web + '?theme=' + encodeURIComponent(root.dataset.theme);
  datKhung(panel, frame);
}

function thoatHtml(giaTri) {
  const kyTu = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  return giaTri.replace(/[&<>"']/g, c => kyTu[c]);
}

const staticModuleCards = [
  {
    id: 'them_module',
    ten: 'Thêm module',
    nhom: 'Khác',
    mo_ta: 'Chọn thư mục code của anh. AI đọc code và đề xuất thẻ module để thêm vào AutoIXD, anh xem và duyệt rồi mới ghi.',
    tinh: true,
    themModule: true
  }
];

function renderModuleCard(muc) {
  const ten = thoatHtml(muc.ten);
  if (muc.themModule) {
    return `<article class="panel card">
      <div class="section-head"><h2 class="section-title">${ten}</h2></div>
      <p class="evidence">Module ngoài</p>
      <p>${thoatHtml(muc.mo_ta || '')}</p>
      <div class="actions">
        <button type="button" class="btn primary" data-them-module>Thêm module</button>
      </div>
    </article>`;
  }
  if (muc.tinh) {
    return `<article class="panel card">
      <div class="section-head"><h2 class="section-title">${ten}</h2>${pill('Sắp có', 'neutral')}</div>
      <p class="evidence">${thoatHtml(muc.nhom)}</p>
      <p>${thoatHtml(muc.mo_ta || '')}</p>
      <div class="actions">
        <button type="button" class="btn" disabled>Sắp có</button>
      </div>
    </article>`;
  }
  const ma = thoatHtml(muc.id);
  const dangCho = muc.bat && appDangCho.has(muc.id);
  const canKhoiDongLai = !muc.loi && muc.bat && muc.kieu !== 'b' && !!muc.can_khoi_dong_lai;
  const trangThai = muc.loi ? 'Lỗi' : dangCho ? 'Đang chờ cổng' : muc.bat ? 'Bật' : 'Tắt';
  const tone = muc.loi ? 'bad' : dangCho ? '' : muc.bat ? 'good' : 'neutral';
  const tenLoi = !muc.loi ? '' : muc.loi.startsWith('Module trùng id') ? `Lỗi trùng mã module (${ma})`
    : muc.loi.includes('hop_dong') ? 'Lỗi phiên bản hợp đồng' : 'Lỗi module';
  return `<article class="panel card ${muc.loi ? 'card-error-border' : ''}">
    <div class="section-head"><h2 class="section-title">${ten}</h2>${pill(trangThai, tone)}</div>
    <p class="evidence">${[muc.nhom, muc.phien_ban && 'Phiên bản ' + muc.phien_ban,
      muc.kieu === 'b' && 'Module ngoài kiểu (b)'].filter(Boolean).map(thoatHtml).join(' · ')}</p>
    <p>${thoatHtml(muc.mo_ta || '')}</p>
    ${nguonModule(muc, true)}
    ${muc.loi ? `<div class="notice-box bad" role="alert"><strong>${tenLoi}</strong><span>${thoatHtml(muc.loi)}</span></div>` : ''}
    ${dangCho ? `<div class="notice-box info" role="status"><strong>Đang chờ cổng <span class="mono">${thoatHtml(String(muc.cong))}</span> mở…</strong>
      <span>Tiến trình module đã được khởi chạy, sẽ tự mở khi dịch vụ sẵn sàng.</span></div>` : ''}
    ${muc.lenh && !muc.loi ? `<details class="tech-details"><summary>Lệnh chạy module kiểu (b)</summary>
      <div class="tech-details-body"><div class="cmd-box">${thoatHtml(muc.lenh.join(' '))}</div></div></details>` : ''}
    ${canKhoiDongLai ? '<p class="evidence" role="status">Mở lại AutoIXD để module này hoạt động.</p>' : ''}
    <div class="card-actions-inline">
      ${canKhoiDongLai ? ''
        : dangCho ? '<button type="button" class="btn" disabled>Đang mở…</button>'
        : muc.bat ? `<a class="btn primary" data-mo="${ma}" href="${thoatHtml(moduleDestination(muc).hash)}">Mở</a>`
        : '<button type="button" class="btn" disabled>Mở</button>'}
      ${switchControl(`module-bat-${ma}`, `Bật hoặc tắt ${ten}`, muc.bat, !!muc.loi || savingModule)}
    </div>
  </article>`;
}

function veTheModule() {
  const nhom = catalogGroup.value;
  const danhSach = [...catalog, ...staticModuleCards].filter(muc => !nhom || muc.nhom === nhom || muc.themModule);
  catalogCards.innerHTML = danhSach.map(renderModuleCard).join('');
  if (!danhSach.length && !catalogStatus.textContent) {
    catalogCards.textContent = 'Không có module trong nhóm này.';
  }
}

const NHOM_MODULE = ['QS', 'KCS', 'Nội nghiệp', 'Khác'];

function moThemModule() {
  const body = openDialog('Thêm module', 'Chọn thư mục chứa code của anh. AI đang bật (Codex hoặc Claude) sẽ đọc phần văn bản trong đó, ' +
    'che các giá trị giống mật khẩu hoặc khoá, rồi đề xuất thẻ module. Chưa có gì được ghi cho đến khi anh bấm Thêm.');
  const nhan = (chu, node) => {
    const l = element('label', chu, 'input-label');
    l.append(node);
    return l;
  };
  const thuMuc = element('input', undefined, 'input');
  thuMuc.placeholder = 'C:\\duong\\dan\\thu_muc_code';
  thuMuc.setAttribute('aria-label', 'Thư mục code');
  const ai = element('select', undefined, 'input');
  const doc = element('button', 'Đọc code và đề xuất', 'btn primary');
  doc.type = 'button';
  const trangThai = element('p', '', 'evidence');
  trangThai.setAttribute('role', 'status');
  const khungDeXuat = element('div');
  body.append(nhan('Thư mục code', thuMuc), nhan('AI trả lời', ai), doc, trangThai, khungDeXuat);

  api('ai-agent').then(kq => {
    const bat = kq.agents.filter(a => a.bat && (a.ma === 'codex' || a.ma === 'claude'));
    for (const a of bat) ai.add(new Option(a.ten + (a.model ? ' · ' + a.model : ''), a.ma));
    if (!bat.length) {
      ai.add(new Option('Chưa bật Codex hoặc Claude', ''));
      doc.disabled = true;
      trangThai.textContent = 'Hãy bật Codex hoặc Claude ở phần cài đặt AI. agy không dùng để đọc code lạ vì quyền chạy lệnh của agy rộng.';
    }
  }).catch(loi => { trangThai.textContent = loi.message; });

  doc.addEventListener('click', async () => {
    khungDeXuat.replaceChildren();
    doc.disabled = true;
    trangThai.textContent = 'Đang đọc code và hỏi AI… (tối đa khoảng 100 giây)';
    try {
      const kq = await api('them-module/de-xuat', { thu_muc: thuMuc.value.trim(), ai: ai.value || undefined });
      trangThai.textContent = `Đã đọc ${kq.so_tep_da_doc} trong ${kq.so_tep} tệp. AI trả lời: ${kq.de_xuat.ly_do || '—'}`;
      hienDeXuatThemModule(khungDeXuat, kq);
    } catch (loi) {
      trangThai.textContent = loi.message;
    } finally {
      doc.disabled = !ai.value;
    }
  });
  dialog.showModal();
  thuMuc.focus();
}

function hienDeXuatThemModule(khung, kq) {
  const dx = kq.de_xuat;
  if (!dx.phu_hop) {
    khung.append(element('p', 'Chưa thêm được: ' + dx.ly_do, 'evidence'));
    return;
  }
  const o = (loai, gia_tri, nhanChu) => {
    const input = element(loai, undefined, 'input');
    if (loai === 'select') for (const n of NHOM_MODULE) input.add(new Option(n, n));
    input.value = gia_tri;
    const l = element('label', nhanChu, 'input-label');
    l.append(input);
    khung.append(l);
    return input;
  };
  const ten = o('input', dx.ten, 'Tên module');
  const ma = o('input', dx.id, 'Mã (chữ thường, số, gạch dưới)');
  const nhom = o('select', dx.nhom, 'Gắn vào nhóm');
  const moTa = o('textarea', dx.mo_ta, 'Mô tả');
  const cong = o('input', String(dx.cong), 'Cổng ứng dụng lắng nghe trên 127.0.0.1');
  cong.type = 'number';
  khung.append(element('p', 'Lệnh sẽ chạy khi anh bấm Mở trên thẻ module:', 'evidence'));
  const lenh = element('pre', dx.lenh.join(' '));
  khung.append(lenh);
  if (dx.ghi_chu) khung.append(element('p', 'Lưu ý: ' + dx.ghi_chu, 'evidence'));
  const xacNhan = element('input');
  xacNhan.type = 'checkbox';
  const dongXacNhan = element('label', ' Tôi hiểu module này sẽ chạy code trong thư mục đã chọn trên máy của tôi bằng lệnh trên. ' +
    'Tôi tin code này.', 'input-label');
  dongXacNhan.prepend(xacNhan);
  khung.append(dongXacNhan);
  const them = element('button', 'Thêm module', 'btn primary');
  them.type = 'button';
  them.disabled = true;
  xacNhan.addEventListener('change', () => { them.disabled = !xacNhan.checked; });
  const loi = element('p', '', 'evidence');
  khung.append(them, loi);
  them.addEventListener('click', async () => {
    them.disabled = true;
    try {
      const ketQua = await api('them-module/them', {
        thu_muc: kq.thu_muc,
        de_xuat: { id: ma.value.trim(), ten: ten.value, mo_ta: moTa.value, nhom: nhom.value, lenh: dx.lenh, cong: Number(cong.value) }
      });
      dialog.close();
      await napDanhSachModule();
      veTheModule();
      showToast(ketQua.loi ? 'Đã thêm nhưng module báo lỗi: ' + ketQua.loi : `Đã thêm module ${ten.value} vào nhóm ${nhom.value}.`);
    } catch (e) {
      loi.textContent = e.message;
      them.disabled = !xacNhan.checked;
    }
  });
}

catalogCards.addEventListener('click', e => {
  if (e.target.closest('[data-them-module]')) moThemModule();
});

function chonTrangDau(workspace) {
  const tab = moduleMenus.get(workspace).querySelector?.('[role="tab"]:not([hidden])');
  const trangDau = tab?.dataset.route ?? `#${workspace}/trong`;
  if (routes.has(trangDau)) byId(`tab-${workspace}`).dataset.route = trangDau;
  if (location.hash === `#${workspace}/trong` && trangDau !== location.hash) {
    history.replaceState(history.state, '', trangDau);
  }
}

// Mục Dựng đề chỉ hiện khi đã cấu hình đường dẫn app dựng đề.
function capNhatDungDe() {
  // Máy chủ chưa trả cấu hình thì giữ nguyên, kẻo mất đường dẫn #qs/dung-de khi tải lại.
  if (live && !('dung_de' in config)) return;
  coDungDe = !!config.dung_de;
  byId('tab-dung-de').hidden = !coDungDe;
  if (!waitingForCatalog) {
    chonTrangDau('qs');
    readRoute();
  }
}

async function napDanhSachModule() {
  catalog = (await api('modules')).modules;
  waitingForCatalog = false;
  for (const hash of moduleHashes.values()) routes.delete(hash);
  moduleHashes.clear();
  for (const menu of moduleMenus.values()) {
    menu.querySelectorAll('[data-module]').forEach(nut => nut.remove());
  }
  tabCon.clear();
  for (const workspace of moduleWorkspaces) byId(`thanh-tab-con-${workspace}`).dataset.goc = '';
  // Module Python chưa được nạp thì không có đường mở (tránh khung 404).
  const dangMo = catalog.filter(muc => muc.bat && !muc.can_khoi_dong_lai);
  const chaCua = moduleParents(dangMo);
  for (const muc of dangMo) {
    const { workspace, id, hash } = moduleDestination(muc);
    const panel = modulePanelId(workspace);
    const cha = dangMo.find(m => m.id === chaCua.get(muc.id));
    // Module con dùng tiêu đề của cha và không có nút riêng ở hàng module.
    routes.set(hash, { workspace, id, title: (cha ?? muc).ten, description: (cha ?? muc).mo_ta, panel, module: muc, cha: cha?.id });
    moduleHashes.set(muc.id, hash);
    if (cha) {
      tabCon.set(cha.id, [...(tabCon.get(cha.id) ?? [cha]), muc]);
      continue;
    }
    const menu = moduleMenus.get(workspace);
    menu.insertAdjacentHTML('beforeend', tabButton(`tab-${id}`, panel, hash, thoatHtml(muc.ten)));
    menu.lastElementChild.dataset.module = muc.id;
  }
  for (const link of content.querySelectorAll('[data-metric-module]')) {
    link.href = moduleHashes.get(link.dataset.metricModule) || '#module/module-danh-sach';
  }
  for (const workspace of moduleWorkspaces) {
    // Dựng đề đứng sau các module QS.
    if (workspace === 'qs') moduleMenus.get(workspace).append?.(byId('tab-dung-de'));
    chonTrangDau(workspace);
    for (const frame of [...byId(modulePanelId(workspace)).children ?? []]) {
      if (frame.dataset.module && routes.get(moduleHashes.get(frame.dataset.module))?.workspace !== workspace) {
        frame.remove();
        frame.removeAttribute('src');
      }
    }
  }
  catalogStatus.textContent = '';
  veTheModule();
  if (live) refreshOverview();
  readRoute();
}

catalogGroup.addEventListener('change', veTheModule);
// Bấm Mở trên thẻ là lệnh chạy; bấm tab hoặc mở lại đường dẫn thì không.
catalogCards.addEventListener('click', event => {
  const ma = event.target.closest?.('a[data-mo]')?.dataset.mo;
  if (ma) yeuCauMo = ma;
});
veTheModule();
catalogCards.addEventListener('change', async event => {
  const nut = event.target;
  if (!nut.id.startsWith('module-bat-') || savingModule) return;
  const ma = nut.id.slice('module-bat-'.length);
  savingModule = true;
  catalogCards.querySelectorAll('input').forEach(input => { input.disabled = true; });
  try {
    await saveConfig({ module_bat: { [ma]: nut.checked } });
    // Trang chính phải tải lại để nhận frame-src mới của app kiểu (b).
    if (catalog.find(muc => muc.id === ma)?.kieu === 'b') location.reload();
    else await napDanhSachModule();
  } catch (error) {
    catalogStatus.textContent = error.message;
  } finally {
    savingModule = false;
    veTheModule();
    byId(nut.id)?.focus();
  }
});

function openDialog(title, message) {
  byId('dialog-title').textContent = title;
  const body = byId('dialog-body');
  body.replaceChildren();
  const paragraph = document.createElement('p');
  paragraph.textContent = message;
  body.append(paragraph);
  return body;
}

byId('draft-status').addEventListener('click', () => {
  if (live) return refreshModules();
  showToast('Trạng thái minh họa · App dựng đề sẵn sàng.');
});
byId('open-draft').addEventListener('click', () => {
  if (live) return openExternal('dung_de', 'open-draft');
  openDialog('Mở app dựng đề', 'Thao tác mở app dựng đề dùng dữ liệu minh họa.');
  dialog.showModal();
});

const acceptanceFile = byId('acceptance-file');
byId('pick-acceptance').addEventListener('click', () => acceptanceFile.click());
acceptanceFile.addEventListener('change', () => {
  const file = acceptanceFile.files[0];
  if (file && !live) byId('acceptance-path').value = file.name;
});
byId('read-acceptance').addEventListener('click', () => {
  if (live) return readAcceptance();
  showToast(`Đã hiển thị bảng K95 mẫu · ${acceptanceSegments.length} đoạn · ${decimal.format(acceptanceTotal)} m³.`);
});

byId('office-report').addEventListener('click', () => {
  if (live) return scrubOffice(false);
  showToast('Báo cáo mẫu · 3 mục tìm thấy, 2 mục sạch.');
});
byId('office-clean').addEventListener('click', () => {
  if (live) {
    byId('clean-dialog').returnValue = '';
    byId('clean-dialog').showModal();
    return;
  }
  openDialog('Ghi bản sạch', 'Mô phỏng ghi Ho_so_ban_giao_mau_sach.xlsx sau khi làm sạch thông tin và nhận xét.');
  dialog.showModal();
});
function applyTraceFilter() {
  if (live) return;
  byId('trace-rows').innerHTML = traceRows(byId('trace-query').value);
}
byId('trace-query').addEventListener('input', applyTraceFilter);
byId('find-traces').addEventListener('click', () => live ? findTraces() : applyTraceFilter());

let liveSites = [];
let liveHasUnassigned = false;
let selectedSiteIds = null;
let activeLogGroup = '';
let logViewMode = 'summary';

function isManualLogItem(item) {
  return item?.nguon === 'tay' || item?.nguon === 'Tay';
}

function normalizeLogTime(gio) {
  if (typeof gio !== 'string') return '';
  const m = /^(\d{1,2}):(\d{2})$/.exec(gio.trim());
  if (!m) return gio.trim();
  return m[1].padStart(2, '0') + ':' + m[2];
}

function calcLogKpiTotal(dayItems) {
  const list = Array.isArray(dayItems) ? dayItems : [];
  let manual = 0;
  for (const item of list) {
    if (isManualLogItem(item)) manual += 1;
  }
  const total = list.length;
  return { total, zalo: total - manual, manual };
}

function calcLogKpiSafety(dayItems) {
  const list = Array.isArray(dayItems) ? dayItems : [];
  let count = 0;
  for (const item of list) {
    if (item && item.nhom === 'safety') count += 1;
  }
  return { count };
}

function calcLogKpiActiveSites(dayItems, sites) {
  const list = Array.isArray(dayItems) ? dayItems : [];
  const enabled = (Array.isArray(sites) ? sites : [])
    .filter(s => s && s.id && s.id !== SITE_ID_UNASSIGNED && s.bat !== false);
  const enabledIds = new Set(enabled.map(s => s.id));
  const activeIds = new Set();
  for (const item of list) {
    if (item && item.cong_truong && enabledIds.has(item.cong_truong)) {
      activeIds.add(item.cong_truong);
    }
  }
  const active = activeIds.size;
  const total = enabled.length;
  const percent = total > 0 ? Math.round((active / total) * 100) : 0;
  return { active, total, percent };
}

function calcLogKpiUnassigned(dayItems) {
  const list = Array.isArray(dayItems) ? dayItems : [];
  let count = 0;
  let latestTime = '';
  for (const item of list) {
    if (!item) continue;
    const sid = item.cong_truong || SITE_ID_UNASSIGNED;
    if (sid !== SITE_ID_UNASSIGNED) continue;
    count += 1;
    const t = normalizeLogTime(item.gio);
    if (t && (!latestTime || t > latestTime)) latestTime = t;
  }
  return { count, latestTime };
}

function selectLogSummaryRows(items, sites) {
  const list = Array.isArray(items) ? items : [];
  const rows = [];
  const regularIds = new Set();
  for (const site of (Array.isArray(sites) ? sites : [])) {
    if (!site || !site.id || site.id === SITE_ID_UNASSIGNED) continue;
    if (regularIds.has(site.id)) continue;
    regularIds.add(site.id);
    rows.push({ id: site.id, ten: site.ten || site.id });
  }
  const hasUnassignedItem = list.some(item => {
    if (!item) return false;
    const sid = item.cong_truong || SITE_ID_UNASSIGNED;
    return sid === SITE_ID_UNASSIGNED || !regularIds.has(sid);
  });
  if (hasUnassignedItem) {
    rows.push({ id: SITE_ID_UNASSIGNED, ten: 'Chưa phân công trường' });
  }
  return rows;
}

function buildLogSummaryMatrix(items, sites, groups = liveLogGroups) {
  const list = Array.isArray(items) ? items : [];
  const groupEntries = Object.entries(groups || liveLogGroups);
  const groupKeys = groupEntries.map(([key]) => key);
  const groupKeySet = new Set(groupKeys);
  const fallbackKey = groupKeySet.has('other') ? 'other' : groupKeys[groupKeys.length - 1];

  const rowMap = new Map();
  const rowOrder = [];
  for (const spec of selectLogSummaryRows(list, sites)) {
    const counts = {};
    for (const k of groupKeys) counts[k] = 0;
    const row = { id: spec.id, ten: spec.ten, counts, total: 0 };
    rowMap.set(spec.id, row);
    rowOrder.push(spec.id);
  }

  const colTotals = {};
  for (const k of groupKeys) colTotals[k] = 0;
  let grandTotal = 0;

  for (const item of list) {
    if (!item) continue;
    let sid = item.cong_truong || SITE_ID_UNASSIGNED;
    if (!rowMap.has(sid)) sid = SITE_ID_UNASSIGNED;
    const row = rowMap.get(sid);
    if (!row) continue;
    const g = groupKeySet.has(item.nhom) ? item.nhom : fallbackKey;
    row.counts[g] += 1;
    row.total += 1;
    colTotals[g] += 1;
    grandTotal += 1;
  }

  return {
    columns: groupEntries.map(([key, [label]]) => ({ key, label })),
    rows: rowOrder.map(id => rowMap.get(id)),
    colTotals,
    grandTotal
  };
}

function serializeLogSummaryMatrix(matrix) {
  return {
    cot: (matrix.columns || []).map(c => ({ ma: c.key, ten: c.label })),
    hang: (matrix.rows || []).map(r => ({
      id: r.id,
      ten: r.ten,
      dem: { ...r.counts },
      tong: r.total
    })),
    tong_cot: { ...(matrix.colTotals || {}) },
    tong_cong: matrix.grandTotal || 0
  };
}

function buildLogSiteCards(items, sites) {
  const list = Array.isArray(items) ? items : [];
  const nameById = new Map();
  const order = [];
  for (const site of (Array.isArray(sites) ? sites : [])) {
    if (site && site.id && !nameById.has(site.id)) {
      nameById.set(site.id, site.ten || site.id);
      order.push(site.id);
    }
  }
  if (!nameById.has(SITE_ID_UNASSIGNED)) {
    nameById.set(SITE_ID_UNASSIGNED, 'Chưa phân công trường');
    order.push(SITE_ID_UNASSIGNED);
  }

  const bySite = new Map();
  for (const item of list) {
    if (!item) continue;
    const rawId = item.cong_truong || SITE_ID_UNASSIGNED;
    const sid = nameById.has(rawId) ? rawId : SITE_ID_UNASSIGNED;
    let entry = bySite.get(sid);
    if (!entry) {
      entry = { id: sid, ten: nameById.get(sid), count: 0, latestTime: '', latestQuote: '' };
      bySite.set(sid, entry);
    }
    entry.count += 1;
    const t = normalizeLogTime(item.gio);
    if (!entry.latestQuote || (t && (!entry.latestTime || t > entry.latestTime))) {
      entry.latestTime = t || entry.latestTime;
      entry.latestQuote = String(item.noi_dung || '');
    }
  }

  return order.filter(id => bySite.has(id)).map(id => bySite.get(id));
}

function declaredSites() {
  return live ? liveSites : sampleSites;
}

function activeSiteOptions() {
  const sites = declaredSites();
  if (!sites.length) return [];
  if (live && liveHasUnassigned) {
    return [...sites, { id: SITE_ID_UNASSIGNED, ten: 'Chưa phân công trường', bat: true }];
  }
  return sites;
}

function readSavedSiteIds() {
  try {
    const raw = localStorage.getItem(SITE_FILTER_KEY);
    if (raw === null) return null;
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

function saveSelectedSiteIds(ids) {
  selectedSiteIds = ids;
  try {
    localStorage.setItem(SITE_FILTER_KEY, JSON.stringify(ids));
  } catch {
    // Bỏ qua nếu trình duyệt chặn lưu.
  }
}

function syncSelectedSiteIds() {
  const opts = activeSiteOptions();
  if (!opts.length) {
    selectedSiteIds = [];
    return;
  }
  const validIds = opts.map(o => o.id);
  if (selectedSiteIds === null) {
    const saved = readSavedSiteIds();
    if (saved !== null) {
      selectedSiteIds = filterValidSiteIds(saved, validIds);
      return;
    }
    selectedSiteIds = opts.filter(o => o.bat !== false).map(o => o.id);
    return;
  }
  selectedSiteIds = filterValidSiteIds(selectedSiteIds, validIds);
}

function countSiteEventsForDate(date) {
  const counts = new Map();
  if (live) {
    for (const item of journal) {
      if (date && item.ngay !== date) continue;
      const sid = item.cong_truong || SITE_ID_UNASSIGNED;
      counts.set(sid, (counts.get(sid) || 0) + 1);
    }
  } else {
    for (const [day, , , , , sid] of siteEvents) {
      if (date && day !== date) continue;
      counts.set(sid, (counts.get(sid) || 0) + 1);
    }
  }
  return counts;
}

function closeSiteMenu(returnFocus = false) {
  const menu = byId('log-site-menu');
  const btn = byId('log-site-btn');
  if (!menu || menu.hidden) return;
  menu.hidden = true;
  btn.setAttribute('aria-expanded', 'false');
  if (returnFocus) btn.focus();
}

function renderSiteMenu(date) {
  const wrap = byId('log-site-wrap');
  const btn = byId('log-site-btn');
  const summary = byId('log-site-summary');
  const menu = byId('log-site-menu');
  const opts = activeSiteOptions();
  if (!opts.length) {
    wrap.hidden = true;
    closeSiteMenu(false);
    return;
  }
  wrap.hidden = false;
  syncSelectedSiteIds();
  summary.textContent = summarizeSiteSelection(selectedSiteIds, opts);

  const counts = countSiteEventsForDate(date);
  const selectedSet = new Set(selectedSiteIds);
  menu.replaceChildren();

  const allLabel = element('label', undefined, 'site-dd-item');
  const allCb = element('input');
  allCb.type = 'checkbox';
  allCb.checked = opts.length > 0 && selectedSiteIds.length === opts.length;
  allCb.addEventListener('change', () => {
    saveSelectedSiteIds(allCb.checked ? opts.map(o => o.id) : []);
    filterLog();
  });
  allLabel.append(
    allCb,
    element('span', 'Tất cả công trường', 'site-dd-name'),
    element('span', String(opts.length), 'site-dd-cnt')
  );
  menu.append(allLabel, element('hr'));

  for (const opt of opts) {
    const lbl = element('label', undefined, 'site-dd-item');
    const cb = element('input');
    cb.type = 'checkbox';
    cb.checked = selectedSet.has(opt.id);
    cb.addEventListener('change', () => {
      const next = new Set(selectedSiteIds);
      if (cb.checked) next.add(opt.id);
      else next.delete(opt.id);
      saveSelectedSiteIds(opts.map(o => o.id).filter(id => next.has(id)));
      filterLog();
    });
    const cnt = counts.get(opt.id) || 0;
    lbl.append(
      cb,
      element('span', opt.ten, 'site-dd-name'),
      element('span', `${cnt} tin`, 'site-dd-cnt')
    );
    menu.append(lbl);
  }

  menu.append(element('hr'));
  const footer = element('div', undefined, 'site-dd-ft');
  const btnClear = element('button', 'Bỏ chọn hết', 'site-dd-link');
  btnClear.type = 'button';
  btnClear.addEventListener('click', () => {
    saveSelectedSiteIds([]);
    filterLog();
  });
  const btnManage = element('button', 'Quản lý công trường ›', 'site-dd-link');
  btnManage.type = 'button';
  btnManage.addEventListener('click', () => {
    closeSiteMenu(false);
    const zaloHash = moduleHashes.get('zalo_sync') || '#noi-nghiep/module-mo-zalo_sync';
    navigate(routes.has(zaloHash) ? zaloHash : '#module/module-danh-sach');
  });
  footer.append(btnClear, btnManage);
  menu.append(footer);
  btn.setAttribute('aria-expanded', String(!menu.hidden));
}

function updateLogSubtitle(opts, eventCount) {
  const sub = byId('log-site-subtitle');
  if (!sub) return;
  if (!opts.length) {
    sub.textContent = '';
    return;
  }
  if (!selectedSiteIds.length) {
    sub.textContent = 'Chưa chọn công trường · 0 mục';
    return;
  }
  const bySiteId = new Map(opts.map(o => [o.id, o.ten]));
  const names = selectedSiteIds.map(id => bySiteId.get(id)).filter(Boolean);
  if (names.length === 1) {
    sub.textContent = `${names[0]} · ${eventCount} mục`;
  } else if (names.length <= 3) {
    sub.textContent = `${names.join(', ')} · ${eventCount} mục`;
  } else {
    sub.textContent = `${names.length} công trường · ${eventCount} mục`;
  }
}

function appendJournalItem(timeline, item, opts, showSiteBadge) {
  const li = element('li');
  const time = element('time', item.gio, 'mono');
  time.setAttribute('datetime', `${item.ngay}T${item.gio}`);
  const detail = element('div');
  detail.append(element('span', item.noi_dung));

  const meta = element('div', undefined, 'timeline-meta');
  if (showSiteBadge) {
    const sid = item.cong_truong || SITE_ID_UNASSIGNED;
    const found = opts.find(o => o.id === sid);
    const siteName = found ? found.ten : 'Chưa phân công trường';
    meta.append(element('span', siteName, 'site-chip ' + siteColorClass(sid, declaredSites())));
  }
  const laTay = item.nguon === 'tay' || item.nguon === 'Tay';
  if (laTay) {
    meta.append(element('span', 'Tay', 'source-tag'));
  }
  const dateDisplay = item.ngay ? item.ngay.split('-').reverse().join('/') : '';
  meta.append(element('span', `Nguồn ${laTay ? 'Tay' : 'Zalo'} · ${dateDisplay}`));
  detail.append(meta);

  const tag = element('span', undefined, 'entry-tag');
  const groupsMap = live ? liveLogGroups : logGroups;
  const [label, tone] = Object.hasOwn(groupsMap, item.nhom) ? groupsMap[item.nhom] : [item.nhom, ''];
  tag.append(element('span', label, 'pill ' + tone));
  li.append(time, detail, tag);
  timeline.append(li);
}

function filterLog() {
  const date = byId('log-date').value;
  renderSiteMenu(date);
  renderJournal(date, activeLogGroup);
}

function selectAllLogSites() {
  const opts = activeSiteOptions();
  if (opts.length) saveSelectedSiteIds(opts.map(o => o.id));
}

byId('log-date').addEventListener('change', filterLog);
byId('refresh-journal').addEventListener('click', () => { if (live) loadJournal(); });
byId('log-kpi-total').addEventListener('click', () => {
  activeLogGroup = '';
  selectAllLogSites();
  filterLog();
});
byId('log-kpi-safety').addEventListener('click', () => {
  activeLogGroup = 'safety';
  selectAllLogSites();
  if (logViewMode === 'summary') logViewMode = 'timeline';
  filterLog();
});
byId('log-kpi-sites').addEventListener('click', () => {
  activeLogGroup = '';
  selectAllLogSites();
  logViewMode = 'sites';
  filterLog();
});
byId('log-kpi-unassigned').addEventListener('click', () => {
  activeLogGroup = '';
  const opts = activeSiteOptions();
  if (opts.length) {
    saveSelectedSiteIds(opts.some(o => o.id === SITE_ID_UNASSIGNED) ? [SITE_ID_UNASSIGNED] : []);
  }
  logViewMode = 'timeline';
  filterLog();
});
byId('log-view-tabs').addEventListener('click', event => {
  const tab = event.target?.closest?.('[data-log-view]');
  if (!tab) return;
  const next = tab.dataset.logView;
  if (next && next !== logViewMode) {
    logViewMode = next;
    filterLog();
  }
});
byId('log-view-tabs').addEventListener('keydown', event => {
  const modes = ['timeline', 'sites', 'summary'];
  const idx = modes.indexOf(logViewMode);
  let nextIdx = -1;
  if (event.key === 'ArrowLeft') nextIdx = (idx - 1 + modes.length) % modes.length;
  else if (event.key === 'ArrowRight') nextIdx = (idx + 1) % modes.length;
  else if (event.key === 'Home') nextIdx = 0;
  else if (event.key === 'End') nextIdx = modes.length - 1;
  if (nextIdx < 0) return;
  event.preventDefault();
  logViewMode = modes[nextIdx];
  filterLog();
  byId('log-tab-' + logViewMode)?.focus();
});
byId('log-export-xlsx').addEventListener('click', exportLogSummaryExcel);
byId('log-export-pdf').addEventListener('click', printLogSummaryPdf);
byId('log-site-btn').addEventListener('click', event => {
  event.stopPropagation();
  const menu = byId('log-site-menu');
  const open = menu.hidden;
  if (open) {
    renderSiteMenu(byId('log-date').value);
    menu.hidden = false;
    byId('log-site-btn').setAttribute('aria-expanded', 'true');
    const first = menu.querySelector('input[type="checkbox"]');
    if (first) first.focus();
  } else {
    closeSiteMenu(false);
  }
});
byId('log-site-btn').addEventListener('keydown', event => {
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    const menu = byId('log-site-menu');
    renderSiteMenu(byId('log-date').value);
    menu.hidden = false;
    byId('log-site-btn').setAttribute('aria-expanded', 'true');
    const first = menu.querySelector('input[type="checkbox"]');
    if (first) first.focus();
  } else if (event.key === 'Escape') {
    closeSiteMenu(true);
  }
});
byId('log-site-menu').addEventListener('keydown', event => {
  const menu = byId('log-site-menu');
  if (event.key === 'Escape') {
    event.preventDefault();
    closeSiteMenu(true);
    return;
  }
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    const items = [...menu.querySelectorAll('input[type="checkbox"], button')];
    const idx = items.indexOf(document.activeElement);
    if (items.length) {
      event.preventDefault();
      const next = event.key === 'ArrowDown'
        ? (idx + 1) % items.length
        : (idx - 1 + items.length) % items.length;
      items[next].focus();
    }
  }
});
document.addEventListener('click', event => {
  const wrap = byId('log-site-wrap');
  if (wrap && typeof wrap.contains === 'function' && !wrap.contains(event.target)) {
    closeSiteMenu(false);
  }
});
filterLog();

function clearFolderSuggestion(box) {
  if (!box) return;
  box.hidden = true;
  delete box.dataset.path;
  delete box.dataset.note;
  box.replaceChildren();
}

function confirmTraCuu(path, onConfirm) {
  const body = openDialog('Xác nhận thư mục Tra cứu', 'App sẽ chạy chương trình trong thư mục này');
  const pathNode = element('p', path, 'mono folder-confirm-path');
  const status = element('p', '', 'evidence folder-confirm-status');
  status.setAttribute('role', 'status');
  const actions = element('div', undefined, 'actions');
  const cancelBtn = element('button', 'Hủy', 'btn ghost');
  cancelBtn.type = 'button';
  cancelBtn.addEventListener('click', () => dialog.close());
  const okBtn = element('button', 'Đồng ý', 'btn primary');
  okBtn.type = 'button';
  okBtn.addEventListener('click', () => run(okBtn, status, async () => {
    try {
      const msg = await onConfirm();
      dialog.close();
      return msg;
    } catch (error) {
      byId('config-status').textContent = 'Lỗi · ' + error.message;
      throw error;
    }
  }));
  actions.append(cancelBtn, okBtn);
  body.append(pathNode, status, actions);
  if (!dialog.open) dialog.showModal();
  okBtn.focus();
}

function saveFolderSuggestion(index, box, useBtn, path, canXacNhan) {
  const key = folderKeys[index];
  const applySave = async extra => {
    const msg = await saveConfig({ [key]: path, ...extra });
    clearFolderSuggestion(box);
    byId('config-status').textContent = msg;
    return msg;
  };
  if (key === 'tra_cuu' && canXacNhan) {
    confirmTraCuu(path, () => applySave({ xac_nhan_chay_tra_cuu: true }));
    return;
  }
  return run(useBtn, 'config-status', async () => {
    try {
      return await applySave({});
    } catch (error) {
      if (key === 'tra_cuu' && error.message.includes('Cần xác nhận')) {
        confirmTraCuu(path, () => applySave({ xac_nhan_chay_tra_cuu: true }));
        return 'Cần xác nhận thư mục Tra cứu.';
      }
      throw error;
    }
  });
}

byId('auto-find').addEventListener('click', () => {
  if (!live) return;
  run('auto-find', 'auto-find-note', async () => {
    const result = await api('cau-hinh/tu-tim', {});
    const suggestions = result.de_xuat || {};
    let count = 0;
    content.querySelectorAll('[data-suggest]').forEach(box => {
      const index = Number(box.dataset.suggest);
      const key = folderKeys[index];
      const item = suggestions[key];
      const path = typeof item?.duong_dan === 'string' ? item.duong_dan.trim() : '';
      const current = (config[key] || '').trim();
      if (!path || path === current) {
        clearFolderSuggestion(box);
        if (!path && !current) {
          box.dataset.note = '1';
          box.replaceChildren(element('span', key === 'nhat_ky_zalo'
            ? 'Chưa có báo cáo trên máy này. Mở Zalo Sync, đồng bộ một lần rồi bấm "Tự tìm" lại.'
            : 'Không tìm thấy trên máy này. Bấm "Nhập đường dẫn".'));
          box.hidden = false;
        }
        return;
      }
      count += 1;
      box.dataset.path = path;
      const pathSpan = element('span', path, 'mono');
      const useBtn = element('button', 'Dùng', 'btn primary');
      useBtn.type = 'button';
      useBtn.addEventListener('click', () =>
        saveFolderSuggestion(index, box, useBtn, path, Boolean(item.can_xac_nhan)));
      box.replaceChildren(pathSpan, useBtn);
      box.hidden = false;
    });
    return count > 0
      ? `Tìm thấy ${count} đề xuất. Bấm "Dùng" ở từng thẻ để lưu.`
      : 'Không có đề xuất mới.';
  });
});

content.querySelectorAll('[data-folder]').forEach(control => control.addEventListener('click', () => {
  const index = Number(control.dataset.folder);
  const folder = folders[index];
  const body = openDialog(`Đường dẫn · ${folder[0]}`, live
    ? 'Nhập đường dẫn làm việc. Để trống để bỏ cấu hình mục này.'
    : 'Nhập đường dẫn thư mục hiển thị trong bản mẫu.');
  const form = document.createElement('form');
  form.innerHTML = '<div class="file-fields"><label>Đường dẫn<input class="mono" required></label></div>' +
    '<div class="actions"><button type="submit" class="btn primary">Lưu đường dẫn</button></div>' +
    '<p class="evidence" role="status"></p>';
  const input = form.querySelector('input');
  input.value = live ? config[folderKeys[index]] ?? '' : folder[1];
  if (live) input.removeAttribute('required');
  form.addEventListener('submit', event => {
    event.preventDefault();
    const path = input.value.trim();
    if (live) {
      const key = folderKeys[index];
      return run(form.querySelector('button'), form.querySelector('p'), async () => {
        try {
          const msg = await saveConfig({ [key]: path });
          dialog.close();
          showToast('Đã lưu cấu hình.');
          return msg;
        } catch (error) {
          if (key === 'tra_cuu' && error.message.includes('Cần xác nhận')) {
            confirmTraCuu(path, async () => {
              const msg = await saveConfig({ tra_cuu: path, xac_nhan_chay_tra_cuu: true });
              byId('config-status').textContent = msg;
              showToast('Đã lưu cấu hình.');
              return msg;
            });
            return '';
          }
          throw error;
        }
      });
    }
    if (!path) {
      input.value = '';
      input.reportValidity();
      return;
    }
    folder[1] = path;
    control.closest('.folder-card').querySelector('.path span').textContent = path;
    dialog.close();
    showToast('Đã cập nhật đường dẫn hiển thị trong bản mẫu.');
  });
  body.append(form);
  dialog.showModal();
  input.focus();
}));

function veThuMucModule() {
  const danhSach = Array.isArray(config.thu_muc_module_them) ? config.thu_muc_module_them : [];
  const khung = byId('module-dirs');
  khung.innerHTML = danhSach.length ? danhSach.map((d, i) => `<div class="module-dir">${pathLine(thoatHtml(d))}
    <button type="button" class="btn ghost compact" data-bo="${i}">Bỏ</button></div>`).join('')
    : pathLine('Chưa cấu hình');
}
byId('module-dirs').addEventListener('click', event => {
  const nut = event.target.closest('[data-bo]');
  if (!nut) return;
  const conLai = config.thu_muc_module_them.filter((_, i) => i !== Number(nut.dataset.bo));
  run(nut, 'module-dirs-status', () => saveConfig({ thu_muc_module_them: conLai }));
});
byId('module-dir-add').addEventListener('click', () => {
  const body = openDialog('Đường dẫn · Thư mục module thêm', 'Nhập đường dẫn thư mục chứa module.json.');
  const form = document.createElement('form');
  form.innerHTML = '<div class="file-fields"><label>Đường dẫn<input class="mono" required></label></div>' +
    '<div class="actions"><button type="submit" class="btn primary">Lưu đường dẫn</button></div>' +
    '<p class="evidence" role="status"></p>';
  form.addEventListener('submit', event => {
    event.preventDefault();
    const path = form.querySelector('input').value.trim();
    if (!path) return;
    return run(form.querySelector('button'), form.querySelector('p'), async () => {
      const msg = await saveConfig({ thu_muc_module_them: [...(config.thu_muc_module_them || []), path] });
      dialog.close();
      showToast('Đã lưu cấu hình.');
      return msg;
    });
  });
  body.append(form);
  dialog.showModal();
  form.querySelector('input').focus();
});

const liveDescriptions = {
  'tong-quan': 'Theo dõi kết quả và cảnh báo trong phiên làm việc.',
  'so-cong-truong': 'Theo dõi nhật ký thi công, nghiệm thu và vật tư từ nhóm Zalo công trường.',
  'base-request': 'Tổng hợp tiến độ duyệt và thời gian xử lý của tất cả đề xuất.',
  'cau-hinh': 'Chọn thư mục làm việc và đường dẫn công cụ.'
};

function describeRoute() {
  const pile = currentRoute.id === 'nghiem-thu' && byId('acceptance-kind').value === 'coc';
  byId('page-description').textContent = pile ? 'Chọn hạng mục và mẫu, đọc khối lượng, xuất biên bản.'
    : (live && liveDescriptions[currentRoute.id]) || currentRoute.description;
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

function putRows(id, rows, columns, empty, options = {}) {
  const { classFor = () => '', rowHead = false, cellClasses = [] } = options;
  const target = byId(id);
  target.replaceChildren();
  if (!rows.length) {
    const tr = element('tr');
    const td = element('td', empty, 'empty');
    td.setAttribute('colspan', String(columns));
    tr.append(td);
    target.append(tr);
    return;
  }
  for (const [index, values] of rows.entries()) {
    const tr = element('tr', undefined, classFor(index));
    for (const [column, value] of values.entries()) {
      const isHead = rowHead && column === 0;
      const cell = element(isHead ? 'th' : 'td', undefined, cellClasses[column]);
      if (isHead) cell.setAttribute('scope', 'row');
      if (Array.isArray(value)) cell.append(element('span', value[0], 'pill ' + value[1]));
      else cell.textContent = value ?? '—';
      tr.append(cell);
    }
    target.append(tr);
  }
}

function putList(target, rows) {
  if (typeof target === 'string') target = byId(target);
  target.replaceChildren();
  for (const [label, status, tone] of rows) {
    const li = element('li');
    li.append(element('span', label), element('span', status, 'pill ' + (tone || '')));
    target.append(li);
  }
}

function linkRows(target, rows) {
  target.replaceChildren();
  for (const [hash, label, status, tone] of rows) {
    const li = element('li');
    const link = element('a');
    link.setAttribute('href', hash);
    link.append(element('span', label), element('span', status, 'pill ' + (tone || '')));
    li.append(link);
    target.append(li);
  }
}

function refreshOverview() {
  const view = byId('view-tong-quan');
  view.querySelector('.stats').setAttribute('aria-label', 'Số liệu tổng hợp');
  const serverChip = overviewServerData?.chi_so || null;
  const numbers = view.querySelectorAll('.metric-link');
  const mergedCounts = [
    overviewCounts.quantity ?? serverChip?.hang_muc ?? null,
    overviewCounts.acceptance ?? serverChip?.nghiem_thu ?? null,
    overviewCounts.payment ?? serverChip?.thanh_toan ?? null
  ];
  mergedCounts.forEach((value, index) => {
    numbers[index].querySelector('strong').textContent = value ?? '—';
  });
  const serverAlerts = (overviewServerData?.canh_bao || []).map(x => [
    x.hash || '#bao-cao/tong-quan', x.tieu_de || '', x.nhan || 'Cảnh báo', x.muc || 'warn'
  ]);
  const lists = view.querySelectorAll('.task-list');
  const alerts = [...serverAlerts, ...Object.values(overviewWarnings).flat()];
  numbers[3].querySelector('strong').textContent = String(alerts.length);
  linkRows(lists[1], alerts);
  if (!alerts.length) lists[1].append(element('li', 'Chưa có cảnh báo trong phiên.'));
  const tasks = [];
  if (mergedCounts[1] === null) tasks.push(['#noi-nghiep/nghiem-thu', 'Đọc bảng khối lượng K95', 'Nội nghiệp']);
  if (mergedCounts[2] === null) tasks.push(['#qs/module-mo-thanh_toan', 'Nhập thông số kỳ thanh toán', 'QS']);
  if (mergedCounts[0] === null) tasks.push(['#qs/module-mo-boc_kl', 'Chọn tệp Hạng mục', 'QS']);
  for (const item of (overviewServerData?.viec_can_lam || [])) {
    if (!tasks.some(t => t[0] === item.hash)) {
      tasks.push([item.hash || '#bao-cao/tong-quan', item.tieu_de || '', item.nhan || 'AutoIXD']);
    }
  }
  const availableTasks = tasks.filter(([hash]) => !hash.startsWith('#qs/module-mo-') || routes.has(hash));
  linkRows(lists[0], availableTasks);
  if (!availableTasks.length) lists[0].append(element('li', 'Đã đủ dữ liệu tổng hợp ban đầu.'));
  const stats = view.querySelector('.stats');
  let journalCard = byId('overview-journal-card');
  if (live) {
    if (!journalCard) {
      journalCard = element('a', undefined, 'metric metric-link');
      journalCard.setAttribute('id', 'overview-journal-card');
      journalCard.setAttribute('href', '#bao-cao/so-cong-truong');
      journalCard.append(element('span', 'Sổ tin công trường'), element('strong', '—'));
      stats.append(journalCard);
    }
    const soBanGhi = serverChip?.so_cong_truong;
    journalCard.querySelector('strong').textContent = soBanGhi ?? '—';
  } else if (journalCard) {
    journalCard.remove();
  }
  let baseCard = byId('overview-base-card');
  if (live && config.base_request_bat) {
    if (!baseCard) {
      baseCard = element('a', undefined, 'metric metric-link');
      baseCard.setAttribute('id', 'overview-base-card');
      baseCard.setAttribute('href', '#bao-cao/base-request');
      baseCard.append(element('span', 'Yêu cầu Base chờ duyệt'), element('strong', '—'));
      stats.append(baseCard);
    }
    const baseSrc = baseRequestData?.tong_hop ? {
      tong: baseRequestData.tong_hop.tong ?? 0,
      so_qua_han: baseRequestData.tong_hop.qua_han?.length ?? 0,
      co_du_lieu: true
    } : serverChip?.base_request;
    const tong = baseSrc?.tong ?? 0;
    const quaHan = baseSrc?.so_qua_han ?? 0;
    baseCard.className = 'metric metric-link' + (quaHan > 0 ? ' warn' : '');
    baseCard.querySelector('strong').textContent = baseSrc?.co_du_lieu ? `${tong} (${quaHan} quá hạn)` : '0 (0 quá hạn)';
  } else if (baseCard) {
    baseCard.remove();
  }
  const sitesSection = byId('overview-sites-section');
  const sitesGrid = byId('overview-sites');
  const sites = overviewServerData?.so_cong_truong?.theo_cong_truong || [];
  if (sitesSection && sitesGrid) {
    if (live && sites.length) {
      sitesSection.hidden = false;
      sitesGrid.replaceChildren();
      for (const s of sites) {
        const card = element('a', undefined, 'overview-site-card' + (s.nghen ? ' warn' : ''));
        card.setAttribute('href', '#bao-cao/so-cong-truong');
        const head = element('div', undefined, 'overview-site-head');
        const badgeText = s.nghen
          ? (s.so_ngay_tre !== null && s.so_ngay_tre !== undefined ? `Nghẽn · tin cách ${s.so_ngay_tre} ngày` : 'Chưa có nhật ký')
          : 'Đang cập nhật';
        head.append(element('strong', s.ten || s.id), element('span', badgeText, 'pill ' + (s.nghen ? 'warn' : 'good')));
        const meta = element('div', undefined, 'overview-site-meta');
        meta.append(
          element('span', `Số tin: ${s.so_ban_ghi ?? 0}`),
          element('span', `Tin mới nhất: ${s.ngay_moi_nhat || 'Chưa có'}`)
        );
        card.append(head, meta);
        sitesGrid.append(card);
      }
    } else {
      sitesSection.hidden = true;
    }
  }
}

async function loadOverview() {
  if (!live) return;
  const request = ++overviewRequest;
  const result = await api('tong-quan');
  if (request !== overviewRequest) return;
  overviewServerData = result;
  refreshOverview();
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

const pileApi = 'nghiem-thu-coc/';
const pileTemplate = byId('pile-template');
const pilePath = byId('pile-source-path');
const pileFile = byId('pile-source-file');
const pileTemplateFile = byId('pile-template-file');
const pileInfoDialog = byId('pile-info-dialog');
const pileInfoForm = byId('pile-info-form');
let pileTemplates = null;
let pileTemplateLoading = false;
let pileColumns = [];
let pileRows = [];
let pileScope;
let pileInfo = null;
let pileInfoLoading = false;
let pileJournalReady = false;
let pileExporting = false;

function activePileTemplate() {
  return pileTemplates?.find(mau => mau.ma === pileTemplate.value);
}

function pileHasValue(value) {
  return !!value?.trim() && value.trim() !== '[?]';
}

function pileValue(row, key) {
  if (key === 'ngay') return true;
  const common = pileInfo && Object.hasOwn(pileInfo, key) ? pileInfo[key] : '';
  const source = Object.hasOwn(row.values, key) ? row.values[key] : '';
  return pileHasValue(common) || pileHasValue(row.edits.get(key) ?? source);
}

function refreshPileSelection() {
  const template = activePileTemplate();
  const coThe = Boolean(template?.the.length);
  let selected = 0;
  let incomplete = 0;
  for (const row of pileRows) {
    const missing = !!template?.the.some(tag => !pileValue(row, tag.khoa));
    incomplete += Number(missing);
    selected += Number(row.checked);
    row.tr.classList.toggle('row-warn', missing);
    row.badge.className = coThe ? `pill ${missing ? 'warn' : 'good'}` : '';
    row.badge.textContent = coThe ? (missing ? 'THIẾU' : 'ĐỦ') : '—';
  }
  const warning = byId('pile-warning');
  warning.hidden = !incomplete;
  warning.textContent = incomplete ? `${incomplete} cấu kiện cần xem` : '';
  const exportButton = byId('pile-export');
  exportButton.textContent = `Xuất ${selected} bộ biên bản`;
  exportButton.disabled = !coThe || !selected || !pileInfo || pileExporting;
}

function pileEditor(row, key, label) {
  const input = element('input', undefined, 'input pile-edit');
  input.placeholder = 'Gõ';
  input.setAttribute('aria-label', `${label} · ${row.values[pileColumns[0].khoa]}`);
  const initial = row.edits.get(key) ?? '';
  input.value = initial;
  input.addEventListener('input', () => {
    row.edits.set(key, input.value);
    refreshPileSelection();
  });
  return input;
}

function renderPileRows() {
  const template = activePileTemplate();
  const head = byId('pile-head');
  const body = byId('pile-rows');
  head.replaceChildren();
  body.replaceChildren();
  if (!pileRows.length) {
    const tr = element('tr');
    tr.append(element('td', 'Đọc tệp số liệu để xem cấu kiện.', 'empty'));
    body.append(tr);
    refreshPileSelection();
    return;
  }
  const tags = new Map(template?.the.map(tag => [tag.khoa, tag.ten]));
  const sourceKeys = new Set(pileColumns.map(col => col.khoa));
  for (const title of ['', ...pileColumns.map(col => col.ten), 'Trạng thái']) {
    const th = element('th', title);
    if (!title) th.setAttribute('aria-label', 'Chọn cấu kiện');
    th.scope = 'col';
    head.append(th);
  }
  const fragment = document.createDocumentFragment();
  for (const row of pileRows) {
    const tr = element('tr');
    const selectCell = element('td');
    const check = element('input');
    check.type = 'checkbox';
    check.checked = row.checked;
    check.setAttribute('aria-label', `Chọn ${row.values[pileColumns[0].khoa]}`);
    check.addEventListener('change', () => {
      row.checked = check.checked;
      refreshPileSelection();
    });
    selectCell.append(check);
    tr.append(selectCell);
    pileColumns.forEach(({ ten, khoa }, index) => {
      const value = row.values[khoa];
      const cell = element(index === 0 ? 'th' : 'td');
      if (index === 0) cell.scope = 'row';
      if (index > 0 && tags.has(khoa) && (!pileValue(row, khoa) || row.edits.has(khoa))) {
        cell.append(pileEditor(row, khoa, ten));
      } else {
        cell.textContent = value || '—';
      }
      tr.append(cell);
    });
    const cell = element('td');
    row.tr = tr;
    row.badge = element('span');
    cell.append(row.badge);
    for (const [key, label] of tags) {
      if (sourceKeys.has(key) || (pileValue(row, key) && !row.edits.has(key))) continue;
      const field = element('label', label, 'input-label pile-extra');
      field.append(pileEditor(row, key, label));
      cell.append(field);
    }
    tr.append(cell);
    fragment.append(tr);
  }
  body.append(fragment);
  refreshPileSelection();
}

function updatePileTemplateCount() {
  const template = activePileTemplate();
  const count = byId('pile-template-count');
  count.hidden = !template;
  count.className = template?.canh_bao ? 'evidence pile-template-warn' : 'evidence';
  count.textContent = template ? (template.canh_bao || `Tìm thấy ${template.the.length} thẻ trong mẫu`) : '';
  renderPileRows();
}

function renderPileTemplates(selected) {
  pileTemplate.replaceChildren(...pileTemplates.map(mau => new Option(`${mau.ten}.${mau.loai}`, mau.ma)));
  if (!pileTemplates.length) pileTemplate.append(new Option('Chưa có mẫu đã lưu', ''));
  if (pileTemplates.some(mau => mau.ma === selected)) pileTemplate.value = selected;
  updatePileTemplateCount();
}

async function loadPileTemplates() {
  if (pileTemplates || pileTemplateLoading) return;
  pileTemplateLoading = true;
  const pick = byId('pile-template-pick');
  const status = byId('pile-template-status');
  pick.disabled = true;
  status.textContent = 'Đang đọc mẫu đã lưu…';
  try {
    const result = await api(pileApi + 'mau');
    pileTemplates = result.mau;
    renderPileTemplates();
    status.textContent = '';
  } catch (error) {
    status.textContent = 'Lỗi · ' + error.message;
  } finally {
    pick.disabled = false;
    pileTemplateLoading = false;
  }
}

function showPileInfo() {
  const details = [pileInfo?.du_an, pileInfo?.goi_thau].filter(Boolean).join(' · ');
  const button = byId('pile-info-open');
  button.textContent = `Thông tin chung: ${details || 'Chưa nhập'} · Sửa`;
  button.disabled = !pileInfo;
  renderPileRows();
}

async function loadPileInfo() {
  if (!pileJournalReady) return;
  const selected = liveSites.filter(site => selectedSiteIds?.includes(site.id));
  const scope = selected.length === 1 ? selected[0] : { id: '', ten: 'Dùng chung' };
  if (scope.id === pileScope?.id && (pileInfo || pileInfoLoading)) return;
  pileScope = scope;
  pileInfoLoading = true;
  pileInfo = null;
  showPileInfo();
  try {
    const result = await api(pileApi + 'thong-tin?cong_truong=' + encodeURIComponent(scope.id));
    if (pileScope === scope) pileInfo = result.thong_tin;
  } catch (error) {
    if (pileScope === scope) showToast('Lỗi · ' + error.message);
  } finally {
    if (pileScope === scope) {
      pileInfoLoading = false;
      showPileInfo();
    }
  }
}

byId('acceptance-kind').addEventListener('change', event => {
  const pile = event.target.value === 'coc';
  for (const id of ['acceptance-k95-source', 'acceptance-k95-result', 'acceptance-k95-table']) byId(id).hidden = pile;
  for (const id of ['pile-templates', 'pile-source', 'pile-info-open', 'pile-results']) byId(id).hidden = !pile;
  describeRoute();
  if (!pile) return;
  if (!live) {
    for (const id of ['pile-template-pick', 'pile-source-pick', 'pile-source-read', 'pile-info-open']) byId(id).disabled = true;
    byId('pile-source-status').textContent = 'Mở AutoIXD qua trình chạy để dùng tệp và xuất biên bản.';
    return;
  }
  loadPileTemplates();
  loadPileInfo();
});

pileTemplate.addEventListener('change', () => {
  byId('pile-export-status').textContent = '';
  updatePileTemplateCount();
});
byId('pile-template-pick').addEventListener('click', () => pileTemplateFile.click());
pileTemplateFile.addEventListener('change', () => {
  const file = pileTemplateFile.files[0];
  if (!file) return;
  pileTemplateFile.value = '';
  run('pile-template-pick', 'pile-template-status', async () => {
    const result = await api(pileApi + 'mau', await filePayload(file, 20));
    // Tải lại danh sách nếu lần đọc đầu gặp lỗi.
    pileTemplates = pileTemplates ? [...pileTemplates, result.mau] : (await api(pileApi + 'mau')).mau;
    renderPileTemplates(result.mau.ma);
    return result.mau.canh_bao ? '' : 'Đã lưu mẫu.';
  });
});

function clearPileSource() {
  if (!pileRows.length) return;
  pileColumns = [];
  pileRows = [];
  renderPileRows();
  byId('pile-source-status').textContent = '';
  byId('pile-export-status').textContent = '';
}

byId('pile-source-pick').addEventListener('click', () => pileFile.click());
pileFile.addEventListener('change', () => {
  if (pileFile.files.length) pilePath.value = '';
  pilePath.placeholder = pileFile.files[0]?.name || 'Đường dẫn tệp Excel';
  clearPileSource();
});
pilePath.addEventListener('input', () => {
  if (pilePath.value.trim()) {
    pileFile.value = '';
    pilePath.placeholder = 'Đường dẫn tệp Excel';
  }
  clearPileSource();
});
byId('pile-source-read').addEventListener('click', async () => {
  const pick = byId('pile-source-pick');
  pilePath.disabled = true;
  pick.disabled = true;
  clearPileSource();
  await run('pile-source-read', 'pile-source-status', async () => {
    const result = await api(pileApi + 'doc', await selectedFile('pile-source', 25));
    pileColumns = result.cot;
    pileRows = result.hang.map(values => ({ values, edits: new Map(), checked: true }));
    renderPileRows();
    return `Đã đọc ${pileRows.length} cấu kiện.`;
  });
  pilePath.disabled = false;
  pick.disabled = false;
});

byId('pile-info-open').addEventListener('click', () => {
  if (!pileInfo) return;
  for (const [key, value] of Object.entries(pileInfo)) pileInfoForm.elements.namedItem(key).value = value;
  byId('pile-info-scope').textContent = pileScope.id ? `Công trường ${pileScope.ten}` : 'Thông tin dùng chung';
  byId('pile-info-status').textContent = '';
  pileInfoDialog.showModal();
});
byId('pile-info-cancel').addEventListener('click', () => pileInfoDialog.close());
pileInfoForm.addEventListener('submit', event => {
  event.preventDefault();
  const scope = pileScope;
  const data = Object.fromEntries(new FormData(pileInfoForm));
  run('pile-info-save', 'pile-info-status', async () => {
    const result = await api(pileApi + 'thong-tin', { cong_truong: scope.id, thong_tin: data });
    if (scope === pileScope) {
      pileInfo = result.thong_tin;
      showPileInfo();
      pileInfoDialog.close();
    }
    return 'Đã lưu thông tin.';
  });
});

byId('pile-export').addEventListener('click', async () => {
  const control = byId('pile-export');
  if (control.disabled) return;
  pileExporting = true;
  await run(control, 'pile-export-status', async () => {
    const result = await api(pileApi + 'xuat', {
      cong_truong: pileScope.id,
      ma_mau: pileTemplate.value,
      cot_ten: pileColumns[0].khoa,
      hang: pileRows.filter(row => row.checked).map(row => ({ ...row.values, ...Object.fromEntries(row.edits) }))
    });
    downloadApiFile(result);
    return `Đã xuất ${result.ten_tep}.${result.can_xem ? ` ${result.can_xem} cấu kiện cần xem ([?]).` : ''}`;
  });
  pileExporting = false;
  refreshPileSelection();
});

function showAcceptanceTotalWarning(message) {
  const warning = byId('acceptance-total-warning');
  warning.textContent = message;
  warning.hidden = !message;
  for (const id of ['acceptance-k95-result', 'acceptance-k95-table']) byId(id).classList.toggle('card-warn-border', !!message);
}

function resetAcceptance() {
  byId('acceptance-total').textContent = '—';
  byId('acceptance-footer').textContent = '—';
  byId('acceptance-meta').textContent = 'Chưa có tệp · 0 đoạn';
  byId('acceptance-count').textContent = acceptanceCount(0, 0);
  byId('acceptance-badge').hidden = true;
  showAcceptanceTotalWarning('');
  putRows('acceptance-rows', [], 8, 'Chọn tệp để đọc khối lượng K95.');
}

function readAcceptance() {
  return run('read-acceptance', 'acceptance-status', async () => {
    // Xoá số của tệp trước ngay từ đầu để tệp mới lỗi thì không đọc nhầm.
    resetAcceptance();
    overviewCounts.acceptance = null;
    overviewWarnings.acceptance = [];
    refreshOverview();
    const source = await selectedFile('acceptance');
    const result = await api('k95/doc', source);
    const area = number => number === null ? '[?]' : decimal.format(number);
    const pct = number => number === null ? '[?]' : decimal.format(number) + '%';
    const mismatch = row => row.ket_qua === 'LỆCH';
    putRows('acceptance-rows', result.doan.map(row => [
      [row.coc, row.coc_cuoi].filter(Boolean).join(' – '), row.ly_trinh, area(row.dien_tich_tk), area(row.dien_tich_tc),
      area(row.dien_tich_nt), area(row.khoi_luong),
      pct(row.lech_tc_nt) + ' / ' + pct(row.lech_tk_nt), [row.ket_qua, mismatch(row) ? 'warn' : 'good']
    ]), 8, 'Không có đoạn K95.', {
      classFor: index => mismatch(result.doan[index]) ? 'row-warn' : '',
      rowHead: true, cellClasses: ['', 'mono', 'number', 'number', 'number', 'number', 'number delta']
    });
    const total = area(result.tong) + ' m³';
    byId('acceptance-total').textContent = total;
    byId('acceptance-footer').textContent = total;
    const count = result.doan.length;
    const bad = result.doan.filter(mismatch).length;
    const fileName = source.tai_len?.ten ?? source.duong_dan.split(/[\\/]/).pop();
    byId('acceptance-meta').textContent = fileName + ' · ' + count + ' đoạn';
    byId('acceptance-count').textContent = acceptanceCount(count, bad);
    const badge = byId('acceptance-badge');
    badge.textContent = bad + ' đoạn lệch';
    badge.hidden = bad === 0;
    overviewCounts.acceptance = count - bad;
    const alerts = [];
    if (bad) alerts.push(['#noi-nghiep/nghiem-thu', bad + ' đoạn K95 cần kiểm tra', 'Lệch', 'warn']);
    const totalMessage = result.tong_sheet === null ? '[?] Thiếu ô tổng NT.'
      : (result.khop_tong ? 'Tổng khớp ô I' : 'Tổng lệch ô I') + result.dong_tong + ' (' + area(result.tong_sheet) + ' m³).';
    if (!result.khop_tong) alerts.push(['#noi-nghiep/nghiem-thu', totalMessage, 'Tổng NT', 'warn']);
    showAcceptanceTotalWarning(result.khop_tong ? '' : totalMessage);
    overviewWarnings.acceptance = alerts;
    refreshOverview();
    return [count + ' đoạn, ' + bad + ' lệch.', totalMessage,
      ...result.can_kiem.map(x => '[?] ' + x)].join(' ');
  });
}

function scrubOffice(write) {
  const buttonId = write ? 'office-clean' : 'office-report';
  const other = byId(write ? 'office-report' : 'office-clean');
  if (other.disabled) return;
  other.disabled = true;
  return run(buttonId, 'office-status', async () => {
    const payload = await selectedFile('office');
    if (write) Object.assign(payload, { che_do: 'ghi', xac_nhan: true });
    const result = await api('kiem-file/lam-sach', payload);
    const entries = [
      ...result.se_xoa.map(x => [x, 'Có thể làm sạch', 'warn']),
      ...result.quan_sat.map(x => [x, 'Chỉ báo']),
      ...result.dang_dung_lien_ket.map(x => [x, 'Đang dùng liên kết ngoài', 'bad'])
    ];
    putList('office-results', entries.length ? entries : [['Không phát hiện mục cần làm sạch.', 'Sạch', 'good']]);
    overviewWarnings.office = entries.length ? [
      ['#noi-nghiep/kiem-tra-file', entries.length + ' mục trong báo cáo Office', 'Office', 'warn']
    ] : [];
    refreshOverview();
    return result.tep_sach ? 'Đã ghi ' + result.tep_sach : 'Đã lập báo cáo Office.';
  }).finally(() => { other.disabled = false; });
}

function findTraces() {
  return run('find-traces', 'trace-status', async () => {
    const dau = byId('trace-query').value.split(/[,;\n]/).map(x => x.trim()).filter(Boolean);
    const result = await api('kiem-file/dau-vet', { ...await selectedFile('office'), dau });
    putRows('trace-rows', result.dau_vet.map(item => [item.cum, item.vi_tri]), 2, 'Không có dấu vết khớp.');
    overviewWarnings.traces = result.dau_vet.length ? [
      ['#noi-nghiep/kiem-tra-file', result.dau_vet.length + ' dấu vết khớp', 'Dấu vết', 'warn']
    ] : [];
    refreshOverview();
    return 'Tìm thấy ' + result.dau_vet.length + ' vị trí.';
  });
}

function checkFormulas() {
  return run('check-formula', 'formula-status', async () => {
    const result = await api('kiem-file/cong-thuc', await selectedFile('office'));
    byId('formula-summary').textContent = result.so_cong_thuc + ' ô công thức · ' + result.so_o_loi
      + ' ô lỗi · ' + result.so_lien_ket_ngoai + ' công thức liên kết ngoài · '
      + result.so_goi_lien_ket_ngoai + ' gói liên kết ngoài';
    const rows = result.loi_o.map(o => [o.sheet, o.o, [o.loi.join(', '), 'bad'], o.cong_thuc]);
    for (const link of result.lien_ket_ngoai) {
      const index = link.id.lastIndexOf('!');
      rows.push([link.id.slice(0, index), link.id.slice(index + 1), ['Liên kết ngoài', 'warn'], link.cong_thuc]);
    }
    putRows('formula-rows', rows, 4, 'Không có ô lỗi hoặc công thức liên kết ngoài.');
    overviewWarnings.formulas = rows.length || result.so_goi_lien_ket_ngoai ? [
      ['#noi-nghiep/kiem-tra-file', result.so_o_loi + ' ô lỗi, ' + result.so_lien_ket_ngoai
        + ' công thức liên kết ngoài, ' + result.so_goi_lien_ket_ngoai + ' gói liên kết ngoài', 'Excel', 'warn']
    ] : [];
    refreshOverview();
    return 'Đã kiểm tra công thức và giá trị lưu sẵn.';
  });
}

function renderLogKpis(dayItems) {
  const totalKpi = calcLogKpiTotal(dayItems);
  byId('log-kpi-total-val').textContent = String(totalKpi.total);
  byId('log-kpi-total-sub').textContent = `${totalKpi.zalo} Zalo · ${totalKpi.manual} ghi tay`;

  const safetyKpi = calcLogKpiSafety(dayItems);
  byId('log-kpi-safety-val').textContent = String(safetyKpi.count);
  byId('log-kpi-safety').className = safetyKpi.count > 0 ? 'metric clickable hot' : 'metric clickable';
  byId('log-kpi-safety-sub').textContent = safetyKpi.count > 0 ? 'Bấm để lọc ngay' : 'Không có cảnh báo';

  const sitesKpi = calcLogKpiActiveSites(dayItems, declaredSites());
  byId('log-kpi-sites-val').textContent = `${sitesKpi.active}/${sitesKpi.total}`;
  byId('log-kpi-sites-bar').style.width = `${sitesKpi.percent}%`;

  const unassignedKpi = calcLogKpiUnassigned(dayItems);
  byId('log-kpi-unassigned-val').textContent = String(unassignedKpi.count);
  byId('log-kpi-unassigned-sub').textContent = unassignedKpi.latestTime
    ? `Mới nhất: ${unassignedKpi.latestTime}`
    : 'Chưa có mục nào';
}

function renderLogGroupChips(dateAndSiteItems) {
  const row = byId('log-group-chips');
  row.replaceChildren();
  const counts = new Map();
  for (const item of dateAndSiteItems) {
    const key = item.nhom || '';
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  const chips = [['', 'Tất cả', dateAndSiteItems.length]];
  for (const [key, [label]] of Object.entries(liveLogGroups)) {
    chips.push([key, label, counts.get(key) || 0]);
  }
  for (const [key, label, cnt] of chips) {
    const active = activeLogGroup === key;
    const btn = element('button', undefined, active ? 'chip active' : 'chip');
    btn.type = 'button';
    btn.dataset.logGroup = key;
    btn.setAttribute('aria-pressed', String(active));
    btn.append(element('span', label), element('span', String(cnt), 'cnt'));
    btn.addEventListener('click', () => {
      activeLogGroup = key;
      if (key && logViewMode === 'summary') logViewMode = 'timeline';
      filterLog();
    });
    row.append(btn);
  }
}

function renderLogSiteCardsView(events, opts) {
  const container = byId('log-site-cards');
  container.replaceChildren();
  const cards = buildLogSiteCards(events, opts);
  if (!cards.length) {
    container.append(element('p', 'Không có mục nhật ký khớp bộ lọc.', 'evidence'));
    return;
  }
  for (const card of cards) {
    const btn = element('button', undefined, 'site-card');
    btn.type = 'button';
    btn.dataset.siteId = card.id;
    const title = element('h3', card.ten);
    const meta = element('div', undefined, 'site-meta');
    meta.append(element('span', `${card.count} tin`), element('span', card.latestTime || '—'));
    const quote = element('div', card.latestQuote ? `"${card.latestQuote}"` : '—', 'site-quote');
    btn.append(title, meta, quote);
    btn.addEventListener('click', () => {
      if (opts.some(o => o.id === card.id)) {
        saveSelectedSiteIds([card.id]);
      }
      logViewMode = 'timeline';
      filterLog();
    });
    container.append(btn);
  }
}

function fillSummaryTableNodes(tbody, tfoot, matrix) {
  tbody.replaceChildren();
  if (!matrix.rows.length) {
    const tr = element('tr');
    const td = element('td', 'Không có dữ liệu phù hợp.', 'empty');
    td.setAttribute('colspan', String(matrix.columns.length + 2));
    tr.append(td);
    tbody.append(tr);
  } else {
    for (const row of matrix.rows) {
      const tr = element('tr');
      tr.append(element('td', row.ten));
      for (const col of matrix.columns) {
        tr.append(element('td', String(row.counts[col.key] || 0), 'mono'));
      }
      tr.append(element('td', String(row.total), 'mono'));
      tbody.append(tr);
    }
  }

  tfoot.replaceChildren();
  const totalTr = element('tr');
  totalTr.append(element('td', 'Tổng'));
  for (const col of matrix.columns) {
    totalTr.append(element('td', String(matrix.colTotals[col.key] || 0), 'mono'));
  }
  totalTr.append(element('td', String(matrix.grandTotal), 'mono'));
  tfoot.append(totalTr);
}

function syncLogPrintArea(date, matrix) {
  const area = byId('log-print-area');
  if (!area) return;
  area.replaceChildren();
  area.append(element('h2', 'Sổ tin công trường — Bảng tổng hợp'));
  area.append(element('p', date ? `Ngày: ${date.split('-').reverse().join('/')}` : 'Tất cả các ngày', 'print-meta'));
  const tbl = element('table', undefined, 'sum-table');
  const thead = element('thead');
  const headTr = element('tr');
  headTr.append(element('th', 'Công trường'));
  for (const col of matrix.columns) headTr.append(element('th', col.label));
  headTr.append(element('th', 'Tổng'));
  thead.append(headTr);
  const tbody = element('tbody');
  const tfoot = element('tfoot');
  fillSummaryTableNodes(tbody, tfoot, matrix);
  tbl.append(thead, tbody, tfoot);
  area.append(tbl);
}

function syncLogViewTabs() {
  const modes = ['timeline', 'sites', 'summary'];
  for (const mode of modes) {
    const active = logViewMode === mode;
    const tab = byId('log-tab-' + mode);
    const panel = byId('log-panel-' + mode);
    if (tab) {
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
    }
    if (panel) panel.hidden = !active;
  }
}

function getLogSummaryState(date) {
  const opts = activeSiteOptions();
  const useSiteFilter = opts.length > 0;
  const selectedSet = new Set(selectedSiteIds || []);
  const sourceList = live
    ? journal
    : siteEvents.map(([ngay, gio, nguon, noi_dung, nhom, cong_truong]) => ({
        ngay, gio, nguon, noi_dung, nhom, cong_truong
      }));
  const dayItems = sourceList.filter(item => !date || item.ngay === date);
  const dateAndSiteItems = dayItems.filter(item => {
    if (useSiteFilter) {
      const sid = item.cong_truong || SITE_ID_UNASSIGNED;
      if (!selectedSet.has(sid)) return false;
    }
    return true;
  });
  const summarySites = useSiteFilter ? opts.filter(o => selectedSet.has(o.id)) : [];
  const matrix = buildLogSummaryMatrix(dateAndSiteItems, summarySites);
  return { opts, useSiteFilter, selectedSet, dayItems, dateAndSiteItems, summarySites, matrix };
}

function exportLogSummaryExcel() {
  if (!live) {
    showToast('Mở ứng dụng qua máy chủ để xuất tệp Excel.');
    return;
  }
  return run('log-export-xlsx', 'log-source', async () => {
    const date = byId('log-date').value;
    const { matrix } = getLogSummaryState(date);
    const payload = {
      ngay: date || '',
      ma_tran: serializeLogSummaryMatrix(matrix)
    };
    const result = await api('so-cong-truong/xuat-excel', payload);
    downloadApiFile(result);
    return `Đã xuất ${result.ten_tep}.`;
  });
}

function printLogSummaryPdf() {
  const date = byId('log-date').value;
  const { matrix } = getLogSummaryState(date);
  syncLogPrintArea(date, matrix);
  if (typeof window.print === 'function') window.print();
}

function renderJournal(date, group) {
  const timeline = byId('timeline');
  const { opts, useSiteFilter, dayItems, dateAndSiteItems, matrix } = getLogSummaryState(date);
  const showSiteBadge = useSiteFilter && shouldShowSiteBadges(selectedSiteIds, opts);
  const events = dateAndSiteItems.filter(item => !group || group === item.nhom);

  renderLogKpis(dayItems);
  renderLogGroupChips(dateAndSiteItems);
  updateLogSubtitle(opts, events.length);

  timeline.replaceChildren();
  for (const item of events) {
    appendJournalItem(timeline, item, opts, showSiteBadge);
  }
  if (!events.length) timeline.append(element('li', 'Không có mục nhật ký khớp bộ lọc.'));

  renderLogSiteCardsView(events, opts);

  fillSummaryTableNodes(byId('log-summary-body'), byId('log-summary-foot'), matrix);
  syncLogPrintArea(date, matrix);
  syncLogViewTabs();
}

async function loadJournal() {
  const source = byId('log-source');
  source.textContent = 'Đang đọc nhật ký công trường…';
  try {
    const result = await api('so-cong-truong');
    journal = Array.isArray(result.nhat_ky) ? result.nhat_ky : [];
    const dsCt = Array.isArray(result.cong_truong) ? result.cong_truong : [];
    liveSites = dsCt.filter(c => c && c.id && c.id !== SITE_ID_UNASSIGNED && c.bat !== false);
    const dsNhom = Array.isArray(result.nhom) ? result.nhom : [];
    liveHasUnassigned = dsNhom.some(n => !n.cong_truong || n.cong_truong === SITE_ID_UNASSIGNED)
      || journal.some(j => !j.cong_truong || j.cong_truong === SITE_ID_UNASSIGNED);
    selectedSiteIds = null;
    syncSelectedSiteIds();
    source.textContent = result.goi_y || '';
    filterLog();
  } catch (error) {
    source.textContent = 'Lỗi · ' + error.message;
  } finally {
    pileJournalReady = true;
    if (currentRoute?.id === 'nghiem-thu' && byId('acceptance-kind').value === 'coc') loadPileInfo();
  }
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
  refreshOverview();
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
  refreshOverview();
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

function displayModules() {
  const ready = modules.dung_de?.ton_tai;
  byId('draft-ready').className = ready ? 'install good' : 'install';
  byId('draft-ready').querySelector('span').textContent = ready ? 'Sẵn sàng' : 'Chưa sẵn sàng';
  byId('draft-status-text').className = ready ? 'status-btn good' : 'status-btn warn';
  byId('draft-status-text').textContent = ready ? 'Có thể mở' : 'Kiểm tra cấu hình';
  byId('draft-path').querySelector('span').textContent = config.dung_de || 'Chưa cấu hình';
}

function refreshModules() {
  return run('draft-status', null, async () => {
    modules = (await api('trang-thai')).module;
    displayModules();
    return 'Đã kiểm tra đường dẫn app dựng đề.';
  });
}

function displayConfig() {
  veThuMucModule();
  content.querySelectorAll('[data-folder]').forEach(control => {
    const key = folderKeys[Number(control.dataset.folder)];
    const card = control.closest('.folder-card');
    card.querySelector('.path').querySelector('span').textContent =
      config[key] || 'Chưa cấu hình';
    const box = card.querySelector('.folder-suggest');
    if (box && !box.hidden && (box.dataset.note && config[key] || box.dataset.path === (config[key] || '').trim())) {
      clearFolderSuggestion(box);
    }
  });
  displayModules();
  capNhatDungDe();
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
  if ('nhat_ky_zalo' in patch) loadJournal();
  try {
    modules = (await api('trang-thai')).module;
    displayModules();
    return 'Đã lưu cấu hình.';
  } catch (error) {
    return 'Đã lưu cấu hình. ' + error.message;
  }
}

function openExternal(module, control) {
  return run(control, null, async () => {
    await api('mo-cong-cu', { module });
    return 'Đã gửi yêu cầu mở công cụ.';
  });
}

function prepareLive() {
  live = true;
  content.querySelectorAll('[data-live]').forEach(node => { node.hidden = false; });
  const acceptancePath = byId('acceptance-path');
  acceptancePath.removeAttribute('readonly');
  acceptancePath.value = '';
  byId('acceptance-sample').hidden = true;
  resetAcceptance();
  byId('acceptance-note').textContent = '% lệch khối lượng TC–NT / TK–NT, lấy NT làm mốc · Ngưỡng 0,5% / 5%.';
  byId('office-sample-path').hidden = true;
  byId('office-results').replaceChildren();
  byId('trace-query').value = '';
  putRows('trace-rows', [], 2, 'Nhập dấu cần dò.');
  byId('formula-summary').textContent = 'Chọn tệp Excel để kiểm tra công thức.';
  putRows('formula-rows', [], 4, 'Chưa kiểm công thức.');
  byId('base-request').disabled = false;
  byId('base-request-note').textContent = 'Tắt mặc định. Chỉ đọc tệp JSON thu thập từ trình duyệt, không đăng nhập hay lưu mật khẩu/cookie hay gửi thông tin nội bộ lên mạng.';
  filterLog();
  displayConfig();
  refreshOverview();
  describeRoute();
}

byId('check-formula').addEventListener('click', checkFormulas);
// Đổi tệp cần kiểm thì xoá kết quả của tệp trước, tránh đọc nhầm khi tệp mới bị lỗi.
function resetOfficeResults() {
  if (!live) return;
  byId('office-results').replaceChildren();
  putRows('trace-rows', [], 2, 'Nhập dấu cần dò.');
  byId('formula-summary').textContent = 'Chọn tệp Excel để kiểm tra công thức.';
  putRows('formula-rows', [], 4, 'Chưa kiểm công thức.');
  for (const id of ['office-status', 'trace-status', 'formula-status']) byId(id).textContent = '';
}
byId('office-file')?.addEventListener('change', resetOfficeResults);
byId('office-path')?.addEventListener('input', resetOfficeResults);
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
// Nút kéo lên thanh dấu trang: chạy script thu thập ngay trên trang Base (bookmarklet).
function ganNutBase(script) {
  for (const [id, cheDo] of [['base-bm-nhanh', 'nhanh'], ['base-bm-day-du', 'day_du'], ['base-bm-tep', 'tep']]) {
    const nut = byId(id);
    if (!nut || !script) continue;
    const ma = script.replace('const CHE_DO = "day_du"', `const CHE_DO = "${cheDo}"`);
    nut.href = 'javascript:' + encodeURIComponent(`(()=>{${ma}
})()`);
  }
}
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
let folderBrowserPath = '';
let folderBrowserTargetInput = null;
let folderBrowserSeq = 0;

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
byId('clean-dialog').addEventListener('close', () => {
  if (byId('clean-dialog').returnValue === 'ghi') scrubOffice(true);
});
for (const id of ['acceptance', 'office', 'base']) {
  const path = byId(id + '-path');
  const file = byId(id + '-file');
  path.addEventListener('input', () => { if (live && path.value.trim()) file.value = ''; });
  file.addEventListener('change', () => { if (live && file.files.length) path.value = ''; });
}

async function connect() {
  try {
    if (!sessionToken || typeof fetch !== 'function') throw new Error();
    modules = (await api('trang-thai')).module;
  } catch {
    waitingForCatalog = false;
    capNhatDungDe();
    const status = byId('sample-mode');
    if (location.protocol === 'http:') {
      status.textContent = 'Chế độ xem mẫu · Mở địa chỉ do trình chạy cấp để kết nối máy chủ.';
    }
    status.hidden = false;
    return;
  }
  prepareLive();
  if (location.hash === configHash) window.napCauHinhAI?.();
  await Promise.all([
    loadJournal(),
    loadOverview().catch(() => {}),
    napDanhSachModule().catch(error => {
      waitingForCatalog = false;
      catalogStatus.textContent = error.message;
      readRoute();
    }),
    api('cau-hinh').then(result => { config = result.cau_hinh; displayConfig(); })
      .catch(error => { byId('config-status').textContent = 'Lỗi · ' + error.message; })
  ]);
}

connect();
