"""Kiểm tra an toàn gói ZIP/OOXML (chống ZIP bomb) và XML (chống DTD/ENTITY)."""

from __future__ import annotations

import re
from pathlib import Path
from zipfile import ZipFile

TOI_DA_GIAI_NEN_ZIP: int = 256 * 1024 * 1024
KICH_THUOC_DOAN_ZIP: int = 64 * 1024

_RE_DTD_XML = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_DUOI_XML = (".xml", ".rels", ".vml")


class LoiKhoMau(ValueError):
    """Lỗi dữ liệu đầu vào hoặc thao tác không hợp lệ trong thư viện mẫu."""


def kiem_tra_xml_an_toan(data: bytes) -> bytes:
    """Từ chối khai báo <!DOCTYPE hoặc <!ENTITY trước khi phân tích XML."""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("Dữ liệu XML không hợp lệ.")
    raw = bytes(data)
    mau = raw
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            mau = raw.decode("utf-16").encode("utf-8")
        except UnicodeError:
            mau = raw.replace(b"\x00", b"")
    elif b"\x00" in raw[:4096]:
        # Phòng trường hợp UTF-16LE/BE không có BOM
        mau = raw.replace(b"\x00", b"")
    if _RE_DTD_XML.search(mau):
        raise ValueError("Tệp XML chứa khai báo DOCTYPE hoặc ENTITY không được phép.")
    return raw


def kiem_tra_header_zip(goi: ZipFile, *, toi_da_byte: int = TOI_DA_GIAI_NEN_ZIP) -> None:
    """Kiểm tra tổng kích thước giải nén khai báo trong header ZIP."""
    tong = 0
    for info in goi.infolist():
        if info.file_size < 0:
            raise ValueError("Kích thước thành viên ZIP không hợp lệ.")
        tong += info.file_size
        if tong > toi_da_byte:
            raise ValueError(
                f"Tổng dung lượng giải nén ZIP vượt quá {toi_da_byte // (1024 * 1024)} MiB."
            )


def doc_phan_zip_an_toan(
    goi: ZipFile,
    part: str,
    *,
    toi_da_byte: int = TOI_DA_GIAI_NEN_ZIP,
) -> bytes:
    """Đọc 1 thành viên trong gói ZIP theo luồng với giới hạn kích thước thực tế."""
    buf = bytearray()
    with goi.open(part, "r") as stream:
        while True:
            doan = stream.read(KICH_THUOC_DOAN_ZIP)
            if not doan:
                break
            buf.extend(doan)
            if len(buf) > toi_da_byte:
                raise ValueError(
                    f"Thành viên ZIP vượt quá {toi_da_byte // (1024 * 1024)} MiB sau giải nén."
                )
    return bytes(buf)


def kiem_tra_goi_zip_an_toan(
    nguon: str | Path | object,
    *,
    toi_da_byte: int = TOI_DA_GIAI_NEN_ZIP,
) -> set[str]:
    """Kiểm tra toàn diện ZIP bomb (khai báo & đọc stream thực) và DTD/ENTITY trên các phần XML."""
    if hasattr(nguon, "seek"):
        nguon.seek(0)
    try:
        with ZipFile(nguon, "r") as goi:
            kiem_tra_header_zip(goi, toi_da_byte=toi_da_byte)
            tong_thuc = 0
            ds_phan: set[str] = set()
            for info in goi.infolist():
                ds_phan.add(info.filename)
                if info.is_dir():
                    continue
                la_xml = info.filename.lower().endswith(_DUOI_XML)
                buf = bytearray() if la_xml else None
                with goi.open(info, "r") as stream:
                    while True:
                        doan = stream.read(KICH_THUOC_DOAN_ZIP)
                        if not doan:
                            break
                        tong_thuc += len(doan)
                        if tong_thuc > toi_da_byte:
                            raise ValueError(
                                f"Tổng dung lượng giải nén ZIP vượt quá {toi_da_byte // (1024 * 1024)} MiB."
                            )
                        if buf is not None:
                            buf.extend(doan)
                if buf is not None:
                    kiem_tra_xml_an_toan(bytes(buf))
            return ds_phan
    finally:
        if hasattr(nguon, "seek"):
            nguon.seek(0)
