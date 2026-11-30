"""Load a local CPU model and tokenize its inputs without network access."""


class TextModel:
    def __init__(self, directory, max_length):
        model = directory / "model.onnx"
        tokenizer = directory / "tokenizer.json"
        if not model.is_file() or not tokenizer.is_file():
            raise RuntimeError(f"Model files missing in {directory}. Run scripts/setup-reranker.ps1.")
        try:
            import numpy
            import onnxruntime
            from tokenizers import Tokenizer
        except ImportError as error:
            raise RuntimeError("Install requirements-reranker.txt to use the local CPU models.") from error
        self.np = numpy
        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        self.tokenizer.enable_padding()
        self.tokenizer.enable_truncation(max_length=max_length)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = onnxruntime.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.input_names = {item.name for item in self.session.get_inputs()}

    def features(self, inputs):
        encodings = self.tokenizer.encode_batch(inputs)
        return {
            "input_ids": self.np.asarray([e.ids for e in encodings], dtype=self.np.int64),
            "attention_mask": self.np.asarray([e.attention_mask for e in encodings],
                                              dtype=self.np.int64),
            "token_type_ids": self.np.asarray([e.type_ids for e in encodings],
                                               dtype=self.np.int64),
        }

    def infer(self, features):
        return self.session.run(None, {name: features[name] for name in self.input_names})[0]
