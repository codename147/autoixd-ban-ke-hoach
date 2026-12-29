"""Đọc PDF thành chữ theo trang: dùng lớp chữ sẵn có, trang scan thì OCR bằng Tesseract."""
import os
import shutil
import subprocess
from pathlib import Path

THU_MUC_TESSDATA = Path(__file__).resolve().parent / "tessdata"  # để vie.traineddata ở đây nếu Tesseract chưa có
IT_CHU = 25  # trang có ít ký tự hơn mức này coi là ảnh scan


class LoiOCR(Exception):
    pass


def tim_tesseract():
    goc = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    ung_vien = [os.environ.get("TESSERACT_CMD"), shutil.which("tesseract")]
    ung_vien += [os.path.join(g, "Tesseract-OCR", "tesseract.exe") for g in goc if g]
    return next((c for c in ung_vien if c and os.path.isfile(c)), None)


def _thieu_tesseract():
    return "PDF scan cần Tesseract-OCR nhưng máy chưa cài (xem README, mục OCR)."


def loi_cai_dat(lang="vie"):
    exe = tim_tesseract()
    if not exe:
        return _thieu_tesseract()
    if (THU_MUC_TESSDATA / f"{lang}.traineddata").is_file():
        return ""
    try:
        kq = subprocess.run([exe, "--list-langs"], capture_output=True, timeout=5,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return "Không kiểm tra được gói ngôn ngữ của Tesseract."
    if not kq.returncode and lang.encode() in kq.stdout.splitlines():
        return ""
    return f"Thiếu gói OCR {lang}.traineddata. Hãy cài gói này hoặc chép vào tools/ocr/tessdata/."


def ocr_anh(anh, lang="vie", thoi_han=180, *, psm=3, dpi=300):
    """Ảnh PNG (bytes) -> chữ. Lỗi thì ném LoiOCR, không trả chuỗi rỗng thay cho lỗi."""
    exe = tim_tesseract()
    if not exe:
        raise LoiOCR(_thieu_tesseract())
    lenh = [exe, "stdin", "stdout", "-l", lang, "--psm", str(psm), "--dpi", str(dpi)]
    if (THU_MUC_TESSDATA / f"{lang}.traineddata").is_file():
        # Đường dẫn tương đối: Tesseract trên Windows không mở được thư mục tên có dấu.
        lenh += ["--tessdata-dir", THU_MUC_TESSDATA.name]
    try:
        kq = subprocess.run(lenh, input=anh, capture_output=True, timeout=thoi_han,
                            cwd=THU_MUC_TESSDATA.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LoiOCR(f"Không chạy được Tesseract: {type(exc).__name__}.") from exc
    if kq.returncode:
        raise LoiOCR(f"Tesseract lỗi (kiểm tra gói {lang}.traineddata): "
                     + kq.stderr.decode("utf-8", "replace").strip()[-300:])
    return kq.stdout.decode("utf-8", "replace")


def ocr_trang(trang, lang="vie", *, psm=3, thoi_han=180):
    import pymupdf

    zoom = min(300 / 72, 4000 / max(trang.rect.width, trang.rect.height))
    anh = trang.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
    return ocr_anh(anh.tobytes("png"), lang, thoi_han, psm=psm, dpi=round(72 * zoom)).strip()


def _doc_trang(trang, lang):
    chu = trang.get_text().strip()
    # Trang trắng (không ảnh, không nét vẽ) thì không cần OCR.
    if len(chu) < IT_CHU and (trang.get_images() or trang.get_drawings()):
        return {"chu": ocr_trang(trang, lang), "nguon": "ocr"}
    return {"chu": chu, "nguon": "lop_chu"}


def doc_pdf(tep, lang="vie", *, doc_trang=None, gioi_han_trang=None):
    """Trả [{"trang": 1, "chu": "...", "nguon": "lop_chu" | "ocr"}, ...]."""
    import pymupdf  # nạp trễ: chỉ cần khi đọc PDF

    mo = {"stream": tep, "filetype": "pdf"} if isinstance(tep, bytes) else {"filename": tep}
    with pymupdf.open(**mo) as tai_lieu:
        if tai_lieu.needs_pass:
            raise ValueError("PDF có mật khẩu, không đọc được.")
        if gioi_han_trang is not None and len(tai_lieu) > gioi_han_trang:
            raise ValueError(f"PDF quá {gioi_han_trang} trang.")
        doc_trang = doc_trang or _doc_trang
        return [{"trang": so, **doc_trang(trang, lang)} for so, trang in enumerate(tai_lieu, 1)]
