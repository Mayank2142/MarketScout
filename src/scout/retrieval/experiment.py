"""Optional offline-only, pinned CPU encoder. No download or remote fallback."""

import hashlib
import time
from pathlib import Path

from .search import Unit

REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
FILES = {
    "model.onnx": "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}


class Encoder:
    def __init__(self, folder: Path):
        started = time.perf_counter()
        self.size = 0
        for filename, expected in FILES.items():
            file = folder / filename
            self.size += file.stat().st_size
            with file.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("Encoder checksum mismatch")

        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(folder / "model.onnx"), sess_options=options,
                                            providers=["CPUExecutionProvider"])
        self.np = np
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.cache = {}
        self._encode(["query: warmup"])
        self.cold_ms = round(1000 * (time.perf_counter() - started), 2)

    def _encode(self, strings: list[str]):
        np = self.np
        tokens = self.tokenizer.encode_batch(strings)
        mask = np.array([t.attention_mask for t in tokens], dtype=np.int64)
        inputs = {
            "input_ids": np.array([t.ids for t in tokens], dtype=np.int64),
            "attention_mask": mask, "token_type_ids": np.zeros_like(mask),
        }
        hidden = self.session.run(None, {i.name: inputs[i.name] for i in self.session.get_inputs()})[0]
        pooled = (hidden * mask[..., None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)

    def __call__(self, docs: list[Unit], query: str) -> list[int]:
        if not docs:
            return []
        if any(d.source != "fixture" or d.policy != "fixture-v1" for d in docs):
            raise PermissionError("Only synthetic benchmark documents can be embedded")
        keys = [(d.partition, d.policy, d.version, d.digest, REVISION) for d in docs]
        missing = [(key, doc) for key, doc in zip(keys, docs, strict=True) if key not in self.cache]
        for offset in range(0, len(missing), 12):
            batch = missing[offset:offset + 12]
            vectors = self._encode(["passage: " + d.text for _, d in batch])
            self.cache.update((k, v) for (k, _), v in zip(batch, vectors, strict=True))
        values = self.np.stack([self.cache[key] for key in keys])
        scores = values @ self._encode(["query: " + query])[0]
        return self.np.argsort(-scores, kind="stable")[:20].tolist()
