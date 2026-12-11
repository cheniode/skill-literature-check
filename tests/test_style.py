"""Reference-entry parsing and APA 7 style rules."""
import unittest

import _base  # noqa: F401
from lc_citations import parse_reference
from lc_style import check_entry, check_list_level, looks_title_case


def rules(raw, fmt="txt", italic=None):
    r = parse_reference(raw)
    r["id"] = "R1"
    r["italic"] = italic or []
    return {f["rule"] for f in check_entry(r, fmt, None)}


GOOD = ("Baddeley, A. (2000). The episodic buffer: A new component of working memory? Trends in Cognitive Sciences, "
        "4(11), 417–423. https://doi.org/10.1016/S1364-6613(00)01538-2")


class TestParse(unittest.TestCase):
    def test_journal(self):
        r = parse_reference(GOOD)
        self.assertEqual((r["year"], r["volume"], r["issue"], r["pages"], r["type"]), ("2000", "4", "11", "417-423", "journal"))
        self.assertEqual(r["authors"][0]["family"], "Baddeley")
        self.assertEqual(r["doi"], "10.1016/s1364-6613(00)01538-2")

    def test_many_authors_with_ellipsis(self):
        raw = ("A, B., " * 19).rstrip(", ") + ", . . . Z, Y. (2016). T. J, 3, Article 1."
        r = parse_reference(raw)
        self.assertTrue(r["authors_truncated"])

    def test_group_author(self):
        r = parse_reference("World Health Organization. (2020). Report title. https://who.int/x")
        self.assertTrue(r["authors"][0]["group"])

    def test_chapter(self):
        r = parse_reference("Lee, K. (2010). Chapter title. In M. Smith (Ed.), Big book (pp. 10–20). Publisher.")
        self.assertEqual(r["type"], "chapter")
        self.assertEqual(r["pages"], "10-20")


class TestApaRules(unittest.TestCase):
    def test_good_entry_has_no_errors(self):
        self.assertEqual(rules(GOOD), set())

    def test_doi_prefix(self):
        self.assertIn("doi_format", rules(GOOD.replace("https://doi.org/", "doi: ")))

    def test_period_after_doi(self):
        self.assertIn("url_period", rules(GOOD + "."))

    def test_missing_ampersand_and_and(self):
        self.assertIn("author_ampersand", rules("Kahneman, D., Tversky, A. (1979). Prospect theory. Econometrica, 47(2), 263–291."))
        self.assertIn("author_and", rules("Kahneman, D., and Tversky, A. (1979). Prospect theory. Econometrica, 47(2), 263–291."))

    def test_full_first_names(self):
        self.assertIn("author_initials", rules("Miller, George (1956). Title. Journal, 63(2), 81–97."))

    def test_et_al_in_list(self):
        self.assertIn("author_et_al", rules("Wu, X., et al. (2020). A title. J, 1(1), 1–2."))

    def test_hyphen_pages(self):
        self.assertIn("page_dash", rules("Lee, A. (2001). A title. J, 1(1), 10-20."))

    def test_vol_label_and_pp(self):
        r = rules("Lee, A. (2001). A title. J, Vol. 1(1), pp. 10–20.")
        self.assertIn("journal_vol_label", r)

    def test_title_case_heuristic(self):
        self.assertTrue(looks_title_case("The Episodic Buffer: A New Component of Working Memory"))
        self.assertFalse(looks_title_case("The episodic buffer: A new component of working memory"))
        self.assertFalse(looks_title_case("Effects of COVID-19 on German students in Berlin"))

    def test_italics_docx(self):
        r = rules(GOOD, fmt="docx", italic=["Trends in Cognitive Sciences, 4"])
        self.assertNotIn("journal_italics", r)
        r = rules(GOOD, fmt="docx", italic=[])
        self.assertIn("journal_italics", r)

    def test_list_order_and_suffix(self):
        refs = [parse_reference(x) for x in [
            "Zed, A. (2000). One. J, 1(1), 1–2.", "Abe, B. (2001). Two. J, 1(1), 1–2.",
            "Abe, B. (2001). Three. J, 1(1), 3–4."]]
        for i, r in enumerate(refs):
            r["id"] = f"R{i}"
        got = {f["rule"] for f in check_list_level(refs, "txt")}
        self.assertIn("list_order", got)
        self.assertIn("year_suffix_needed", got)


if __name__ == "__main__":
    unittest.main()
