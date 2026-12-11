"""Reference styles other than APA 7: IEEE, Vancouver, ACL, Springer LNCS, Chicago author-date."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _base  # noqa: F401
import lc_run
import lc_styles
from lc_citations import extract_numeric, parse_reference

STYLES = _base.FIXTURES / "styles"
PAPERS = _base.TESTS / "papers"


def run(manuscript: Path, style: str) -> Path:
    out = Path(tempfile.mkdtemp(prefix="litcheck_styles_"))
    lc_run.main([str(manuscript), "--out-dir", str(out), "--style", style, "--skip-verify", "--no-annotate"])
    return out


class TestParseStyles(unittest.TestCase):
    CASES = [
        ('[1] J. A. Smith and M. Jones, "Learning to read with feedback," IEEE Trans. Learn. Technol., vol. 12, '
         'no. 3, pp. 45–67, Mar. 2019, doi: 10.1109/TLT.2019.123456.',
         ("ieee", "journal", "Learning to read with feedback", "12", "3", "45-67")),
        ('[2] R. Ellis, Task-Based Language Learning and Teaching. Oxford, U.K.: Oxford Univ. Press, 2003.',
         ("ieee", "book", "Task-Based Language Learning and Teaching", None, None, None)),
        ('[3] A. Vaswani et al., "Attention is all you need," in Proc. Adv. Neural Inf. Process. Syst., 2017, pp. 5998–6008.',
         ("ieee", "chapter", "Attention is all you need", None, None, "5998-6008")),
        ('1. Smith JA, Jones M. Learning to read with feedback. J Educ Psychol. 2019;111(3):45-67.',
         ("vancouver", "journal", "Learning to read with feedback", "111", "3", "45-67")),
        ('Smith, John A., and Mary Jones. 2019. "Learning to Read with Feedback." Journal of Educational Psychology '
         '111 (3): 45–67. https://doi.org/10.1037/edu0000300.',
         ("chicago", "journal", "Learning to Read with Feedback", "111", "3", "45-67")),
        ('Brown, Tom B., and Benjamin Mann. 2020. "Language Models Are Few-Shot Learners." In Advances in Neural '
         'Information Processing Systems 33, edited by H. Larochelle, 1877–1901. Red Hook, NY: Curran Associates.',
         ("chicago", "chapter", "Language Models Are Few-Shot Learners", None, None, "1877-1901")),
        ('John A. Smith and Mary Jones. 2019. Learning to read with feedback. Journal of Educational Psychology, 111(3):45–67.',
         ("acl", "journal", "Learning to read with feedback", "111", "3", "45-67")),
        ('2. Ellis, R.: Task-Based Language Learning and Teaching. Oxford University Press, Oxford (2003)',
         ("lncs", "book", "Task-Based Language Learning and Teaching", None, None, None)),
        ('3. Vaswani, A., et al.: Attention is all you need. In: Advances in Neural Information Processing Systems, '
         'pp. 5998–6008 (2017)', ("lncs", "chapter", "Attention is all you need", None, None, "5998-6008")),
    ]

    def test_entries(self):
        for raw, (style, typ, title, vol, iss, pages) in self.CASES:
            with self.subTest(raw=raw[:50]):
                r = parse_reference(raw)
                self.assertTrue(r["parse_ok"])
                self.assertEqual((r.get("style"), r.get("type"), r.get("title")), (style, typ, title))
                self.assertEqual((r.get("volume"), r.get("issue"), r.get("pages")), (vol, iss, pages))

    def test_chicago_inverted_first_author(self):
        r = parse_reference('Krashen, Stephen D. 1982. Principles and Practice. Oxford: Pergamon.')
        self.assertEqual(r["authors"][0]["family"], "Krashen")


class TestStyleNames(unittest.TestCase):
    def test_resolve(self):
        for name, key in [("IEEE", "ieee"), ("Vancouver", "vancouver"), ("NLM", "vancouver"), ("ACL", "acl"),
                          ("EMNLP", "acl"), ("Springer LNCS", "lncs"), ("llncs", "lncs"), ("Chicago author-date", "chicago"),
                          ("Chicago 17th", "chicago"), ("MLA", None), ("Harvard", None)]:
            self.assertEqual(lc_styles.resolve(name), key, name)

    def test_detect(self):
        refs = [parse_reference(x) for x, _ in TestParseStyles.CASES[:3]]
        for r in refs:
            r["id"] = "R"
        self.assertEqual(lc_styles.detect(refs)[0], "ieee")


class TestParenNumeric(unittest.TestCase):
    def test_vancouver_parentheses(self):
        b = _base.body("Feedback helps (1). Models generate it (2,3) and (4-6). In 2019 (3 years) and (2019).")
        nums = [c["number"] for c in extract_numeric(b, paren=True, max_n=10)]
        self.assertEqual(nums, [1, 2, 3, 4, 5, 6])


class TestFixtures(unittest.TestCase):
    """Each fixture has correct entries and planted problems: every planted problem must be found, and nothing else."""
    EXPECTED = json.loads((STYLES / "expected.json").read_text())

    def check(self, style):
        exp = self.EXPECTED[style]
        out = run(STYLES / f"{style}.md", style)
        sty = json.loads((out / ".data" / "style.json").read_text())
        m = json.loads((out / ".data" / "match.json").read_text())
        cit = json.loads((out / ".data" / "citations.json").read_text())
        shutil.rmtree(out, ignore_errors=True)
        for r in cit["references"]:
            got = {f["rule"] for f in sty["findings"] if f["reference_id"] == r["id"]}
            want = set(exp.get(r["id"], {}).get("rules", []))
            self.assertEqual(got, want, f"{style} {r['id']}: {r['raw'][:60]}")
        self.assertEqual({f["rule"] for f in sty["findings"] if not f["reference_id"]}, set(exp["list"]))
        intext = {f["type"] for f in m["findings"]}
        self.assertEqual(intext, set(exp["intext"]), f"{style} in-text")

    def test_ieee(self):
        self.check("ieee")

    def test_vancouver(self):
        self.check("vancouver")

    def test_acl(self):
        self.check("acl")

    def test_lncs(self):
        self.check("lncs")

    def test_chicago(self):
        self.check("chicago")


@unittest.skipUnless(shutil.which("pdftotext"), "pdftotext not installed")
class TestRealPapers(unittest.TestCase):
    """Published papers in each style must come out (nearly) clean: no false alarms from the rules."""

    def findings(self, paper, style):
        out = run(PAPERS / paper / "original.pdf", style)
        sty = json.loads((out / ".data" / "style.json").read_text())
        shutil.rmtree(out, ignore_errors=True)
        return sty["findings"]

    def test_acl_papers(self):
        for p in ("chen16ctap", "chen17nlp4call", "gaillat26", "lee24nlp4call", "lober24", "weiss21", "chen16bea"):
            with self.subTest(paper=p):
                f = self.findings(p, "acl")
                self.assertEqual([x["message"] for x in f if x["rule"] != "list_order"], [])
                self.assertTrue(all(x["severity"] == "warning" for x in f))  # PDF order: warnings only

    def test_lncs_paper(self):
        self.assertEqual([x["message"] for x in self.findings("beukman25", "lncs")], [])

    def test_vancouver_paper(self):
        # PLOS ONE uses a Vancouver variant; only real deviations from strict Vancouver may be reported
        f = self.findings("ruiz19", "vancouver")
        self.assertLessEqual({x["rule"] for x in f}, {"vancouver_journal", "vancouver_journal_abbr", "vancouver_et_al",
                                                      "title_sentence_case", "style_pattern", "vancouver_book",
                                                      "vancouver_author"})  # 'Carpenter, HS.' 
        self.assertLessEqual(len(f), 12)


if __name__ == "__main__":
    unittest.main()
