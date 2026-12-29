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


def ocr_anh(anh, lang="vie", thoi_han=180):
    """Ảnh PNG (bytes) -> chữ. Lỗi thì ném LoiOCR, không trả chuỗi rỗng thay cho lỗi."""
    exe = tim_tesseract()
    if not exe:
        raise LoiOCR("PDF scan cần Tesseract-OCR nhưng máy chưa cài (xem README, mục OCR).")
    lenh = [exe, "stdin", "stdout", "-l", lang, "--psm", "3", "--dpi", "300"]
    if (THU_MUC_TESSDATA / f"{lang}.traineddata").is_file():
        # Đường dẫn tương đối: Tesseract trên Windows không mở được thư mục tên có dấu.
        lenh += ["--tessdata-dir", THU_MUC_TESSDATA.name]
    try:
        kq = subprocess.run(lenh, input=anh, capture_output=True, timeout=thoi_han,
                            cwd=THU_MUC_TESSDATA.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LoiOCR(f"Không chạy được Tesseract: {type(exc).__name__}.") from exc
    if kq.returncode:
        raise LoiOCR(f"Tesseract lỗi (kiểm tra gói ngôn ngữ '{lang}'): "
                     + kq.stderr.decode("utf-8", "replace").strip()[-300:])
    return kq.stdout.decode("utf-8", "replace")


def doc_pdf(tep, lang="vie"):
    """Trả [{"trang": 1, "chu": "...", "nguon": "lop_chu" | "ocr"}, ...]."""
    import pymupdf  # nạp trễ: chỉ cần khi đọc PDF

    ket_qua = []
    with pymupdf.open(tep) as tai_lieu:
        for so, trang in enumerate(tai_lieu, 1):
            chu, nguon = trang.get_text().strip(), "lop_chu"
            # Trang trắng (không ảnh, không nét vẽ) thì không cần OCR.
            if len(chu) < IT_CHU and (trang.get_images() or trang.get_drawings()):
                zoom = min(300 / 72, 4000 / max(trang.rect.width, trang.rect.height))
                anh = trang.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
                chu, nguon = ocr_anh(anh.tobytes("png"), lang).strip(), "ocr"
            ket_qua.append({"trang": so, "chu": chu, "nguon": nguon})
    return ket_qua
