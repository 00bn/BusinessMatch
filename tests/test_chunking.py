from matching.chunking import chunk_text


def words(text: str) -> int:
    # Stand-in tokenizer: one token per word. Additive like MiniLM's WordPiece.
    return len(text.split())


def _sentence(i: int, length: int = 10) -> str:
    return " ".join([f"S{i}"] + [f"w{i}x{j}" for j in range(length - 2)]) + " end."


def test_empty_text_has_no_chunks():
    assert chunk_text("", words) == []
    assert chunk_text("   \n ", words) == []


def test_text_within_limit_is_one_unchanged_chunk():
    text = "Provision of cloud hosting.\nIncludes 24/7 support."
    assert chunk_text(text, words, max_tokens=50) == [text]


def test_long_text_is_split_into_chunks_within_the_limit():
    text = " ".join(_sentence(i) for i in range(30))  # 300 tokens
    chunks = chunk_text(text, words, max_tokens=50, overlap_tokens=10)

    assert len(chunks) > 1
    assert all(words(c) <= 50 for c in chunks)


def test_every_sentence_is_kept_whole_in_some_chunk():
    sentences = [_sentence(i) for i in range(30)]
    chunks = chunk_text(" ".join(sentences), words, max_tokens=50, overlap_tokens=10)

    for sentence in sentences:
        assert any(sentence in chunk for chunk in chunks), sentence


def test_consecutive_chunks_overlap_by_their_boundary_sentence():
    # 10-token sentences and a 10-token overlap: each chunk after the first
    # starts by repeating the last sentence of the chunk before it.
    sentences = [_sentence(i) for i in range(30)]
    chunks = chunk_text(" ".join(sentences), words, max_tokens=50, overlap_tokens=10)

    for first, second in zip(chunks, chunks[1:]):
        last_of_first = next(s for s in sentences if first.endswith(s))
        assert second.startswith(last_of_first)


def test_overlap_is_dropped_rather_than_exceeding_the_limit():
    # s0 (8 tokens) fits the overlap, but s0 + s1 (8 + 45) would exceed 50,
    # so the second chunk is s1 alone.
    s0, s1, s2 = _sentence(0, 8), _sentence(1, 45), _sentence(2, 8)
    chunks = chunk_text(f"{s0} {s1} {s2}", words, max_tokens=50, overlap_tokens=10)

    assert chunks == [s0, s1, s2]


def test_single_sentence_over_the_limit_is_cut_between_words():
    long_sentence = " ".join(f"w{j}" for j in range(120)) + "."
    chunks = chunk_text(long_sentence, words, max_tokens=50, overlap_tokens=10)

    assert all(words(c) <= 50 for c in chunks)
    assert " ".join(chunks).split() == long_sentence.split()


def test_lines_are_sentence_boundaries():
    text = "\n".join(f"- item {i} of the scope of works" for i in range(20))
    chunks = chunk_text(text, words, max_tokens=30, overlap_tokens=0)

    assert all(words(c) <= 30 for c in chunks)
    assert all(c.startswith("- item") for c in chunks)


def test_abbreviation_followed_by_lowercase_does_not_split_a_sentence():
    sentence = "Services e.g. hosting and support for the council estate."
    text = " ".join([sentence] * 6)
    chunks = chunk_text(text, words, max_tokens=12, overlap_tokens=0)

    assert all(c == sentence for c in chunks)
