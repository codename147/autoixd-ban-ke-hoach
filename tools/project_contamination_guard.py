"""Tìm dấu vết dự án trong văn bản, XLSX/XLSM và DOCX."""
import argparse
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.ooxml import doc_phan, kiem_tra_zip, parse_xml, sheet_parts, ten_local


_VAN_BAN = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml", ".html", ".htm", ".ini", ".log"}
_DINH_DANG_ZIP = {".xlsx", ".xlsm", ".docx"}
_ATTR_KY_THUAT = {"id", "pid", "fmtid", "type", "style", "r", "ref", "space"}


def chuan_hoa(value):
    value = unicodedata.normalize("NFD", value.casefold().replace("đ", "d"))
    return " ".join("".join(x for x in value if not unicodedata.combining(x)).split())


def doc_dau(tep):
    data = json.loads(Path(tep).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or "cam" not in data or "cho_phep" not in data:
        raise ValueError('JSON cần hai danh sách "cam" và "cho_phep"')
    for key in ("cam", "cho_phep"):
        value = data[key]
        if not isinstance(value, list) or not all(isinstance(x, str) and chuan_hoa(x) for x in value):
            raise ValueError(f"{key} phải là danh sách cụm từ khác rỗng")
    return data


def _khoang(text, cum):
    """Tìm các vị trí khớp nguyên từ/cụm, tránh khớp nhầm chuỗi con nằm giữa từ khác."""
    if not cum:
        return
    kiem_dau = cum[0].isalnum()
    kiem_cuoi = cum[-1].isalnum()
    start = text.find(cum)
    while start != -1:
        end = start + len(cum)
        hop_dau = not kiem_dau or start == 0 or not text[start - 1].isalnum()
        hop_cuoi = not kiem_cuoi or end == len(text) or not text[end].isalnum()
        if hop_dau and hop_cuoi:
            yield start, end
        start = text.find(cum, start + 1)


@dataclass(frozen=True)
class DauVet:
    tep: str
    vi_tri: str
    cum: str
    vi_tri_chuan_hoa: int


def _van_ban(tep):
    data = tep.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError:
            if tep.suffix.lower() not in _VAN_BAN:
                return
            text = data.decode("cp1258")
    if any(ord(c) < 32 and c not in "\n\r\t\f" for c in text):
        if tep.suffix.lower() in _VAN_BAN:
            raise ValueError("Tệp văn bản chứa ký tự điều khiển không hỗ trợ")
        return
    for i, line in enumerate(text.splitlines(), 1):
        yield f"dòng {i}", line


def _richtext(elem):
    """Nối các run hiển thị, bỏ thông tin ngữ âm rPh."""
    return "".join(
        x.text or "" for child in elem if ten_local(child.tag) in ("t", "r")
        for x in child.iter() if ten_local(x.tag) == "t"
    )


def _truong_xml(root, part):
    """Đọc text và các thuộc tính có thể chứa nội dung do người dùng nhập."""
    stt = Counter()
    for x in root.iter():
        tag = ten_local(x.tag)
        stt[tag] += 1
        nhan = x.get("name") or x.get("ref") or str(stt[tag])
        vi_tri = f"{part} | {tag}[{nhan}]"
        if x.text and x.text.strip():
            yield vi_tri, x.text
        for key, value in x.attrib.items():
            key = ten_local(key)
            if key not in _ATTR_KY_THUAT:
                yield f"{vi_tri}/@{key}", value


def _doc_sheet(archive, part, name, shared):
    root = parse_xml(doc_phan(archive, part))
    tags_them = {"oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter"}
    for x in root.iter():
        tag = ten_local(x.tag)
        if tag == "c":
            vi_tri = f"{name}!{x.get('r', '?')}"
            for child in x:
                ten = ten_local(child.tag)
                text = child.text
                if ten == "is":
                    yield vi_tri, _richtext(child)
                elif ten == "f" and text:
                    yield f"{vi_tri} | công thức", text
                elif ten == "v" and text:
                    if x.get("t") == "s":
                        chi_so = int(text)
                        if not 0 <= chi_so < len(shared):
                            raise ValueError(f"{vi_tri} có chỉ mục sharedStrings ngoài phạm vi")
                        yield vi_tri, shared[chi_so]
                    elif x.get("t") == "str":
                        yield vi_tri, text
        elif tag in tags_them and x.text:
            yield f"{name} | {tag}", x.text


def _comments_xlsx(root, part):
    for x in root.iter():
        tag = ten_local(x.tag)
        if tag == "author" and x.text:
            yield f"{part} | tác giả", x.text
        if tag.casefold() not in ("comment", "threadedcomment"):
            continue
        vi_tri = f"{part} | {tag}[{x.get('ref', '?')}]"
        for child in x:
            if ten_local(child.tag) == "text":
                yield vi_tri, _richtext(child) or "".join(child.itertext())
        for key, value in x.attrib.items():
            if ten_local(key) not in _ATTR_KY_THUAT:
                yield f"{vi_tri}/@{ten_local(key)}", value


def _xlsx(goi):
    shared = []
    if "xl/sharedStrings.xml" in goi.namelist():
        root = parse_xml(doc_phan(goi, "xl/sharedStrings.xml"))
        shared = [_richtext(x) for x in root if ten_local(x.tag) == "si"]
        for i, text in enumerate(shared):
            yield f"xl/sharedStrings.xml | si[{i}]", text

    for sheet, part in sheet_parts(goi):
        name = sheet.get("name", "")
        yield f"tên sheet [{name}]", name
        yield from _doc_sheet(goi, part, name, shared)
    wb = parse_xml(doc_phan(goi, "xl/workbook.xml"))
    for x in wb.iter():
        if ten_local(x.tag) == "definedName":
            ten = x.get("name", "")
            yield f"tên định nghĩa [{ten}] | tên", ten
            yield f"tên định nghĩa [{ten}] | tham chiếu", x.text or ""
    for part in goi.namelist():
        if not part.endswith((".xml", ".rels")):
            continue
        if re.match(r"xl/(?:comments[/\d.]|threadedcomments/)", part, re.I):
            yield from _comments_xlsx(parse_xml(doc_phan(goi, part)), part)
        elif re.match(r"xl/(?:persons?/|tables/|externalLinks/|drawings/|charts/|worksheets/_rels/)", part, re.I):
            yield from _truong_xml(parse_xml(doc_phan(goi, part)), part)


def _docx(goi):
    for part in goi.namelist():
        if not part.startswith(("word/", "customXml/")) or not part.endswith((".xml", ".rels")):
            continue
        root = parse_xml(doc_phan(goi, part))
        cac_doan = [x for x in root.iter() if ten_local(x.tag) == "p"]
        for i, para in enumerate(cac_doan, 1):
            text = "".join(
                (x.text or "") if ten_local(x.tag) in ("t", "delText", "instrText") else " "
                for x in para.iter() if ten_local(x.tag) in ("t", "delText", "instrText", "tab", "br")
            )
            yield f"{part} | đoạn {i}", text
        # Bao gồm tác giả nhận xét, đường dẫn và các trường ngoài đoạn văn.
        yield from ((vi_tri, text) for vi_tri, text in _truong_xml(root, part)
                    if not cac_doan or "/@" in vi_tri)


def _noi_dung(tep):
    if tep.suffix.lower() not in _DINH_DANG_ZIP:
        yield from _van_ban(tep)
        return
    with ZipFile(tep) as goi:
        kiem_tra_zip(goi)
        for part in goi.namelist():
            if part.startswith("docProps/") and part.endswith(".xml"):
                yield from _truong_xml(parse_xml(doc_phan(goi, part)), part)
        yield from (_docx(goi) if tep.suffix.lower() == ".docx" else _xlsx(goi))


def quet(duong_dan, dau, *, bo_qua=()):
    """Một cụm được phép chỉ miễn các lần xuất hiện nằm trong cụm ấy."""
    ket_qua, loi = [], []
    cam = {chuan_hoa(x): x for x in reversed(dau["cam"])}
    cho_phep = set(map(chuan_hoa, dau["cho_phep"]))
    bo_qua = set(map(Path.resolve, map(Path, bo_qua)))
    duong_dan = Path(duong_dan)
    if not duong_dan.exists():
        raise FileNotFoundError(duong_dan)

    def kiem(tep, vi_tri, text):
        if not text:
            return
        text = chuan_hoa(text)
        mien = [k for cum in cho_phep for k in _khoang(text, cum)]
        for khoa, cum in cam.items():
            for a, b in _khoang(text, khoa):
                if not any(m <= a and b <= n for m, n in mien):
                    ket_qua.append(DauVet(str(tep), vi_tri, cum, a + 1))

    def duyet():
        if duong_dan.is_file():
            yield duong_dan
            return
        for goc, dirs, files in os.walk(duong_dan, onerror=lambda exc: loi.append(str(exc))):
            goc = Path(goc)
            dirs[:] = sorted(d for d in dirs if not ((goc / d).is_symlink() or (goc / d).is_junction()))
            yield from (goc / ten for ten in sorted(files) if not (goc / ten).is_symlink())

    for tep in duyet():
        if tep.resolve() in bo_qua:
            continue
        kiem(tep, "tên tệp", tep.name)
        try:
            for vi_tri, text in _noi_dung(tep):
                kiem(tep, vi_tri, text)
        except (BadZipFile, ET.ParseError, KeyError, OSError, RuntimeError, ValueError) as exc:
            loi.append(f"{tep} | {exc}")
    return ket_qua, loi


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("duong_dan", type=Path)
    parser.add_argument("--dau", type=Path, required=True)
    parser.add_argument("--ra", type=Path, help="Ghi đầy đủ vị trí vào JSON mới")
    args = parser.parse_args(argv)
    try:
        ket_qua, loi = quet(args.duong_dan, doc_dau(args.dau), bo_qua=(args.dau,))
        if args.ra:
            ds = {"dau_vet": [asdict(x) for x in ket_qua], "loi_doc": loi}
            with args.ra.open("x", encoding="utf-8") as stream:
                json.dump(ds, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        else:
            for x in ket_qua:
                print(f"{x.tep} | {x.vi_tri} | {x.cum} | vị trí chuẩn hóa {x.vi_tri_chuan_hoa}")
    except (OSError, ValueError) as exc:
        print(f"Lỗi | {exc}", file=sys.stderr)
        return 2
    for msg in loi:
        print(f"Lỗi đọc | {msg}", file=sys.stderr)
    print(f"{len(ket_qua)} lần khớp | {len(loi)} lỗi đọc")
    if ket_qua:
        return 1
    return 2 if loi else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
