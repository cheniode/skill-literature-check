"""In-text citation extraction (author-date, numeric, LaTeX postnotes)."""
import unittest

from _base import body
from lc_citations import extract_author_date, extract_numeric, parse_locator


def cites(text):
    c, _ = extract_author_date(body(text))
    return [(x["kind"], x["names"], x["et_al"], x["year"], (x["locator"] or {}).get("raw")) for x in c]


class TestParenthetical(unittest.TestCase):
    def test_single(self):
        self.assertEqual(cites("Memory is limited (Miller, 1956)."), [("parenthetical", ["Miller"], False, "1956", None)])

    def test_two_authors_page(self):
        self.assertEqual(cites("Risk (Kahneman & Tversky, 1979, p. 263)."),
                         [("parenthetical", ["Kahneman", "Tversky"], False, "1979", "p. 263")])

    def test_multiple_and_prefix(self):
        r = cites("Shown before (e.g., Lee, 2019; see also Wu et al., 2020a, 2020b; Ng, in press).")
        self.assertEqual([(x[1][0], x[3]) for x in r], [("Lee", "2019"), ("Wu", "2020a"), ("Wu", "2020b"), ("Ng", "in press")])
        self.assertTrue(r[1][2])

    def test_page_range_en_dash(self):
        r = cites("As argued (Smith, 2018, pp. 12–14).")
        self.assertEqual(r[0][4], "pp. 12-14")

    def test_nd(self):
        self.assertEqual(cites("A website (World Health Organization, n.d.).")[0][3], "n.d.")

    def test_three_authors_listed(self):
        self.assertEqual(cites("(Ahn, Bell, & Cruz, 2015)")[0][1], ["Ahn", "Bell", "Cruz"])

    def test_diacritics_and_particles(self):
        r = cites("(Müller & van der Berg, 2017; O’Brien, 2012)")
        self.assertEqual(r[0][1], ["Müller", "van der Berg"])
        self.assertEqual(r[1][1], ["O’Brien"])

    def test_group_author_abbreviation(self):
        c, ab = extract_author_date(body("Guidance (American Psychological Association [APA], 2020). Later (APA, 2020)."))
        self.assertEqual(ab, {"APA": "American Psychological Association"})
        self.assertEqual(c[1]["abbr_of"], "American Psychological Association")


class TestNarrative(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(cites("Baddeley (2000) proposed a buffer."), [("narrative", ["Baddeley"], False, "2000", None)])

    def test_and(self):
        self.assertEqual(cites("As Smith and Jones (2019) showed.")[0][1], ["Smith", "Jones"])

    def test_et_al_possessive(self):
        r = cites("In Wu et al.'s (2021, p. 5) study.")
        self.assertEqual(r, [("narrative", ["Wu"], True, "2021", "p. 5")])

    def test_sentence_starter_not_author(self):
        r = cites("However, Cohen (1992) argued otherwise.")
        self.assertEqual(r[0][1], ["Cohen"])

    def test_multiple_years(self):
        self.assertEqual([x[3] for x in cites("Lee (2019, 2021) argued.")], ["2019", "2021"])

    def test_quote_then_page(self):
        c, _ = extract_author_date(body('Baddeley (2000) called it "a limited-capacity temporary storage system" (p. 421).'))
        self.assertEqual(c[0]["locator"]["pages"], [["421", "421"]])
        self.assertIn("limited-capacity", c[0]["quote"])

    def test_quote_parenthetical(self):
        c, _ = extract_author_date(body('It is "the magical number seven" (Miller, 1956, p. 81).'))
        self.assertEqual(c[0]["quote"], "the magical number seven")


class TestFalsePositives(unittest.TestCase):
    def test_statistics(self):
        self.assertEqual(cites("Participants (N = 2019) and (p < .05, 2020)."), [])

    def test_bare_year(self):
        self.assertEqual(cites("Data were collected in spring (2019)."), [])

    def test_sentence_starter_alone(self):
        self.assertEqual(cites("In (2019) nothing happened."), [])

    def test_quote_in_previous_sentence(self):
        c, _ = extract_author_date(body('He said "this is a quoted phrase". However, Cohen (1992) disagreed.'))
        self.assertIsNone(c[0]["quote"])


class TestNumericAndLocators(unittest.TestCase):
    def test_numeric(self):
        c = extract_numeric(body("Shown in [1], [3-5] and [2, 7]."))
        self.assertEqual([x["number"] for x in c], [1, 3, 4, 5, 2, 7])

    def test_latex_postnote(self):
        self.assertEqual(parse_locator("p.~12")["pages"], [["12", "12"]])
        self.assertEqual(parse_locator("pp.~12--15")["pages"], [["12", "15"]])

    def test_paragraph_locator(self):
        self.assertEqual(parse_locator("para. 4")["kind"], "paragraph")


if __name__ == "__main__":
    unittest.main()
