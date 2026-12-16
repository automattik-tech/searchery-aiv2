"""Turn uploaded files into text sections.

Each extractor returns a list of ``(text, page)`` tuples. ``page`` is a
1-based page number for PDFs and ``None`` for formats without pages, so
answers can cite "report.pdf, p. 4".
"""
import csv
import html
import io
import re
from pathlib import Path

IMAGE_EXTENSIONS = {"png", "jpg", "jpeg"}


def extract(path: Path):
    ext = path.suffix.lower().lstrip(".")
    if ext == "pdf":
        return _pdf(path)
    if ext == "docx":
        return _docx(path)
    if ext in {"txt", "md"}:
        return [(_read_text(path), None)]
    if ext == "csv":
        return [(_csv(path), None)]
    if ext in {"html", "htm"}:
        return [(_html(path), None)]
    if ext in IMAGE_EXTENSIONS:
        return [(_ocr(path), None)]
    raise ValueError(f"Unsupported file type: .{ext}")


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _pdf(path: Path):
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:  # a single broken page should not sink the file
            text = ""
        # Re-join words hyphenated across line breaks.
        text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
        if text.strip():
            pages.append((text, number))
    return pages


def _docx(path: Path):
    from docx import Document

    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs]
    # Tables hold a lot of the content in real-world documents.
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return [("\n".join(parts), None)]


def _csv(path: Path) -> str:
    text = _read_text(path)
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return ""
    header, body = rows[0], rows[1:]
    lines = []
    for row in body:
        pairs = [f"{h}: {v}" for h, v in zip(header, row) if v.strip()]
        lines.append("; ".join(pairs) + ".")
    return "\n".join(lines) if lines else ", ".join(header)


def _html(path: Path) -> str:
    text = _read_text(path)
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(text)


def _ocr(path: Path) -> str:
    """OCR is optional: install Tesseract + ``pytesseract`` to enable it."""
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return ""
    try:
        with Image.open(path) as img:
            return pytesseract.image_to_string(img)
    except Exception:
        return ""
