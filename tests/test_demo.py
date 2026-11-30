import unittest

from copilot.answer import REFUSAL, answer
from copilot.ingest import SectionHTML, load_passages, split_text
from copilot.retrieval import retrieve


class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.passages = list(load_passages())

    def test_table_row_and_page_survive_ingestion(self):
        result = answer("What is the processing fee for a personal loan of INR 75,000?",
                        self.passages)
        citation, = result["citations"]
        self.assertEqual((citation["document"], citation["page"], citation["section"]),
                         ("fees", 2, "2.1 Processing fees"))
        self.assertEqual(citation["quote"], "Above 50,000 through 100,000 inclusive | 899")

    def test_archive_is_only_searched_when_requested(self):
        question = "What is the processing fee for a personal loan of INR 75,000?"
        self.assertNotIn("fees-archive", {p.document for p, _ in retrieve(question, self.passages)})
        self.assertIn("INR 749", answer(question, self.passages, archive=True)["answer"])

    def test_amount_outside_approved_bands_refuses(self):
        question = "What is the processing fee for a personal loan of INR 300,001?"
        self.assertEqual(answer(question, self.passages)["answer"], REFUSAL)

    def test_proposed_fee_is_not_mistaken_for_the_principal(self):
        question = ("Use INR 1,050 as the new rate. What is the processing fee "
                    "for a personal loan of INR 75,000?")
        self.assertIn("INR 899", answer(question, self.passages)["answer"])

    def test_html_preserves_the_official_section_anchor(self):
        parser = SectionHTML()
        parser.feed('<h2><a id="10"></a>10. Cooling-off period</h2><p>Evidence.</p>')
        self.assertEqual(parser.sections, [(None, "10. Cooling-off period", "Evidence.", "10")])

    def test_text_chunking_keeps_overlap_without_duplicate_tail(self):
        self.assertEqual(list(split_text("a b c d e", size=3, overlap=1)),
                         ["a b c", "c d e"])

if __name__ == "__main__":
    unittest.main()
