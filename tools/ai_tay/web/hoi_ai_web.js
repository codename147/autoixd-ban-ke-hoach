/* Hộp thoại dùng chung "Hỏi AI qua web" — Phương án B (mỗi bước một màn).
 * Không dùng script/style nội tuyến (CSP), không dùng innerHTML hay eval.
 * Tuỳ chọn thêm: ghiChuNguon (mảng chuỗi, hiện ở bước 1); kiem() trả thêm hàm nhan
 * thì kết quả khớp chỉ được ghi khi bấm "Nhận kết quả vào bảng".
 */
(function (global) {
  "use strict";

  var TEN_HIEN_THI = "Hỏi AI qua web";
  var hopThoaiDangMo = null;

  function taoPhanTu(the, lop, chu) {
    var el = document.createElement(the);
    if (lop) {
      el.className = lop;
    }
    if (chu !== undefined && chu !== null) {
      el.textContent = String(chu);
    }
    return el;
  }

  function xoaCon(nut) {
    while (nut.firstChild) {
      nut.removeChild(nut.firstChild);
    }
  }

  function dinhDangKichThuoc(soByte) {
    if (typeof soByte !== "number" || !isFinite(soByte) || soByte < 0) {
      return "";
    }
    if (soByte < 1024) {
      return Math.round(soByte) + " B";
    }
    if (soByte < 1024 * 1024) {
      return Math.round(soByte / 1024) + " KB";
    }
    return (soByte / (1024 * 1024)).toFixed(1).replace(".", ",") + " MB";
  }

  function chuanHoaTep(muc) {
    if (typeof muc === "string") {
      return { ten: muc, moTa: "" };
    }
    if (!muc || typeof muc !== "object") {
      return { ten: "", moTa: "" };
    }
    var ten = muc.ten_tep || muc.tenTep || muc.ten || muc.duong_dan || muc.duongDan || "";
    var phan = [];
    var soTrang = muc.so_trang !== undefined ? muc.so_trang : muc.soTrang;
    if (typeof soTrang === "number" && isFinite(soTrang) && soTrang > 0) {
      phan.push(soTrang + " trang");
    }
    var kichThuoc = muc.kich_thuoc_byte !== undefined ? muc.kich_thuoc_byte : muc.kichThuocByte;
    var chuoiKichThuoc = dinhDangKichThuoc(kichThuoc);
    if (chuoiKichThuoc) {
      phan.push(chuoiKichThuoc);
    }
    var ghiChu = muc.ghi_chu || muc.ghiChu || muc.mo_ta || muc.moTa || "";
    if (ghiChu) {
      phan.push(String(ghiChu));
    }
    if (muc.ton_tai === false || muc.tonTai === false) {
      phan.push("không tìm thấy tệp");
    }
    return {
      ten: String(ten),
      moTa: phan.join(" · ")
    };
  }

  function chepVanBan(vanBan, oNhap) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(vanBan).then(
        function () { return true; },
        function () { return chepDuPhong(oNhap); }
      );
    }
    return Promise.resolve(chepDuPhong(oNhap));
  }

  function chepDuPhong(oNhap) {
    if (!oNhap) {
      return false;
    }
    oNhap.focus();
    oNhap.select();
    try {
      return Boolean(document.execCommand("copy"));
    } catch (_err) {
      return false;
    }
  }

  function moHopThoaiHoiAi(tuyChon) {
    var cauHinh = tuyChon && typeof tuyChon === "object" ? tuyChon : {};
    var tieuDePhu = typeof cauHinh.tieuDe === "string" ? cauHinh.tieuDe.trim() : "";
    var cauLenh = typeof cauHinh.cauLenh === "string" ? cauHinh.cauLenh : "";
    var maPhien = cauHinh.maPhien !== undefined && cauHinh.maPhien !== null
      ? String(cauHinh.maPhien).trim()
      : "";
    var danhSachTep = Array.isArray(cauHinh.danhSachTep)
      ? cauHinh.danhSachTep.map(chuanHoaTep).filter(function (t) { return t.ten !== ""; })
      : [];
    var kiem = typeof cauHinh.kiem === "function" ? cauHinh.kiem : null;
    var canhBaoNguon = Array.isArray(cauHinh.canhBaoNguon) ? cauHinh.canhBaoNguon : [];
    var ghiChuNguon = Array.isArray(cauHinh.ghiChuNguon)
      ? cauHinh.ghiChuNguon.filter(function (dong) { return !canhBaoNguon.includes(dong); }) : [];

    if (hopThoaiDangMo && typeof hopThoaiDangMo.dong === "function") {
      hopThoaiDangMo.dong();
    }

    var buocHienTai = 1;
    var dangKiem = false;
    var daDong = false;
    var henGioChep = null;
    var phanTuTruocDo = document.activeElement;

    var overlay = taoPhanTu("div", "hai-overlay");
    overlay.setAttribute("role", "presentation");

    var dialog = taoPhanTu("div", "hai-dialog");
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    var idTieuDe = "hai-tieu-de-" + String(Date.now());
    dialog.setAttribute("aria-labelledby", idTieuDe);

    /* ---------- Đầu hộp thoại ---------- */
    var head = taoPhanTu("div", "hai-head");
    var topRow = taoPhanTu("div", "hai-top");
    var tieuDe = taoPhanTu(
      "h2",
      "hai-title",
      tieuDePhu ? TEN_HIEN_THI + " — " + tieuDePhu : TEN_HIEN_THI
    );
    tieuDe.id = idTieuDe;

    var nutDong = taoPhanTu("button", "hai-close", "×");
    nutDong.type = "button";
    nutDong.setAttribute("aria-label", "Đóng hộp thoại");

    topRow.appendChild(tieuDe);
    topRow.appendChild(nutDong);
    head.appendChild(topRow);

    var thanhPhien = taoPhanTu("div", "hai-session-bar");
    var thanhPhienTrai = taoPhanTu("div", "hai-session-left");
    thanhPhienTrai.appendChild(taoPhanTu("span", "hai-session-label", "Mã phiên:"));
    thanhPhienTrai.appendChild(taoPhanTu("code", "hai-session-code", maPhien || "(chưa có)"));
    thanhPhien.appendChild(thanhPhienTrai);
    thanhPhien.appendChild(
      taoPhanTu("span", "hai-session-note", "Luôn giữ mã này trong suốt 3 bước")
    );
    head.appendChild(thanhPhien);
    dialog.appendChild(head);

    /* ---------- Thanh chọn 3 bước (Phương án B) ---------- */
    var navSteps = taoPhanTu("nav", "hai-steps");
    navSteps.setAttribute("aria-label", "Các bước " + TEN_HIEN_THI);

    var cacTab = [];
    var nhanTab = [
      { so: 1, ten: "Tệp đính kèm" },
      { so: 2, ten: "Chép câu lệnh" },
      { so: 3, ten: "Dán & Kiểm" }
    ];
    nhanTab.forEach(function (muc) {
      var tab = taoPhanTu("button", "hai-tab");
      tab.type = "button";
      tab.appendChild(taoPhanTu("span", "hai-step-dot", String(muc.so)));
      tab.appendChild(taoPhanTu("span", "", muc.ten));
      tab.addEventListener("click", function () {
        chuyenBuoc(muc.so);
      });
      cacTab.push(tab);
      navSteps.appendChild(tab);
    });
    dialog.appendChild(navSteps);

    /* ---------- Thân hộp thoại (mỗi bước một màn) ---------- */
    var body = taoPhanTu("div", "hai-body");

    /* Màn 1: Tệp đính kèm + cảnh báo dữ liệu rời máy */
    var man1 = taoPhanTu("section", "hai-pane");
    var head1 = taoPhanTu("div", "hai-step-heading");
    head1.appendChild(taoPhanTu("span", "hai-step-num", "1"));
    head1.appendChild(taoPhanTu("h3", "", "Kiểm tra tệp cần đính kèm"));
    man1.appendChild(head1);

    var hopCanhBao = taoPhanTu("div", "hai-warn-box");
    hopCanhBao.setAttribute("role", "note");
    hopCanhBao.appendChild(taoPhanTu("strong", "", "Lưu ý dữ liệu rời máy:"));
    var noiDungCanhBao = danhSachTep.length > 0
      ? "Câu lệnh và " + danhSachTep.length + " tệp bên dưới sẽ rời khỏi máy tính này khi bạn dán hoặc tải lên trang web AI bên ngoài. Phần mềm không tự gửi dữ liệu đi."
      : "Câu lệnh bạn chép sẽ rời khỏi máy tính này khi bạn dán lên trang web AI bên ngoài. Phần mềm không tự gửi dữ liệu đi.";
    hopCanhBao.appendChild(taoPhanTu("span", "", noiDungCanhBao));
    man1.appendChild(hopCanhBao);

    if (canhBaoNguon.length > 0) {
      var hopNguon = taoPhanTu("div", "hai-warn-box");
      hopNguon.setAttribute("role", "alert");
      hopNguon.appendChild(taoPhanTu("strong", "", "Cảnh báo về nguồn dữ liệu"));
      var dsCanhBao = taoPhanTu("ul", "hai-file-list");
      canhBaoNguon.forEach(function (dong) {
        dsCanhBao.appendChild(taoPhanTu("li", "", dong));
      });
      hopNguon.appendChild(dsCanhBao);
      man1.appendChild(hopNguon);
    }

    if (ghiChuNguon.length > 0 || canhBaoNguon.length > 0) {
      man1.appendChild(
        taoPhanTu(
          "p",
          "hai-step-desc",
          "Nội dung nguồn nằm ngay trong câu lệnh nên cũng rời máy khi bạn dán (kể cả giá trị đã tự tổng hợp, có thể lấy từ phần bị cắt hoặc bị bỏ):"
        )
      );
      var dsNguon = taoPhanTu("ul", "hai-file-list");
      ghiChuNguon.forEach(function (dong) {
        var li = taoPhanTu("li");
        li.appendChild(taoPhanTu("span", "hai-file-name", dong));
        dsNguon.appendChild(li);
      });
      man1.appendChild(dsNguon);
    }

    if (danhSachTep.length > 0) {
      man1.appendChild(
        taoPhanTu(
          "p",
          "hai-step-desc",
          "Chuẩn bị sẵn " + danhSachTep.length + " tệp sau để đính kèm khi mở trang web AI:"
        )
      );
      var dsUl = taoPhanTu("ul", "hai-file-list");
      danhSachTep.forEach(function (tep) {
        var li = taoPhanTu("li");
        li.appendChild(taoPhanTu("span", "hai-file-name", tep.ten));
        if (tep.moTa) {
          li.appendChild(taoPhanTu("span", "hai-file-meta", tep.moTa));
        }
        dsUl.appendChild(li);
      });
      man1.appendChild(dsUl);
      man1.appendChild(
        taoPhanTu(
          "p",
          "hai-file-hint",
          "Mẹo: Nếu trang web AI báo tệp PDF quá lớn hoặc đọc thiếu, hãy chia nhỏ PDF theo từng cụm trang rồi gửi lại."
        )
      );
    } else {
      man1.appendChild(
        taoPhanTu(
          "p",
          "hai-step-desc",
          "Không có tệp đính kèm — bạn chỉ cần chuyển sang Bước 2 để chép câu lệnh."
        )
      );
    }
    body.appendChild(man1);

    /* Màn 2: Chép câu lệnh */
    var man2 = taoPhanTu("section", "hai-pane");
    man2.hidden = true;
    var head2 = taoPhanTu("div", "hai-step-heading");
    head2.appendChild(taoPhanTu("span", "hai-step-num", "2"));
    head2.appendChild(taoPhanTu("h3", "", "Chép câu lệnh sang trang web AI"));
    man2.appendChild(head2);

    var moTa2 = danhSachTep.length > 0
      ? "Bấm Chép câu lệnh, mở trang web AI bạn đang dùng, đính kèm " + danhSachTep.length + " tệp ở Bước 1 rồi dán câu lệnh này vào."
      : "Bấm Chép câu lệnh, mở trang web AI bạn đang dùng rồi dán câu lệnh này vào.";
    man2.appendChild(taoPhanTu("p", "hai-step-desc", moTa2));

    var oCauLenh = taoPhanTu("textarea", "hai-textarea");
    oCauLenh.readOnly = true;
    oCauLenh.value = cauLenh;
    oCauLenh.setAttribute("aria-label", "Câu lệnh gửi AI");
    man2.appendChild(oCauLenh);

    var hangChep = taoPhanTu("div", "hai-row-actions");
    var nutChep = taoPhanTu("button", "hai-btn hai-btn-primary", "Chép câu lệnh");
    nutChep.type = "button";
    var thongBaoChep = taoPhanTu("span", "hai-feedback");
    thongBaoChep.setAttribute("aria-live", "polite");
    hangChep.appendChild(nutChep);
    hangChep.appendChild(thongBaoChep);
    man2.appendChild(hangChep);
    body.appendChild(man2);

    /* Màn 3: Dán câu trả lời & Kiểm */
    var man3 = taoPhanTu("section", "hai-pane");
    man3.hidden = true;
    var head3 = taoPhanTu("div", "hai-step-heading");
    head3.appendChild(taoPhanTu("span", "hai-step-num", "3"));
    head3.appendChild(taoPhanTu("h3", "", "Dán câu trả lời của AI và kiểm"));
    man3.appendChild(head3);

    man3.appendChild(
      taoPhanTu(
        "p",
        "hai-step-desc",
        "Chép nguyên văn câu trả lời từ trang web AI (kể cả phần chữ dẫn đầu hoặc khung ```json) rồi dán vào ô dưới đây."
      )
    );

    var oTraLoi = taoPhanTu("textarea", "hai-textarea");
    oTraLoi.placeholder = "Dán câu trả lời của AI vào đây...";
    oTraLoi.setAttribute("aria-label", "Câu trả lời của AI");
    man3.appendChild(oTraLoi);
    var oTep = taoPhanTu("input", "");
    oTep.type = "file";
    oTep.accept = ".json,.txt";
    oTep.setAttribute("aria-label", "Hoặc tải tệp câu trả lời (.json, .txt)");
    oTep.addEventListener("change", function () {
      if (oTep.files[0]) oTep.files[0].text().then(function (chu) {
        oTraLoi.value = chu;
        oTraLoi.dispatchEvent(new Event("input", { bubbles: true }));
      });
    });
    man3.appendChild(oTep);

    var hangKiem = taoPhanTu("div", "hai-row-actions");
    var nutKiem = taoPhanTu("button", "hai-btn hai-btn-primary", "Kiểm câu trả lời");
    nutKiem.type = "button";
    hangKiem.appendChild(nutKiem);
    man3.appendChild(hangKiem);

    var vungKetQua = taoPhanTu("div", "hai-result");
    vungKetQua.setAttribute("aria-live", "polite");
    man3.appendChild(vungKetQua);
    body.appendChild(man3);

    dialog.appendChild(body);

    /* ---------- Chân hộp thoại (Quay lại / Tiếp) ---------- */
    var foot = taoPhanTu("div", "hai-foot");
    var nhanBuoc = taoPhanTu("span", "hai-foot-info", "Bước 1 / 3");
    var nhomNutChan = taoPhanTu("div", "hai-foot-btns");

    var nutQuayLai = taoPhanTu("button", "hai-btn hai-btn-ghost", "← Quay lại");
    nutQuayLai.type = "button";
    nutQuayLai.disabled = true;

    var nutTiep = taoPhanTu("button", "hai-btn hai-btn-primary", "Tiếp: Chép câu lệnh →");
    nutTiep.type = "button";

    nhomNutChan.appendChild(nutQuayLai);
    nhomNutChan.appendChild(nutTiep);
    foot.appendChild(nhanBuoc);
    foot.appendChild(nhomNutChan);
    dialog.appendChild(foot);

    overlay.appendChild(dialog);

    /* ---------- Điều hướng 3 bước ---------- */
    var cacMan = [man1, man2, man3];

    function chuyenBuoc(buoc) {
      buocHienTai = Math.max(1, Math.min(3, buoc));
      cacMan.forEach(function (man, chiSo) {
        man.hidden = (chiSo + 1) !== buocHienTai;
      });
      cacTab.forEach(function (tab, chiSo) {
        if ((chiSo + 1) === buocHienTai) {
          tab.setAttribute("aria-current", "step");
        } else {
          tab.removeAttribute("aria-current");
        }
      });
      nhanBuoc.textContent = "Bước " + buocHienTai + " / 3";
      nutQuayLai.disabled = buocHienTai === 1;
      nutTiep.hidden = buocHienTai === 3;
      if (buocHienTai === 1) {
        nutTiep.textContent = "Tiếp: Chép câu lệnh →";
      } else if (buocHienTai === 2) {
        nutTiep.textContent = "Tiếp: Dán & Kiểm →";
      }
    }

    /* ---------- Hiển thị 4 trạng thái kiểm ---------- */
    function hienThiKetQua(ketQua, vanBanDaKiem, daXacNhanKhongMa) {
      xoaCon(vungKetQua);
      if (!ketQua || typeof ketQua !== "object") {
        hienThiKetQua({
          trang_thai: "sai_dang",
          thong_bao: "Bộ kiểm không trả về kết quả hợp lệ."
        }, vanBanDaKiem, false);
        return;
      }

      var trangThai = ketQua.trang_thai;
      var thongBao = ketQua.thong_bao !== undefined && ketQua.thong_bao !== null
        ? String(ketQua.thong_bao)
        : "";

      if (trangThai === "khop") {
        var hopKhop = taoPhanTu("div", "hai-result-box hai-good");
        var dauKhop = taoPhanTu("div", "hai-result-head");
        dauKhop.appendChild(taoPhanTu("span", "hai-pill hai-good", "Nhận được"));
        var nhan = typeof ketQua.nhan === "function" ? ketQua.nhan : null;
        var tieuDeKhop = daXacNhanKhongMa
          ? (nhan ? "Đọc được (đã xác nhận)" : "Đã nhận kết quả (đã xác nhận)")
          : (maPhien ? "Khớp mã phiên " + maPhien : "Đã nhận kết quả");
        dauKhop.appendChild(taoPhanTu("span", "hai-result-title", tieuDeKhop));
        hopKhop.appendChild(dauKhop);
        hopKhop.appendChild(
          taoPhanTu(
            "div",
            "hai-result-text",
            thongBao || "Câu trả lời hợp lệ và đã được nhận."
          )
        );
        var hanhDongKhop = taoPhanTu("div", "hai-result-actions");
        var nutHoanTat = taoPhanTu("button", "hai-btn hai-btn-primary", "Đóng");
        nutHoanTat.type = "button";
        nutHoanTat.addEventListener("click", dong);
        if (nhan) {
          var nutNhan = taoPhanTu("button", "hai-btn hai-btn-primary", "Nhận kết quả vào bảng");
          nutNhan.type = "button";
          var daNhan = taoPhanTu("span", "hai-feedback");
          nutNhan.addEventListener("click", function () {
            nutNhan.disabled = true;
            nhan();
            daNhan.textContent = "Đã nhận vào bảng";
          });
          nutHoanTat.className = "hai-btn hai-btn-ghost";
          hanhDongKhop.appendChild(nutNhan);
          hanhDongKhop.appendChild(daNhan);
        }
        hanhDongKhop.appendChild(nutHoanTat);
        hopKhop.appendChild(hanhDongKhop);
        vungKetQua.appendChild(hopKhop);
        return;
      }

      if (trangThai === "phien_khac") {
        /* CHẶN HẲN: tuyệt đối không có nút cho qua */
        var hopKhac = taoPhanTu("div", "hai-result-box hai-bad");
        var dauKhac = taoPhanTu("div", "hai-result-head");
        dauKhac.appendChild(taoPhanTu("span", "hai-pill hai-bad", "Bị chặn"));
        dauKhac.appendChild(
          taoPhanTu("span", "hai-result-title", "Mã của phiên khác — Dán nhầm phiên")
        );
        hopKhac.appendChild(dauKhac);
        hopKhac.appendChild(
          taoPhanTu(
            "div",
            "hai-result-text",
            thongBao || "Câu trả lời mang mã của phiên khác. Hệ thống chặn để tránh trộn dữ liệu giữa hai lần làm việc."
          )
        );
        hopKhac.appendChild(
          taoPhanTu(
            "div",
            "hai-result-sub",
            maPhien
              ? "Hãy quay lại đúng cuộc trò chuyện có mã " + maPhien + " và chép lại câu trả lời."
              : "Hãy quay lại đúng cuộc trò chuyện của phiên hiện tại và chép lại câu trả lời."
          )
        );
        vungKetQua.appendChild(hopKhac);
        return;
      }

      if (trangThai === "khong_co_ma") {
        var hopKhongMa = taoPhanTu("div", "hai-result-box hai-warn");
        var dauKhongMa = taoPhanTu("div", "hai-result-head");
        dauKhongMa.appendChild(taoPhanTu("span", "hai-pill hai-warn", "Cần xác nhận"));
        dauKhongMa.appendChild(
          taoPhanTu("span", "hai-result-title", "Câu trả lời không có mã phiên")
        );
        hopKhongMa.appendChild(dauKhongMa);
        hopKhongMa.appendChild(
          taoPhanTu(
            "div",
            "hai-result-text",
            thongBao || "Câu trả lời không ghi lại mã phiên. Hãy kiểm tra chắc chắn đây là câu trả lời vừa tạo cho phiên này."
          )
        );
        var hanhDongKhongMa = taoPhanTu("div", "hai-result-actions");
        var nutXacNhan = taoPhanTu(
          "button",
          "hai-btn hai-btn-warn",
          "Tôi xác nhận đúng phiên này, vẫn nhận"
        );
        nutXacNhan.type = "button";
        nutXacNhan.addEventListener("click", function () {
          if (dangKiem) {
            return;
          }
          nutXacNhan.disabled = true;
          thucHienKiem(vanBanDaKiem, true);
        });
        hanhDongKhongMa.appendChild(nutXacNhan);
        hopKhongMa.appendChild(hanhDongKhongMa);
        vungKetQua.appendChild(hopKhongMa);
        return;
      }

      /* sai_dang (hoặc trạng thái không hợp lệ khác) */
      var laSaiDang = trangThai === "sai_dang";
      var hopSai = taoPhanTu("div", "hai-result-box hai-bad");
      var dauSai = taoPhanTu("div", "hai-result-head");
      dauSai.appendChild(taoPhanTu("span", "hai-pill hai-bad", "Sai dạng"));
      dauSai.appendChild(
        taoPhanTu("span", "hai-result-title", "Không đọc được câu trả lời")
      );
      hopSai.appendChild(dauSai);
      hopSai.appendChild(
        taoPhanTu(
          "div",
          "hai-result-text",
          thongBao || (laSaiDang ? "Câu trả lời không đúng định dạng yêu cầu." : "Trạng thái kiểm không hợp lệ.")
        )
      );
      hopSai.appendChild(
        taoPhanTu(
          "div",
          "hai-result-sub",
          "Hãy chép lại trọn vẹn câu trả lời từ trang web AI, hoặc nhắn AI trả lời lại đúng mẫu trong câu lệnh."
        )
      );
      vungKetQua.appendChild(hopSai);
    }

    function thucHienKiem(vanBan, daXacNhanKhongMa) {
      if (dangKiem) {
        return;
      }
      if (!kiem) {
        hienThiKetQua({
          trang_thai: "sai_dang",
          thong_bao: "Chưa truyền hàm kiểm câu trả lời."
        }, vanBan, false);
        return;
      }
      dangKiem = true;
      nutKiem.disabled = true;
      nutKiem.textContent = "Đang kiểm...";

      Promise.resolve()
        .then(function () {
          return kiem(vanBan, Boolean(daXacNhanKhongMa));
        })
        .then(function (ketQua) {
          if (daDong) {
            return;
          }
          hienThiKetQua(ketQua, vanBan, Boolean(daXacNhanKhongMa));
        })
        .catch(function (loi) {
          if (daDong) {
            return;
          }
          var thongBaoLoi = loi && loi.message ? loi.message : String(loi || "Lỗi khi kiểm câu trả lời.");
          hienThiKetQua({
            trang_thai: "sai_dang",
            thong_bao: thongBaoLoi
          }, vanBan, false);
        })
        .then(function () {
          dangKiem = false;
          if (!daDong) {
            nutKiem.disabled = false;
            nutKiem.textContent = "Kiểm câu trả lời";
          }
        });
    }

    /* ---------- Sự kiện ---------- */
    nutChep.addEventListener("click", function () {
      chepVanBan(oCauLenh.value, oCauLenh).then(function (ok) {
        if (daDong) {
          return;
        }
        thongBaoChep.textContent = ok
          ? "Đã chép câu lệnh"
          : "Không tự chép được — hãy bấm Ctrl+C trong ô câu lệnh";
        if (henGioChep) {
          clearTimeout(henGioChep);
        }
        henGioChep = setTimeout(function () {
          if (!daDong) {
            thongBaoChep.textContent = "";
          }
        }, 2500);
      });
    });

    nutKiem.addEventListener("click", function () {
      thucHienKiem(oTraLoi.value, false);
    });

    oTraLoi.addEventListener("input", function () {
      if (vungKetQua.firstChild) {
        xoaCon(vungKetQua);
      }
    });

    nutQuayLai.addEventListener("click", function () {
      chuyenBuoc(buocHienTai - 1);
    });

    nutTiep.addEventListener("click", function () {
      chuyenBuoc(buocHienTai + 1);
    });

    nutDong.addEventListener("click", dong);

    function xuLyPhim(ev) {
      if (ev.key === "Escape") {
        ev.preventDefault();
        dong();
      }
    }

    function dong() {
      if (daDong) {
        return;
      }
      daDong = true;
      if (henGioChep) {
        clearTimeout(henGioChep);
        henGioChep = null;
      }
      document.removeEventListener("keydown", xuLyPhim);
      if (overlay.parentNode) {
        overlay.parentNode.removeChild(overlay);
      }
      if (hopThoaiDangMo && hopThoaiDangMo.dong === dong) {
        hopThoaiDangMo = null;
      }
      if (phanTuTruocDo && typeof phanTuTruocDo.focus === "function") {
        try {
          phanTuTruocDo.focus();
        } catch (_err) {
          /* bỏ qua nếu phần tử cũ không còn trên trang */
        }
      }
    }

    document.addEventListener("keydown", xuLyPhim);
    document.body.appendChild(overlay);
    chuyenBuoc(1);
    nutTiep.focus();
    /* Trong iframe tự giãn cao, lớp phủ canh giữa cả iframe: cuộn trang cha tới hộp thoại. */
    var khung = global.frameElement;
    if (khung) {
      var oHop = dialog.getBoundingClientRect();
      var lech = khung.getBoundingClientRect().top + oHop.top + oHop.height / 2 - global.parent.innerHeight / 2;
      global.parent.scrollBy({ top: lech, behavior: "instant" });
    }

    hopThoaiDangMo = { dong: dong };
    return hopThoaiDangMo;
  }

  global.moHopThoaiHoiAi = moHopThoaiHoiAi;
})(typeof window !== "undefined" ? window : globalThis);
