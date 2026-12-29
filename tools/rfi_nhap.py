"""Tạo nháp phiếu RFI / Đề xuất, kiểm checklist hồ sơ đính kèm và xuất bản sạch (.md / .docx)."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
from xml.sax.saxutils import escape as xml_escape
from zipfile import ZIP_DEFLATED, ZipFile

SCHEMA_RFI = "rfi_nhap.v1"
LOAI_PHIEU = ("rfi", "nghiem_thu_k95", "de_xuat_vat_tu", "trinh_duyet")
TEN_LOAI = {
    "rfi": "Phiếu yêu cầu làm rõ kỹ thuật (RFI)",
    "nghiem_thu_k95": "Phiếu rà soát nghiệm thu đắp nền K95",
    "de_xuat_vat_tu": "Phiếu đề xuất vật tư / cắt thép",
    "trinh_duyet": "Phiếu kiểm hồ sơ trình duyệt",
}

CHECKLIST_MAC_DINH: dict[str, tuple[tuple[str, str, tuple[str, ...]], ...]] = {
    "rfi": (
        ("ban_ve", "Bản vẽ trích trang có khoanh vùng nghi vấn", ("ban_ve", "pdf", "dwg", "dxf", "anh", "png")),
        ("chi_dan", "Trích dẫn Chỉ dẫn kỹ thuật / Spec liên quan", ("cdkt", "spec", "chi_dan", "hs-")),
        ("nhat_ky", "Nhật ký hiện trường / biên bản liên quan", ("nhat_ky", "daily_report", "bb", "nk-")),
    ),
    "nghiem_thu_k95": (
        ("bang_k95", "Bảng khối lượng đắp nền K95 đã đối chiếu", ("k95", "khoi_luong", "xlsx", "xlsm")),
        ("thi_nghiem", "Phiếu kết quả thí nghiệm độ chặt", ("thi_nghiem", "las", "do_chat", "pdf")),
        ("trac_ngang", "Trắc ngang / sơ đồ vị trí lớp đắp", ("trac_ngang", "tn", "dwg", "dxf", "pdf")),
    ),
    "de_xuat_vat_tu": (
        ("thong_ke", "Bảng thống kê / phương án cắt thép", ("thep", "cat_thep", "pdx", "xlsx")),
        ("ton_kho", "Bảng tổng hợp vật tư đã nhập / tồn kho", ("ton_kho", "bth", "vat_tu", "xlsx")),
        ("tien_do", "Kế hoạch / tiến độ thi công tương ứng", ("tien_do", "mpp", "ke_hoach")),
    ),
    "trinh_duyet": (
        ("to_trinh", "Tờ trình / phiếu yêu cầu duyệt", ("to_trinh", "de_xuat", "docx", "pdf")),
        ("ho_so_ky_thuat", "Bản vẽ / thuyết minh / bảng tính kèm theo", ("ban_ve", "thuyet_minh", "bang_tinh", "xlsx", "pdf")),
        ("chung_chi", "Chứng chỉ xuất xưởng / kết quả thí nghiệm", ("chung_chi", "co", "cq", "las", "thi_nghiem")),
    ),
}


def _bo_dau_thuong(s: str) -> str:
    import unicodedata

    n = unicodedata.normalize("NFD", s or "")
    n = "".join(ch for ch in n if unicodedata.category(ch) != "Mn")
    return n.replace("đ", "d").replace("Đ", "D").lower()


def kiem_checklist_ho_so(
    loai: str = "trinh_duyet",
    *,
    danh_sach_tep: list[str] | None = None,
    nguon_trich: list[dict] | None = None,
    checklist_tuy_chon: list[dict] | None = None,
) -> dict:
    """Đối chiếu danh sách tệp/nguồn đính kèm với checklist bắt buộc của loại hồ sơ."""
    loai_chuan = loai if loai in LOAI_PHIEU else "trinh_duyet"
    cac_tep = [str(x).strip() for x in (danh_sach_tep or []) if str(x).strip()]
    tep_fold = [(_bo_dau_thuong(t), t) for t in cac_tep]
    the_nguon = [_bo_dau_thuong(str(m.get("id_the") or "") + " " + str(m.get("tieu_de") or "")) for m in (nguon_trich or []) if isinstance(m, dict)]

    chi_tiet: list[dict] = []
    if isinstance(checklist_tuy_chon, list) and checklist_tuy_chon:
        for idx, muc in enumerate(checklist_tuy_chon, 1):
            if not isinstance(muc, dict):
                continue
            ten = str(muc.get("ten") or "").strip()
            if not ten:
                continue
            bat_buoc = bool(muc.get("bat_buoc", True))
            da_co = bool(muc.get("da_co", False))
            chi_tiet.append(
                {
                    "ma": str(muc.get("ma") or f"muc_{idx}"),
                    "ten": ten,
                    "bat_buoc": bat_buoc,
                    "da_co": da_co,
                    "khop": str(muc.get("khop") or ""),
                }
            )
    else:
        for ma, ten, tu_khoa in CHECKLIST_MAC_DINH[loai_chuan]:
            khop = ""
            for f_tep, goc in tep_fold:
                if any(tk in f_tep for tk in tu_khoa):
                    khop = goc
                    break
            if not khop:
                for f_ng in the_nguon:
                    if any(tk in f_ng for tk in tu_khoa):
                        khop = "Có trong nguồn trích dẫn"
                        break
            chi_tiet.append(
                {
                    "ma": ma,
                    "ten": ten,
                    "bat_buoc": True,
                    "da_co": bool(khop),
                    "khop": khop,
                }
            )

    bat_buoc_ds = [m for m in chi_tiet if m["bat_buoc"]]
    con_thieu = [m["ten"] for m in bat_buoc_ds if not m["da_co"]]
    so_dat = sum(1 for m in bat_buoc_ds if m["da_co"])
    return {
        "loai": loai_chuan,
        "du_ho_so": len(con_thieu) == 0,
        "so_dat": so_dat,
        "tong_bat_buoc": len(bat_buoc_ds),
        "con_thieu": con_thieu,
        "chi_tiet": chi_tiet,
    }


def tao_nhap_rfi(
    *,
    tieu_de: str,
    loai: str = "rfi",
    noi_dung: str = "",
    nguon_trich: list[dict] | None = None,
    bat_thuong: list[dict] | None = None,
    k95_lech: list[dict] | None = None,
    danh_sach_tep: list[str] | None = None,
    checklist_tuy_chon: list[dict] | None = None,
    cong_truong: str = "",
    bay_gio: datetime | None = None,
) -> dict:
    """Tạo đối tượng phiếu RFI / Đề xuất nháp giữ nguyên 100% nguồn trích dẫn."""
    tieu_de_sach = (tieu_de or "").strip()
    if not tieu_de_sach:
        raise ValueError("Tiêu đề phiếu RFI / đề xuất không được để trống.")
    loai_chuan = loai if loai in LOAI_PHIEU else "rfi"
    moc = bay_gio or datetime.now()

    nguon_chuan: list[dict] = []
    for idx, m in enumerate(nguon_trich or [], 1):
        if not isinstance(m, dict):
            continue
        nguon_chuan.append(
            {
                "id_the": str(m.get("id_the") or f"NG-{idx}"),
                "loai_nguon": str(m.get("loai_nguon") or ""),
                "tieu_de": str(m.get("tieu_de") or m.get("rel") or ""),
                "doan_trich": str(m.get("doan_trich") or m.get("tom_tat_dong") or ""),
            }
        )

    bt_chuan: list[dict] = []
    for b in bat_thuong or []:
        if not isinstance(b, dict):
            continue
        bt_chuan.append(
            {
                "loai": str(b.get("loai") or ""),
                "ngay": str(b.get("ngay") or ""),
                "mo_ta": str(b.get("mo_ta") or ""),
                "goi_y": list(b.get("goi_y") or []),
            }
        )

    k95_chuan: list[dict] = []
    for d in k95_lech or []:
        if not isinstance(d, dict):
            continue
        k95_chuan.append(
            {
                "coc": str(d.get("coc") or ""),
                "ly_trinh": str(d.get("ly_trinh") or ""),
                "lech_tc_nt": d.get("lech_tc_nt"),
                "lech_tk_nt": d.get("lech_tk_nt"),
            }
        )

    kiem_hs = kiem_checklist_ho_so(
        loai_chuan,
        danh_sach_tep=danh_sach_tep,
        nguon_trich=nguon_chuan,
        checklist_tuy_chon=checklist_tuy_chon,
    )

    ma_phieu = f"{loai_chuan.upper()}-{moc.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
    return {
        "schema": SCHEMA_RFI,
        "id": ma_phieu,
        "loai": loai_chuan,
        "ten_loai": TEN_LOAI[loai_chuan],
        "ngay_tao": moc.strftime("%Y-%m-%d %H:%M"),
        "cong_truong": (cong_truong or "").strip() or "[?]",
        "tieu_de": tieu_de_sach,
        "noi_dung": (noi_dung or "").strip() or "[?]",
        "nguon_trich": nguon_chuan,
        "bat_thuong": bt_chuan,
        "k95_lech": k95_chuan,
        "checklist": kiem_hs,
    }


def xuat_rfi_markdown(nhap: dict) -> str:
    """Kết xuất phiếu RFI / đề xuất sang Markdown sạch (không dấu vết công cụ)."""
    dong = [
        f"# {nhap.get('ten_loai', 'Phiếu đề xuất')}",
        "",
        f"- **Mã phiếu:** {nhap.get('id', '[?]')}",
        f"- **Ngày lập:** {nhap.get('ngay_tao', '[?]')}",
        f"- **Công trường:** {nhap.get('cong_truong', '[?]')}",
        f"- **Tiêu đề:** {nhap.get('tieu_de', '[?]')}",
        "",
        "## 1. Nội dung đề nghị / làm rõ",
        nhap.get("noi_dung", "[?]"),
        "",
    ]

    if nhap.get("bat_thuong"):
        dong.append("## 2. Điểm bất thường từ Sổ tin công trường")
        for b in nhap["bat_thuong"]:
            ngay = f" ({b['ngay']})" if b.get("ngay") else ""
            dong.append(f"- {b.get('mo_ta', '')}{ngay}")
        dong.append("")

    if nhap.get("k95_lech"):
        dong.append("## 3. Đoạn nghiệm thu K95 có chênh lệch")
        for d in nhap["k95_lech"]:
            dong.append(
                f"- Cọc {d.get('coc', '[?]')} ({d.get('ly_trinh', '[?]')}): "
                f"lệch TC–NT = {d.get('lech_tc_nt', '[?]')}% · lệch TK–NT = {d.get('lech_tk_nt', '[?]')}%."
            )
        dong.append("")

    if nhap.get("nguon_trich"):
        dong.append("## Nguồn đối chiếu")
        for m in nhap["nguon_trich"]:
            dong.append(f"- **[{m.get('id_the', '')}]** {m.get('tieu_de', '')}")
            trich = str(m.get("doan_trich") or "").strip()
            if trich:
                for line in trich.splitlines()[:6]:
                    dong.append(f"  > {line}")
        dong.append("")

    cl = nhap.get("checklist") or {}
    chi_tiet = cl.get("chi_tiet") or []
    if chi_tiet:
        trang_thai = "ĐỦ HỒ SƠ" if cl.get("du_ho_so") else f"CÒN THIẾU {len(cl.get('con_thieu') or [])} MỤC"
        dong.append(f"## Hồ sơ đính kèm ({trang_thai})")
        for m in chi_tiet:
            dau = "[x]" if m.get("da_co") else "[ ]"
            khop = f" — {m['khop']}" if m.get("khop") else ""
            dong.append(f"- {dau} {m.get('ten', '')}{khop}")
        dong.append("")

    return "\n".join(dong).strip() + "\n"


def _tao_doan_xml(text: str, *, dam: bool = False, co_chu: int = 22) -> str:
    rpr = f'<w:rPr>{ "<w:b/>" if dam else "" }<w:sz w:val="{co_chu}"/><w:szCs w:val="{co_chu}"/></w:rPr>'
    return f'<w:p><w:r>{rpr}<w:t xml:space="preserve">{xml_escape(text)}</w:t></w:r></w:p>'


def xuat_rfi_docx(nhap: dict, dich: Path) -> Path:
    """Kết xuất phiếu RFI / đề xuất ra tệp .docx OOXML sạch (không metadata cá nhân)."""
    md_lines = xuat_rfi_markdown(nhap).splitlines()
    paragraphs: list[str] = []
    for raw in md_lines:
        line = raw.strip()
        if not line:
            paragraphs.append("<w:p/>")
            continue
        if line.startswith("# "):
            paragraphs.append(_tao_doan_xml(line[2:].strip(), dam=True, co_chu=28))
        elif line.startswith("## "):
            paragraphs.append(_tao_doan_xml(line[3:].strip(), dam=True, co_chu=24))
        else:
            sach = re.sub(r"\*\*(.*?)\*\*", r"\1", line)
            paragraphs.append(_tao_doan_xml(sach, dam=False, co_chu=22))

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        + "".join(paragraphs)
        + "<w:sectPr/></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )

    dich = Path(dich)
    dich.parent.mkdir(parents=True, exist_ok=True)
    tam = dich.with_name(f"{dich.name}.{secrets.token_hex(6)}.tmp")
    try:
        with ZipFile(tam, "w", compression=ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
            zf.writestr("_rels/.rels", rels_xml.encode("utf-8"))
            zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
        tam.replace(dich)
    finally:
        tam.unlink(missing_ok=True)
    return dich


def luu_nhap_rfi(thu_muc: Path, nhap: dict, kiem_duong_dan=None) -> Path:
    goc = kiem_duong_dan(thu_muc) if kiem_duong_dan else Path(thu_muc).resolve()
    goc.mkdir(parents=True, exist_ok=True)
    ma = re.sub(r"[^A-Za-z0-9._-]", "_", str(nhap.get("id") or "RFI"))
    dich = goc / f"{ma}.json"
    if kiem_duong_dan:
        dich = kiem_duong_dan(dich)
    tam = dich.with_name(f"{dich.name}.{secrets.token_hex(6)}.tmp")
    try:
        with tam.open("x", encoding="utf-8") as stream:
            json.dump(nhap, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        tam.replace(dich)
    finally:
        tam.unlink(missing_ok=True)
    return dich


def liet_ke_nhap_rfi(thu_muc: Path, kiem_duong_dan=None) -> list[dict]:
    goc = kiem_duong_dan(thu_muc) if kiem_duong_dan else Path(thu_muc).resolve()
    if not goc.is_dir():
        return []
    ds: list[tuple[int, dict]] = []
    for tep in goc.glob("*.json"):
        if tep.name.startswith("."):
            continue
        try:
            an_toan = kiem_duong_dan(tep) if kiem_duong_dan else tep.resolve()
            if not an_toan.is_file():
                continue
            obj = json.loads(an_toan.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and obj.get("schema") == SCHEMA_RFI:
                ds.append((an_toan.stat().st_mtime_ns, obj))
        except (OSError, ValueError):
            continue
    ds.sort(key=lambda x: x[0], reverse=True)
    return [x[1] for x in ds]
