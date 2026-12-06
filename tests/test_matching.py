import numpy as np
import pytest

from matching.embeddings import MLServerEmbedder, get_embedder


class _FakeSentenceTransformer:
    instances: list["_FakeSentenceTransformer"] = []

    def __init__(self, model_name: str, revision: str | None = None) -> None:
        self.model_name = model_name
        self.revision = revision
        _FakeSentenceTransformer.instances.append(self)

    def encode(self, texts: list[str], normalize_embeddings: bool) -> np.ndarray:
        rng = np.random.default_rng(0)
        vectors = rng.random((len(texts), 384)).astype(np.float32)
        if normalize_embeddings:
            vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors


def test_local_embedder_returns_normalised_vectors(monkeypatch):
    import sentence_transformers

    monkeypatch.setattr(sentence_transformers, "SentenceTransformer", _FakeSentenceTransformer)

    from matching.embeddings import LocalEmbedder

    embedder = LocalEmbedder()
    vectors = embedder.embed(["software development consultancy", "road maintenance"])

    assert vectors.shape == (2, 384)
    norms = np.linalg.norm(vectors, axis=1)
    np.testing.assert_allclose(norms, 1.0, atol=1e-5)


def test_local_embedder_loads_the_locked_model_revision(monkeypatch):
    import sentence_transformers

    from matching.embeddings import MODEL_NAME, MODEL_REVISION, LocalEmbedder

    monkeypatch.setattr(sentence_transformers, "SentenceTransformer", _FakeSentenceTransformer)
    _FakeSentenceTransformer.instances.clear()

    LocalEmbedder()

    [model] = _FakeSentenceTransformer.instances
    assert model.model_name == MODEL_NAME
    assert model.revision == MODEL_REVISION
    # A full 40-char commit hash, not a branch name like "main" that can move.
    assert len(MODEL_REVISION) == 40 and all(c in "0123456789abcdef" for c in MODEL_REVISION)


def test_mlserver_embedder_posts_v2_payload_and_normalises(monkeypatch):
    captured = {}

    class _FakeResponse:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {
                "outputs": [
                    {
                        "data": [1.0, 0.0, 3.0, 4.0],
                        "shape": [2, 2],
                    }
                ]
            }

    class _FakeClient:
        def __init__(self, timeout: float) -> None:
            pass

        def post(self, url: str, json: dict) -> _FakeResponse:
            captured["url"] = url
            captured["json"] = json
            return _FakeResponse()

    monkeypatch.setattr("matching.embeddings.httpx.Client", _FakeClient)

    embedder = MLServerEmbedder(url="http://mlserver:8080/v2/models/embedder/infer")
    vectors = embedder.embed(["alpha", "beta"])

    assert captured["url"] == "http://mlserver:8080/v2/models/embedder/infer"
    assert captured["json"]["inputs"][0]["data"] == ["alpha", "beta"]
    assert vectors.shape == (2, 2)
    norms = np.linalg.norm(vectors, axis=1)
    np.testing.assert_allclose(norms, 1.0, atol=1e-5)


def test_get_embedder_rejects_unknown_backend(monkeypatch):
    get_embedder.cache_clear()
    monkeypatch.setenv("EMBEDDING_BACKEND", "nonsense")
    with pytest.raises(ValueError):
        get_embedder()
    get_embedder.cache_clear()


def test_local_embedder_counts_tokens_with_the_models_own_tokenizer(monkeypatch):
    import sentence_transformers

    from matching.embeddings import LocalEmbedder

    class _FakeTokenizer:
        def __call__(self, text, add_special_tokens, verbose):
            assert add_special_tokens is False
            return {"input_ids": [101] * 7}

    class _ModelWithTokenizer(_FakeSentenceTransformer):
        tokenizer = _FakeTokenizer()

    monkeypatch.setattr(sentence_transformers, "SentenceTransformer", _ModelWithTokenizer)

    assert LocalEmbedder().count_tokens("any text") == 7
