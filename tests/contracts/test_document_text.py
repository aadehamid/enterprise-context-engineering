"""Tests for the text readers of the twelve document formats (pipelines/document_text.py)."""
from __future__ import annotations

import io
import json
import sys
import unittest
from datetime import date, datetime
from typing import Any
from unittest import mock

from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from pipelines.document_text import READERS, Unreadable, holds, lines

PASSAGE = "Tank level: 12.5 ft, checked at noon"
TABLE = [["Tank", "Level"], ["TK-9", "12.5 ft"]]


def saved(file: Any) -> bytes:
    held = io.BytesIO()
    file.save(held)
    return held.getvalue()


def docx(*paragraphs: list[str]) -> bytes:
    """Return a document with a styled paragraph for each list of runs, and then the table."""
    file = Document()
    file.add_heading("Report", 1)
    for runs in paragraphs:
        paragraph = file.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.keep_with_next = True
        for run in runs:
            paragraph.add_run(run).bold = True
    table = file.add_table(rows=0, cols=2)
    for row in [*TABLE, ["Total of all tanks", ""]]:
        for cell, text in zip(table.add_row().cells, row):
            cell.text = text
    last = table.rows[-1].cells
    last[0].merge(last[1])
    return saved(file)


def pptx(*paragraphs: list[str]) -> bytes:
    """Return a deck of one slide. The text stands in a box inside a group, and the table beside it."""
    file = Presentation()
    slide = file.slides.add_slide(file.slide_layouts[6])
    slide.background.fill.solid()
    frame = slide.shapes.add_group_shape().shapes.add_textbox(0, 0, Inches(4), Inches(1)).text_frame
    for number, runs in enumerate(paragraphs):
        paragraph = frame.paragraphs[0] if number == 0 else frame.add_paragraph()
        for run in runs:
            paragraph.add_run().text = run
    table = slide.shapes.add_table(2, 2, 0, Inches(2), Inches(4), Inches(1)).table
    for row, texts in enumerate(TABLE):
        for column, text in enumerate(texts):
            table.cell(row, column).text = text
    return saved(file)


def xlsx(*rows: list[Any]) -> bytes:
    file = Workbook()
    for row in rows:
        file.active.append(row)
    return saved(file)


def vtt(*cues: str) -> bytes:
    return ("WEBVTT\n\nNOTE not shown\n\n" + "".join(f"{number}\n00:0{number}.000 --> 00:0{number + 1}.000\n{cue}\n\n" for number, cue in enumerate(cues))).encode()


def eml(body: str) -> bytes:
    return (f"From: a@example.com\nSubject: Level report\nContent-Type: text/plain; charset=utf-8\nContent-Transfer-Encoding: quoted-printable\n\n{body}").encode()


def pdf(text: str) -> bytes:
    """Return a PDF of one page with one line of text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ]
    data, places = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    return data + b"xref\n0 5\n0000000000 65535 f \n" + table + b"trailer << /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % len(data)


DOCUMENTS = {
    "txt": f"Report\n{PASSAGE}\n".encode(),
    "md": f"# Report\n\n{PASSAGE}\n".encode(),
    "vtt": vtt(f"<v Ana>{PASSAGE}"),
    "csv": f"note\n{PASSAGE}\n".encode(),
    "json": json.dumps({"figures": {"Tank_level": "12.5 ft, checked at noon"}}).encode(),
    "chat_json": json.dumps({"messages": [{"text": PASSAGE}]}).encode(),
    "eml": eml("Tank level: 12.5 ft, checked=\n at noon\n"),
    "plotly_html": f'<html lang="en"><head><meta name="a" content="b"></head><body><h1>Report</h1><p>{PASSAGE}</p></body></html>'.encode(),
    "pdf": pdf(PASSAGE),
    "docx": docx(["Tank level: 1", "2.5 ft, checked at noon"]),
    "pptx": pptx(["Tank level: 1", "2.5 ft, checked at noon"]),
    "xlsx": xlsx([PASSAGE]),
}


def outcome(file_format: str, raw: bytes) -> str:
    """Return the name of the error, so that every other end fails an assertion."""
    try:
        return str(lines(file_format, raw))
    except Exception as error:
        return type(error).__name__


class DocumentTextTest(unittest.TestCase):
    def test_a_passage_is_found_in_each_format(self) -> None:
        self.assertEqual(set(DOCUMENTS), set(READERS))
        self.assertEqual(len(READERS), 12)
        for file_format, raw in DOCUMENTS.items():
            with self.subTest(file_format):
                self.assertIn(PASSAGE, lines(file_format, raw))
                self.assertTrue(holds(file_format, raw, PASSAGE))
                self.assertFalse(holds(file_format, raw, PASSAGE.replace("12.5", "12.6")))

    def test_a_passage_is_a_whole_line(self) -> None:
        """A part of a line can say something else than the line."""
        for written, quoted in (("$1,250,000", "$1,250"), ("12,500 bbl/d", "500 bbl/d"), ("-12.5", "12.5"), ("(12.5) M", "12.5"), ("sulfur < 10 ppm", "10 ppm"),
                                ("Not approved", "approved"), ("10 mW", "10 MW"), ("Level 12.5 ft", "Level 12.5"), ("12\u202f500 bbl", "12 500 bbl"), ("\u201312.5", "-12.5")):
            for file_format in ("txt", "md", "csv"):
                with self.subTest(file_format, written=written, quoted=quoted):
                    self.assertFalse(holds(file_format, f"{written}\n".encode(), quoted))
                    self.assertTrue(holds(file_format, f"{written}\n".encode(), written))
        self.assertFalse(holds("txt", b"12\n500\n", "12 500"))

    def test_spaces_may_differ(self) -> None:
        self.assertTrue(holds("txt", b"  on 2026-03-04,  12\tft \r\n", "on 2026-03-04, 12\u00a0ft"))

    def test_an_empty_passage_is_not_found(self) -> None:
        self.assertFalse(holds("txt", b"a\n\n \n", "") or holds("txt", b"a\n\n \n", " "))

    def test_a_row_of_a_table_is_one_line(self) -> None:
        page = b"<table><tr><th>Tank</th><th>Level</th></tr><tr><td>TK-9</td><td>12.5 <b>ft</b></td></tr></table>"
        for file_format, raw in (("docx", docx()), ("pptx", pptx()), ("xlsx", xlsx(*TABLE)), ("plotly_html", page)):
            with self.subTest(file_format):
                self.assertTrue(holds(file_format, raw, "Tank | Level") and holds(file_format, raw, "TK-9 | 12.5 ft"))
                self.assertFalse(holds(file_format, raw, "12.5 ft"))
        self.assertTrue(holds("docx", docx(), "Total of all tanks"), "a cell that spans two columns stands once")

    def test_a_row_of_a_csv_file_is_quoted_as_it_stands(self) -> None:
        raw = b'# Prices: A-1,66.13\nid,note\n1,"Pump, tripped"\n'
        self.assertTrue(holds("csv", raw, '1,"Pump, tripped"') and holds("csv", raw, "# Prices: A-1,66.13"))
        self.assertFalse(holds("csv", raw, "Pump, tripped"))

    def test_a_cell_is_read_as_a_person_sees_it(self) -> None:
        raw = xlsx([date(2026, 3, 4), datetime(2026, 3, 4, 6, 30), 12.5, 3.0, 2 / 3, True, None, 7])
        self.assertEqual(lines("xlsx", raw), ["2026-03-04 | 2026-03-04 06:30 | 12.5 | 3 | 0.6667 | yes | 7"])

    def test_a_value_of_a_json_document_has_its_name(self) -> None:
        raw = json.dumps({"tank_level": 12.5, "checks": [{"done": False}, "two pumps"], "empty": None}).encode()
        self.assertEqual(lines("json", raw), ["tank level: 12.5", "done: no", "two pumps"])

    def test_a_chat_shows_what_was_pasted(self) -> None:
        pasted = [[{"tank": "TK-9", "level": 12.5}], {"note": "today", "rows": [["TK-9", 12.5]]}]
        for attachment, expected in zip(pasted, (["TK-9 | 12.5"], ["note: today", "TK-9 | 12.5"])):
            raw = json.dumps({"messages": [{"from": "Ana", "text": "See below", "attachment": attachment}]}).encode()
            self.assertEqual(lines("chat_json", raw), ["See below", *expected])

    def test_a_subtitle_is_read_without_its_speaker(self) -> None:
        raw = vtt("<v Ana>Sulfur &lt; 10 ppm\nand <b>pressure</b> &gt; 50 psi</v>", "<v.loud Bob>Yes")
        self.assertEqual(lines("vtt", raw), ["Sulfur < 10 ppm and pressure > 50 psi", "Yes"])

    def test_a_subtitle_of_another_form_is_refused(self) -> None:
        for raw, words in ((b"\n" + vtt("<v Ana>12"), "no WebVTT"), (b"WEBVTT\n\n00:05 --> 00:06\n<v Ana>12\n", "another form"), (vtt("12"), "no speaker"), (vtt("<v Ana>12</v><v Bob>500</v>"), "two speakers")):
            with self.subTest(raw=raw), self.assertRaisesRegex(Unreadable, words):
                lines("vtt", raw)

    def test_the_subject_of_an_email_is_read(self) -> None:
        self.assertEqual(lines("eml", eml("Hello,\n\nall is well.\n")), ["Level report", "Hello,", "all is well."])

    def test_only_the_visible_text_of_a_page_is_read(self) -> None:
        raw = b"<style>p {}</style><script>var level = 12;</script><h2>Level <span>of TK-9</span></h2><div>12.5 ft<br>at noon</div><ul><li>one<li>two</ul>"
        self.assertEqual(lines("plotly_html", raw), ["Level of TK-9", "12.5 ft", "at noon", "one", "two"])

    def test_the_dot_of_a_list_in_a_pdf_is_read_as_a_dot(self) -> None:
        self.assertTrue(holds("pdf", pdf("\x7f 12.5 ft"), "\u2022 12.5 ft"))

    def test_a_missing_package_is_no_fault_of_the_document(self) -> None:
        with mock.patch.dict(sys.modules, {"docx": None}):
            self.assertEqual(outcome("docx", DOCUMENTS["docx"]), "ModuleNotFoundError")

    def test_bytes_of_another_format_are_unreadable(self) -> None:
        for file_format in READERS:
            with self.subTest(file_format):
                self.assertEqual(outcome(file_format, b"\xff\xfe no document"), "Unreadable")
        for file_format, raw in (("json", b"[1]"), ("chat_json", b"{}"), ("eml", b"Subject: a\n\nb"), ("doc", b"a"), ("chat_json", b'{"messages": [{"text": null}]}'), ("chat_json", b'{"messages": [{"text": 5}]}'),
                                 ("eml", b"From: a\nSubject: b\nContent-Type: application/octet-stream\n\nc"), ("eml", b"From: a\nSubject: b\nContent-Type: message/rfc822\n\nSubject: c\n\nd")):
            with self.subTest(file_format, raw=raw):
                self.assertEqual(outcome(file_format, raw), "Unreadable")


if __name__ == "__main__":
    unittest.main()
