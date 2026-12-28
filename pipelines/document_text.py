"""Get the text out of a stored document, to check that a quoted passage is really in it.

Twelve file formats have a reader here. Each returns the blocks of a document: its paragraphs, cells,
messages or, where a format marks none, its whole text. ``holds`` looks for a passage inside one
block. Only the kind and number of spaces and line breaks may differ. Every other character counts,
and the passage must begin and end where a word does. ``$1,250`` is therefore not in ``$1,250,000``.

``holds`` says that the words are there. It cannot say that they mean the same on their own: ``10 ppm``
is found in ``< 10 ppm``, and ``12`` in ``12 500`` when an ordinary space groups the digits.
"""
from __future__ import annotations

import csv
import email
import email.policy
import html
import io
import itertools
import json
import re
import zipfile
import zlib
from html.parser import HTMLParser
from typing import Any, Callable, Iterator
from xml.etree import ElementTree

# What the readers raise on bytes that are not of their format. A wrong PDF raises pypdf's own errors,
# which are made from Exception only, so ``_pdf`` turns them into ValueError.
UNREADABLE = (ValueError, LookupError, zipfile.BadZipFile, zlib.error, ElementTree.ParseError)

# Tags inside a line of HTML. Every other tag ends the block before it.
_INLINE = {"a", "abbr", "b", "code", "em", "i", "mark", "s", "small", "span", "strong", "sub", "sup", "u"}
_UNSEEN = {"script", "style"}
_CUE_TAG = re.compile(r"</?(?:c|i|b|u|v|lang|ruby|rt)(?:[.\s][^<>\n]*)?>|<[0-9:.]+>")


class _Blocks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found = [""]
        self.unseen = False

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag not in _INLINE:
            self.found.append("")
        if tag in _UNSEEN:
            self.unseen = True

    def handle_endtag(self, tag: str) -> None:
        self.unseen = False
        if tag not in _INLINE:
            self.found.append("")

    def handle_data(self, data: str) -> None:
        if not self.unseen:
            self.found[-1] += data


def _strings(value: Any) -> Iterator[str]:
    """Yield every text of a JSON document, and every named value as ``name: value``, which is how a fact is quoted."""
    if isinstance(value, dict):
        for name, held in value.items():
            if isinstance(held, str):
                yield f"{name.replace('_', ' ')}: {held}"
            yield from _strings(held)
    elif isinstance(value, list):
        for held in value:
            yield from _strings(held)
    elif isinstance(value, str):
        yield value


def _json(raw: bytes) -> list[str]:
    return list(_strings(json.loads(raw, parse_float=str, parse_int=str)))


def _csv(raw: bytes) -> list[str]:
    """Return each cell. A line that begins with # outside a quoted cell is a remark, and its commas belong to its text."""
    lines = iter(io.StringIO(raw.decode("utf-8"), newline=""))
    found: list[str] = []
    for line in lines:
        # The csv reader takes further lines only while a quoted cell is open.
        found += [line] if line.startswith("#") else next(csv.reader(itertools.chain([line], lines)), [])
    return found


def _vtt(raw: bytes) -> list[str]:
    """Return the text of each cue without its tags."""
    found = []
    for part in re.split(r"\n[ \t]*\n", raw.decode("utf-8").replace("\r\n", "\n")):
        lines = part.split("\n")
        times = [place for place, line in enumerate(lines) if "-->" in line]
        if times:
            found.append(html.unescape(_CUE_TAG.sub("", "\n".join(lines[times[0] + 1:]))))
    return found


def _html(raw: bytes) -> list[str]:
    parser = _Blocks()
    parser.feed(raw.decode("utf-8"))
    parser.close()
    return parser.found


def _eml(raw: bytes) -> list[str]:
    body = email.message_from_bytes(raw, policy=email.policy.default).get_body(("plain", "html"))
    if body is None:
        return []
    text = body.get_content()
    return _html(text.encode("utf-8")) if body.get_content_subtype() == "html" else [text]


def _pdf(raw: bytes) -> list[str]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        return ["\n".join(page.extract_text() for page in PdfReader(io.BytesIO(raw)).pages)]
    except PyPdfError as error:
        raise ValueError(str(error)) from error


def _name(element: ElementTree.Element) -> str:
    return element.tag.rpartition("}")[2]


def _parts(raw: bytes, folder: str) -> dict[str, ElementTree.Element]:
    """Return the XML files of one folder in an Office file."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = [name for name in archive.namelist() if name.startswith(folder) and name.endswith(".xml")]
        return {name: ElementTree.fromstring(archive.read(name)) for name in names}


def _run_text(element: ElementTree.Element) -> str:
    """Join the pieces of a paragraph. A program can cut one number into several pieces."""
    return "".join((part.text or "") if _name(part) == "t" else " " if _name(part) in ("tab", "br", "cr") else "" for part in element.iter())


def _paragraphs(folder: str) -> Callable[[bytes], list[str]]:
    return lambda raw: [_run_text(part) for root in _parts(raw, folder).values() for part in root.iter() if _name(part) == "p"]


def _xlsx(raw: bytes) -> list[str]:
    """Return each cell as it was stored. A cell of the type ``s`` holds the place of its text in a list."""
    parts = _parts(raw, "xl/")
    shared = [_run_text(item) for item in parts.pop("xl/sharedStrings.xml", ElementTree.Element("sst"))]
    found = []
    for name, root in parts.items():
        for cell in (part for part in root.iter() if _name(part) == "c" and name.startswith("xl/worksheets/")):
            value = next((part.text or "" for part in cell if _name(part) == "v"), None)
            found.append(_run_text(cell) if value is None else shared[int(value)] if cell.get("t") == "s" else value)
    return found


def _plain(raw: bytes) -> list[str]:
    return [raw.decode("utf-8")]


READERS: dict[str, Callable[[bytes], list[str]]] = {
    "txt": _plain,
    "md": _plain,
    "vtt": _vtt,
    "csv": _csv,
    "json": _json,
    "chat_json": _json,
    "eml": _eml,
    "plotly_html": _html,
    "pdf": _pdf,
    "docx": _paragraphs("word/"),
    "pptx": _paragraphs("ppt/slides/"),
    "xlsx": _xlsx,
}


def _spaced(text: str) -> str:
    """Return the text with one space between two words. A space that does not break a line stays as it is."""
    return re.sub(r"[ \t\r\n\f\v]+", " ", text).strip(" ")


def holds(file_format: str, raw: bytes, passage: str) -> bool:
    """Say whether one block of a document holds a passage, character for character and in whole words."""
    wanted = _spaced(passage)
    if not any(sign.isalnum() for sign in wanted):
        return False
    return any(f" {wanted} " in f" {_spaced(block)} " for block in READERS[file_format](raw))
