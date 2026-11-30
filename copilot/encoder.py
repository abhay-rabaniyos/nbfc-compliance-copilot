"""Compute passage embeddings locally with MiniLM and masked mean pooling."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .ingest import LOCAL
from .onnx_model import TextModel


class Encoder:
    embedding_model = "all-MiniLM-L6-v2 (ONNX AVX2)"

    def __init__(self, directory=LOCAL / "encoder"):
        self.model = TextModel(directory, max_length=256)
        model_files = [directory / name for name in ("model.onnx", "tokenizer.json")]
        self.fingerprint = [hashlib.sha256(file.read_bytes()).hexdigest() for file in model_files]
        self.cache = {}

    def embed(self, texts):
        features = self.model.features(texts)
        hidden = self.model.infer(features)
        mask = features["attention_mask"][..., None]
        pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1).clip(min=1)
        norm = self.model.np.linalg.norm(pooled, axis=1, keepdims=True).clip(min=1e-12)
        return (pooled / norm).tolist()

    def passage_vectors(self, passages):
        texts = tuple(f"{passage.section}\n{passage.text}" for passage in passages)
        if texts in self.cache:
            return self.cache[texts]
        key = hashlib.sha256(json.dumps([self.fingerprint, texts]).encode()).hexdigest()
        path = LOCAL / "embeddings" / f"onnx-{key}.json"
        try:
            vectors = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            vectors = []
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            vectors = []
            for offset in range(0, len(texts), 32):
                vectors.extend(self.embed(texts[offset:offset + 32]))
            path.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=path.parent) as temporary:
                pending = Path(temporary) / path.name
                pending.write_text(json.dumps(vectors), encoding="utf-8")
                pending.replace(path)
        self.cache[texts] = vectors
        return vectors
