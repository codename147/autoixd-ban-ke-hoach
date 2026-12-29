// Script thu thập chỉ ĐỌC nội dung đang hiển thị trên trang Base Request (schema base_request.v2).
// Cách dùng: mở trang danh sách đã đăng nhập -> mở DevTools Console -> dán toàn bộ đoạn mã này và nhấn Enter.
// Chỉ bấm tiêu đề từng đề xuất trong danh sách và nút "tải thêm thảo luận". Không gọi API/mạng,
// không đọc cookie/mật khẩu; miền lấy từ location.origin.
// Riêng chế độ "tep": đọc đường dẫn "Tải xuống" của trang để trình duyệt tải ngay tại chỗ (chỉ nhận máy api
// cùng miền Base); đường dẫn không được ghi vào JSON, console hay gửi đi đâu.
(() => {
  // ===== Cấu hình =====
  const DA_TAI = []; // app điền tệp đã lưu trên máy [mã đề xuất, đuôi, byte, tên]; chế độ "tep" bỏ qua các tệp này
  const TU_NGAY = ""; // YYYY-MM-DD; có giá trị thì bỏ đề xuất tạo sớm hơn ngày này
  const GIOI_HAN = 200; // số đề xuất tối đa mỗi lượt
  const CHE_DO = "day_du"; // "nhanh": chỉ đọc danh sách, không mở từng đề xuất; "tep": tải tệp đính kèm (app tự đổi khi tạo nút)
  const CHO_TOI_DA = 8000; // ms chờ tối đa khi trang không đổi thêm
  // ====================

  const CHUA_RO = "[?]";
  const NUT_TAI_THEM = "TẢI THÊM CÁC THẢO LUẬN TRƯỚC";
  const MOC_PANEL = ["NGƯỜI XÉT DUYỆT", "NGƯỜI THEO DÕI", "HÀNH ĐỘNG CHÍNH", "LỊCH SỬ HOẠT ĐỘNG"];
  const RE_GIO = /^\d{1,2}:\d{2}\s+[A-Za-z]{3}\s+\d{1,2},\s+\d{4}$/;

  const cacDong = (text) =>
    String(text || "").split("\n").map((s) => s.trim()).filter(Boolean);

  // Hàm thuần: innerText của khung chi tiết -> các trường (chưa có tệp, vì tệp lấy từ DOM).
  const phanTichChiTiet = (textBody, tieuDe) => {
    const dong = cacDong(textBody);
    const tim = (kieuSo, tu = 0) => {
      for (let i = tu; i < dong.length; i++) if (kieuSo(dong[i])) return i;
      return -1;
    };
    const kq = {
      id: CHUA_RO, tieu_de: tieuDe || CHUA_RO, trang_thai: CHUA_RO, nguoi_tao: CHUA_RO,
      nhom: CHUA_RO, thoi_gian_tao: CHUA_RO, cap_nhat: CHUA_RO, han: CHUA_RO,
      noi_dung: CHUA_RO, nguoi_xet_duyet: [], thao_luan: [],
      so_thao_luan: CHUA_RO, so_dinh_kem_thao_luan: CHUA_RO,
    };

    const iTT = tim((s) => /^Trạng thái:/.test(s));
    if (iTT >= 0) kq.trang_thai = dong[iTT].replace(/^Trạng thái:\s*/, "").trim() || CHUA_RO;

    const iThongTin = tim((s) => s === "THÔNG TIN ĐỀ XUẤT");
    const iMa = tim((s) => /^MÃ ĐỀ XUẤT:/.test(s), Math.max(iThongTin, 0));
    if (iMa >= 0) {
      const v = dong[iMa].replace(/^MÃ ĐỀ XUẤT:\s*/, "").trim() || dong[iMa + 1] || "";
      if (/^[A-Za-z0-9_-]+$/.test(v)) kq.id = v;
    }

    const iTep = tim((s) => s === "TÀI LIỆU ĐÍNH KÈM", Math.max(iThongTin, 0));
    const gioiHanThongTin = iTep >= 0 ? iTep : dong.length;
    const giaTri = (nhan) => {
      const i = tim((s) => s === nhan || s === `${nhan}:`, Math.max(iThongTin, 0));
      if (i < 0 || i + 1 >= gioiHanThongTin) return CHUA_RO;
      return dong[i + 1];
    };
    kq.nguoi_tao = giaTri("Người tạo");
    kq.nhom = giaTri("Nhóm đề xuất");
    kq.thoi_gian_tao = giaTri("Thời gian tạo");
    kq.cap_nhat = giaTri("Cập nhật gần nhất");
    kq.han = giaTri("Thời hạn của đề xuất");
    const iND = tim((s) => s === "Nội dung đề xuất", Math.max(iThongTin, 0));
    if (iND >= 0) {
      const nd = dong.slice(iND + 1, gioiHanThongTin).join("\n").trim();
      if (nd) kq.noi_dung = nd;
    }

    const iDuyet = tim((s) => s === "NGƯỜI XÉT DUYỆT");
    if (iDuyet >= 0) {
      for (let i = iDuyet + 1; i < dong.length && !MOC_PANEL.includes(dong[i]); i++) {
        if (dong[i + 1] && dong[i + 1].startsWith("@") && !dong[i].startsWith("@")) kq.nguoi_xet_duyet.push(dong[i]);
      }
    }
    if (!kq.nguoi_xet_duyet.length) kq.nguoi_xet_duyet.push(CHUA_RO);

    const iTL = tim((s) => s === "THẢO LUẬN");
    if (iTL >= 0) {
      let cuoi = tim((s) => /^CÔNG TY CỔ PHẦN/.test(s) || MOC_PANEL.includes(s), iTL + 1);
      if (cuoi < 0) cuoi = dong.length;
      const khoi = dong.slice(iTL + 1, cuoi).filter((s) => s !== NUT_TAI_THEM);
      const viTriGio = [];
      khoi.forEach((s, i) => { if (RE_GIO.test(s) && i > 0) viTriGio.push(i); });
      viTriGio.forEach((t, k) => {
        const het = k + 1 < viTriGio.length ? viTriGio[k + 1] - 1 : khoi.length;
        const nguoi = khoi[t - 1]
          .replace(/\s+chia sẻ một thảo luận$/, "")
          .replace(/\s+created a request\b.*$/, "").trim();
        let soDinhKem = 0;
        const nd = [];
        for (let i = t + 1; i < het; i++) {
          const s = khoi[i];
          if (/^Thảo luận \d+\s*·/.test(s)) break;
          if (s === "Thích") continue;
          if (/^Xem trước\s*·\s*Tải xuống/.test(s)) { soDinhKem++; continue; }
          nd.push(s);
        }
        kq.thao_luan.push({
          nguoi: nguoi || CHUA_RO, gio: khoi[t], noi_dung: nd.join("\n") || CHUA_RO, so_dinh_kem: soDinhKem,
        });
      });
      kq.so_thao_luan = kq.thao_luan.length;
      kq.so_dinh_kem_thao_luan = kq.thao_luan.reduce((a, b) => a + b.so_dinh_kem, 0);
    }
    kq.moc = phanTichMoc(dong, kq.thoi_gian_tao);
    return kq;
  };

  // Hàm thuần: mục "HÀNH ĐỘNG CHÍNH" -> các mốc {gio, hanh_dong, ai, mo_ta}; không có mục thì [].
  const THANG_EN = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
  const phanTichMoc = (dong, thoiGianTao) => {
    const bd = dong.indexOf("HÀNH ĐỘNG CHÍNH");
    if (bd < 0) return [];
    let het = dong.length;
    for (let i = bd + 1; i < dong.length; i++) {
      if (MOC_PANEL.includes(dong[i]) || /^CÔNG TY CỔ PHẦN/.test(dong[i])) { het = i; break; }
    }
    const t = /(\d{1,2}):(\d{2})\s+(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(thoiGianTao || "");
    const thangTao = t ? Number(t[4]) : null;
    const namTao = t ? Number(t[5]) : null;
    const laNgay = (i) => {
      const m = /^([A-Za-z]{3})\s+(\d{1,2})$/.exec(dong[i] || "");
      return m && THANG_EN.includes(m[1].toLowerCase()) && /^\d{1,2}:\d{2}$/.test(dong[i + 1] || "") ? m : null;
    };
    const ketQua = [];
    for (let i = bd + 1; i < het; i++) {
      const m = laNgay(i);
      if (!m) continue;
      let j = i + 2;
      const moTa = [];
      while (j < het && !laNgay(j)) moTa.push(dong[j++]);
      const chu = moTa.slice(0, 2).join(" ");
      const hanhDong = /rejected/i.test(chu) ? "tu_choi" : /approved the request/i.test(chu) ? "duyet"
        : /created this request|^Request created/i.test(chu) ? "tao" : "khac";
      const ten = /^(.+?)\s+(?:approved|rejected|created)\b/.exec(moTa.find((s) => !/^Request created/i.test(s) && /\s(?:approved|rejected|created)\b/.test(s)) || "");
      let gio = CHUA_RO;
      if (namTao) {
        const thang = THANG_EN.indexOf(m[1].toLowerCase()) + 1;
        const nam = namTao + (thang < thangTao ? 1 : 0);
        gio = `${nam}-${String(thang).padStart(2, "0")}-${m[2].padStart(2, "0")} ${dong[i + 1].padStart(5, "0")}`;
      }
      ketQua.push({ gio, hanh_dong: hanhDong, ai: ten ? ten[1].trim() : CHUA_RO, mo_ta: chu.slice(0, 200) });
      i = j - 1;
    }
    return ketQua;
  };

  // Đổi "dd/mm/yyyy" hoặc "Mon dd, yyyy" sang YYYY-MM-DD; không đọc được thì null (không lọc).
  const ngayIso = (s) => {
    const a = /(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(s || "");
    if (a) return `${a[3]}-${a[2].padStart(2, "0")}-${a[1].padStart(2, "0")}`;
    const b = /([A-Za-z]{3})[a-z]*\s+(\d{1,2}),?\s+(\d{4})/.exec(s || "");
    const m = b ? ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"].indexOf(b[1].toLowerCase()) : -1;
    return b && m >= 0 ? `${b[3]}-${String(m + 1).padStart(2, "0")}-${b[2].padStart(2, "0")}` : null;
  };

  const chay = async () => {
    const goc = location.origin;
    const ngayLay = new Date().toISOString();
    const canhBao = [];
    const yeuCau = [];
    // Tab bị che thì trình duyệt giãn setTimeout của trang tới 1 phút/lần; bộ đếm trong Worker không bị.
    let ngu = (ms) => new Promise((r) => setTimeout(r, ms));
    try {
      const tho = new Worker(URL.createObjectURL(new Blob(["onmessage=e=>setTimeout(()=>postMessage(0),e.data)"])));
      const nguTrang = ngu;
      ngu = (ms) => new Promise((r) => { tho.onmessage = r; tho.onerror = () => { ngu = nguTrang; r(); }; tho.postMessage(ms); });
    } catch (_) { /* trang chặn Worker: dùng setTimeout thường */ }
    const maHienTai = () => new URLSearchParams(location.search).get("request");
    const dsTieuDe = () => [...document.querySelectorAll(".name.text-link")];
    const tong = Math.min(dsTieuDe().length, GIOI_HAN);
    let truoc = null; // mục đầu có thể đang mở sẵn, nên không so với địa chỉ hiện tại

    if (CHE_DO === "nhanh") {
      const TRANG_THAI = { "chấp thuận": "Đã chấp thuận", "từ chối": "Đã từ chối" };
      [...document.querySelectorAll(".request-item")].slice(0, GIOI_HAN).forEach((r, i) => {
        const ma = r.getAttribute("data-id") || CHUA_RO;
        const tieuDe = ((r.querySelector(".name") || {}).innerText || "").trim() || CHUA_RO;
        const sub = ((r.querySelector(".sub") || {}).innerText || "").trim();
        const nhom = /^Nhóm:\s*(.+?)\s*·/.exec(sub);
        const dong = cacDong(r.innerText);
        const tt = dong[dong.length - 1] || CHUA_RO;
        const lu = Number(r.getAttribute("data-lu"));
        const ngay = ((r.querySelector(".date") || {}).innerText || "").trim();
        const moc = ngayIso(ngay);
        if (TU_NGAY && moc && moc < TU_NGAY) return;
        yeuCau.push({
          id: ma, link: ma === CHUA_RO ? goc : `${goc}/home?request=${encodeURIComponent(ma)}`, tieu_de: tieuDe,
          trang_thai: TRANG_THAI[tt.toLowerCase()] || tt,
          nguoi_tao: ((r.querySelector(".creator") || {}).innerText || "").trim() || CHUA_RO,
          nhom: nhom ? nhom[1] : CHUA_RO, thoi_gian_tao: ngay || CHUA_RO,
          cap_nhat: lu ? new Date(lu * 1000).toISOString() : CHUA_RO, han: CHUA_RO,
          noi_dung: sub.replace(/^Nhóm:.*?·\s*/, "") || CHUA_RO,
          nguoi_xet_duyet: [...r.querySelectorAll(".approver[title]")].map((x) => x.title.trim()).filter(Boolean),
          tep: [], thao_luan: [], so_thao_luan: CHUA_RO, so_dinh_kem_thao_luan: CHUA_RO,
        });
        console.log(`${i + 1} ${tieuDe}`);
      });
    }

    const docTep = () => {
      const tep = [];
      const daCo = new Set();
      document.querySelectorAll(".file-list .file").forEach((f) => {
        const ten = ((f.querySelector(".name .ap-xdot") || {}).innerText || "").trim() || CHUA_RO;
        const p = ((f.querySelector(".file-desc") || {}).innerText || "").split("·").map((s) => s.trim());
        const mucTep = { ten, dung_luong: p[0] || CHUA_RO, thoi_gian: /Tải xuống/.test(p[1] || "") ? CHUA_RO : (p[1] || CHUA_RO) };
        const khoa = JSON.stringify(mucTep);
        if (!daCo.has(khoa)) { daCo.add(khoa); tep.push(mucTep); }
      });
      return tep;
    };

    // Đợi đúng đề xuất vừa bấm, đủ "N thảo luận" và nội dung đứng yên; null nếu không nạp được.
    // Nút tải thêm luôn hiện kể cả khi đã đủ, nên chỉ bấm khi còn thiếu.
    const docMuc = async (maDong, tieuDe) => {
      let kq = null, chuKy = "", dungYen = 0, daBamKhiCo = -1;
      let het = Date.now() + CHO_TOI_DA;
      while (Date.now() < het) {
        await ngu(100);
        const m = maHienTai();
        if (!m || (maDong ? m !== maDong : m === truoc)) continue;
        const text = document.body.innerText || "";
        const ct = phanTichChiTiet(text, tieuDe);
        if (ct.id !== m) continue; // khung còn của đề xuất khác (đã gặp lệch 1 dòng)
        const dong = cacDong(text);
        const dem = dong.slice(dong.indexOf("THẢO LUẬN") + 1).find((s) => /^\d+ thảo luận$/.test(s));
        const tongTL = dem ? parseInt(dem, 10) : null;
        const co = ct.thao_luan.length;
        kq = { ma: m, ct, tep: docTep(), co, tongTL };
        const moi = JSON.stringify([ct, kq.tep, tongTL]);
        if (moi !== chuKy) { chuKy = moi; dungYen = 0; het = Date.now() + CHO_TOI_DA; continue; }
        dungYen++;
        if (dungYen < 3) continue;
        if (tongTL === null ? dungYen >= 15 : co >= tongTL) return kq;
        if (co > 0 && co !== daBamKhiCo) {
          const nut = [...document.querySelectorAll("a, button, span, div, p")]
            .find((x) => x.children.length === 0 && (x.textContent || "").trim().toUpperCase() === NUT_TAI_THEM);
          if (nut) { nut.click(); daBamKhiCo = co; }
        }
      }
      return kq;
    };

    // Tệp chính và tệp trong thảo luận của đề xuất đang mở; "link" chỉ giữ trong bộ nhớ.
    const layTep = (tieuDe) => {
      const mienTai = "api." + location.hostname.split(".").slice(1).join(".");
      const tho = [...document.querySelectorAll(".file-list .file")].map((f) => ({
        nguon: "chinh", link: (f.querySelector(".a.url") || { getAttribute() {} }).getAttribute("data-url"), byte: null,
        dung_luong: ((f.querySelector(".file-desc") || {}).innerText || "").split("·")[0].trim() }));
      document.querySelectorAll(".request-posts .li.post").forEach((p) => {
        const bai = window.jQuery(p).data("object") || {};
        (bai.attachments || []).forEach((t) => tho.push(
          { nguon: "thao_luan", link: t.download, ten: t.name, byte: Number(t.size) || null, dung_luong: "" }));
      });
      const ra = [];
      tho.forEach((t) => {
        let u = null;
        try { u = new URL(t.link); } catch (_) { /* báo bên dưới */ }
        const ten = t.ten || (u && u.searchParams.get("name")) || CHUA_RO;
        if (!u || u.protocol !== "https:" || u.hostname !== mienTai || !u.pathname.startsWith("/files/")) {
          canhBao.push(`${tieuDe}: không có đường dẫn tải hợp lệ cho tệp ${ten}.`);
          return;
        }
        ra.push({ ...t, ten, link: u });
      });
      return ra;
    };
    const canTai = [];

    const tieuDeTrang = document.title;
    const batDau = Date.now();
    let loiLienTiep = 0;
    for (let i = 0; CHE_DO !== "nhanh" && i < tong; i++) {
      const giay = Math.ceil((Date.now() - batDau) / Math.max(i, 1) * (tong - i) / 1000);
      document.title = `${i + 1}/${tong}${i ? ` · còn ~${giay} giây` : ""} · Base Request`;
      const el = dsTieuDe()[i];
      if (!el) { canhBao.push(`Mục ${i + 1}: không còn trong danh sách.`); continue; }
      const tieuDe = (el.innerText || "").split("\n").map((s) => s.trim()).filter(Boolean)[0] || CHUA_RO;
      const hang = el.closest(".request-item");
      const maDong = hang && hang.getAttribute("data-id");
      try {
        el.click();
        let kq = await docMuc(maDong, tieuDe);
        if (!kq) { // máy chủ chậm hoặc từ chối: lùi 5 giây rồi thử lại một lần
          await ngu(5000);
          el.click();
          kq = await docMuc(maDong, tieuDe);
        }
        if (!kq) {
          canhBao.push(`Mục ${i + 1} (${tieuDe}): chi tiết không nạp kịp.`);
          yeuCau.push({ id: CHUA_RO, link: CHUA_RO, tieu_de: tieuDe, trang_thai: CHUA_RO, nguoi_tao: CHUA_RO,
            nhom: CHUA_RO, thoi_gian_tao: CHUA_RO, cap_nhat: CHUA_RO, han: CHUA_RO, noi_dung: CHUA_RO,
            nguoi_xet_duyet: [CHUA_RO], tep: [], thao_luan: [], so_thao_luan: CHUA_RO, so_dinh_kem_thao_luan: CHUA_RO });
          if (++loiLienTiep >= 3) {
            document.title = `DỪNG ở ${i + 1}/${tong}: Base không phản hồi, chạy lại sau`;
            console.log("Dừng vì 3 đề xuất liền không nạp được; không tải tệp để khỏi thay bản cũ bằng bản thiếu.");
            return "";
          }
          continue;
        }
        loiLienTiep = 0;
        const { ma, ct, tep } = kq;
        truoc = ma;
        if (kq.tongTL !== null && kq.co < kq.tongTL) canhBao.push(`Mục ${i + 1} (${tieuDe}): chỉ đọc được ${kq.co}/${kq.tongTL} thảo luận.`);
        const moc = ngayIso(ct.thoi_gian_tao);
        if (TU_NGAY && moc && moc < TU_NGAY) {
          console.log(`${i + 1}/${tong} bỏ qua (tạo ${moc}): ${tieuDe}`);
          continue;
        }
        if (CHE_DO === "tep") canTai.push({ id: ma, tieu_de: tieuDe, tep: layTep(tieuDe) });
        yeuCau.push({ ...ct, id: ma, link: `${goc}/home?request=${encodeURIComponent(ma)}`, tep });
        console.log(`${i + 1}/${tong} ${tieuDe} (${ct.so_thao_luan} thảo luận, ${tep.length} tệp)`);
      } catch (loi) {
        canhBao.push(`Mục ${i + 1} (${tieuDe}): lỗi ${loi && loi.message ? loi.message : loi}`);
      }
    }
    document.title = tieuDeTrang;
    if (!yeuCau.length) {
      console.log("Không đọc được đề xuất nào; không tải tệp.");
      return "";
    }

    const luuJson = (chuoiJson, tenTep) => {
      try {
        const blob = new Blob([chuoiJson], { type: "application/json;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const theA = document.createElement("a");
        theA.href = url;
        theA.download = tenTep;
        document.body.appendChild(theA);
        theA.click();
        theA.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (_) {
        // Nếu trình duyệt chặn tải tự động, người dùng sao chép trực tiếp chuỗi JSON trả về.
      }
      return chuoiJson;
    };

    if (CHE_DO === "tep") {
      const d = new Date(Date.now());
      const luot = [d.getFullYear(), d.getMonth() + 1, d.getDate(), d.getHours(), d.getMinutes(), d.getSeconds()]
        .map((x) => String(x).padStart(2, "0")).join("");
      const hangDoi = [];
      const sach = (s) => String(s).normalize("NFC").toLowerCase().replace(/[<>:"/\\|?*_\x00-\x1f]+/g, "").replace(/^[ .]+|[ .]+$/g, "");
      const duoiCua = (ten) => (/\.[A-Za-z0-9]{1,8}$/.exec(ten) || [""])[0].toLowerCase();
      const khopCo = (t, byte) => {
        if (t.byte > 0) return byte === t.byte;
        const m = /^([\d.]+)\s*(B|KB|MB|GB)$/.exec(String(t.dung_luong || "").trim());
        return !!m && Math.abs(byte / 1024 ** ["B", "KB", "MB", "GB"].indexOf(m[2]) - Number(m[1])) < (m[1].includes(".") ? 0.011 : 1.001);
      };
      let boQua = 0;
      const can = canTai.map((m) => {
        const thay = new Set();
        const tep = m.tep.filter((t) => {
          const khoa = [sach(t.ten), t.byte || t.dung_luong].join("|");
          const co = thay.has(khoa) || DA_TAI.some(([id, duoi, byte, ten]) => String(id) === String(m.id) && duoi === duoiCua(t.ten) &&
            khopCo(t, byte) && (!ten || sach(t.ten).startsWith(sach(ten))));
          thay.add(khoa);
          if (co) boQua++;
          return !co;
        });
        return { ...m, tep };
      }).filter((m) => m.tep.length);
      const muc = can.map((m) => ({ id: m.id, tieu_de: m.tieu_de, tep: m.tep.map((t, k) => {
        const duoi = /\.[A-Za-z0-9]{1,8}$/.exec(t.ten);
        const maTep = `BR_${luot}_${m.id}_${String(k + 1).padStart(2, "0")}${duoi ? duoi[0] : ""}`;
        t.link.searchParams.set("name", maTep);
        hangDoi.push(t);
        return { ma: maTep, ten: t.ten, nguon: t.nguon, byte: t.byte, dung_luong: t.dung_luong };
      }) }));
      const ke = luuJson(JSON.stringify({ schema: "base_tep.v1", luot, nguon: goc, muc, canh_bao: canhBao }, null, 2),
        `base_tep_${luot}.json`);
      for (let k = 0; k < hangDoi.length; k++) {
        const t = hangDoi[k];
        document.title = `Tải tệp ${k + 1}/${hangDoi.length} · Base Request`;
        const khung = document.createElement("iframe"); // khung ẩn: lỗi của một tệp không làm mất trang
        khung.hidden = true;
        khung.src = t.link.href;
        document.body.appendChild(khung);
        const mb = /^([\d.]+)\s*MB/.exec(t.dung_luong);
        const byte = t.byte || (mb ? Number(mb[1]) * 1048576 : 0);
        await ngu(Math.max(1000, byte / 5000)); // giãn theo dung lượng (~5 MB/giây) để không dồn tải lên máy chủ
      }
      document.title = `Đã gọi tải ${hangDoi.length} tệp (bỏ qua ${boQua} tệp đã có) · chờ Chrome tải xong rồi về app bấm Xếp tệp`;
      console.log(`Tải ${hangDoi.length} tệp mới, bỏ qua ${boQua} tệp đã có trên máy hoặc trùng nhau.`);
      return ke;
    }
    return luuJson(JSON.stringify(
      { schema: "base_request.v2", ngay_lay: ngayLay, nguon: goc, yeu_cau: yeuCau, canh_bao: canhBao }, null, 2),
      `base_request_${ngayLay.slice(0, 10)}.json`);
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { phanTichChiTiet }; // để kiểm thử bằng Node
    return;
  }
  if (typeof document === "undefined") return;
  return chay();
})();
