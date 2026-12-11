"""Comparing a run with an earlier run of the same manuscript: finding that run by content, matching items
by content, and carrying over the agent's judgements and corrections."""
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import _base  # noqa: F401
import lc_compare
import lc_run
from lc_common import read_json, write_json

HERE = Path(__file__).resolve().parent
PAPERS = HERE / "papers"


def manuscript(name: str) -> Path:
    return next(p for p in (PAPERS / name).glob("manuscript.*") if p.suffix in (".docx", ".tex", ".md"))


def run(path: Path, *extra) -> Path:
    lc_run.main([str(path), "--skip-verify", "--no-ocr", *extra])
    return path.parent / f"{path.stem}_litcheck"


def revise(src: Path, dst: Path):
    """The 'user's revision' of the Word test manuscript: one problem fixed, one new problem."""
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for it in zi.infolist():
            b = zi.read(it.filename)
            if it.filename == "word/document.xml":
                x = b.decode("utf-8")
                assert "Norirs, 2009" in x
                x = x.replace("Norirs, 2009", "Norris, 2009", 1)
                i = x.index("The needs ana")
                b = (x[:i] + "As argued earlier (Nobody, 2020). " + x[i:]).encode("utf-8")
            zo.writestr(it, b)


class Isolated(unittest.TestCase):
    """Own LITCHECK_HOME (run registry) and working folder per test class."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="litcheck_cmp_"))
        cls.env = mock.patch.dict(os.environ, {"LITCHECK_HOME": str(cls.tmp / "home")})
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)


class TestSimilarity(Isolated):
    """The thresholds, on test manuscripts: same paper vs different (also related) papers."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fp = {}
        for n in ("bear24", "lee26dib", "lee26lid", "kim24rmal", "kim24ssla", "chen16bea"):
            d = cls.tmp / n
            d.mkdir()
            src = manuscript(n)
            for f in src.parent.glob("*"):
                if f.name not in ("original.pdf", "case.json"):
                    shutil.copy(f, d / f.name)
            out = run(d / src.name, "--no-annotate", "--no-compare")
            cls.fp[n] = lc_compare.fingerprint(out / ".data")

    def band(self, a, b):
        return lc_compare.band(lc_compare.similarity(self.fp[a], self.fp[b]))

    def test_same(self):
        self.assertEqual(self.band("bear24", "bear24"), "match")

    def test_related_papers_ask(self):
        # a data paper and its article; two papers from one study: many shared references, different text
        self.assertEqual(self.band("lee26dib", "lee26lid"), "possible")
        self.assertEqual(self.band("kim24rmal", "kim24ssla"), "possible")

    def test_unrelated(self):
        self.assertEqual(self.band("bear24", "chen16bea"), "none")
        self.assertEqual(self.band("kim24rmal", "lee26lid"), "none")

    def test_heavy_revision_still_matches(self):
        a = self.fp["bear24"]
        b = {"refs": a["refs"][: int(len(a["refs"]) * 0.75)], "text": a["text"][::2] + ["x%09d" % i for i in range(200)]}
        self.assertEqual(lc_compare.band(lc_compare.similarity(a, b)), "match")

    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext not installed")
    def test_pdf_vs_word(self):
        d = self.tmp / "pdf"
        d.mkdir()
        shutil.copy(PAPERS / "bear24" / "original.pdf", d / "original.pdf")
        out = run(d / "original.pdf", "--no-annotate", "--no-compare")
        self.assertEqual(lc_compare.band(lc_compare.similarity(lc_compare.fingerprint(out / ".data"), self.fp["bear24"])),
                         "match")


class TestRevision(Isolated):
    """First run, agent work, revision saved under a new name, second run."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        d = cls.tmp / "work"
        d.mkdir()
        shutil.copy(PAPERS / "bear24" / "manuscript.docx", d / "paper.docx")
        cls.first = run(d / "paper.docx")
        dd = cls.first / ".data"
        write_json(dd / "agent_suggestions.json", [
            {"target": "reference", "id": "R6", "find": "Language, Learning and Technology",
             "replace": "Language Learning & Technology", "reason": "journal name", "source": "publisher page"}])
        write_json(dd / "judgements.json", {"C7": {"verdict": "unclear", "note": "test"}})
        revise(d / "paper.docx", d / "paper_v2.docx")
        cls.second = run(d / "paper_v2.docx")
        cls.cmp = read_json(cls.second / ".data" / "compare.json")

    def test_found_automatically(self):
        self.assertEqual(self.cmp["status"], "compared")
        self.assertEqual(self.cmp["how"], "automatic")
        self.assertTrue(self.cmp["baseline_source"].endswith("paper.docx"))

    def test_fixed_open_new(self):
        fixed = [p["item"] for p in self.cmp["fixed"]]
        self.assertTrue(any("Norirs" in x for x in fixed), fixed)
        self.assertEqual([p["item"] for p in self.cmp["new"]], ["(Nobody, 2020) (para 23)"])
        self.assertGreater(len(self.cmp["open"]), 10)  # ids shifted by the new citation, items still matched

    def test_agent_work_carried_over(self):
        dd = self.second / ".data"
        j = read_json(dd / "judgements.json")
        cits = {c["id"]: c for c in read_json(dd / "citations.json")["citations"]}
        self.assertEqual([cits[k]["raw"] for k in j], ["(Fryer & Carpenter, 2006, p. 39)"])
        s = read_json(dd / "agent_suggestions.json")
        refs = {r["id"]: r for r in read_json(dd / "citations.json")["references"]}
        self.assertIn("Bibauw", refs[s[0]["target_id"]]["raw"])
        self.assertTrue(any(x["source"].startswith("agent") for x in read_json(dd / "suggestions.json")["suggestions"]))

    def test_summary(self):
        s = (self.second / ".data" / "summary.txt").read_text()
        self.assertIn("1 new.", s)
        self.assertIn("(Nobody, 2020)", s)

    def test_in_place_keeps_history(self):
        d = self.tmp / "work"
        shutil.copy(d / "paper_v2.docx", d / "paper.docx")
        out = run(d / "paper.docx")
        hist = list((out / ".data" / "history").iterdir())
        self.assertEqual(len(hist), 1)
        self.assertTrue((hist[0] / "judgements.json").exists())
        cmp = read_json(out / ".data" / "compare.json")
        self.assertEqual(cmp["status"], "compared")
        self.assertEqual(Path(cmp["baseline"]), hist[0])  # its own previous run, not the v2 folder
        self.assertIn("Fryer", " ".join(c["raw"] for c in read_json(out / ".data" / "citations.json")["citations"]
                                        if c["id"] in read_json(out / ".data" / "judgements.json")))


class TestDifferentDocument(Isolated):
    def test_same_name_other_paper(self):
        d = self.tmp / "w"
        d.mkdir()
        shutil.copy(PAPERS / "bear24" / "manuscript.docx", d / "paper.docx")
        out = run(d / "paper.docx")
        write_json(out / ".data" / "judgements.json", {"C7": {"verdict": "not_supported"}})
        (d / "paper.docx").unlink()
        shutil.copy(manuscript("kim24rmal"), d / "paper.md")
        out = run(d / "paper.md")
        cmp = read_json(out / ".data" / "compare.json")
        self.assertEqual(cmp["status"], "different")
        self.assertFalse((out / ".data" / "judgements.json").exists())  # stale agent work not reused
        self.assertIn("different document", (out / ".data" / "summary.txt").read_text())

    def test_no_compare(self):
        d = self.tmp / "n"
        d.mkdir()
        shutil.copy(PAPERS / "bear24" / "manuscript.docx", d / "paper.docx")
        run(d / "paper.docx", "--no-annotate")
        out = run(d / "paper.docx", "--no-annotate", "--no-compare")
        self.assertFalse((out / ".data" / "compare.json").exists())


class TestPossibleAndManual(Isolated):
    def test_possible_then_compare_on_request(self):
        a, b = self.tmp / "a", self.tmp / "b"
        a.mkdir()
        b.mkdir()
        shutil.copy(manuscript("lee26lid"), a / manuscript("lee26lid").name)
        shutil.copy(manuscript("lee26dib"), b / manuscript("lee26dib").name)
        oa = run(a / manuscript("lee26lid").name, "--no-annotate")
        ob = run(b / manuscript("lee26dib").name, "--no-annotate")
        cmp = read_json(ob / ".data" / "compare.json")
        self.assertEqual(cmp["status"], "possible")
        self.assertIn("may be a revision", (ob / ".data" / "summary.txt").read_text())
        lc_compare.main([str(ob), "--with", str(oa)])
        cmp = read_json(ob / ".data" / "compare.json")
        self.assertEqual((cmp["status"], cmp["how"]), ("compared", "requested"))
        self.assertIn("Compared with the run", (ob / ".data" / "summary.txt").read_text())


if __name__ == "__main__":
    unittest.main()
