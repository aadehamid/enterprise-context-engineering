"""Get the lines of a stored document, to check that a quoted passage is really in it.

This check finds a mistake of the publisher, such as a quote from another version of a document. It is
no defence against a document that somebody built to mislead. The digest of the bundle does that,
because it ties every byte to the publisher's release.

The documents have no fixed layout. A line is a whole paragraph, bullet, table row, chat message line or
subtitle. The publisher quotes whole lines only, so ``holds`` wants one line that is equal to the passage.
Only the kind and number of spaces may differ. ``$1,250`` is therefore not found in ``$1,250,000``, and
``10 ppm`` is not found in ``< 10 ppm``.

The lines are built in the way in which the publisher builds them before it quotes. The README beside the
lockfile names the publisher's own reader. The cells of a table row are joined by `` | ``, and a value of a JSON document is
written as ``name: value``. A row of a CSV file keeps its commas.

What this check does not see:

* It does not compare the place that the locator names. A passage that stands in another part of the same
  document is found.
* It reads the text and not the look. A raised digit, a struck word or a hidden sheet is plain text here.
* A cell with a formula gives the result that was stored with it. Nothing is calculated again, and no script of
  a page is run, so the figures of a chart are not read.
* A number of a workbook, a JSON document or a pasted list is compared to four decimals, a time of a workbook to
  the minute, and neither in the format in which the program shows it.
* The headers, footers, notes and comments of an Office file and the names of speakers and senders are not read.
"""
from __future__ import annotations

import email
import email.policy
import html
import io
import json
import re
from datetime import date, datetime, time
from html.parser import HTMLParser
from typing import Any, Callable, Iterable, Iterator

_CLOCK = r"(?:\d{2,}:)?\d{2}:\d{2}\.\d{3}"
_CUE = re.compile(rf"^{_CLOCK} --> {_CLOCK}[^\n]*\n((?:[^\n]+\n?)+)", re.M)
_SPEAKER = re.compile(r"^<v(?:\.[\w.]+)? [^>]+>(.*?)(?:</v>)?$", re.S)
_BLOCKS = {"p", "li", "tr", "div", "figcaption", "dt", "dd", "button", "label", "caption", "h1", "h2", "h3", "h4", "h5", "h6", "title", "footer", "header", "br"}


class Unreadable(ValueError):
    """Raised when the bytes are no document of the stated format."""


def _value(value: Any) -> str:
    """Return a cell or a JSON value as a person reads it."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M") if (value.hour, value.minute) != (0, 0) else value.strftime("%Y-%m-%d")
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return str(value)


def _row(cells: Iterable[str]) -> str:
    return " | ".join(cells)


def _text(raw: bytes) -> list[str]:
    """Return the text. A row of a CSV file is quoted as it stands in the file, with its commas."""
    return [raw.decode("utf-8")]


def _md(raw: bytes) -> list[str]:
    """Return each line, and a heading without its signs."""
    return [re.sub(r"^#{1,6} +(.+?)(?: +#+)?$", r"\1", line.rstrip()) for line in raw.decode("utf-8").split("\n")]


def _pairs(value: Any) -> Iterator[str]:
    """Return the values of a JSON document, each with its name. An underscore in a name is read as a space."""
    for name, part in value.items() if isinstance(value, dict) else (("", part) for part in value):
        if isinstance(part, (dict, list)):
            yield from _pairs(part)
        elif part not in (None, ""):
            yield f"{name.replace('_', ' ')}: {_value(part)}" if name else _value(part)


def _json(raw: bytes) -> list[str]:
    body = json.loads(raw.decode("utf-8"))
    if not isinstance(body, dict):
        raise Unreadable("the file is no JSON object")
    return list(_pairs(body))


def _pasted(value: Any) -> Iterator[str]:
    """Return the rows of a list that somebody pasted into a chat."""
    for row in value if isinstance(value, list) else [value]:
        if isinstance(row, dict) and any(isinstance(part, list) for part in row.values()):
            for name, part in row.items():
                yield from _pasted(part) if isinstance(part, (list, dict)) else [f"{name}: {_value(part)}"]
        elif isinstance(row, dict):
            yield _row(json.dumps(part) if isinstance(part, dict) else _value(part) for part in row.values())
        else:
            yield _row(map(_value, row)) if isinstance(row, list) else _value(row)


def _chat(raw: bytes) -> list[str]:
    return [line for message in json.loads(raw.decode("utf-8"))["messages"] for line in (message["text"], *_pasted(message.get("attachment") or []))]


def _vtt(raw: bytes) -> list[str]:
    """Return the words of each subtitle, without the name of the speaker."""
    text = raw.decode("utf-8").replace("\r\n", "\n")
    cues = _CUE.findall(text)
    if not text.startswith("WEBVTT") or len(cues) != text.count(" --> "):
        raise Unreadable("the file is no WebVTT transcript, or a subtitle has another form than the others")
    found = []
    for cue in cues:
        spoken = _SPEAKER.match(cue.strip())
        if spoken is None or re.search(r"<v[ .]", spoken[1]):
            raise Unreadable("a subtitle has no speaker or two speakers")
        found.append(" ".join(html.unescape(re.sub(r"</?[a-z][^>]*>", "", spoken[1])).split()))
    return found


def _eml(raw: bytes) -> list[str]:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    if message["From"] is None or message["Subject"] is None:
        raise Unreadable("the file is no email message")
    return [str(message["Subject"]), message.get_content()]


class _Page(HTMLParser):
    """The visible text of a page. A script and a style are not visible."""

    def __init__(self) -> None:
        super().__init__()
        self.found, self.hidden, self.cells = [""], 0, 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in ("td", "th"):
            self.found[-1] += " | " if self.cells else ""
            self.cells += 1
        elif tag in _BLOCKS:
            self.found.append("")
            self.cells = 0 if tag == "tr" else self.cells

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self.hidden -= 1
        elif tag in ("table", "p", "div", "h1", "h2", "h3"):
            self.found.append("")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.found[-1] += data.replace("\n", " ")


def _html(raw: bytes) -> list[str]:
    page = _Page()
    page.feed(raw.decode("utf-8"))
    page.close()
    return page.found


def _pdf(raw: bytes) -> list[str]:
    from pypdf import PdfReader

    # The program that writes the PDF files stores the dot of a list as the sign 0x7F. A person sees the dot.
    return [page.extract_text().replace("\x7f", "\u2022") for page in PdfReader(io.BytesIO(raw)).pages]


def _docx(raw: bytes) -> list[str]:
    from docx import Document
    from docx.table import Table

    found = []
    for part in Document(io.BytesIO(raw)).iter_inner_content():
        if isinstance(part, Table):
            for row in part.rows:
                cells = {id(cell._tc): cell for cell in row.cells}  # A cell that spans columns comes once for each of them.
                found.append(_row(" ".join(cell.text.split()) for cell in cells.values()).strip(" |"))
        else:
            found.append(part.text)
    return found


def _shapes(shapes: Any) -> Iterator[Any]:
    for shape in shapes:
        yield from _shapes(shape.shapes) if hasattr(shape, "shapes") else [shape]


def _pptx(raw: bytes) -> list[str]:
    from pptx import Presentation

    found: list[str] = []
    for shape in (shape for slide in Presentation(io.BytesIO(raw)).slides for shape in _shapes(slide.shapes)):
        if shape.has_text_frame:
            found += [paragraph.text.replace("\v", " ") for paragraph in shape.text_frame.paragraphs]
        elif shape.has_table:
            found += [_row(" ".join(cell.text.split()) for cell in row.cells if not cell.is_spanned).strip(" |") for row in shape.table.rows]
    return found


def _xlsx(raw: bytes) -> list[str]:
    from openpyxl import load_workbook

    return [_row(_value(cell.value) for cell in row if cell.value is not None) for sheet in load_workbook(io.BytesIO(raw), data_only=True).worksheets for row in sheet.iter_rows()]


READERS: dict[str, Callable[[bytes], list[str]]] = {
    "txt": _text, "csv": _text, "md": _md, "json": _json, "chat_json": _chat, "vtt": _vtt, "eml": _eml,
    "plotly_html": _html, "pdf": _pdf, "docx": _docx, "pptx": _pptx, "xlsx": _xlsx,
}


def _spaced(text: str) -> str:
    """Return a line with one space between two words. Other rare spaces stay, because one can part the digits of a number."""
    return re.sub(r"[ \t\r\f\v\u00a0]+", " ", text).strip()


def lines(file_format: str, raw: bytes) -> list[str]:
    """Return the lines of a document that hold something, or raise ``Unreadable``."""
    try:
        return [line for part in READERS[file_format](raw) for line in map(_spaced, part.split("\n")) if line]
    except (Unreadable, ImportError):  # A missing package is no fault of the document.
        raise
    except Exception as error:  # Each library has errors of its own for a broken file, and all of them mean the same here.
        raise Unreadable(f"{type(error).__name__}: {error}") from error


def holds(file_format: str, raw: bytes, passage: str) -> bool:
    """Say whether one line of a document is the passage."""
    return bool(_spaced(passage)) and _spaced(passage) in lines(file_format, raw)
