"""OpenDocument text (.odt) input: read directly or via LibreOffice; the annotated copy is .odt when LibreOffice
is installed (comments and tracked changes kept), otherwise Word."""
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import _base  # noqa: F401
import lc_common
import lc_convert
import lc_run
from lc_common import read_json

HERE = Path(__file__).resolve().parent
ODT = HERE / "fixtures" / "odt" / "manuscript.odt"
DOCX = HERE / "papers" / "bear24" / "manuscript.docx"


def run(manuscript: Path, *extra) -> Path:
    out = Path(tempfile.mkdtemp(prefix="litcheck_odt_"))
    lc_run.main([str(manuscript), "--out-dir", str(out), "--skip-verify", *extra])
    return out


def counts(out: Path):
    cit = read_json(out / ".data" / "citations.json")
    m = read_json(out / ".data" / "match.json")
    return len(cit["citations"]), len(cit["references"]), sorted(f["type"] for f in m["findings"])


class TestOdtNative(unittest.TestCase):
    """Without LibreOffice: read with the standard library; annotated copy as Word."""

    @classmethod
    def setUpClass(cls):
        with mock.patch.dict(os.environ, {"LITCHECK_NO_OFFICE": "1"}):
            cls.out = run(ODT)
        cls.ref = run(DOCX, "--no-annotate")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)
        shutil.rmtree(cls.ref, ignore_errors=True)

    def test_detected(self):
        self.assertTrue(lc_convert.is_odt(ODT))
        self.assertEqual(read_json(self.out / ".data" / "document.json")["format"], "odt")

    def test_same_results_as_word(self):
        self.assertEqual(counts(self.out), counts(self.ref))

    def test_italics_read(self):
        cit = read_json(self.out / ".data" / "citations.json")
        self.assertGreater(sum(1 for r in cit["references"] if r.get("italic")), 20)

    def test_word_copy(self):
        ann = self.out / "manuscript.litcheck.docx"
        self.assertTrue(ann.exists())
        xml = zipfile.ZipFile(ann).read("word/document.xml").decode("utf-8")
        self.assertIn("<w:ins ", xml)
        self.assertGreater(zipfile.ZipFile(ann).read("word/comments.xml").count(b"<w:comment "), 150)


@unittest.skipUnless(lc_common.office_binary(), "LibreOffice not installed")
class TestOdtLibreOffice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run(ODT, "--report-format", "auto")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_odt_copy_with_comments_and_changes(self):
        ann = self.out / "manuscript.litcheck.odt"
        self.assertTrue(ann.exists())
        x = zipfile.ZipFile(ann).read("content.xml").decode("utf-8")
        self.assertGreater(x.count("<office:annotation "), 150)
        self.assertGreater(x.count("<text:changed-region "), 10)

    def test_reject_all_gives_original(self):
        from test_suggest import docx_versions

        with tempfile.TemporaryDirectory() as td:
            a = docx_versions(lc_common.office_convert(self.out / "manuscript.litcheck.odt", "docx", Path(td) / "a"))
            b = docx_versions(lc_common.office_convert(ODT, "docx", Path(td) / "b"))
        self.assertEqual([r for r, _ in a if r.strip()], [r for r, _ in b if r.strip()])
        self.assertIn("(Norris, 2009, p. 581)", "\n".join(x for _, x in a))

    def test_report_in_odt(self):
        self.assertTrue((self.out / "report.odt").exists())


if __name__ == "__main__":
    unittest.main()
