"""Tự tổng hợp không AI và xuất báo cáo sạch (.docx / .xlsx)."""

from __future__ import annotations

import io
import math
import os
import re
import tempfile
from copy import copy
from pathlib import Path
from xml.dom import Node, minidom
from zipfile import ZipFile

from tools.ooxml import chu_rel, dich_rel

from ._an_toan import (
    TOI_DA_GIAI_NEN_ZIP,
    doc_phan_zip_an_toan,
    kiem_tra_goi_zip_an_toan,
    kiem_tra_xml_an_toan,
)
from .doc_nguon import chuan_hoa_khoa

GIA_TRI_THIEU: str = "[?]"

_RE_THE = re.compile(r"\{\{\s*([^{}\r\n]+?)\s*\}\}")
_RE_THE_DON = re.compile(r"^\s*\{\{\s*([^{}\r\n]+?)\s*\}\}\s*$")
_RE_SO_THUAN_EXCEL = re.compile(r"^-?(?:0|[1-9]\d*)(?:\.\d+)?$")
_RE_PHAN_XML_DOCX = re.compile(r"^word/(?:document|header\d*|footer\d*|footnotes|endnotes)\.xml$", re.IGNORECASE)
_RE_PHAN_WORD_XML = re.compile(r"^word/[^/]+\.xml$", re.IGNORECASE)
_RE_PHAN_XOA_DOCX = re.compile(
    r"^word/(?:comments(?:extended|ids|extensible)?|people)\.xml(?:\.rels)?$"
    r"|^word/_rels/(?:comments(?:extended|ids|extensible)?|people)\.xml\.rels$",
    re.IGNORECASE,
)
_RE_SHEET_XLSX = re.compile(r"^xl/worksheets/[^/]+\.xml$", re.IGNORECASE)

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_REL_LOAI_XOA_DOCX = {
    "comments",
    "commentsextended",
    "commentsids",
    "commentsextensible",
    "people",
    "person",
}
_PROPS_OOXML = ("docProps/core.xml", "docProps/app.xml", "docProps/custom.xml")
_NHAN_RIENG_TU_DOCX = {
    "author",
    "creator",
    "lastmodifiedby",
    "lastsavedby",
    "lastauthor",
    "company",
    "companyname",
    "manager",
    "hyperlinkbase",
    "template",
    "application",
    "appversion",
    "title",
    "subject",
    "description",
    "keywords",
    "lastprinted",
    "category",
    "comments",
    "contentstatus",
}

def _chuan_ten_the(ten: str) -> str:
    return re.sub(r"\s+", " ", ten).strip()


def _chuan_bang_gia_tri(bang_gia_tri: dict[str, str] | list[dict]) -> dict[str, str]:
    ket_qua: dict[str, str] = {}
    if isinstance(bang_gia_tri, list):
        for muc in bang_gia_tri:
            if isinstance(muc, dict) and "the" in muc:
                ten = _chuan_ten_the(str(muc["the"]))
                ket_qua[ten] = str(muc.get("gia_tri", ""))
    elif isinstance(bang_gia_tri, dict):
        for k, v in bang_gia_tri.items():
            ket_qua[_chuan_ten_the(str(k))] = "" if v is None else str(v)
    return ket_qua


def _doi_dau_phay(bang: dict[str, str]) -> dict[str, str]:
    """Số thuần có phần thập phân đổi '.' thành ',' (chỉ dùng khi ghi dạng chữ)."""
    return {
        k: v.replace(".", ",") if _RE_SO_THUAN_EXCEL.fullmatch(v.strip()) else v
        for k, v in bang.items()
    }


def tong_hop_cung(
    danh_sach_the: list[str],
    nguon_du_lieu: dict | None,
    tham_so_ky: dict | None = None,
) -> list[dict]:
    """Chỉ điền khi tên thẻ trùng nhãn chuẩn hóa và các giá trị nguồn đồng nhất."""
    kho_tra: dict[str, dict[str, str]] = {}

    def nap(du_lieu: dict | None, nhan_nguon: str, ghi_de: bool = False,
            tep_theo_khoa: dict | None = None) -> None:
        if not isinstance(du_lieu, dict):
            return
        for k, v in du_lieu.items():
            if v is None:
                continue
            gia_tri = str(v).strip()
            if not gia_tri:
                continue
            khoa_chuan = chuan_hoa_khoa(str(k))
            if not khoa_chuan:
                continue
            nguon = (tep_theo_khoa or {}).get(k) or f"{nhan_nguon}, mục {k}"
            if ghi_de:
                kho_tra[khoa_chuan] = {gia_tri: nguon}
            else:
                kho_tra.setdefault(khoa_chuan, {}).setdefault(gia_tri, nguon)

    if isinstance(nguon_du_lieu, dict):
        cac_cap = nguon_du_lieu.get("cac_cap_gia_tri")
        ung_vien = nguon_du_lieu.get("ung_vien_theo_khoa")
        if isinstance(ung_vien, dict):
            kho_tra.update(ung_vien)
        elif isinstance(cac_cap, dict):
            nap(cac_cap, "Tệp nguồn", tep_theo_khoa=nguon_du_lieu.get("tep_theo_khoa"))
        else:
            nap(nguon_du_lieu, "Tệp nguồn")

    # Tham số kỳ do người dùng chỉ định trực tiếp được ưu tiên hơn
    nap(tham_so_ky, "Tham số kỳ", ghi_de=True)

    ket_qua: list[dict] = []
    for the_goc in danh_sach_the:
        the = _chuan_ten_the(str(the_goc))
        khoa_the = chuan_hoa_khoa(the)
        cac_gia_tri = kho_tra.get(khoa_the, {})
        thieu = len(cac_gia_tri) != 1
        if len(cac_gia_tri) == 1:
            gia_tri, nguon = next(iter(cac_gia_tri.items()))
        elif len(cac_gia_tri) > 1:
            gia_tri = ""
            nguon = "Nguồn có giá trị khác nhau: " + "; ".join(dict.fromkeys(cac_gia_tri.values()))
        else:
            gia_tri, nguon = GIA_TRI_THIEU, ""

        ket_qua.append(
            {
                "the": the,
                "gia_tri": gia_tri,
                "nguon": nguon,
                "thieu": thieu,
            }
        )

    return ket_qua


def _lay_text_dom(el) -> str:
    return "".join(
        c.data for c in el.childNodes if c.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE)
    )


def _dat_text_dom(dom, el, gia_tri: str, *, giu_xuong_dong: bool = True) -> None:
    for c in list(el.childNodes):
        el.removeChild(c)
    if gia_tri:
        el.appendChild(dom.createTextNode(gia_tri))
    co_khoang_trang = bool(gia_tri) and (
        gia_tri[0].isspace() or gia_tri[-1].isspace() or (giu_xuong_dong and "\n" in gia_tri)
    )
    if co_khoang_trang:
        el.setAttribute("xml:space", "preserve")
    elif el.hasAttribute("xml:space"):
        el.removeAttribute("xml:space")


def _tinh_toan_thay_the_cac_t(ds_t: list, bang: dict[str, str]) -> list[str] | None:
    if not ds_t:
        return None
    cac_doan_text = [_lay_text_dom(t) for t in ds_t]
    toan_bo = "".join(cac_doan_text)
    if "{{" not in toan_bo:
        return None

    cac_khop: list[tuple[int, int, str]] = []
    for m in _RE_THE.finditer(toan_bo):
        ten_the = _chuan_ten_the(m.group(1))
        if ten_the in bang:
            cac_khop.append((m.start(), m.end(), bang[ten_the]))

    if not cac_khop:
        return None

    # Thay từ cuối về đầu để không làm lệch chỉ số của các thẻ trước đó
    vi_tri: list[tuple[int, int]] = []
    pos = 0
    for txt in cac_doan_text:
        vi_tri.append((pos, pos + len(txt)))
        pos += len(txt)

    for bat_dau, ket_thuc, gia_tri_moi in reversed(cac_khop):
        run_dau = -1
        run_cuoi = -1
        for idx, (a, b) in enumerate(vi_tri):
            if run_dau == -1 and a <= bat_dau < b:
                run_dau = idx
            if a < ket_thuc <= b:
                run_cuoi = idx
                break
        if run_dau == -1 or run_cuoi == -1:
            continue

        a_dau, _ = vi_tri[run_dau]
        a_cuoi, _ = vi_tri[run_cuoi]
        tien_to = cac_doan_text[run_dau][: bat_dau - a_dau]
        hau_to = cac_doan_text[run_cuoi][ket_thuc - a_cuoi :]

        if run_dau == run_cuoi:
            cac_doan_text[run_dau] = tien_to + gia_tri_moi + hau_to
        else:
            cac_doan_text[run_dau] = tien_to + gia_tri_moi
            for idx in range(run_dau + 1, run_cuoi):
                cac_doan_text[idx] = ""
            cac_doan_text[run_cuoi] = hau_to

        vi_tri = []
        pos = 0
        for txt in cac_doan_text:
            vi_tri.append((pos, pos + len(txt)))
            pos += len(txt)

    return cac_doan_text


def _thu_thap_t_docx_dom(node, out: list) -> None:
    """Thu thập <w:t> thuộc đoạn văn hiện tại, không chui vào <w:txbxContent> hay <w:p> lồng."""
    for child in node.childNodes:
        if child.nodeType != Node.ELEMENT_NODE:
            continue
        if child.localName in ("txbxContent", "p"):
            continue
        if child.localName == "t" and child.namespaceURI in (_W_NS, None):
            out.append(child)
        else:
            _thu_thap_t_docx_dom(child, out)


def _thay_the_trong_doan_docx_dom(dom, doan, bang: dict[str, str]) -> bool:
    ds_t: list = []
    _thu_thap_t_docx_dom(doan, ds_t)
    cac_doan_text = _tinh_toan_thay_the_cac_t(ds_t, bang)
    if cac_doan_text is None:
        return False

    for elem, txt_tho in zip(ds_t, cac_doan_text):
        txt = txt_tho.replace("\r\n", "\n").replace("\r", "\n")
        if "\n" not in txt:
            _dat_text_dom(dom, elem, txt, giu_xuong_dong=False)
            continue

        cac_dong = txt.split("\n")
        _dat_text_dom(dom, elem, cac_dong[0], giu_xuong_dong=False)
        cha = elem.parentNode
        if cha is None or cha.localName != "r":
            continue

        ns = elem.namespaceURI
        prefix = f"{elem.prefix}:" if elem.prefix else ""
        ref = elem.nextSibling
        for dong_tiep in cac_dong[1:]:
            br = dom.createElementNS(ns, f"{prefix}br") if ns else dom.createElement(f"{prefix}br")
            t_moi = dom.createElementNS(ns, f"{prefix}t") if ns else dom.createElement(f"{prefix}t")
            _dat_text_dom(dom, t_moi, dong_tiep, giu_xuong_dong=False)
            cha.insertBefore(br, ref)
            cha.insertBefore(t_moi, ref)

    return True


def _lam_sach_xml_word_dom(dom) -> bool:
    """Xóa tham chiếu comment và ẩn danh w:author trong phần XML Word."""
    thay_doi = False
    for node in list(dom.getElementsByTagName("*")):
        if node.parentNode is None:
            continue
        if node.localName in ("commentRangeStart", "commentRangeEnd", "commentReference") and node.namespaceURI in (_W_NS, None):
            node.parentNode.removeChild(node)
            thay_doi = True
            continue
        for attr in list(node.attributes.values()):
            ten_local = attr.localName or attr.name.rsplit(":", 1)[-1]
            if ten_local in ("author", "initials") and attr.value != "":
                node.setAttribute(attr.name, "")
                thay_doi = True
    return thay_doi


def _lam_sach_props_ooxml(du_lieu_xml: bytes, ten_phan: str) -> bytes:
    dom = minidom.parseString(kiem_tra_xml_an_toan(du_lieu_xml))
    goc = dom.documentElement
    thay_doi = False
    for node in list(goc.childNodes):
        if node.nodeType != Node.ELEMENT_NODE:
            continue
        nhan = node.getAttribute("name") if node.localName == "property" else (node.localName or "")
        khoa = re.sub(r"[^a-z0-9]", "", nhan.casefold())
        if khoa not in _NHAN_RIENG_TU_DOCX:
            continue
        thay_doi = True
        if ten_phan.endswith("/custom.xml") or node.localName not in ("creator", "lastModifiedBy", "Company", "Manager"):
            node.parentNode.removeChild(node)
        else:
            for con in list(node.childNodes):
                node.removeChild(con)
    return dom.toxml(encoding="UTF-8") if thay_doi else du_lieu_xml


def _don_rels_va_content_types(
    du_lieu_xml: bytes,
    ten_phan: str,
    bo_phan: set[str],
    loai_xoa: set[str],
) -> bytes:
    if not bo_phan and ten_phan == "[Content_Types].xml":
        return du_lieu_xml
    dom = minidom.parseString(kiem_tra_xml_an_toan(du_lieu_xml))
    thay_doi = False
    if ten_phan == "[Content_Types].xml":
        for node in list(dom.documentElement.childNodes):
            if node.nodeType == Node.ELEMENT_NODE and node.localName == "Override":
                part_name = node.getAttribute("PartName").lstrip("/")
                if part_name in bo_phan or part_name.lower() in {p.lower() for p in bo_phan}:
                    node.parentNode.removeChild(node)
                    thay_doi = True
    elif ten_phan.endswith(".rels"):
        chu = chu_rel(ten_phan)
        bo_phan_lower = {p.lower() for p in bo_phan}
        for node in list(dom.documentElement.childNodes):
            if node.nodeType != Node.ELEMENT_NODE or node.localName != "Relationship":
                continue
            loai = node.getAttribute("Type").rsplit("/", 1)[-1].lower()
            noi_bo = node.getAttribute("TargetMode") != "External"
            dich = dich_rel(chu, node.getAttribute("Target")) if noi_bo else ""
            if loai in loai_xoa or (dich and dich.lower() in bo_phan_lower):
                node.parentNode.removeChild(node)
                thay_doi = True
    return dom.toxml(encoding="UTF-8") if thay_doi else du_lieu_xml


def _ghi_zip_nguyen_tu(dich: Path, ghi_fn) -> None:
    dich.parent.mkdir(parents=True, exist_ok=True)
    fd, tam_str = tempfile.mkstemp(dir=dich.parent, prefix=f".{dich.name}.", suffix=".tmp")
    os.close(fd)
    tam = Path(tam_str)
    try:
        tam.unlink(missing_ok=True)
        ghi_fn(tam)
        os.replace(tam, dich)
    finally:
        tam.unlink(missing_ok=True)


def xuat_docx(
    tep_mau: str | Path,
    bang_gia_tri: dict[str, str] | list[dict],
    tep_dich: str | Path,
    *,
    dau_phay_thap_phan: bool = False,
) -> Path:
    """Thay thế thẻ {{...}} trong .docx (body, bảng, header/footer, textbox), hỗ trợ \\n và làm sạch metadata."""
    mau = Path(tep_mau)
    dich = Path(tep_dich)
    bang = _chuan_bang_gia_tri(bang_gia_tri)
    if dau_phay_thap_phan:
        bang = _doi_dau_phay(bang)

    ds_phan = kiem_tra_goi_zip_an_toan(mau, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
    bo_phan = {p for p in ds_phan if _RE_PHAN_XOA_DOCX.match(p)}

    def _ghi(dich_tam: Path) -> None:
        with ZipFile(mau, "r") as goi_doc, ZipFile(dich_tam, "w") as goi_ghi:
            goi_ghi.comment = b""
            for info in goi_doc.infolist():
                ten_phan = info.filename
                if ten_phan in bo_phan:
                    continue
                du_lieu = doc_phan_zip_an_toan(goi_doc, ten_phan, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)

                if _RE_PHAN_WORD_XML.match(ten_phan):
                    dom = minidom.parseString(kiem_tra_xml_an_toan(du_lieu))
                    da_sua = False
                    if _RE_PHAN_XML_DOCX.match(ten_phan):
                        for doan in list(dom.getElementsByTagNameNS(_W_NS, "p")):
                            if _thay_the_trong_doan_docx_dom(dom, doan, bang):
                                da_sua = True
                        if not dom.getElementsByTagNameNS(_W_NS, "p"):
                            # Phòng trường hợp XML thử nghiệm không khai báo namespace chuẩn
                            for doan in list(dom.getElementsByTagName("p")):
                                if _thay_the_trong_doan_docx_dom(dom, doan, bang):
                                    da_sua = True
                    if _lam_sach_xml_word_dom(dom):
                        da_sua = True
                    if da_sua:
                        du_lieu = dom.toxml(encoding="UTF-8")
                elif ten_phan in _PROPS_OOXML:
                    du_lieu = _lam_sach_props_ooxml(du_lieu, ten_phan)
                elif ten_phan == "[Content_Types].xml" or ten_phan.endswith(".rels"):
                    du_lieu = _don_rels_va_content_types(du_lieu, ten_phan, bo_phan, _REL_LOAI_XOA_DOCX)

                goi_ghi.writestr(copy(info), du_lieu)

    _ghi_zip_nguyen_tu(dich, _ghi)
    return dich


def _thu_thap_t_excel_dom(node, out: list) -> None:
    for child in node.childNodes:
        if child.nodeType != Node.ELEMENT_NODE:
            continue
        if child.localName == "rPh":
            continue
        if child.localName == "t":
            out.append(child)
        elif child.localName == "r":
            _thu_thap_t_excel_dom(child, out)


def _thay_the_muc_chuoi_excel(dom, phan_tu_chuoi, bang: dict[str, str]) -> bool:
    ds_t: list = []
    _thu_thap_t_excel_dom(phan_tu_chuoi, ds_t)
    if not ds_t:
        return False
    toan_bo = "".join(_lay_text_dom(t) for t in ds_t)
    if toan_bo.lstrip().startswith("="):
        return False
    cac_doan_text = _tinh_toan_thay_the_cac_t(ds_t, bang)
    if cac_doan_text is None:
        return False
    for elem, txt in zip(ds_t, cac_doan_text):
        _dat_text_dom(dom, elem, txt, giu_xuong_dong=True)
    return True


def _thay_the_shared_strings_xlsx(du_lieu_xml: bytes, bang: dict[str, str]) -> bytes:
    dom = minidom.parseString(kiem_tra_xml_an_toan(du_lieu_xml))
    da_sua = False
    for si in dom.getElementsByTagName("*"):
        if si.localName == "si" and _thay_the_muc_chuoi_excel(dom, si, bang):
            da_sua = True
    return dom.toxml(encoding="UTF-8") if da_sua else du_lieu_xml


def _so_thuan_excel(gia_tri: str) -> str | None:
    """Trả về chuỗi số thuần hợp lệ cho ô số Excel (giữ nguyên mã có số 0 đầu hoặc >15 chữ số dạng chuỗi)."""
    s = gia_tri.strip()
    if not _RE_SO_THUAN_EXCEL.fullmatch(s):
        return None
    so_chu_so = sum(1 for c in s if c.isdigit())
    if so_chu_so == 0 or so_chu_so > 15:
        return None
    try:
        if not math.isfinite(float(s)):
            return None
    except ValueError:
        return None
    return s


def _anh_xa_sst_so_thuan(du_lieu_xml: bytes, bang: dict[str, str]) -> dict[int, str]:
    """Tìm các mục <si> trong sharedStrings chỉ chứa duy nhất 1 thẻ {{...}} có giá trị điền là số thuần."""
    dom = minidom.parseString(kiem_tra_xml_an_toan(du_lieu_xml))
    ket_qua: dict[int, str] = {}
    idx = 0
    for si in dom.getElementsByTagName("*"):
        if si.localName != "si":
            continue
        ds_t: list = []
        _thu_thap_t_excel_dom(si, ds_t)
        if ds_t:
            toan_bo = "".join(_lay_text_dom(t) for t in ds_t)
            m = _RE_THE_DON.fullmatch(toan_bo)
            if m:
                ten_the = _chuan_ten_the(m.group(1))
                if ten_the in bang:
                    so = _so_thuan_excel(bang[ten_the])
                    if so is not None:
                        ket_qua[idx] = so
        idx += 1
    return ket_qua


def _chuyen_o_thanh_so_excel(dom, cell, so_thuan: str) -> None:
    """Chuyển ô <c> từ chuỗi (t='s' / t='inlineStr') sang ô số <v>so</v>, giữ nguyên thuộc tính style s='...'."""
    if cell.hasAttribute("t"):
        cell.removeAttribute("t")
    for con in list(cell.childNodes):
        if con.nodeType == Node.ELEMENT_NODE and con.localName in ("is", "v"):
            cell.removeChild(con)
    ns = cell.namespaceURI
    prefix = f"{cell.prefix}:" if cell.prefix else ""
    v_el = dom.createElementNS(ns, f"{prefix}v") if ns else dom.createElement(f"{prefix}v")
    v_el.appendChild(dom.createTextNode(so_thuan))
    cell.appendChild(v_el)


def _thay_the_inline_sheet_xlsx(
    du_lieu_xml: bytes,
    bang: dict[str, str],
    sst_so_thuan: dict[int, str] | None = None,
    bang_chu: dict[str, str] | None = None,
) -> bytes:
    dom = minidom.parseString(kiem_tra_xml_an_toan(du_lieu_xml))
    da_sua = False
    # Chỉ thay thế nội dung chuỗi inline <is> hoặc chuyển ô thẻ đơn thuần số sang kiểu số, tuyệt đối không chạm <f>
    for cell in list(dom.getElementsByTagName("*")):
        if cell.localName != "c":
            continue
        co_cong_thuc = any(
            c.nodeType == Node.ELEMENT_NODE and c.localName == "f" for c in cell.childNodes
        )
        if co_cong_thuc:
            continue

        loai_o = cell.getAttribute("t")
        if loai_o == "s" and sst_so_thuan:
            v_el = next(
                (c for c in cell.childNodes if c.nodeType == Node.ELEMENT_NODE and c.localName == "v"),
                None,
            )
            if v_el is not None:
                chi_so_txt = _lay_text_dom(v_el).strip()
                if chi_so_txt.isdigit() and int(chi_so_txt) in sst_so_thuan:
                    _chuyen_o_thanh_so_excel(dom, cell, sst_so_thuan[int(chi_so_txt)])
                    da_sua = True
            continue

        is_el = next(
            (c for c in cell.childNodes if c.nodeType == Node.ELEMENT_NODE and c.localName == "is"),
            None,
        )
        if is_el is None:
            continue

        ds_t: list = []
        _thu_thap_t_excel_dom(is_el, ds_t)
        if ds_t:
            toan_bo = "".join(_lay_text_dom(t) for t in ds_t)
            m = _RE_THE_DON.fullmatch(toan_bo)
            if m:
                ten_the = _chuan_ten_the(m.group(1))
                if ten_the in bang:
                    so = _so_thuan_excel(bang[ten_the])
                    if so is not None:
                        _chuyen_o_thanh_so_excel(dom, cell, so)
                        da_sua = True
                        continue

        if _thay_the_muc_chuoi_excel(dom, is_el, bang if bang_chu is None else bang_chu):
            da_sua = True
    return dom.toxml(encoding="UTF-8") if da_sua else du_lieu_xml


def _ke_hoach_sach_giu_lien_ket(goi: ZipFile, ke_hoach: KeHoach) -> KeHoach:
    """Giữ các liên kết ngoài khi mẫu có công thức cần chúng."""
    from tools.office_scrub import KeHoach

    kh_sach = KeHoach()
    kh_sach.bo_phan = {p for p in ke_hoach.bo_phan if "externallink" not in p.lower()}
    for p, data in ke_hoach.thay_the.items():
        if p.startswith("docProps/") or p.lower().endswith(".vml"):
            kh_sach.thay_the[p] = data
    for info in goi.infolist():
        p = info.filename
        if p in kh_sach.bo_phan:
            continue
        if p == "[Content_Types].xml" or p.endswith(".rels"):
            goc = doc_phan_zip_an_toan(goi, p, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
            moi = _don_rels_va_content_types(goc, p, kh_sach.bo_phan, set())
            if moi != goc:
                kh_sach.thay_the[p] = moi
    return kh_sach


def xuat_xlsx(
    tep_mau: str | Path,
    bang_gia_tri: dict[str, str] | list[dict],
    tep_dich: str | Path,
    *,
    dau_phay_thap_phan: bool = False,
) -> Path:
    """Thay thế thẻ {{...}} trực tiếp trong sharedStrings/inline string .xlsx, giữ biểu đồ/form/công thức và luôn làm sạch metadata."""
    mau = Path(tep_mau)
    dich = Path(tep_dich)
    bang = _chuan_bang_gia_tri(bang_gia_tri)
    bang_chu = _doi_dau_phay(bang) if dau_phay_thap_phan else bang

    kiem_tra_goi_zip_an_toan(mau, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)

    buf = io.BytesIO()
    with ZipFile(mau, "r") as goi_doc, ZipFile(buf, "w") as goi_tam:
        goi_tam.comment = b""
        sst_so_thuan: dict[int, str] = {}
        sst_name = next((i.filename for i in goi_doc.infolist() if i.filename.lower() == "xl/sharedstrings.xml"), None)
        if sst_name is not None:
            sst_goc = doc_phan_zip_an_toan(goi_doc, sst_name, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
            sst_so_thuan = _anh_xa_sst_so_thuan(sst_goc, bang)

        for info in goi_doc.infolist():
            ten_phan = info.filename
            du_lieu = doc_phan_zip_an_toan(goi_doc, ten_phan, toi_da_byte=TOI_DA_GIAI_NEN_ZIP)
            if ten_phan.lower() == "xl/sharedstrings.xml":
                du_lieu = _thay_the_shared_strings_xlsx(du_lieu, bang_chu)
            elif _RE_SHEET_XLSX.match(ten_phan):
                du_lieu = _thay_the_inline_sheet_xlsx(du_lieu, bang, sst_so_thuan=sst_so_thuan, bang_chu=bang_chu)
            elif ten_phan in _PROPS_OOXML:
                du_lieu = _lam_sach_props_ooxml(du_lieu, ten_phan)
            goi_tam.writestr(copy(info), du_lieu)

    buf.seek(0)

    def _ghi(dich_tam: Path) -> None:
        # nạp trễ: tools.office_scrub kéo openpyxl (~1 s) lúc khởi động app
        from tools.office_scrub import ghi_goi, kiem_ke

        with ZipFile(buf, "r") as goi:
            ke_hoach = kiem_ke(goi, giu_ghi_chu=True)
            if ke_hoach.dang_dung_lien_ket:
                kh_sach = _ke_hoach_sach_giu_lien_ket(goi, ke_hoach)
                ghi_goi(goi, kh_sach, dich_tam)
            else:
                ghi_goi(goi, ke_hoach, dich_tam)

    _ghi_zip_nguyen_tu(dich, _ghi)
    return dich


def xuat_bao_cao(
    tep_mau: str | Path,
    bang_gia_tri: dict[str, str] | list[dict],
    tep_dich: str | Path,
    *,
    dau_phay_thap_phan: bool = False,
) -> Path:
    """Xuất báo cáo sạch tự động theo định dạng tệp mẫu (.docx hoặc .xlsx)."""
    duoi = Path(tep_mau).suffix.lower()
    if duoi in (".docx", ".docm"):
        return xuat_docx(tep_mau, bang_gia_tri, tep_dich, dau_phay_thap_phan=dau_phay_thap_phan)
    if duoi in (".xlsx", ".xlsm"):
        return xuat_xlsx(tep_mau, bang_gia_tri, tep_dich, dau_phay_thap_phan=dau_phay_thap_phan)
    raise ValueError(f"Định dạng mẫu chưa được hỗ trợ: {duoi}")
