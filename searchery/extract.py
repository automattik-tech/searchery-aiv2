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

# Bump when extraction changes, so existing libraries are re-read on start.
EXTRACT_VERSION = 2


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
    try:
        page_texts = _pdf_pages_pdfium(path)
    except ImportError:
        page_texts = _pdf_pages_pypdf(path)
    pages = []
    for number, text in enumerate(page_texts, start=1):
        # Re-join words hyphenated across line breaks.
        text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
        if text.strip():
            pages.append((text, number))
    return pages


def _pdf_pages_pdfium(path: Path):
    """Extract page text with PDFium (the PDF engine in Chrome).

    Typeset PDFs (books, InDesign exports) usually store real space
    characters between words, and kerning as small gaps *inside* words.
    Every PDF reader guesses extra spaces from gaps, which turns kerned
    words into "Af ter" and "ser vant". PDFium marks which spaces it guessed,
    so on lines where most word breaks are real spaces, the guessed ones are
    dropped. Lines made of gaps only (e.g. LaTeX output) keep them.
    """
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    texts = []
    pdf = pdfium.PdfDocument(str(path))
    try:
        for page in pdf:
            try:
                textpage = page.get_textpage()
                handle = textpage.raw
                count = raw.FPDFText_CountChars(handle)
                text = textpage.get_text_range(0, count)
                if len(text) == count:  # one string position per PDF character
                    chars = [
                        (ch, ch == " " and bool(raw.FPDFText_IsGenerated(handle, i)))
                        for i, ch in enumerate(text)
                    ]
                else:  # rare (characters outside the BMP): ask char by char
                    chars = [
                        (chr(raw.FPDFText_GetUnicode(handle, i)), bool(raw.FPDFText_IsGenerated(handle, i)))
                        for i in range(count)
                    ]
                texts.append(_drop_guessed_spaces(chars))
                textpage.close()
            except Exception:  # a single broken page should not sink the file
                texts.append("")
            finally:
                page.close()
    finally:
        pdf.close()
    return texts


def _drop_guessed_spaces(chars):
    """``chars`` is ``[(character, was_guessed)]`` for one page."""
    lines, line = [], []
    for ch, guessed in chars:
        if ch == "\n":
            lines.append(line)
            line = []
        elif ch == "\r":
            continue
        elif ch == "\x02":  # PDFium's marker for a line-end soft hyphen
            line.append(("-", False))
        else:
            line.append((ch, guessed))
    lines.append(line)

    out = []
    for line in lines:
        real = sum(1 for ch, g in line if ch == " " and not g)
        guessed = sum(1 for ch, g in line if ch == " " and g)
        trust_real = real > 0 and real >= guessed
        out.append("".join(ch for ch, g in line if not (trust_real and g and ch == " ")))
    return "\n".join(out)


def _pdf_pages_pypdf(path: Path):
    from pypdf import PdfReader

    texts = []
    for page in PdfReader(str(path)).pages:
        try:
            texts.append(page.extract_text() or "")
        except Exception:
            texts.append("")
    return texts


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
