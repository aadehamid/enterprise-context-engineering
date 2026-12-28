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
    "plotly_html": f"<html><body><h1>Report</h1><p>{PASSAGE}</p></body></html>".encode(),
    "pdf": pdf(PASSAGE),
    "docx": office(word__document="<d><p><r><t>Tank level: 1</t></r><r><t>2.5 ft,</t><br/><t>checked at noon</t></r></p></d>"),
    "pptx": office(ppt__slides__slide1=f"<s><p><r><t>{PASSAGE}</t></r></p></s>"),
    "xlsx": office(xl__worksheets__sheet1=f'<s><c t="inlineStr"><is><t>{PASSAGE}</t></is></c></s>'),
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
            ("csv", b"day,price\n12,500\n"), ("json", json.dumps({"a": ["12", "500"]}).encode()), ("plotly_html", b"<p>12</p><p>500</p>"),
            ("vtt", b"WEBVTT\n\n00:00.000 --> 00:02.000\n12\n\n00:02.000 --> 00:03.000\n500\n"),
            ("docx", office(word__document="<d><p><t>12</t></p><p><t>500</t></p></d>")),
            ("xlsx", office(xl__worksheets__sheet1="<s><c><v>12</v></c><c><v>500</v></c></s>")),
        ):
            with self.subTest(file_format):
                self.assertTrue(holds(file_format, raw, "12") and holds(file_format, raw, "500"))
                self.assertFalse(holds(file_format, raw, "12 500") or holds(file_format, raw, "12,500") or holds(file_format, raw, "12500"))

    def test_a_number_cut_by_a_format_stays_one_number(self) -> None:
        runs = "<d><p><r><t>-</t></r><r><t>$1,250</t></r><r><t>,000</t></r></p></d>"
        for file_format, raw in (
            ("plotly_html", b"<p><b>-</b><i>$1,250</i>,000</p>"), ("vtt", b"WEBVTT\n\n00:00.000 --> 00:02.000\n<v Ana>-<b>$1,250</b>,000\n"),
            ("docx", office(word__document=runs)), ("pptx", office(ppt__slides__slide1=runs)),
            ("xlsx", office(xl__sharedStrings="<sst><si><t>other</t></si><si><r><t>-$1,250</t></r><r><t>,000</t></r></si></sst>",
                            xl__worksheets__sheet1='<s><c t="s"><v>1</v></c></s>')),
        ):
            with self.subTest(file_format):
                self.assertTrue(holds(file_format, raw, "-$1,250,000"))
                self.assertFalse(any(holds(file_format, raw, part) for part in ("$1,250", "-$1,250", "$1,250,000", "1", ",000")))

    def test_a_remark_in_a_table_is_read_as_text(self) -> None:
        raw = b'# Prices: A-1,66.13 USD\nid,note\n1,"Pump\n#2 tripped"\n# Later: 7,5\n2,12\n'
        for quoted in ("Prices: A-1,66.13 USD", "Pump #2 tripped", "Later: 7,5", "12"):
            with self.subTest(quoted):
                self.assertTrue(holds("csv", raw, quoted))
        self.assertFalse(holds("csv", raw, "2,12"))

    def test_what_a_subtitle_compares_is_read(self) -> None:
        raw = b"WEBVTT\n\nNOTE not shown\n\n00:00.000 --> 00:02.000\n<v Ana>Sulfur < 10 ppm and pressure &gt; 50 psi\n"
        self.assertTrue(holds("vtt", raw, "Sulfur < 10 ppm and pressure > 50 psi"))
        self.assertFalse(holds("vtt", raw, "Sulfur 50 psi") or holds("vtt", raw, "not shown"))

    def test_only_what_a_person_sees_is_read(self) -> None:
        self.assertFalse(holds("plotly_html", b"<script>var level = 12 ;</script><p>Level</p>", "12"))
        self.assertTrue(holds("eml", b"Content-Type: text/html; charset=utf-8\n\n<p>Level <b>12.5</b> ft</p>\n", "Level 12.5 ft"))

    def test_bytes_of_another_format_raise_one_of_the_named_errors(self) -> None:
        for file_format in ("txt", "json", "pdf", "docx"):
            with self.subTest(file_format), self.assertRaises(UNREADABLE):
                holds(file_format, b"\xff\xfe no document", PASSAGE)

    def test_a_passage_without_a_letter_or_digit_is_not_found(self) -> None:
        self.assertFalse(holds("txt", b"a - b", " - ") or holds("txt", b"a - b", ""))


if __name__ == "__main__":
    unittest.main()
