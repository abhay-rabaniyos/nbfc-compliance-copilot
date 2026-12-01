import unittest

from copilot.answer import REFUSAL, answer
from copilot.ingest import SectionHTML, load_passages, split_text
from copilot.retrieval import fuse, retrieve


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

    def test_fusion_promotes_passage_found_by_both_rankings(self):
        first, second, shared = self.passages[:3]
        fused = fuse([(first, 10), (shared, 1)], [(second, 0.8), (shared, 0.1)])
        self.assertEqual(fused[0][0], shared)

    def test_html_preserves_the_official_section_anchor(self):
        parser = SectionHTML()
        parser.feed('<h2><a id="10"></a>10. Cooling-off period</h2><p>Evidence.</p>')
        self.assertEqual(parser.sections, [(None, "10. Cooling-off period", "Evidence.", "10")])

    def test_text_chunking_keeps_overlap_without_duplicate_tail(self):
        self.assertEqual(list(split_text("a b c d e", size=3, overlap=1)),
                         ["a b c", "c d e"])

    def test_hallucinated_quote_is_rejected(self):
        class Model:
            def embed(self, texts):
                return [[1.0, 0.0] for _ in texts]

            def passage_vectors(self, passages):
                return [[1.0, 0.0] for _ in passages]

            def ask(self, question, passages):
                return [{"source": 1, "answer": "Fabricated rule", "quote": "No such text"}]

        output = answer("What does the collections policy say?", self.passages, Model())
        self.assertEqual(output["answer"], REFUSAL)

    def test_grounded_answer_uses_source_wording(self):
        class Model:
            def ask(self, question, passages):
                return [{"source": 1, "answer": "Unverified agency name",
                         "quote": passages[0].text}]

        question = "What must a FinServe recovery agent say when introducing themselves?"
        output = answer(question, self.passages, Model(), strategy="keyword")
        citation, = output["citations"]
        self.assertEqual(output["answer"], citation["quote"] + " [1]")
        self.assertEqual(citation["document"], "collections")

    def test_low_reranker_confidence_skips_generation(self):
        class Model:
            def ask(self, question, passages):
                raise AssertionError("The model should never see weak evidence.")

        def reranker(question, hits):
            return [(passage, -5) for passage, _ in hits]

        output = answer("What does the collections policy say?", self.passages, Model(),
                        strategy="keyword", reranker=reranker)
        self.assertEqual(output["answer"], REFUSAL)

    def test_finserve_identity_cites_company_overview(self):
        for question in ("what is finserve", "What is Finserev?", "Tell me about FinServe Capital."):
            with self.subTest(question=question):
                trace = {}
                output = answer(question, self.passages, model=object(), trace=trace)
                self.assertIn("fictional Indian non-banking financial company", output["answer"])
                citation, = output["citations"]
                self.assertEqual(citation["section"], "7.2 FinServe Capital overview")
                self.assertEqual(trace["path"], "document_overview")
                self.assertEqual(trace["sent"], [])

    def test_finserve_identity_refuses_when_overview_is_outside_the_catalog(self):
        output = answer("What is FinServe?", [p for p in self.passages if p.document != "msme"],
                        model=object())
        self.assertEqual(output["answer"], REFUSAL)


if __name__ == "__main__":
    unittest.main()
