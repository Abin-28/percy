"""Turn attached files into text, so that the language model can read them.

PDF, Word, Excel, PowerPoint, CSV, text and calendar files are read directly. Pictures and scanned
PDFs go through text recognition (OCR), which runs on our own computer too.
"""
import io
import logging
from functools import lru_cache
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader

log = logging.getLogger(__name__)

MAX_BYTES = 15_000_000
MAX_PDF_PAGES = 5
MAX_ROWS = 50     # rows of a table


def read(name: str, data: bytes) -> str:
    """The file name and the text of the file. Unknown and broken files only give their name."""
    reader = READERS.get(Path(name).suffix.lower())
    if reader is None or len(data) > MAX_BYTES:
        return f"File: {name} (cannot be read)"
    try:
        return f"File: {name}\n{reader(data)}".strip()
    except Exception as error:  # for example a broken or password-protected file
        log.warning("Could not read an attachment (%s)", type(error).__name__)
        return f"File: {name} (cannot be read)"


def _pdf(data: bytes) -> str:
    pages = PdfReader(io.BytesIO(data)).pages[:MAX_PDF_PAGES]
    text = "\n".join(page.extract_text() for page in pages).strip()
    if text:
        return text
    return "\n".join(_picture(image.data) for page in pages for image in page.images)  # a scan


def _word(data: bytes) -> str:
    document = Document(io.BytesIO(data))
    lines = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        lines += [" | ".join(cell.text for cell in row.cells) for row in table.rows[:MAX_ROWS]]
    return "\n".join(line for line in lines if line.strip())


def _excel(data: bytes) -> str:
    lines = []
    for sheet in load_workbook(io.BytesIO(data), read_only=True, data_only=True):
        for row in sheet.iter_rows(max_row=MAX_ROWS, values_only=True):
            cells = [str(cell) for cell in row if cell is not None]
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def _powerpoint(data: bytes) -> str:
    slides = Presentation(io.BytesIO(data)).slides
    return "\n".join(shape.text_frame.text for slide in slides for shape in slide.shapes
                     if shape.has_text_frame and shape.text_frame.text.strip())


def _plain(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:  # files from an older Excel
        return data.decode("cp1252", errors="replace")


def _picture(data: bytes) -> str:
    lines, _ = _text_recognition()(data)
    return "\n".join(text for _, text, _ in lines or [])


@lru_cache
def _text_recognition():
    from rapidocr_onnxruntime import RapidOCR  # loaded only for the first picture, because it is slow
    return RapidOCR()


READERS = {
    ".pdf": _pdf, ".docx": _word, ".xlsx": _excel, ".pptx": _powerpoint,
    ".csv": _plain, ".txt": _plain, ".ics": _plain,
    ".jpg": _picture, ".jpeg": _picture, ".png": _picture,
}
