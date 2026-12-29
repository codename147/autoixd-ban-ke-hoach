"""Tra cứu tên phần và quan hệ nội bộ trong gói OOXML."""
import codecs
import posixpath
import re
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import ZipFile

TOI_DA_GIAI_NEN_ZIP = 256 * 1024 * 1024
_KICH_THUOC_DOAN = 64 * 1024
_RE_DTD_XML = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_RE_DTD_TEXT = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_RE_XML_ENCODING = re.compile(
    r"<\?xml\b[^>]*?\bencoding\s*=\s*['\"]([A-Za-z0-9._-]+)['\"]",
    re.IGNORECASE,
)
_DUOI_XML = (".xml", ".rels", ".vml")
_LOI_DTD_XML = "XML chứa khai báo DOCTYPE hoặc ENTITY không được phép"


def kiem_tra_zip(goi, toi_da_byte=TOI_DA_GIAI_NEN_ZIP):
    """Kiểm tra tổng kích thước khai báo giải nén của gói ZIP."""
    tong = 0
    for info in goi.infolist():
        if info.file_size < 0:
            raise ValueError("Kích thước thành viên ZIP không hợp lệ")
        tong += info.file_size
        if tong > toi_da_byte:
            raise ValueError(f"Tổng dung lượng giải nén ZIP vượt quá {toi_da_byte // (1024 * 1024)} MiB")


def doc_phan(goi, part, *, toi_da_byte=TOI_DA_GIAI_NEN_ZIP):
    """Đọc một thành viên ZIP theo luồng với giới hạn kích thước thực tế."""
    buf = bytearray()
    with goi.open(part, "r") as stream:
        while True:
            doan = stream.read(_KICH_THUOC_DOAN)
            if not doan:
                break
            buf.extend(doan)
            if len(buf) > toi_da_byte:
                raise ValueError(f"Thành viên ZIP vượt quá {toi_da_byte // (1024 * 1024)} MiB sau giải nén")
    return bytes(buf)


def _decode_an_toan(data: bytes, encoding: str, buoc: int = 1) -> str | None:
    try:
        codecs.lookup(encoding)
    except LookupError:
        return None
    if buoc > 1:
        cat = len(data) - (len(data) % buoc)
        nguon = data[:cat]
    else:
        nguon = data
    try:
        return nguon.decode(encoding, errors="replace")
    except (UnicodeError, LookupError):
        return None


def kiem_tra_xml(data):
    """Từ chối khai báo DTD/ENTITY trong dữ liệu XML ở mọi encoding trước khi parse."""
    if isinstance(data, str):
        if _RE_DTD_TEXT.search(data):
            raise ValueError(_LOI_DTD_XML)
        return data

    if _RE_DTD_XML.search(data):
        raise ValueError(_LOI_DTD_XML)

    da_kiem: set[str] = set()
    khai_bao_enc: list[str] = []

    def _kiem_ban_giai_ma(encoding: str, buoc: int = 1) -> None:
        try:
            ten_chuan = codecs.lookup(encoding).name
        except LookupError:
            return
        if ten_chuan in da_kiem:
            return
        da_kiem.add(ten_chuan)
        van_ban = _decode_an_toan(data, ten_chuan, buoc=buoc)
        if not van_ban:
            return
        if _RE_DTD_TEXT.search(van_ban):
            raise ValueError(_LOI_DTD_XML)
        khop = _RE_XML_ENCODING.search(van_ban[:512])
        if khop:
            khai_bao_enc.append(khop.group(1))

    _kiem_ban_giai_ma("utf-8", buoc=1)
    if b"\x00" in data or data.startswith((b"\xff\xfe", b"\xfe\xff")):
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            _kiem_ban_giai_ma("utf-16", buoc=2)
        _kiem_ban_giai_ma("utf-16-le", buoc=2)
        _kiem_ban_giai_ma("utf-16-be", buoc=2)
        _kiem_ban_giai_ma("utf-32-le", buoc=4)
        _kiem_ban_giai_ma("utf-32-be", buoc=4)
    if data.startswith(b"\x4c\x6f\xa7\x94"):
        _kiem_ban_giai_ma("cp037", buoc=1)

    for enc in khai_bao_enc:
        _kiem_ban_giai_ma(enc, buoc=1)

    return data


def parse_xml(data):
    """Kiểm tra an toàn DTD/ENTITY rồi phân tích XML bằng ElementTree."""
    an_toan = kiem_tra_xml(data)
    parser = ET.XMLParser()
    expat = getattr(parser, "parser", None)
    if expat is not None:
        def _chan_dtd(*_args):
            raise ValueError(_LOI_DTD_XML)

        expat.StartDoctypeDeclHandler = _chan_dtd
        if hasattr(expat, "EntityDeclHandler"):
            expat.EntityDeclHandler = _chan_dtd
    return ET.fromstring(an_toan, parser=parser)


def kiem_tra_tep_zip_xml(tep, *, toi_da_byte=TOI_DA_GIAI_NEN_ZIP):
    """Kiểm tra ZIP bomb (khai báo và thực tế) và DTD/ENTITY trên toàn bộ tệp OOXML."""
    with ZipFile(tep) as goi:
        kiem_tra_zip(goi, toi_da_byte=toi_da_byte)
        tong_thuc = 0
        for info in goi.infolist():
            if info.is_dir():
                continue
            la_xml = info.filename.lower().endswith(_DUOI_XML)
            buf = bytearray() if la_xml else None
            with goi.open(info, "r") as stream:
                while True:
                    doan = stream.read(_KICH_THUOC_DOAN)
                    if not doan:
                        break
                    tong_thuc += len(doan)
                    if tong_thuc > toi_da_byte:
                        raise ValueError(f"Tổng dung lượng giải nén ZIP vượt quá {toi_da_byte // (1024 * 1024)} MiB")
                    if buf is not None:
                        buf.extend(doan)
            if buf is not None:
                kiem_tra_xml(bytes(buf))


def ten_local(qname):
    return qname.rsplit("}", 1)[-1]


def duong_rel(part):
    thu_muc, ten = posixpath.split(part)
    return posixpath.join(thu_muc, "_rels", ten + ".rels")


def chu_rel(part):
    thu_muc, ten = posixpath.split(part)
    return posixpath.join(posixpath.dirname(thu_muc), ten.removesuffix(".rels"))


def dich_rel(chu, target):
    target = unquote(target)
    if target.startswith("/"):
        return posixpath.normpath(target.lstrip("/"))
    return posixpath.normpath(posixpath.join(posixpath.dirname(chu), target))


def sheet_parts(goi, wb="xl/workbook.xml"):
    """Trả các cặp (khai báo sheet, đường dẫn phần) theo thứ tự trong workbook."""
    wb_xml = parse_xml(doc_phan(goi, wb))
    rels = parse_xml(doc_phan(goi, duong_rel(wb)))
    dich = {
        rel.attrib["Id"]: dich_rel(wb, rel.attrib["Target"]) for rel in rels
        if rel.get("TargetMode") != "External"
    }
    for sheet in (x for x in wb_xml.iter() if ten_local(x.tag) == "sheet"):
        rid = next((v for k, v in sheet.attrib.items() if ten_local(k) == "id"), None)
        if rid in dich:
            yield sheet, dich[rid]
