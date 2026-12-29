"""Tests for the text readers of the twelve document formats (pipelines/document_text.py)."""
from __future__ import annotations

import io
import json
import unittest
import zipfile

from pipelines.document_text import READERS, UNREADABLE, holds

PASSAGE = "Tank level: 12.5 ft, checked at noon"


def office(**parts: str) -> bytes:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as archive:
        for name, text in parts.items():
            archive.writestr(name.replace("__", "/") + ".xml", text)
    return held.getvalue()


MAIN = "http://schemas.openxmlformats.org/{}/2006/main"
WORD, DRAWING, SLIDE, SHEET = (MAIN.format(name) for name in ("wordprocessingml", "drawingml", "presentationml", "spreadsheetml"))


def docx(body: str) -> bytes:
    return office(word__document=f'<document xmlns="{WORD}" xmlns:mc="urn:mc" mc:Ignorable=""><body>{body}</body></document>')


def pptx(body: str, show: str = "") -> bytes:
    return office(ppt__slides__slide1=f'<p:sld xmlns:p="{SLIDE}" xmlns="{DRAWING}"{show}><p:cSld><p:spTree><p:sp><p:txBody>{body}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>')


def xlsx(cells: str, state: str = "") -> bytes:
    return office(xl__workbook=f'<workbook xmlns="{SHEET}"><sheets><sheet name="a" sheetId="1" id="r1"{state}/></sheets></workbook>',
                  xl__worksheets__sheet1=f'<worksheet xmlns="{SHEET}"><sheetData><row r="1">{cells}</row></sheetData></worksheet>')


def vtt(cue: str) -> bytes:
    return f"WEBVTT\n\nNOTE not shown\n\n00:00.000 --> 00:02.000\n{cue}\n".encode()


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
    "md": f"# Report\n\n- {PASSAGE}\n".encode(),
    "vtt": f"WEBVTT\n\n00:00.000 --> 00:02.000\n{PASSAGE}\n".encode(),
    "csv": b'note\n"Tank level: 12.5 ft, checked at noon"\n',
    "json": json.dumps({"figures": {"Tank_level": "12.5 ft, checked at noon"}}).encode(),
    "chat_json": json.dumps({"messages": [{"text": PASSAGE}]}).encode(),
    "eml": b"From: a@example.com\nContent-Type: text/plain; charset=utf-8\n"
           b"Content-Transfer-Encoding: quoted-printable\n\nTank level: 12.5 ft, checked=\n at noon\n",
    "plotly_html": f'<html lang="en"><body><h1>Report</h1><p>{PASSAGE}</p></body></html>'.encode(),
    "pdf": pdf(PASSAGE),
    "docx": docx("<p><r><t>Tank level: 1</t></r><r><t>2.5 ft, checked at noon</t></r></p>"),
    "pptx": pptx(f"<p><r><t>{PASSAGE}</t></r></p>"),
    "xlsx": xlsx(f'<c r="A1" t="inlineStr"><is><t xml:space="preserve">{PASSAGE}</t></is></c>'),
}


class DocumentTextTest(unittest.TestCase):
    def test_there_is_a_document_for_each_reader(self) -> None:
        self.assertEqual(set(DOCUMENTS), set(READERS))
        self.assertEqual(len(READERS), 12)

    def test_a_passage_is_found_in_each_format(self) -> None:
        for file_format, raw in DOCUMENTS.items():
            with self.subTest(file_format):
                self.assertTrue(holds(file_format, raw, PASSAGE))

    def test_another_number_is_not_found(self) -> None:
        for file_format, raw in DOCUMENTS.items():
            with self.subTest(file_format):
                self.assertFalse(holds(file_format, raw, PASSAGE.replace("12.5", "12.6")))

    def test_a_number_is_compared_whole(self) -> None:
        for written, quoted in (("125", "12.5"), ("1.25", "12.5"), ("-12.5", "12.5"), ("12.5", "-12.5"), ("12 5", "12.5"),
                                ("112.5", "12.5"), ("12.57", "12.5"), ("0.5", ".5"), ("\u221212.5", "12.5")):
            with self.subTest(written=written, quoted=quoted):
                self.assertFalse(holds("txt", f"Level {written} ft".encode(), f"Level {quoted} ft"))
                self.assertFalse(holds("txt", f"Level {written} ft".encode(), quoted))

    def test_no_character_of_a_passage_may_differ(self) -> None:
        for written, quoted in (("$1,250,000", "$1,250"), ("12,500 bbl/d", "12"), ("12,500 bbl/d", "500 bbl/d"), ("-$12.5/bbl", "$12.5/bbl"),
                                ("$12.5/bbl", "-$12.5/bbl"), ("(12.5) M", "12.5 M"), ("1.2e-5 ppm", "1.2e5 ppm"), ("1.2e5 ppm", "1.2"),
                                ("Level--12.5", "Level -12.5"), ("1/2 open", "1"), ("12:30", "12"), ("10\u00b2 m", "10"), ("1\u00bd in", "1"),
                                ("12.5%", "12.5"), ("12\u202f500 bbl", "12"), ("SO-704-1", "SO-704"), ("\u201312.5", "12.5"), ('6" valve', "6' valve"),
                                ('6" valve', "6 valve"), ("10 mW", "10 MW"), ("10Mb/s", "10MB/s"), ("($12.5 million)", "$12.5 million"),
                                ("12.5 %", "12.5 ppm"), ("sulfur < 10 ppm", "sulfur > 10 ppm"), ("12.5 $/bbl", "12.5 \u20ac/bbl"), ("12.5 $/bbl", "12.5 bbl"),
                                ("**12.5** ft", "12.5 ft"), ("Not approved", "Approved"), ("disapproved", "approved")):
            with self.subTest(written=written, quoted=quoted):
                self.assertFalse(holds("txt", f"Value {written} end".encode(), quoted))
                self.assertTrue(holds("txt", f"Value {written} end".encode(), written))

    def test_spaces_and_line_breaks_may_differ(self) -> None:
        self.assertTrue(holds("txt", b"on 2026-03-04,  12\r\n\tft of", "2026-03-04, 12 ft"))

    def test_what_a_match_does_not_say(self) -> None:
        """These two are the limits that the module names."""
        self.assertTrue(holds("txt", b"sulfur < 10 ppm", "10 ppm"))
        self.assertTrue(holds("txt", b"12 500 bbl", "12"))

    def test_a_passage_lies_inside_one_block(self) -> None:
        for file_format, raw in (
            ("txt", b"12\n\n500\n"), ("md", b"12\n \n500\n"), ("eml", b"Content-Type: text/plain\n\n12\n\n500\n"), ("csv", b"day,price\n12,500\n"), ("json", json.dumps({"a": ["12", "500"]}).encode()), ("plotly_html", b"<p>12</p><p>500</p>"),
            ("vtt", b"WEBVTT\n\n00:00.000 --> 00:02.000\n12\n\n00:02.000 --> 00:03.000\n500\n"),
            ("docx", docx("<p><r><t>12</t></r></p><p><r><t>500</t></r></p>")),
            ("pptx", pptx("<p><r><t>12</t></r></p><p><r><t>500</t></r></p>")), ("xlsx", xlsx('<c r="A1"><v>12</v></c><c r="B1"><v>500</v></c>')),
        ):
            with self.subTest(file_format):
                self.assertTrue(holds(file_format, raw, "12") and holds(file_format, raw, "500"))
                self.assertFalse(holds(file_format, raw, "12 500") or holds(file_format, raw, "12,500") or holds(file_format, raw, "12500"))

    def test_a_number_cut_into_runs_stays_one_number(self) -> None:
        runs = "<p><r><t>-</t></r><r><t>$1,250</t></r><r><t>,000</t></r></p>"
        for file_format, raw in (("docx", docx(runs)), ("pptx", pptx(runs))):
            with self.subTest(file_format):
                self.assertFalse(any(holds(file_format, raw, part) for part in ("$1,250", "-$1,250", "$1,250,000", "1", ",000")))
                self.assertTrue(holds(file_format, raw, "-$1,250,000"))

    def test_an_element_that_ppc_does_not_write_is_refused(self) -> None:
        """Each of these can make a person see something else than the plain text says."""
        math = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
        run = "<p><r><t>10</t></r><r>{}<t>2</t></r></p>"
        cases = (
            ("plotly_html", b"<p>10<sup>2</sup> m</p>", r"sup\[\]"), ("plotly_html", b"<p><s>$10</s> $12</p>", r"s\[\]"), ("plotly_html", b"<p>12<br>5</p>", r"br\[\]"),
            ("plotly_html", b"<template><p>12</p></template>", r"template\[\]"), ("plotly_html", b"<p hidden>12</p>", r"p\[hidden\]"),
            ("plotly_html", b"<p>12<script></script>5</p>", "script stands inside p"), ("plotly_html", b'<p>12<meta charset="utf-8">5</p>', "meta stands inside p"), ("plotly_html", b"<p>12</sup>5</p>", "end tag sup"),
            ("plotly_html", b"<p>12</h1>5</p>", "end tag h1"),
            ("vtt", b"WEBVTT\n\nSTYLE\n/* a --> b */\n12\n", "no cue and no note"), ("vtt", b"WEBVTT\n\n00:05.000 --> 00:02.000\n12\n", "no cue and no note"),
            ("vtt", b"\n" + vtt("12"), "WEBVTT alone"),
            ("vtt", vtt("<v Ana>12<0.5>5"), "a tag"), ("vtt", vtt("<v Ana>Index <i 10 and j > 5"), "a tag"), ("vtt", vtt("<v Ana>12</v><v Bob>500</v>"), "a tag"),
            ("vtt", b"WEBVTT\n\nREGION\nid:12\n", "no cue and no note"), ("vtt", b"WEBVTT 12\n", "WEBVTT alone"),
            ("vtt", vtt("12\n00:02.000 --> 00:03.000\n5"), "a tag"),
            ("docx", docx(run.format('<rPr><vertAlign val="superscript"/></rPr>')), r"rPr\[\]"), ("docx", docx(run.format("<noBreakHyphen/>")), r"noBreakHyphen\[\]"),
            ("docx", docx(f"<p><m:r {math}><m:t>12</m:t></m:r></p>"), "math}r is none"),
            ("pptx", pptx(run.format('<rPr baseline="30000"/>')), r"rPr\[baseline\]"), ("pptx", pptx(run.format(""), ' show="0"'), r"sld\[show\]"),
            ("xlsx", xlsx('<c r="A1" t="b"><v>1</v></c>'), "the type b"), ("xlsx", xlsx('<c r="A1" t="s"><v>1</v></c>'), "the type s"),
            ("xlsx", xlsx('<c r="A1" s="1"><v>46085</v></c>'), r"c\[r,s\]"), ("xlsx", xlsx('<c r="A1"><v>12</v></c>', ' state="hidden"'), r"sheet\[id,name,sheetId,state\]"),
            ("xlsx", office(xl__workbook="<a/>", xl__styles="<a/>"), "xl/styles.xml"),
            ("eml", b"Content-Type: text/html; charset=utf-8\n\n<p>12</p>\n", "text/html"), ("eml", b"Content-Type: text/plain; format=flowed; delsp=yes\n\n12 \n500\n", "flowed"),
        )
        for file_format, raw, words in cases:
            with self.subTest(file_format, words=words), self.assertRaisesRegex(ValueError, words):
                READERS[file_format](raw)

    def test_a_name_keeps_the_underscore_beside_a_digit(self) -> None:
        raw = json.dumps({"batch_12_500": "ok", "SO_704_1": "open", "D2-ULS_price_usd": "88.5"}).encode()
        for quoted in ("12", "batch 12", "SO 704", "704"):
            with self.subTest(quoted):
                self.assertFalse(holds("json", raw, quoted))
        self.assertTrue(holds("json", raw, "batch_12_500: ok") and holds("json", raw, "D2-ULS price usd: 88.5"))

    def test_a_remark_in_a_table_is_read_as_text(self) -> None:
        raw = b'# Prices: A-1,66.13 USD\nid,note\n1,"Pump\n#2 tripped"\n# Later: 7,5\n2,12\n'
        for quoted in ("Prices: A-1,66.13 USD", "Pump #2 tripped", "Later: 7,5", "12"):
            with self.subTest(quoted):
                self.assertTrue(holds("csv", raw, quoted))
        self.assertFalse(holds("csv", raw, "2,12"))

    def test_what_a_subtitle_compares_is_read(self) -> None:
        raw = vtt("<v Ana>Sulfur &lt; 10 ppm and pressure &gt; 50 psi")
        self.assertTrue(holds("vtt", raw, "Sulfur < 10 ppm and pressure > 50 psi"))
        self.assertFalse(holds("vtt", raw, "Sulfur 50 psi") or holds("vtt", raw, "not shown") or holds("vtt", raw, "Ana"))
        for note in (b"NOTE\n", b"NOTE\told cue\n", b"NOTE old cue\n \n"):
            with self.subTest(note=note):
                self.assertFalse(holds("vtt", raw.replace(b"NOTE not shown", note + b"00:00.000 --> 00:02.000\n999 ppm"), "999 ppm"))

    def test_only_headings_and_paragraphs_of_a_page_are_read(self) -> None:
        raw = b"<head><title>7</title></head><script>var level = 12 ;</script><h2>8</h2><p>Level</p>"
        self.assertTrue(holds("plotly_html", raw, "8"))
        self.assertFalse(holds("plotly_html", raw, "12") or holds("plotly_html", raw, "7"))

    def test_bytes_of_another_format_raise_one_of_the_named_errors(self) -> None:
        for file_format in ("txt", "json", "pdf", "docx"):
            with self.subTest(file_format), self.assertRaises(UNREADABLE):
                holds(file_format, b"\xff\xfe no document", PASSAGE)
        for file_format, raw in (("csv", b"1" * 200_000), ("docx", office(word__styles="<a/>"))):
            with self.subTest(file_format, raw=raw[:20]), self.assertRaises(UNREADABLE):
                holds(file_format, raw, PASSAGE)

    def test_an_encrypted_part_and_an_unknown_compression_are_unreadable(self) -> None:
        sound = office(word__document="<a/>")
        for name, offset, value in (("encrypted", 6, 1), ("compression", 8, 99)):
            raw = bytearray(sound)
            # The same field stands in the header of the part and, two bytes later, in the directory at the end.
            raw[offset] = raw[sound.rindex(b"PK\x01\x02") + offset + 2] = value
            with self.subTest(name), self.assertRaises(UNREADABLE):
                holds("docx", bytes(raw), PASSAGE)

    def test_a_passage_without_a_letter_or_digit_is_not_found(self) -> None:
        self.assertFalse(holds("txt", b"a - b", " - ") or holds("txt", b"a - b", ""))


if __name__ == "__main__":
    unittest.main()
