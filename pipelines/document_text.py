"""Get the text out of a stored document, to check that a quoted passage is really in it.

Twelve file formats have a reader here. Each returns the document's words in reading order. The
readers keep no layout, so ``holds`` compares letters and numbers only. A decimal point and a minus
sign belong to their number.
"""
from __future__ import annotations

import csv
import email
import email.policy
import io
import json
import re
import zipfile
from html.parser import HTMLParser
from typing import Any, Callable, Iterator
from xml.etree import ElementTree

# The folder in an Office file that holds what a person reads.
_OFFICE_PARTS = {"docx": "word/", "pptx": "ppt/slides/", "xlsx": "xl/"}


# What the readers raise on bytes that are not of their format. A wrong PDF raises pypdf's own errors,
# which are made from Exception only, so ``_pdf`` turns them into ValueError.
UNREADABLE = (ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError)


class _Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_data(self, data: str) -> None:
        self.found.append(data)


def _strings(value: Any) -> Iterator[str]:
    """Yield every name and value of a JSON document. ``name: value`` is how a fact is quoted."""
    if isinstance(value, dict):
        for name, held in value.items():
            yield name
            yield from _strings(held)
    elif isinstance(value, list):
        for held in value:
            yield from _strings(held)
    elif value is not None:
        yield str(value)


def _json(raw: bytes) -> str:
    return " ".join(_strings(json.loads(raw, parse_float=str, parse_int=str)))


def _csv(raw: bytes) -> str:
    return " ".join(cell for row in csv.reader(io.StringIO(raw.decode("utf-8"))) for cell in row)


def _html(raw: bytes) -> str:
    parser = _Words()
    parser.feed(raw.decode("utf-8"))
    parser.close()
    return " ".join(parser.found)


def _eml(raw: bytes) -> str:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    body = message.get_body(("plain", "html"))
    return "" if body is None else body.get_content()


def _pdf(raw: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        return " ".join(page.extract_text() for page in PdfReader(io.BytesIO(raw)).pages)
    except PyPdfError as error:
        raise ValueError(str(error)) from error


def _office(folder: str) -> Callable[[bytes], str]:
    def read(raw: bytes) -> str:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = [n for n in archive.namelist() if n.startswith(folder) and n.endswith(".xml")]
            roots = [ElementTree.fromstring(archive.read(name)) for name in sorted(names)]
        return " ".join(text for root in roots for text in root.itertext())

    return read


def _plain(raw: bytes) -> str:
    return raw.decode("utf-8")


READERS: dict[str, Callable[[bytes], str]] = {
    "txt": _plain,
    "md": _plain,
    "vtt": _plain,
    "csv": _csv,
    "json": _json,
    "chat_json": _json,
    "eml": _eml,
    "plotly_html": _html,
    "pdf": _pdf,
    **{name: _office(folder) for name, folder in _OFFICE_PARTS.items()},
}


# A number with its minus sign and decimal points, or a run of letters.
_PIECE = re.compile(r"(?:(?<!\w)[-\u2212])?(?:\d+(?:\.\d+)*|(?<![\w.])\.\d+)|[^\W\d_]+")


def _bare(text: str) -> str:
    """Return letters and numbers without spaces and punctuation. A space stays between two numbers."""
    kept = ""
    for piece in _PIECE.findall(text):
        kept += " " + piece if kept[-1:].isdigit() and not piece[0].isalpha() else piece
    return kept.replace("\u2212", "-").casefold()


def holds(file_format: str, raw: bytes, passage: str) -> bool:
    """Say whether a document holds a passage, whatever its line breaks and punctuation."""
    wanted = _bare(passage)
    if not wanted:
        return False
    # A passage that begins or ends with a number must not match a part of a longer number.
    before = "" if wanted[0].isalpha() else r"(?<![\d.-])"
    after = r"(?!\.?\d)" if wanted[-1].isdigit() else ""
    return re.search(before + re.escape(wanted) + after, _bare(READERS[file_format](raw))) is not None
