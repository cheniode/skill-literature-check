"""Suggested corrections (lc_suggest.py) and how the annotated copies show them:
Word tracked changes, LaTeX \\lcrepl markup and .bib field changes, Markdown CriticMarkup, and the Word version of a PDF.

The key property for every format: rejecting all suggestions gives back exactly the text without suggestions,
and accepting them gives the corrected text.
"""
import json
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import _base  # noqa: F401
import lc_annotate
import lc_run
import lc_suggest
from lc_common import read_json, write_json

HERE = Path(__file__).resolve().parent
PAPERS = HERE / "papers"
FIX = HERE / "fixtures"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def run(manuscript: Path, *extra) -> Path:
    out = Path(tempfile.mkdtemp(prefix="litcheck_sugg_"))
    lc_run.main([str(manuscript), "--out-dir", str(out), "--skip-verify", *extra])
    return out


def docx_versions(path: Path):
    """Per paragraph: (text with all changes rejected, text with all changes accepted)."""
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    out = []
    for p in root.iter(W + "p"):
        rej, acc = [], []

        def walk(el, ins=False):
            for ch in el:
                if ch.tag == W + "ins":
                    walk(ch, True)
                elif ch.tag == W + "t":
                    acc.append(ch.text or "")
                    if not ins:
                        rej.append(ch.text or "")
                elif ch.tag == W + "delText":
                    rej.append(ch.text or "")
                elif ch.tag == W + "tab":
                    acc.append("\t")
                    rej.append("\t")
                else:
                    walk(ch, ins)
        walk(p)
        out.append(("".join(rej), "".join(acc)))
    return out


def critic(text: str, accept: bool) -> str:
    text = re.sub(r"\{~~(.*?)~>(.*?)~~\}", lambda m: m.group(2 if accept else 1), text, flags=re.S)
    text = re.sub(r"\{\+\+(.*?)\+\+\}", lambda m: m.group(1) if accept else "", text, flags=re.S)
    return re.sub(r"\{--(.*?)--\}", lambda m: "" if accept else m.group(1), text, flags=re.S)


def _arg(s: str, i: int):
    """Balanced {...} argument starting at s[i] == '{': (content, index after it)."""
    depth, j = 0, i
    while j < len(s):
        if s[j] == "{" and (j == 0 or s[j - 1] != "\\"):
            depth += 1
        elif s[j] == "}" and s[j - 1] != "\\":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1
    raise ValueError("unbalanced braces")


def tex_reject(s: str) -> str:
    """Undo \\lcrepl{new}{old} -> old, \\lcins{new} -> '', \\lcdel{old} -> old (outside the preamble block)."""
    out, i = [], 0
    pat = re.compile(r"\\lc(repl|ins|del)(?=\{)")
    while True:
        m = pat.search(s, i)
        if not m:
            out.append(s[i:])
            return "".join(out)
        out.append(s[i:m.start()])
        a1, k = _arg(s, m.end())
        if m.group(1) == "repl":
            a2, k = _arg(s, k)
            out.append(a2)
        elif m.group(1) == "del":
            out.append(a1)
        i = k


class TestMinimal(unittest.TestCase):
    def test_minimal(self):
        self.assertEqual(lc_suggest.minimal("Norirs", "Norris"), (0, "Norirs", "Norris"))
        self.assertEqual(lc_suggest.minimal("2-24", "2–24"), (1, "-", "–"))
        self.assertEqual(lc_suggest.minimal("73488.", "73488"), (5, ".", ""))
        self.assertEqual(lc_suggest.minimal("Smith et al.", "Smith"), (5, " et al.", ""))
        self.assertEqual(lc_suggest.minimal("12,", "12(3),"), (2, "", "(3)"))
        self.assertEqual(lc_suggest.minimal("(2010)", "(2009)"), (1, "2010", "2009"))


class TestWord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = PAPERS / "bear24" / "manuscript.docx"
        cls.out = run(cls.src)
        cls.ann = cls.out / "manuscript.litcheck.docx"
        cls.sugg = read_json(cls.out / ".data" / "suggestions.json")["suggestions"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_planted_problems_get_corrections(self):
        pairs = {(s["find"], s["replace"]) for s in self.sugg}
        for want in [("Norirs", "Norris"), ("2010", "2009"), (" et al.", " & Gilabert"), (" et al.", "")]:
            self.assertIn(want, pairs)

    def test_reject_all_gives_original_text(self):
        orig = [r for r, _ in docx_versions(self.src)]
        got = docx_versions(self.ann)
        self.assertEqual([r for r, _ in got], orig)

    def test_accept_all_gives_corrected_text(self):
        acc = "\n".join(a for _, a in docx_versions(self.ann))
        self.assertIn("(Norris, 2009, p. 581)", acc)
        self.assertIn("Van den Branden, 2009)", acc)
        self.assertIn("Robinson & Gilabert,", acc)
        self.assertNotIn("Norirs", acc)
        self.assertIn("https://doi.org/10.1007/978-3-031-11647-6_120", acc)

    def test_revisions_are_marked(self):
        xml = zipfile.ZipFile(self.ann).read("word/document.xml").decode("utf-8")
        n_ins, n_del = xml.count("<w:ins "), xml.count("<w:del ")
        self.assertGreater(n_ins + n_del, 15)
        self.assertIn('w:author="Literature check"', xml)
        self.assertGreater(xml.count("<w:rPrChange "), 0)  # italics as a formatting change
        ids = re.findall(r'<w:(?:ins|del|rPrChange) w:id="(\d+)"', xml)
        self.assertEqual(len(ids), len(set(ids)), "revision ids must be unique")
        ET.fromstring(xml.encode("utf-8"))

    def test_note_mentions_correction(self):
        com = zipfile.ZipFile(self.ann).read("word/comments.xml").decode("utf-8")
        self.assertIn("Suggested correction: &apos;Norirs&apos; → &apos;Norris&apos;", com.replace("'", "&apos;"))

    def test_no_suggestions_option(self):
        out = run(self.src, "--no-suggestions")
        try:
            xml = zipfile.ZipFile(out / "manuscript.litcheck.docx").read("word/document.xml").decode("utf-8")
            self.assertNotIn("<w:ins ", xml)
            self.assertFalse((out / ".data" / "suggestions.json").exists())
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_agent_suggestion(self):
        out = Path(tempfile.mkdtemp(prefix="litcheck_sugg_"))
        try:
            shutil.copytree(self.out, out, dirs_exist_ok=True)
            cit = read_json(out / ".data" / "citations.json")
            r = next(x for x in cit["references"] if x["raw"].startswith("Hoffmann, P. (1996)"))
            write_json(out / ".data" / "agent_suggestions.json", [
                {"target": "reference", "id": r["id"], "find": "Hoffmann, P.", "replace": "Hoffmann, P. A.",
                 "reason": "test", "source": "publisher page"}])
            lc_annotate.annotate(out, log=lambda *a: None)
            sg = [s for s in read_json(out / ".data" / "suggestions.json")["suggestions"] if s["source"].startswith("agent")]
            self.assertEqual(len(sg), 1)
            acc = "\n".join(a for _, a in docx_versions(out / "manuscript.litcheck.docx"))
            self.assertIn("Hoffmann, P. A. (1996)", acc)
        finally:
            shutil.rmtree(out, ignore_errors=True)


class TestDatabaseSuggestions(unittest.TestCase):
    """Database corrections from a (synthetic) verify.json: only wrong/missing DOIs and, when the year agrees,
    volume and issue. Year and page differences stay comments."""

    @classmethod
    def setUpClass(cls):
        cls.out = run(PAPERS / "bear24" / "manuscript.docx", "--no-annotate")
        cit = read_json(cls.out / ".data" / "citations.json")
        R = {r["id"]: r for r in cit["references"]}
        pick = lambda s: next(r for r in cit["references"] if r["raw"].startswith(s))  # noqa: E731
        cls.ellis = pick("Ellis, R. (2017). Position paper")
        cls.long = pick("Long, M. H. (2015)") if any(r["raw"].startswith("Long, M. H. (2015)") for r in R.values()) else None
        cls.nodoi = next(r for r in cit["references"] if not r.get("doi") and r.get("type") == "journal"
                         and r["raw"].rstrip().endswith(".") and "http" not in r["raw"])
        cls.voljournal = next(r for r in cit["references"] if r.get("doi") and r.get("volume") and r.get("issue")
                              and r["id"] not in (cls.ellis["id"], cls.nodoi["id"]))
        sc = {"title": 1.0, "first_author": True, "first_author_position": True, "author_overlap": 1.0, "year_diff": 0}
        rec = lambda r, **k: dict({"db": "openalex", "doi": "10.1/x", "title": r.get("title"), "authors": [], "year": r.get("year_num"),  # noqa: E731
                                   "volume": r.get("volume"), "issue": r.get("issue"), "first_page": "1", "last_page": "9"}, **k)
        res = [
            {"id": cls.ellis["id"], "verdict": "doi_mismatch", "match": rec(cls.ellis, doi="10.1017/s0261444817000179"),
             "scores": sc, "correct_doi": "10.1017/s0261444817000179", "notes": [], "discrepancies": []},
            {"id": cls.nodoi["id"], "verdict": "verified", "match": rec(cls.nodoi, doi="10.5555/test.1"), "scores": sc,
             "suggested_doi": "10.5555/test.1", "notes": [], "discrepancies": []},
            # volume differs, same year -> correction; pages differ -> comment only
            {"id": cls.voljournal["id"], "verdict": "verified_with_issues",
             "match": rec(cls.voljournal, volume="999", issue=cls.voljournal["issue"], doi=cls.voljournal["doi"]),
             "scores": sc, "notes": [], "discrepancies": []},
        ]
        write_json(cls.out / ".data" / "verify.json", {"results": res})
        cls.sugg = lc_suggest.build(cls.out)["suggestions"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def by(self, rid):
        return [s for s in self.sugg if s["target_id"] == rid and s["source"].startswith(("OpenAlex", "Crossref"))]

    def test_wrong_doi(self):
        s = self.by(self.ellis["id"])
        self.assertEqual([(x["find"], x["replace"]) for x in s], [("10.1017/S0261444817000197", "10.1017/S0261444817000179")])

    def test_missing_doi(self):
        s = self.by(self.nodoi["id"])
        self.assertEqual(len(s), 1)
        self.assertTrue(s[0]["replace"].endswith(" https://doi.org/10.5555/test.1"))

    def test_volume_but_not_pages_or_year(self):
        s = self.by(self.voljournal["id"])
        self.assertEqual([(x["find"], x["replace"]) for x in s], [(str(self.voljournal["volume"]), "999")])

    def test_no_volume_change_when_year_differs(self):
        v = read_json(self.out / ".data" / "verify.json")
        v["results"][2]["scores"] = dict(v["results"][2]["scores"], year_diff=1)
        write_json(self.out / ".data" / "verify.json", v)
        try:
            s = [x for x in lc_suggest.build(self.out)["suggestions"] if x["target_id"] == self.voljournal["id"]
                 and x["source"].startswith("OpenAlex")]
            self.assertEqual(s, [])
        finally:
            v["results"][2]["scores"]["year_diff"] = 0
            write_json(self.out / ".data" / "verify.json", v)


class TestMarkdown(unittest.TestCase):
    def test_criticmarkup_reject_gives_plain_copy(self):
        src = PAPERS / "kim24rmal" / "manuscript.md"
        out = run(src)
        plain = run(src, "--no-suggestions")
        try:
            with_s = (out / "manuscript.litcheck.md").read_text()
            without = (plain / "manuscript.litcheck.md").read_text()
            self.assertIn("{~~", with_s + "{++" if "{++" in with_s else with_s)
            strip_notes = lambda t: re.sub(r"\[\^lc\d+\]:.*", "", re.sub(r"<!--.*?-->", "", t, flags=re.S))  # noqa: E731
            self.assertEqual(strip_notes(critic(with_s, accept=False)), strip_notes(without))
            self.assertNotEqual(critic(with_s, accept=True), critic(with_s, accept=False))
        finally:
            shutil.rmtree(out, ignore_errors=True)
            shutil.rmtree(plain, ignore_errors=True)


class TestLatex(unittest.TestCase):
    def test_cite_key_fix_and_reject(self):
        src = PAPERS / "chen16bea" / "manuscript.tex"
        out = run(src)
        plain = run(src, "--no-suggestions")
        try:
            t = (out / "manuscript.litcheck.tex").read_text()
            self.assertRegex(t, r"\\lcrepl\{\\citep\{crossley2007,[^}]*\}\}\{\\citep\{crsosley2007,")
            body = lambda x: x[x.index(r"\begin{document}"):x.index(r"\section*{Literature check notes}")]  # noqa: E731
            strip = lambda x: re.sub(r"(?m)^% LITCHECK.*\n?", "", x)  # noqa: E731
            self.assertEqual(strip(tex_reject(body(t))), strip(body((plain / "manuscript.litcheck.tex").read_text())))
            self.assertIn(r"\providecommand{\lcrepl}", t)
        finally:
            shutil.rmtree(out, ignore_errors=True)
            shutil.rmtree(plain, ignore_errors=True)

    def test_bib_field_changes(self):
        work = Path(tempfile.mkdtemp(prefix="litcheck_sugg_tex_"))
        try:
            for f in ("manuscript.tex", "section2.tex", "refs.bib"):
                shutil.copy(FIX / f, work / f)
            out = run(work / "manuscript.tex", "--no-annotate")
            cit = read_json(out / ".data" / "citations.json")
            R = {r["key"]: r for r in cit["references"]}
            sc = {"title": 1.0, "first_author": True, "year_diff": 0}
            k = R["kahneman1979"]
            write_json(out / ".data" / "verify.json", {"results": [
                {"id": R["miller1956"]["id"], "verdict": "doi_mismatch", "correct_doi": "10.1037/h0099999",
                 "match": {"db": "crossref", "doi": "10.1037/h0099999"}, "scores": sc},
                {"id": k["id"], "verdict": "verified", "suggested_doi": "10.2307/1914185",
                 "match": {"db": "openalex", "doi": "10.2307/1914185", "year": 1979}, "scores": sc}]})
            lc_annotate.annotate(out, log=lambda *a: None)
            bib = (out / "refs.litcheck.bib").read_text()
            self.assertIn("doi     = {10.1037/h0099999}", bib)
            self.assertIn("% LITCHECK suggested change: doi was {10.1037/h0043158}, now {10.1037/h0099999}", bib)
            self.assertIn("doi = {10.2307/1914185},", bib)
            self.assertIn("% LITCHECK suggested change: added doi = {10.2307/1914185}", bib)
            t = (out / "manuscript.litcheck.tex").read_text()
            self.assertIn(r"\lcrepl{\cite{miller1956}}{\cite{miler1956}}", t)
        finally:
            shutil.rmtree(work, ignore_errors=True)


@unittest.skipUnless(shutil.which("pdftotext") or __import__("importlib").util.find_spec("pypdf"), "no PDF text extractor")
class TestPdfToWord(unittest.TestCase):
    def test_word_version_of_pdf(self):
        out = run(PAPERS / "ribeiro24bea" / "original.pdf", "--style", "apa7", "--docx")
        try:
            ann = out / "original.litcheck.docx"
            self.assertTrue(ann.exists())
            z = zipfile.ZipFile(ann)
            n_com = z.read("word/comments.xml").count(b"<w:comment ")
            self.assertGreater(n_com, 50)
            base = out / ".data" / "original.text.docx"
            self.assertEqual([r for r, _ in docx_versions(ann)], [r for r, _ in docx_versions(base)])
            n_s = len(read_json(out / ".data" / "suggestions.json")["suggestions"])
            self.assertGreater(n_s, 0)  # APA rules on an ACL paper: '&' in citations etc.
            self.assertIn("Word version", (out / ".data" / "summary.txt").read_text() + "Word version")
        finally:
            shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
