"""Get the text out of a stored document, to check that a quoted passage is really in it.

Twelve file formats have a reader here. Each returns the document's words in reading order. The
readers keep no layout, so ``holds`` ignores spaces, line breaks and the punctuation between words.
A word that holds a digit is compared whole, with its sign, currency, separators and unit. ``$1,250``
is therefore not a part of ``$1,250,000``. Two words stay two words: ``12`` is found in ``12 500``,
because a table can hold two numbers side by side. A minus sign with a space after it is a dash.
"""
from __future__ import annotations

import csv
import email
import email.policy
import io
import json
import re
import zipfile
import zlib
from html.parser import HTMLParser
from typing import Any, Callable, Iterator
from xml.etree import ElementTree

# The folder in an Office file that holds what a person reads.
_OFFICE_PARTS = {"docx": "word/", "pptx": "ppt/slides/", "xlsx": "xl/"}


# What the readers raise on bytes that are not of their format. A wrong PDF raises pypdf's own errors,
# which are made from Exception only, so ``_pdf`` turns them into ValueError.
UNREADABLE = (ValueError, LookupError, zipfile.BadZipFile, zlib.error, ElementTree.ParseError)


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
    """Return the cells of each row. A line that begins with # is a remark, and its commas belong to its text."""
    lines = raw.decode("utf-8").splitlines(keepends=True)
    remarks = [line for line in lines if line.startswith("#")]
    table = csv.reader(io.StringIO("".join(line for line in lines if not line.startswith("#"))))
    return " ".join([*remarks, *(cell for row in table for cell in row)])


def _vtt(raw: bytes) -> str:
    """Return the cues without their tags. A tag such as <v Name> stands right before the first word."""
    return re.sub(r"<[^<>\n]*>", " ", raw.decode("utf-8"))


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
    "vtt": _vtt,
    "csv": _csv,
    "json": _json,
    "chat_json": _json,
    "eml": _eml,
    "plotly_html": _html,
    "pdf": _pdf,
    **{name: _office(folder) for name, folder in _OFFICE_PARTS.items()},
}


# Marks that text, tables and Markdown put around a word. They say nothing about a number.
_AROUND = "*_`|\"'\u2018\u2019\u201c\u201d"
_AFTER = _AROUND + ".,;:!?"
_PAIRS = ("()", "[]", "{}")
# Spaces that do not break a line can group the digits of one number.
_GROUPED = re.compile(r"(?<=\d)[\u00a0\u2007\u2009\u202f](?=\d)")


def _number_word(word: str) -> str:
    """Return a word that holds a digit without the marks around it. A bracket goes only when its partner is elsewhere."""
    before = None
    while word != before:
        before = word
        word = word.lstrip(_AROUND).rstrip(_AFTER)
        for opening, closing in _PAIRS:
            if word.startswith(opening) and closing not in word:
                word = word[1:]
            if word.endswith(closing) and opening not in word:
                word = word[:-1]
    return word


def _comparable(text: str) -> str:
    """Return the letters of the words without a digit, and each word with a digit whole and set apart."""
    kept = []
    for word in _GROUPED.sub("\u00b7", text).replace("\u2212", "-").split():
        if any(sign.isnumeric() for sign in word):
            kept.append(f"\n{_number_word(word)}\n")
        else:
            kept.append("".join(sign for sign in word if sign.isalpha()))
    return "".join(kept).casefold()


def holds(file_format: str, raw: bytes, passage: str) -> bool:
    """Say whether a document holds a passage, whatever its line breaks and the punctuation between its words."""
    wanted = _comparable(passage)
    return bool(wanted) and wanted in _comparable(READERS[file_format](raw))
