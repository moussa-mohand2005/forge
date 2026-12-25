"""Local-only BGE CPU encoder. No model or runtime is loaded at import time."""
from hashlib import sha256
from pathlib import Path

MODEL_ID = "Xenova/bge-small-en-v1.5"
REVISION = "ea104dacec62c0de699686887e3f920caeb4f3e3"
FILES = {
    "onnx/model_int8.onnx": "bf64d05457cb391fa88d045faf5927a15ea36d96228ddf23ea970087afdc1197",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}
DIMENSIONS = 384
MAX_TOKENS = 512
DEFAULT_DIR = Path.home() / "Models" / "bge-small-en-v1.5-int8"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def verify(path, expected):
    digest = sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise ValueError(f"Unexpected digest for {path.name}")


class LocalEncoder:
    def __init__(self, directory=DEFAULT_DIR):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        directory = Path(directory)
        for name, digest in FILES.items():
            verify(directory / name, digest)
        tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=MAX_TOKENS)
        tokenizer.no_padding()
        self.pad_id = tokenizer.token_to_id("[PAD]")
        self.tokenizer = tokenizer
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(
            str(directory / "onnx/model_int8.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def encode(self, texts, *, batch_size=None, query=False):
        import numpy as np

        if isinstance(texts, str) or (batch_size is not None and not 1 <= batch_size <= 16):
            raise ValueError("Expected a sequence of texts and a batch size from 1 to 16")
        vectors = np.empty((len(texts), DIMENSIONS), dtype=np.float32)
        window = batch_size or 4
        for i in range(0, len(texts), window):
            batch = texts[i:i + window]
            if any(not isinstance(t, str) or not t.strip() for t in batch):
                raise ValueError("Expected non-empty strings")
            if query:
                batch = [QUERY_PREFIX + text for text in batch]
            encoded = self.tokenizer.encode_batch(batch)
            # Avoid padding a whole window to the length of one large code fragment.
            step = window if batch_size or max(len(t.ids) for t in encoded) <= 128 else 1
            for j in range(0, len(encoded), step):
                tokens = encoded[j:j + step]
                width = max(len(t.ids) for t in tokens)
                for t in tokens:
                    if len(t.ids) < width:
                        t.pad(width, pad_id=self.pad_id)
                inputs = {name: np.asarray([getattr(t, attr) for t in tokens], dtype=np.int64)
                          for name, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"),
                                             ("token_type_ids", "type_ids"))}
                cls = self.session.run(["last_hidden_state"], inputs)[0][:, 0, :]
                norms = np.linalg.norm(cls, axis=1, keepdims=True)
                if cls.shape != (len(tokens), DIMENSIONS) or not np.isfinite(norms).all() or (norms == 0).any():
                    raise ValueError("Invalid embedding output")
                vectors[i+j:i+j+len(tokens)] = cls / norms
                del cls  # release the full hidden-state buffer before the next inference
        return vectors
