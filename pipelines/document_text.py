"""Get the text out of a stored document, to check that a quoted passage is really in it.

This check finds a mistake of the publisher, such as a quote from another version of a document. It is
no defence against a document that somebody built to mislead. The digest of the bundle does that,
because it ties every byte to the publisher's release.

The publisher writes its documents with code of its own, and each of the twelve formats uses few
elements. The readers for HTML, subtitles, e-mail and Office files know those elements and refuse a
document with any other, because a superscript, a hidden sheet or a second kind of cell can change
what a person sees.

A reader returns the blocks of a document: its paragraphs, cells or subtitles, and for a PDF its whole
text. ``holds`` looks for a passage inside one block. Only the kind and number of spaces and line breaks
may differ, and in the name of a JSON value an underscore between two letters counts as a space. Every
other character counts, and the passage must begin and end where a word does. ``$1,250`` is therefore
not in ``$1,250,000``.

What this check does not see:

* A passage can mean something else on its own. ``10 ppm`` is found in ``< 10 ppm``, and ``12`` in
  ``12 500`` when an ordinary space groups the digits.
* A PDF gives its text without its layout, so a raised digit there looks like any other.
* The style sheets of Word and PowerPoint files are not read, and no script of a page is run.
* A cell with a formula gives the result that was stored with it. Nothing is calculated again.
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
from typing import Any, Callable, Iterable, Iterator
from xml.etree import ElementTree

# What the readers raise on bytes that they cannot read. A wrong PDF raises pypdf's own errors, which
# are made from Exception only, so ``_pdf`` turns them into ValueError. zipfile raises RuntimeError for
# an encrypted part and NotImplementedError, which is made from it, for an unknown compression.
UNREADABLE = (ValueError, LookupError, RuntimeError, csv.Error, zipfile.BadZipFile, zlib.error, ElementTree.ParseError)

# Each element as the publisher writes it, with the names of its attributes.
_HTML = set("html[lang] head[] meta[charset] title[] script[] script[src] script[id,type] body[] section[] div[id] h1[] h2[] p[]".split())
_DOCX = set(
    "document[Ignorable] body[] p[] pPr[] pStyle[val] r[] t[] tbl[] tblPr[] tblW[type,w] tblGrid[] gridCol[w] tr[] tc[] tcPr[] tcW[type,w] "
    "tblLook[firstColumn,firstRow,lastColumn,lastRow,noHBand,noVBand,val] sectPr[rsidR,rsidRPr,rsidSect] pgSz[h,w] "
    "pgMar[bottom,footer,gutter,header,left,right,top] cols[space] docGrid[linePitch]".split())
_PPTX = set(
    "sld[] cSld[] spTree[] sp[] nvGrpSpPr[] nvSpPr[] cNvPr[id,name] cNvGrpSpPr[] cNvSpPr[] cNvSpPr[txBox] nvPr[] ph[type] grpSpPr[] spPr[] spLocks[noGrp] "
    "xfrm[] off[x,y] ext[cx,cy] prstGeom[prst] avLst[] noFill[] txBody[] bodyPr[] bodyPr[wrap] spAutoFit[] lstStyle[] p[] pPr[] defRPr[sz] r[] t[] "
    "clrMapOvr[] masterClrMapping[]".split())
_XLSX = set("workbook[] sheets[] sheet[id,name,sheetId] worksheet[] sheetData[] row[r] c[r] c[r,t] is[] t[space] f[] v[]".split())
_CLOCK = r"((?:\d\d:)?\d\d:\d\d\.\d{3})"
_OFFICE = "http://schemas.openxmlformats.org/{}/2006/main"
_WORD, _DRAWING, _SLIDE, _SHEET = (_OFFICE.format(name) for name in ("wordprocessingml", "drawingml", "presentationml", "spreadsheetml"))


def _known(name: str, attributes: Iterable[str], known: set[str]) -> None:
    written = f"{name}[{','.join(sorted(attributes))}]"
    if written not in known:
        raise ValueError(f"the element {written} is none that this reader knows")


class _Page(HTMLParser):
    """The headings and paragraphs of a page. A page is refused when one of them, or the title, holds another element."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []
        self.open = ""

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        _known(tag, (name for name, _ in attrs), _HTML)
        if self.open:
            raise ValueError(f"the element {tag} stands inside {self.open}")
        if tag in ("title", "h1", "h2", "p"):
            self.open = tag
            self.found.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag not in {name.partition("[")[0] for name in _HTML} or self.open not in ("", tag):
            raise ValueError(f"the end tag {tag} closes nothing that is open")
        self.open = ""

    def handle_data(self, data: str) -> None:
        if self.open not in ("", "title"):
            self.found[-1] += data


def _strings(value: Any) -> Iterator[str]:
    """Yield every text of a JSON document, and every named one also as ``name: text``, which is how a fact is quoted.

    An underscore between two letters is quoted as a space. One beside a digit stays, because it can part a number.
    """
    if isinstance(value, dict):
        for name, held in value.items():
            if isinstance(held, str):
                yield f"{re.sub('(?<=[A-Za-z])_(?=[A-Za-z])', ' ', name)}: {held}"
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


def _plain(raw: bytes) -> list[str]:
    """Return the paragraphs, which blank lines part."""
    return re.split(r"\n[ \t]*\n", raw.decode("utf-8").replace("\r\n", "\n"))


def _vtt(raw: bytes) -> list[str]:
    """Return the text of each cue. The only tag names the speaker at the start of a line."""
    title, *parts = re.split(r"\n\n+", raw.decode("utf-8").replace("\r\n", "\n").rstrip("\n"))
    if title != "WEBVTT":
        raise ValueError(f"the file begins with {title[:40]!r} and not with WEBVTT alone")
    found = []
    for part in parts:
        lines = part.split("\n")
        if re.match(r"NOTE(?:\s|$)", part):
            continue
        if "-->" in lines[0]:
            lines.insert(0, "")
        times = re.fullmatch(f"{_CLOCK} --> {_CLOCK}", lines[1]) if len(lines) > 2 else None
        if times is None or len(times[1]) != len(times[2]) or times[1] >= times[2]:
            raise ValueError(f"the part that begins with {part[:40]!r} is no cue and no note")
        text = "\n".join(re.sub(r"^<v [^<>&]+>", "", line) for line in lines[2:])
        if "<" in text or "-->" in text:
            raise ValueError(f"the cue {text[:40]!r} holds a tag that this reader does not know")
        found.append(html.unescape(text))
    return found


def _html(raw: bytes) -> list[str]:
    page = _Page()
    page.feed(raw.decode("utf-8"))
    page.close()
    return page.found


def _eml(raw: bytes) -> list[str]:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    if message.get_content_type() != "text/plain" or set(message["Content-Type"].params if message["Content-Type"] else ()) - {"charset"}:
        raise ValueError(f"the message is {message['Content-Type']} and not one plain text")
    return _plain(message.get_content().encode("utf-8"))


def _pdf(raw: bytes) -> list[str]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        return ["\n".join(page.extract_text() for page in PdfReader(io.BytesIO(raw)).pages)]
    except PyPdfError as error:
        raise ValueError(str(error)) from error


def _parts(raw: bytes, wanted: str, known: set[str], *namespaces: str) -> list[ElementTree.Element]:
    """Return the XML files of an Office file whose names fit, after a look at each of their elements."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        found = [ElementTree.fromstring(archive.read(name)) for name in archive.namelist() if re.fullmatch(wanted, name)]
    if not found:
        raise ValueError(f"the file has no part {wanted}")
    for element in (element for root in found for element in root.iter()):
        namespace, _, name = element.tag.lstrip("{").rpartition("}")
        if namespace not in namespaces:
            raise ValueError(f"the element {element.tag} is none that this reader knows")
        _known(name, (attribute.rpartition("}")[2] for attribute in element.attrib), known)
    return found


def _texts(roots: list[ElementTree.Element], namespace: str) -> list[str]:
    """Return the paragraphs. A program can cut one number into several runs."""
    return ["".join(text.text or "" for text in part.iter(f"{{{namespace}}}t")) for root in roots for part in root.iter(f"{{{namespace}}}p")]


def _docx(raw: bytes) -> list[str]:
    return _texts(_parts(raw, r"word/document\.xml", _DOCX, _WORD), _WORD)


def _pptx(raw: bytes) -> list[str]:
    return _texts(_parts(raw, r"ppt/slides/[^/]+\.xml", _PPTX, _SLIDE, _DRAWING), _DRAWING)


def _xlsx(raw: bytes) -> list[str]:
    """Return the text or the number of each cell. A workbook with styles is refused, so a number is shown as it is stored."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for name in archive.namelist():
            if name.startswith("xl/") and not re.fullmatch(r"xl/(?:workbook\.xml|_rels/workbook\.xml\.rels|worksheets/[^/]+\.xml)", name):
                raise ValueError(f"the part {name} is none that this reader knows")
    _parts(raw, r"xl/workbook\.xml", _XLSX, _SHEET)
    found = []
    for cell in (cell for root in _parts(raw, r"xl/worksheets/[^/]+\.xml", _XLSX, _SHEET) for cell in root.iter(f"{{{_SHEET}}}c")):
        kind = cell.get("t")
        if kind not in (None, "inlineStr", "e"):
            raise ValueError(f"a cell of the type {kind} is none that this reader knows")
        found += [text.text or "" for text in cell.iter(f"{{{_SHEET}}}{'t' if kind == 'inlineStr' else 'v'}")]
    return found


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
    "docx": _docx,
    "pptx": _pptx,
    "xlsx": _xlsx,
}


def _spaced(text: str) -> str:
    """Return the text with one space between two words. A space that does not break a line stays as it is."""
    return re.sub(r"[ \t\r\n\f\v]+", " ", text).strip(" ")


def holds(file_format: str, raw: bytes, passage: str) -> bool:
    """Say whether one block of a document holds a passage in whole words, as the module text describes."""
    wanted = _spaced(passage)
    if not any(sign.isalnum() for sign in wanted):
        return False
    return any(f" {wanted} " in f" {_spaced(block)} " for block in READERS[file_format](raw))
