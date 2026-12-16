"""Split documents into overlapping, sentence-aligned passages.

The original backend embedded each whole document as one vector. MiniLM only
reads the first 256 tokens, so anything after the first page was invisible
to search, and the QA model got one huge, mostly irrelevant context. Small
passages fix both problems.
"""
import re

_SENTENCE_END = re.compile(r"(?<=[.!?。])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9])|\n{2,}")


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    # Single newlines inside paragraphs are usually just line wrapping.
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sentences(text: str):
    sentences, start = [], 0
    for match in _SENTENCE_END.finditer(text):
        piece = text[start:match.start()].strip()
        if piece:
            sentences.append(piece)
        start = match.end()
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def _hard_wrap(sentence: str, size: int):
    """Break a sentence longer than ``size`` on word boundaries."""
    words, out, current = sentence.split(" "), [], ""
    for word in words:
        if current and len(current) + 1 + len(word) > size:
            out.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    if current:
        out.append(current)
    return out


def chunk_text(text: str, size: int = 900, overlap: int = 150):
    text = normalize(text)
    if not text:
        return []

    sentences = []
    for sentence in split_sentences(text):
        sentences.extend(_hard_wrap(sentence, size) if len(sentence) > size else [sentence])

    chunks, current = [], []
    length = 0
    for sentence in sentences:
        if current and length + len(sentence) + 1 > size:
            chunks.append(" ".join(current))
            # Carry the last sentences over so facts that straddle a
            # boundary are still found together.
            carry, carry_len = [], 0
            for prev in reversed(current):
                if carry_len + len(prev) > overlap:
                    break
                carry.insert(0, prev)
                carry_len += len(prev) + 1
            current, length = carry, carry_len
        current.append(sentence)
        length += len(sentence) + 1
    if current:
        chunks.append(" ".join(current))
    return chunks
