"""Đọc PDF, Word, Excel thành các trang dòng chữ."""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

from modules.lap_bao_cao._an_toan import doc_phan_zip_an_toan, kiem_tra_goi_zip_an_toan, kiem_tra_xml_an_toan
from tools import ocr

from .chung import nfc

DUOI = (".pdf", ".docx", ".xlsx", ".xlsm")
TOI_DA_TRANG = 60
TOI_THIEU_CHU = 20  # trang PDF ít chữ hơn mức này coi là scan
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _dong_pdf(trang) -> list[str]:
    """Ghép chữ theo hàng ngang để một dòng bảng nằm trên một dòng."""
    hang: list[tuple[float, list]] = []
    for w in sorted(trang.get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        y = (w[1] + w[3]) / 2
        if hang and abs(y - hang[-1][0]) <= (w[3] - w[1]) * 0.5:
            hang[-1][1].append(w)
        else:
            hang.append((y, [w]))
    return [nfc(" ".join(w[4] for w in sorted(ds, key=lambda w: w[0]))) for _, ds in hang]


def _doc_trang_pdf(trang, lang):
    import pymupdf

    dong = _dong_pdf(trang)
    anh = trang.get_image_info()
    # Ảnh phủ trang có thể kèm lớp chữ OCR lỗi. Ưu tiên đọc lại ảnh để so bảng.
    phu_trang = any(abs(pymupdf.Rect(a["bbox"]) & trang.rect) > 0.8 * abs(trang.rect) for a in anh)
    kq = {"chu": "\n".join(dong), "nguon": "lop_chu"}
    if phu_trang or (sum(map(len, dong)) < TOI_THIEU_CHU and (anh or trang.get_drawings())):
        try:
            return {"chu": ocr.ocr_trang(trang, lang, psm=4, thoi_han=90), "nguon": "ocr"}
        except ocr.LoiOCR as exc:
            kq["canh_bao"] = str(exc)
    return kq


def _doc_pdf(raw: bytes) -> dict:
    cac_trang = ocr.doc_pdf(raw, doc_trang=_doc_trang_pdf, gioi_han_trang=TOI_DA_TRANG)
    return {
        "trang": [{"so": t["trang"], "dong": nfc(t["chu"]).splitlines(), "ocr": t["nguon"] == "ocr"}
                  for t in cac_trang],
        "bang": [],
        "canh_bao": [f"Trang {t['trang']}: {t['canh_bao']}" for t in cac_trang if "canh_bao" in t],
    }


def _doc_docx(raw: bytes) -> dict:
    """Số trang lấy theo dấu ngắt trang Word đã lưu; không có thì để trống (không đoán)."""
    kiem_tra_goi_zip_an_toan(io.BytesIO(raw))
    with ZipFile(io.BytesIO(raw)) as goi:
        goc = ET.fromstring(kiem_tra_xml_an_toan(doc_phan_zip_an_toan(goi, "word/document.xml")))
    trang: list[list[str]] = [[]]
    bang = []
    co_ngat = False

    def chu(p) -> str:
        nonlocal co_ngat
        ra = []
        for n in p.iter():
            if n.tag == _W + "t":
                ra.append(n.text or "")
            elif n.tag == _W + "tab":
                ra.append(" ")
            elif n.tag == _W + "lastRenderedPageBreak" or (n.tag == _W + "br" and n.get(_W + "type") == "page"):
                co_ngat = True
                if trang[-1] or ra:
                    trang.append([])
        return nfc("".join(ra))

    for khoi in goc.find(_W + "body"):
        if khoi.tag == _W + "tbl":
            hang = []
            for tr in khoi.iter(_W + "tr"):
                o = [" ".join(chu(p) for p in tc.iter(_W + "p")).strip() for tc in tr.findall(_W + "tc")]
                hang.append(o)
                trang[-1].append(" ".join(x for x in o if x))
            bang.append({"trang": len(trang), "hang": hang})
        else:
            for p in ([khoi] if khoi.tag == _W + "p" else khoi.iter(_W + "p")):
                trang[-1].append(chu(p))
    if not co_ngat:
        for b in bang:
            b["trang"] = None
    return {"trang": [{"so": i if co_ngat else None, "dong": d, "ocr": False} for i, d in enumerate(trang, 1)],
            "bang": bang, "canh_bao": []}


def _doc_xlsx(raw: bytes) -> dict:
    import openpyxl

    kiem_tra_goi_zip_an_toan(io.BytesIO(raw))
    wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
    trang, bang = [], []
    try:
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            hang = [list(h) for h in ws.iter_rows(max_row=3000, max_col=40, values_only=True)]
            dong = [nfc(" ".join(x.strftime("%d/%m/%Y") if hasattr(x, "strftime") else str(x)
                                 for x in h if x is not None)) for h in hang]
            trang.append({"so": None, "dong": [d for d in dong if d], "ocr": False})
            bang.append({"trang": None, "hang": hang})
    finally:
        wb.close()
    return {"trang": trang, "bang": bang, "canh_bao": []}


def doc_tep(ten: str, raw: bytes) -> dict:
    duoi = Path(ten).suffix.lower()
    if duoi not in DUOI:
        raise ValueError("Chỉ nhận PDF, Word (.docx), Excel (.xlsx, .xlsm).")
    try:
        kq = _doc_pdf(raw) if duoi == ".pdf" else _doc_docx(raw) if duoi == ".docx" else _doc_xlsx(raw)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Không đọc được tệp (tệp hỏng hoặc sai định dạng).") from exc
    return {"ten": ten, **kq}


def toan_van(tep: dict) -> str:
    return "\n".join(d for t in tep["trang"] for d in t["dong"])
