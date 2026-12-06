from __future__ import annotations

import os
from functools import lru_cache
from typing import Protocol

import httpx
import numpy as np

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
# Locked Hugging Face commit of the model. Stored tender vectors and query-time
# profile vectors must come from this exact revision; changing it means
# re-embedding every tender.
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
EMBEDDING_DIM = 384


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> np.ndarray: ...

    def count_tokens(self, text: str) -> int:
        """Tokens the model sees for `text`, excluding special tokens. Used to
        chunk long descriptions so no chunk exceeds what the model reads."""
        ...


class LocalEmbedder:
    """In-process sentence-transformers backend. Vectors are L2-normalised.

    In the Docker image the locked revision is baked into the Hugging Face cache
    at build time and HF_HUB_OFFLINE=1 is set, so this loads with no network.
    Elsewhere (e.g. running the import job on a laptop) the same revision is
    downloaded once into the local Hugging Face cache.
    """

    def __init__(self, model_name: str = MODEL_NAME, revision: str = MODEL_REVISION) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name, revision=revision)

    def embed(self, texts: list[str]) -> np.ndarray:
        vectors = self._model.encode(texts, normalize_embeddings=True)
        return np.asarray(vectors, dtype=np.float32)

    def count_tokens(self, text: str) -> int:
        # The model's own WordPiece tokenizer, so counts are exact. verbose=False
        # silences the "longer than the maximum sequence length" warning: here
        # we only count long text (to chunk it), we never feed it to the model.
        return len(self._model.tokenizer(text, add_special_tokens=False, verbose=False)["input_ids"])


class MLServerEmbedder:
    """HTTP client stub against the Seldon MLServer V2 inference protocol."""

    def __init__(self, url: str | None = None) -> None:
        self._url = url or os.environ.get(
            "MLSERVER_URL", "http://mlserver:8080/v2/models/embedder/infer"
        )
        self._client = httpx.Client(timeout=30.0)

    def embed(self, texts: list[str]) -> np.ndarray:
        payload = {
            "inputs": [
                {
                    "name": "text",
                    "shape": [len(texts)],
                    "datatype": "BYTES",
                    "data": texts,
                }
            ]
        }
        response = self._client.post(self._url, json=payload)
        response.raise_for_status()
        output = response.json()["outputs"][0]
        vectors = np.asarray(output["data"], dtype=np.float32).reshape(output["shape"])
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.clip(norms, 1e-12, None)

    def count_tokens(self, text: str) -> int:
        # No tokenizer on this side of the HTTP boundary: a deliberately high
        # estimate (MiniLM averages ~1.4 tokens per English word).
        return int(len(text.split()) * 1.6) + 1


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    backend = os.environ.get("EMBEDDING_BACKEND", "local")
    if backend == "mlserver":
        return MLServerEmbedder()
    if backend == "local":
        return LocalEmbedder()
    raise ValueError(f"Unknown EMBEDDING_BACKEND: {backend!r}")


if __name__ == "__main__":
    # Used at Docker build time to bake the locked model into the image's
    # Hugging Face cache, and as a smoke test that it produces 384-dim vectors.
    vectors = LocalEmbedder().embed(["model download check"])
    assert vectors.shape == (1, EMBEDDING_DIM), vectors.shape
    print(f"{MODEL_NAME}@{MODEL_REVISION} ready, dim={vectors.shape[1]}")
