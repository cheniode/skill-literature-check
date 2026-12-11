"""Citation <-> reference matching in both directions."""
import unittest

from _base import body
from lc_citations import extract_author_date, extract_numeric, parse_reference
from lc_match import match


def run(text, refs, mode="author-date"):
    if mode == "numeric":
        cites, ab = extract_numeric(body(text)), {}
    else:
        cites, ab = extract_author_date(body(text))
    rs = [parse_reference(r) for r in refs]
    for i, r in enumerate(rs):
        r["id"] = f"R{i + 1}"
    for i, c in enumerate(cites):
        c["id"] = f"C{i + 1}"
    res = match({"mode": mode, "citations": cites, "references": rs, "abbreviations": ab})
    return res, {f["type"] for f in res["findings"]}, res["findings"]


MILLER = "Miller, G. A. (1956). The magical number seven, plus or minus two. Psychological Review, 63(2), 81–97."
KT = "Kahneman, D., & Tversky, A. (1979). Prospect theory: An analysis of decision under risk. Econometrica, 47(2), 263–291."
WU = "Wu, X., Li, Y., & Chen, Z. (2020). A study of things. Journal of Stuff, 1(1), 1–10."


class TestMatching(unittest.TestCase):
    def test_all_matched(self):
        res, types, _ = run("(Miller, 1956) and Kahneman and Tversky (1979).", [KT, MILLER])
        self.assertNotIn("missing_reference", types)
        self.assertNotIn("uncited_reference", types)

    def test_missing_reference_with_year_hint(self):
        _, types, f = run("(Miller, 1957)", [MILLER])
        miss = [x for x in f if x["type"] == "missing_reference"][0]
        self.assertIn("R1", miss["suggestion"])
        self.assertIn("uncited_reference", types)

    def test_spelling_hint(self):
        _, _, f = run("(Miler, 1956)", [MILLER])
        self.assertIn("spelling", [x for x in f if x["type"] == "missing_reference"][0]["suggestion"])

    def test_uncited(self):
        _, types, f = run("(Miller, 1956)", [MILLER, KT])
        self.assertEqual([x["reference_ids"] for x in f if x["type"] == "uncited_reference"], [["R2"]])

    def test_et_al_rules(self):
        _, types, _ = run("(Kahneman et al., 1979)", [KT])
        self.assertIn("et_al_misuse", types)
        _, types, _ = run("(Wu, Li, & Chen, 2020)", [WU])
        self.assertIn("et_al_missing", types)
        _, types, _ = run("(Wu et al., 2020)", [WU])
        self.assertFalse(types & {"et_al_missing", "et_al_misuse", "missing_reference"})

    def test_two_authors_one_named(self):
        _, types, _ = run("(Kahneman, 1979)", [KT])
        self.assertIn("names_incomplete", types)

    def test_ampersand_rules(self):
        _, types, _ = run("(Kahneman and Tversky, 1979)", [KT])
        self.assertIn("ampersand_usage", types)
        _, types, _ = run("Kahneman & Tversky (1979) argued.", [KT])
        self.assertIn("ampersand_usage", types)

    def test_year_suffix(self):
        refs = ["Lee, A. (2019a). First paper. J, 1(1), 1–2.", "Lee, A. (2019b). Second paper. J, 1(1), 3–4."]
        _, types, f = run("(Lee, 2019a, 2019b)", refs)
        self.assertFalse(types & {"missing_reference", "uncited_reference"})

    def test_ambiguous_et_al(self):
        refs = ["Wu, X., Li, Y., & Chen, Z. (2020). A. J, 1(1), 1–2.", "Wu, X., Park, J., & Kim, S. (2020). B. J, 1(1), 3–4."]
        _, types, _ = run("(Wu et al., 2020)", refs)
        self.assertIn("ambiguous_citation", types)

    def test_group_author_abbreviation(self):
        refs = ["American Psychological Association. (2020). Publication manual (7th ed.). https://doi.org/10.1037/0000165-000"]
        _, types, _ = run("First (American Psychological Association [APA], 2020), then (APA, 2020).", refs)
        self.assertNotIn("missing_reference", types)

    def test_diacritics(self):
        refs = ["Müller, K. (2015). Title here. Journal, 2(1), 1–9."]
        _, types, _ = run("(Muller, 2015)", refs)
        self.assertNotIn("missing_reference", types)

    def test_quote_without_page(self):
        _, types, _ = run('It is "the magical number seven" (Miller, 1956).', [MILLER])
        self.assertIn("quote_without_page", types)

    def test_paren_order(self):
        _, types, _ = run("(Miller, 1956; Kahneman & Tversky, 1979)", [KT, MILLER])
        self.assertIn("paren_order", types)

    def test_numeric(self):
        refs = ["[1] A. Author, “T,” J., 2000.", "[2] B. Author, “U,” J., 2001.", "[3] C. Author, “V,” J., 2002."]
        _, types, f = run("See [1] and [4].", refs, mode="numeric")
        self.assertIn("missing_reference", types)
        self.assertEqual(sorted(x["reference_ids"][0] for x in f if x["type"] == "uncited_reference"), ["R2", "R3"])


class TestLatexMatching(unittest.TestCase):
    def test_keys(self):
        from lc_convert import convert
        from lc_citations import extract_all
        from _base import FIXTURES

        doc = convert(FIXTURES / "manuscript.tex")
        cit = extract_all(doc)
        self.assertEqual(cit["mode"], "latex")
        res = match(cit)
        miss = [f for f in res["findings"] if f["type"] == "missing_reference"]
        self.assertEqual(len(miss), 1)
        self.assertIn("miller1956", miss[0]["suggestion"])  # typo key 'miler1956'
        unc = [f for f in res["findings"] if f["type"] == "uncited_reference"]
        self.assertEqual([f["severity"] for f in unc], ["info"])  # unused .bib entry is only info


if __name__ == "__main__":
    unittest.main()
