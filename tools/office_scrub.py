"""Kiểm kê và làm sạch metadata OOXML của XLSX/XLSM."""
import argparse
import re
import sys
from copy import copy
from dataclasses import dataclass, field
from pathlib import Path
from xml.dom import Node, minidom
from xml.etree import ElementTree as ET
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.excel_eval import co_duong_dan, lien_ket_ngoai
from tools.ooxml import (
    chu_rel, dich_rel, doc_phan, duong_rel, kiem_tra_xml, kiem_tra_zip,
    parse_xml, sheet_parts, ten_local,
)


_WB = "xl/workbook.xml"
_PROPS = ("docProps/core.xml", "docProps/app.xml", "docProps/custom.xml")
_NHAN_RIENG_TU = {
    "author", "creator", "lastmodifiedby", "lastsavedby", "lastauthor",
    "company", "companyname", "manager", "hyperlinkbase",
}
_REL_XOA = {"comments", "comment", "threadedcomment", "threadedcomments", "person", "persons", "externallink"}
_GOI_XOA = re.compile(r"^xl/(?:comments[/\d.]|threadedcomments/|persons?/|externallinks/)", re.I)
_TAG_CONG_THUC = {"f", "formula", "formula1", "formula2", "calculatedColumnFormula", "totalsRowFormula"}
_CHUOI_EXCEL = re.compile(r'"(?:[^"]|"")*"')


@dataclass
class KeHoach:
    se_xoa: list[str] = field(default_factory=list)
    quan_sat: list[str] = field(default_factory=list)
    dang_dung_lien_ket: list[str] = field(default_factory=list)
    bo_phan: set[str] = field(default_factory=set, repr=False)
    thay_the: dict[str, bytes] = field(default_factory=dict, repr=False)


def _the(node):
    return [
        x for x in node.childNodes
        if x.nodeType == Node.ELEMENT_NODE
    ]


def _doc(goi, part):
    return minidom.parseString(kiem_tra_xml(doc_phan(goi, part)))


def _bo(node):
    node.parentNode.removeChild(node)


def _luu_xem_xet(ke_hoach, part, dom):
    ke_hoach.thay_the[part] = dom.toxml(encoding="UTF-8")


def _thuoc_tinh_nhay_cam(node):
    return any(
        co_duong_dan(a.value.lstrip("= '\"")) for a in node.attributes.values()
        if a.name != "xmlns" and a.prefix != "xmlns"
    )


def _chua_duong_dan(node):
    return _thuoc_tinh_nhay_cam(node) or any(
        co_duong_dan(x.data.lstrip("= '\"")) if x.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE)
        else x.nodeType == Node.ELEMENT_NODE and _chua_duong_dan(x)
        for x in node.childNodes
    )


def _metadata(goi, part, ke_hoach):
    dom = _doc(goi, part)
    thay_doi = False
    for x in _the(dom.documentElement):
        nhan = x.getAttribute("name") if x.localName == "property" else x.localName
        khoa = re.sub(r"[^a-z0-9]", "", nhan.casefold())
        if khoa not in _NHAN_RIENG_TU and not _chua_duong_dan(x):
            continue
        if not x.childNodes and not x.hasAttributes():
            continue
        ke_hoach.se_xoa.append(f"{part} | {nhan}")
        thay_doi = True
        if part.endswith("/custom.xml") or x.localName not in ("creator", "lastModifiedBy", "Company", "Manager"):
            _bo(x)
        else:
            for y in list(x.childNodes):
                x.removeChild(y)
            for a in list(x.attributes.values()):
                if a.name != "xmlns" and a.prefix != "xmlns" and co_duong_dan(a.value):
                    x.removeAttributeNode(a)
    if thay_doi:
        _luu_xem_xet(ke_hoach, part, dom)


def _phan_loai_ten(recs):
    """Tìm tên có đường dẫn, kể cả tên gọi gián tiếp một tên có đường dẫn."""
    ngoai = {i for i, (_, text) in enumerate(recs) if lien_ket_ngoai(text) or co_duong_dan(text.lstrip("= '\""))}
    while True:
        patt = _mau_ten(recs[i][0] for i in sorted(ngoai))
        moi = {
            i for i, (_, text) in enumerate(recs)
            if patt and patt.search(_CHUOI_EXCEL.sub("", text))
        } - ngoai
        if not moi:
            return ngoai, patt
        ngoai.update(moi)


def _mau_ten(cac_ten):
    ten = sorted({x for x in cac_ten if x}, key=len, reverse=True)
    if ten:
        return re.compile(r"(?<![\w.\\])(?:" + "|".join(map(re.escape, ten)) + r")(?![\w.\\])", re.I)
    return None


def _cong_thuc_ngoai(goi, part, sheet, patt):
    if part.startswith("xl/externalLinks/"):
        return
    root = parse_xml(doc_phan(goi, part))
    # Tên sheet và tọa độ chỉ có trong XML bảng tính.
    o_chua = {
        f: x.get("r") for x in root.iter() if ten_local(x.tag) == "c"
        for f in x if ten_local(f.tag) == "f"
    } if sheet else {}
    for f in root.iter():
        tag = ten_local(f.tag)
        text = f.text or ""
        if tag in _TAG_CONG_THUC and (lien_ket_ngoai(text) or patt and patt.search(_CHUOI_EXCEL.sub("", text))):
            vi_tri = f"{sheet}!{o_chua[f]}" if o_chua.get(f) else f"{sheet or part} | {tag}"
            yield vi_tri


def _gom_khoang(cac_khoang):
    gom = []
    for dau, cuoi in sorted(cac_khoang):
        if gom and dau <= gom[-1][1] + 1:
            gom[-1] = (gom[-1][0], max(cuoi, gom[-1][1]))
        else:
            gom.append((dau, cuoi))
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in gom)


def _bao_an(goi, part, sheet, ke_hoach):
    if sheet.get("state", "visible") != "visible":
        ke_hoach.quan_sat.append(f"{sheet.get('name')} | sheet {sheet.get('state')}")
    if "/chartsheets/" in part:
        return
    doc = parse_xml(doc_phan(goi, part))
    hang = []
    cot = []
    for x in doc.iter():
        if x.get("hidden") not in ("1", "true"):
            continue
        tag = ten_local(x.tag)
        if tag == "row" and "r" in x.attrib:
            r = int(x.attrib["r"])
            hang.append((r, r))
        elif tag == "col":
            cot.append((int(x.attrib["min"]), int(x.attrib["max"])))
    for nhan, khoang in (("hàng ẩn", hang), ("cột ẩn", cot)):
        if khoang:
            ke_hoach.quan_sat.append(f"{sheet.get('name')} | {nhan} | {_gom_khoang(khoang)}")


def _bo_tham_chieu(dom, rid):
    thay_doi = False
    for x in list(dom.getElementsByTagName("*")):
        if x.parentNode is None:
            continue
        if any(a.namespaceURI and a.namespaceURI.endswith("/relationships") and a.value in rid
               for a in x.attributes.values()):
            cha = x.parentNode
            _bo(x)
            thay_doi = True
            while cha.parentNode is not None and cha.localName in ("ext", "extLst", "externalReferences") and not _the(cha):
                ong = cha.parentNode
                _bo(cha)
                cha = ong
    return thay_doi


def kiem_ke(goi, *, giu_ghi_chu=False):
    """Lập phương án chỉnh sửa từ ZipFile đã mở, chưa ghi gói mới."""
    kiem_tra_zip(goi)
    ke_hoach = KeHoach()
    parts = set(goi.namelist())
    sheets = list(sheet_parts(goi))
    maps = {part: sheet.get("name") for sheet, part in sheets}
    for sheet, part in sheets:
        _bao_an(goi, part, sheet, ke_hoach)
    for p in _PROPS:
        if p in parts:
            _metadata(goi, p, ke_hoach)

    wb = _doc(goi, _WB)
    dinh_nghia = list(wb.getElementsByTagNameNS("*", "definedName"))
    recs = [(x.getAttribute("name"), "".join(
        y.data for y in x.childNodes if y.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE)
    )) for x in dinh_nghia]
    ngoai, patt = _phan_loai_ten(recs)
    for p in sorted(parts):
        if p.startswith("xl/") and p.endswith(".xml") and not _GOI_XOA.match(p):
            ke_hoach.dang_dung_lien_ket.extend(_cong_thuc_ngoai(goi, p, maps.get(p), patt))
    for i in sorted(ngoai):
        ke_hoach.se_xoa.append(f"{_WB} | tên định nghĩa {recs[i][0]}")
        cha = dinh_nghia[i].parentNode
        _bo(dinh_nghia[i])
        if not _the(cha):
            _bo(cha)

    quan_he_xoa = {"externallink"} if giu_ghi_chu else _REL_XOA
    ke_hoach.bo_phan.update(
        p for p in parts if _GOI_XOA.match(p) and (not giu_ghi_chu or p.lower().startswith("xl/externallinks/"))
    )
    mats = {}
    for rel in sorted(p for p in parts if p.endswith(".rels")):
        dom = _doc(goi, rel)
        chu = chu_rel(rel)
        for x in _the(dom.documentElement):
            loai = x.getAttribute("Type").rsplit("/", 1)[-1].lower()
            noi_bo = x.getAttribute("TargetMode") != "External"
            dich = dich_rel(chu, x.getAttribute("Target")) if noi_bo else None
            if loai in quan_he_xoa and dich in parts:
                ke_hoach.bo_phan.add(dich)
            mats.setdefault(rel, []).append((x, loai, dich))

    ke_hoach.bo_phan.update(
        duong_rel(p) for p in list(ke_hoach.bo_phan) if duong_rel(p) in parts
    )
    ke_hoach.se_xoa.extend(sorted(ke_hoach.bo_phan))
    for rel, cac_quan_he in mats.items():
        if rel in ke_hoach.bo_phan:
            continue
        rid = set()
        for x, loai, dich in cac_quan_he:
            if loai in quan_he_xoa or dich in ke_hoach.bo_phan:
                rid.add(x.getAttribute("Id"))
                ke_hoach.se_xoa.append(f"{rel} | {loai} {x.getAttribute('Id')}")
                _bo(x)
            elif x.getAttribute("TargetMode") == "External":
                ke_hoach.quan_sat.append(f"{rel} | quan hệ ngoài {loai} {x.getAttribute('Id')}")
        if not rid:
            continue
        _luu_xem_xet(ke_hoach, rel, cac_quan_he[0][0].ownerDocument)
        chu = chu_rel(rel)
        if chu in parts:
            dom = wb if chu == _WB else _doc(goi, chu)
            if _bo_tham_chieu(dom, rid) and chu != _WB:
                _luu_xem_xet(ke_hoach, chu, dom)

    references = list(wb.getElementsByTagNameNS("*", "externalReferences"))
    for x in references:
        ke_hoach.se_xoa.append(f"{_WB} | externalReferences")
        _bo(x)
    if ngoai or references or duong_rel(_WB) in ke_hoach.thay_the:
        _luu_xem_xet(ke_hoach, _WB, wb)

    for p in sorted(parts) if not giu_ghi_chu else ():
        if not p.lower().endswith(".vml") or p in ke_hoach.bo_phan:
            continue
        dom = _doc(goi, p)
        notes = [
            x for x in dom.getElementsByTagNameNS("*", "shape")
            if any(c.getAttribute("ObjectType") == "Note" for c in x.getElementsByTagNameNS("*", "ClientData"))
        ]
        if notes:
            for x in notes:
                _bo(x)
            ke_hoach.se_xoa.append(f"{p} | {len(notes)} hình ghi chú")
            _luu_xem_xet(ke_hoach, p, dom)

    p = "[Content_Types].xml"
    dom = _doc(goi, p)
    overrides = [
        x for x in _the(dom.documentElement) if x.getAttribute("PartName").lstrip("/") in ke_hoach.bo_phan
    ]
    if overrides:
        for x in overrides:
            _bo(x)
        _luu_xem_xet(ke_hoach, p, dom)
    return ke_hoach


def ghi_goi(goi, ke_hoach, dich):
    """Ghi gói mới với từng phần chưa chỉnh sửa được sao chép nguyên byte."""
    if ke_hoach.dang_dung_lien_ket:
        raise ValueError("Công thức đang dùng liên kết ngoài")
    kiem_tra_zip(goi)
    with ZipFile(dich, "x") as moi:
        moi.comment = goi.comment
        for info in goi.infolist():
            p = info.filename
            if p not in ke_hoach.bo_phan:
                data = ke_hoach.thay_the[p] if p in ke_hoach.thay_the else doc_phan(goi, info)
                # Giữ phương thức nén và metadata ZIP của từng phần.
                moi.writestr(copy(info), data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tep", type=Path)
    nhom = parser.add_mutually_exclusive_group(required=True)
    nhom.add_argument("--bao-cao", action="store_true")
    nhom.add_argument("--ra", type=Path)
    args = parser.parse_args(argv)
    if args.tep.suffix.lower() not in (".xlsx", ".xlsm"):
        parser.error("Đầu vào cần là XLSX hoặc XLSM")
    if args.ra and args.ra.suffix.lower() != args.tep.suffix.lower():
        parser.error("Đầu ra cần cùng định dạng với đầu vào")
    try:
        with ZipFile(args.tep) as goi:
            ke_hoach = kiem_ke(goi)
            for x in ke_hoach.quan_sat:
                print(f"Chỉ báo | {x}")
            for x in ke_hoach.se_xoa:
                print(f"Có thể làm sạch | {x}")
            for x in ke_hoach.dang_dung_lien_ket:
                print(f"Công thức đang dùng liên kết ngoài | {x}")
            print(f"Tổng | {len(ke_hoach.se_xoa)} mục có thể làm sạch | "
                  f"{len(ke_hoach.dang_dung_lien_ket)} vị trí công thức ngoài")
            if args.ra:
                if ke_hoach.dang_dung_lien_ket:
                    print("Giữ nguyên gói vì công thức đang dùng liên kết ngoài")
                    return 2
                ghi_goi(goi, ke_hoach, args.ra)
                print(f"Đã ghi {args.ra} | {len(ke_hoach.bo_phan)} phần bỏ | "
                      f"{len(ke_hoach.thay_the)} phần sửa")
    except (BadZipFile, ET.ParseError, ExpatError, KeyError, OSError, ValueError) as exc:
        print(f"Lỗi gói OOXML | {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
