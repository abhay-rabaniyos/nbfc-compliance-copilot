"""Score question–passage pairs with a local MiniLM cross-encoder."""
from .ingest import LOCAL
from .onnx_model import TextModel


class Reranker:
    def __init__(self, directory=LOCAL / "reranker"):
        self.model = TextModel(directory, max_length=512)

    def __call__(self, question, hits):
        if not hits:
            return []
        pairs = [(question, f"{p.title}\n{p.section}\n{p.text}") for p, _ in hits]
        scores = self.model.infer(self.model.features(pairs)).reshape(-1)
        return sorted(
            [(passage, float(score)) for (passage, _), score in zip(hits, scores, strict=True)],
            key=lambda hit: -hit[1],
        )
