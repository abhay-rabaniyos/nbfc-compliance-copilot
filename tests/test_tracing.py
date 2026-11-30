from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from copilot.evaluation import source_diagnostics
from copilot.library import Library
from copilot.ingest import LOCAL


class TraceTests(TestCase):
    def test_feedback_and_trace_share_id_and_mask_identity_patterns(self):
        LOCAL.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=LOCAL) as directory:
            path = Path(directory) / "trace.sqlite"
            library = Library(path)
            answer_id = library.record_answer([], {"question": "ABCDE1234F and 1234-5678-9012"})
            library.rate({"answer_id": answer_id, "rating": "helpful", "comment": "abcde1234f"})
            reopened = Library(path)
            self.assertEqual(reopened.trace(answer_id)["question"], "[PAN redacted] and [Aadhaar redacted]")
            self.assertEqual(reopened.feedback()[0]["comment"], "[PAN redacted]")
            self.assertIsNone(reopened.trace("unknown"))

    def test_diagnostics_identify_where_evidence_was_lost(self):
        sources = [(letter, 1, "Policy") for letter in "abcd"]
        rows = source_diagnostics(sources, sources[:3], set(sources[:2]), {sources[0]}, "model")
        self.assertEqual([row["stage"] for row in rows], [
            "cited", "sent_but_not_cited", "filtered_before_model", "absent_from_ranked",
        ])
