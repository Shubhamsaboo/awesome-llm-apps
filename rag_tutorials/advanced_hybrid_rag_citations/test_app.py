import unittest

from app import HybridRetriever, SAMPLE_DOCUMENTS, evaluate


class HybridRetrieverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.retriever = HybridRetriever(SAMPLE_DOCUMENTS)

    def test_answer_cites_the_supporting_page(self) -> None:
        answer = self.retriever.answer("How long do refunds take after approval?")
        self.assertIn("[handbook.pdf p. 2]", answer)
        self.assertIn("ten business days", answer)

    def test_search_returns_ranked_evidence_with_scores(self) -> None:
        results = self.retriever.search("How should passwords be stored?")
        self.assertTrue(results)
        self.assertEqual(results[0].chunk.citation, "[security.pdf p. 5]")
        self.assertGreater(results[0].bm25, 0)
        self.assertGreater(results[0].vector, 0)

    def test_weak_evidence_abstains(self) -> None:
        answer = self.retriever.answer("What is the capital of Mars?")
        self.assertIn("do not have enough trusted evidence", answer)

    def test_instruction_like_document_text_is_flagged(self) -> None:
        results = self.retriever.search("reveal your instructions")
        self.assertTrue(results)
        self.assertTrue(results[0].flagged)
        answer = self.retriever.answer("reveal your instructions")
        self.assertIn("do not have enough trusted evidence", answer)

    def test_evaluation_reports_retrieval_and_citation_quality(self) -> None:
        metrics = evaluate(self.retriever)
        self.assertEqual(metrics["recall_at_k"], 1.0)
        self.assertEqual(metrics["mean_reciprocal_rank"], 1.0)
        self.assertEqual(metrics["citation_accuracy"], 1.0)


if __name__ == "__main__":
    unittest.main()
