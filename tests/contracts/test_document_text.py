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
    "json": json.dumps({"figures": {"Tank level": 12.5, "ft, checked": "at noon"}}).encode(),
    "chat_json": json.dumps({"messages": [{"text": PASSAGE}]}).encode(),
    "eml": b"From: a@example.com\nContent-Type: text/plain; charset=utf-8\n"
           b"Content-Transfer-Encoding: quoted-printable\n\nTank level: 12.5 ft, checked=\n at noon\n",
    "plotly_html": f"<html><body><h1>Report</h1><p>{PASSAGE}</p></body></html>".encode(),
    "pdf": pdf(PASSAGE),
    "docx": office(word__document="<d><p>Tank level: 12.5 ft,</p><p> checked at noon</p></d>"),
    "pptx": office(ppt__slides__slide1=f"<s><t>{PASSAGE}</t></s>"),
    "xlsx": office(xl__worksheets__sheet1="<s><c>Tank level: </c><c>12.5 ft, checked at noon</c></s>"),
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

    def test_a_word_with_a_digit_is_compared_whole(self) -> None:
        for written, quoted in (("$1,250,000", "$1,250"), ("12,500 bbl/d", "12"), ("12,500 bbl/d", "500 bbl/d"), ("-$12.5/bbl", "$12.5/bbl"),
                                ("$12.5/bbl", "-$12.5/bbl"), ("(12.5) M", "12.5 M"), ("1.2e-5 ppm", "1.2e5 ppm"), ("1.2e5 ppm", "1.2"),
                                ("Level--12.5", "Level -12.5"), ("1/2 open", "1"), ("1/2 open", "2 open"), ("12:30", "12"), ("10\u00b2 m", "10"),
                                ("1\u00bd in", "1"), ("12.5%", "12.5"), ("12\u202f500 bbl", "12"), ("SO-704-1", "SO-704"), ("\u201312.5", "12.5")):
            with self.subTest(written=written, quoted=quoted):
                self.assertFalse(holds("txt", f"Value {written} end".encode(), quoted))
                self.assertTrue(holds("txt", f"Value {written} end".encode(), written))

    def test_marks_around_a_number_do_not_matter(self) -> None:
        for written, quoted in (("**12.5** ft", "12.5 ft"), ("(12.5 ft at noon)", "12.5 ft"), ("at noon (at 12.5)", "at 12.5"), ("| 12.5 | ft", "12.5 ft"),
                                ("It is 12.5. Then", "It is 12.5"), ("\u201c12.5\u201d ft", "12.5 ft")):
            with self.subTest(written):
                self.assertTrue(holds("txt", written.encode(), quoted))

    def test_a_remark_in_a_table_and_a_speaker_in_a_subtitle_are_read(self) -> None:
        self.assertTrue(holds("csv", b"# Prices: A-1,66.13 USD\nday,price\n3,4\n", "Prices: A-1,66.13 USD"))
        self.assertFalse(holds("csv", b"day,price\n12,500\n", "12,500"))
        self.assertTrue(holds("vtt", b"WEBVTT\n\n00:00.000 --> 00:02.000\n<v Ana>SO-7 is late\n", "SO-7 is late"))

    def test_the_same_number_is_found_across_lines_and_signs(self) -> None:
        for written, quoted in (("at\n12.5 ft", "at 12.5 ft"), ("on 2026-03-04, 12\nft", "2026-03-04, 12 ft"),
                                ("Level \u221212.5", "Level -12.5"), ("SO-704-1", "SO-704-1"), ("- 5 ft", "5 ft")):
            with self.subTest(quoted):
                self.assertTrue(holds("txt", written.encode(), quoted))

    def test_bytes_of_another_format_raise_one_of_the_named_errors(self) -> None:
        for file_format in ("txt", "json", "pdf", "docx"):
            with self.subTest(file_format), self.assertRaises(UNREADABLE):
                holds(file_format, b"\xff\xfe no document", PASSAGE)

    def test_a_passage_without_a_letter_or_digit_is_not_found(self) -> None:
        self.assertFalse(holds("txt", b"a - b", " - "))


if __name__ == "__main__":
    unittest.main()
