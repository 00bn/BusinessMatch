"""Split long tender text into passages MiniLM can read in full.

all-MiniLM-L6-v2 reads at most 256 tokens per text and silently ignores the
rest, so a long description embedded whole loses its tail. Instead, text is cut
into chunks of whole sentences, each at most CHUNK_MAX_TOKENS tokens, and each
chunk is embedded separately. Consecutive chunks repeat their boundary
sentence(s) (up to CHUNK_OVERLAP_TOKENS) so context carries across the cut.

Chunks are linked back to their tender by `tender_passages.tender_id`; the
semantic ranker scores a tender by its best-matching chunk.
"""

from __future__ import annotations

import re
from typing import Callable

# Leaves room under MiniLM's 256 for its two special tokens and a margin.
CHUNK_MAX_TOKENS = 200
CHUNK_OVERLAP_TOKENS = 40

# A sentence ends at . ! or ? followed by whitespace and an uppercase letter,
# digit, quote or bracket (so "e.g. the" doesn't split); line breaks always end one.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


def _sentences(text: str) -> list[str]:
    sentences = []
    for line in text.splitlines():
        line = line.strip()
        if line:
            sentences.extend(s.strip() for s in _SENTENCE_BREAK.split(line) if s.strip())
    return sentences


def _split_long_sentence(sentence: str, count_tokens: Callable[[str], int], max_tokens: int) -> list[str]:
    """A single sentence over the limit is cut between words. MiniLM's WordPiece
    tokenizer splits on whitespace first, so per-word counts add up exactly."""
    pieces: list[str] = []
    words: list[str] = []
    used = 0
    for word in sentence.split():
        n = count_tokens(word)
        if words and used + n > max_tokens:
            pieces.append(" ".join(words))
            words, used = [], 0
        words.append(word)
        used += n
    if words:
        pieces.append(" ".join(words))
    return pieces


def chunk_text(
    text: str,
    count_tokens: Callable[[str], int],
    max_tokens: int = CHUNK_MAX_TOKENS,
    overlap_tokens: int = CHUNK_OVERLAP_TOKENS,
) -> list[str]:
    """Split `text` into chunks of at most `max_tokens` tokens. Text that
    already fits comes back unchanged as a single chunk."""
    text = text.strip()
    if not text:
        return []
    if count_tokens(text) <= max_tokens:
        return [text]

    units: list[tuple[str, int]] = []
    for sentence in _sentences(text):
        n = count_tokens(sentence)
        if n <= max_tokens:
            units.append((sentence, n))
        else:
            units.extend((p, count_tokens(p)) for p in _split_long_sentence(sentence, count_tokens, max_tokens))

    chunks: list[str] = []
    current: list[tuple[str, int]] = []
    used = 0
    for sentence, n in units:
        if current and used + n > max_tokens:
            chunks.append(" ".join(s for s, _ in current))
            # Carry the trailing sentence(s) into the next chunk as overlap, but
            # only if the next sentence still fits alongside them.
            carry: list[tuple[str, int]] = []
            carried = 0
            for s, m in reversed(current):
                if carried + m > overlap_tokens:
                    break
                carry.insert(0, (s, m))
                carried += m
            if carried + n > max_tokens:
                carry, carried = [], 0
            current, used = carry, carried
        current.append((sentence, n))
        used += n
    chunks.append(" ".join(s for s, _ in current))
    return chunks
