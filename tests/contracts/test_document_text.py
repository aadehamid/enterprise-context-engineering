"""Tests for the text readers of the twelve document formats (pipelines/document_text.py)."""
from __future__ import annotations

import io
import json
import unittest
import zipfile

from pipelines.document_text import READERS, holds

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

    def test_a_passage_without_a_letter_or_digit_is_not_found(self) -> None:
        self.assertFalse(holds("txt", b"a - b", " - "))


if __name__ == "__main__":
    unittest.main()
