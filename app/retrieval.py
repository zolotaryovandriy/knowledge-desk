"""Deterministic BM25 retrieval and overlapping word-window chunking."""

from collections import Counter
from math import log
import re

STOP_WORDS = set("""
a an and are as at be by can could did do does for from had has have how i
in is it me my of on or our should the their them these this to was we were
what when where which who will with would you your
""".split())


def tokenize(text: str) -> list[str]:
    """Unicode-aware tokenization, with a light plural normalization."""
    terms = re.findall(r"[^\W_]+", text.casefold())
    return [
        term[:-1] if len(term) > 4 and term.endswith("s") and not term.endswith("ss") else term
        for term in terms
        if term not in STOP_WORDS
    ]


def split_text(text: str, size: int = 100, overlap: int = 20) -> list[str]:
    """Split on word boundaries, preserving original text and overlap."""
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("Require 0 <= overlap < size")
    words = list(re.finditer(r"\S+", text))
    if not words:
        return []
    result = []
    for start in range(0, len(words), size - overlap):
        end = min(start + size, len(words))
        result.append(text[words[start].start():words[end - 1].end()])
        if end == len(words):
            break
    return result


def search(chunks: list[dict], question: str, limit: int = 4) -> list[dict]:
    """Rank matching chunks with BM25. Never return an unrelated zero-score chunk."""
    query = set(tokenize(question))
    if not query or not chunks:
        return []
    tokens = [tokenize(c["title"] + " " + c["text"]) for c in chunks]
    counts = [Counter(t) for t in tokens]
    mean_length = max(1, sum(map(len, tokens)) / len(tokens))
    doc_frequency = {t: sum(t in count for count in counts) for t in query}
    scored = []
    k1, b = 1.5, 0.75
    for chunk, count, words in zip(chunks, counts, tokens):
        score = 0.0
        for term in query:
            frequency = count[term]
            if not frequency:
                continue
            idf = log(1 + (len(chunks) - doc_frequency[term] + 0.5) /
                      (doc_frequency[term] + 0.5))
            score += idf * frequency * (k1 + 1) / (
                frequency + k1 * (1 - b + b * len(words) / mean_length))
        if score:
            scored.append({**chunk, "score": round(score, 5)})
    scored.sort(key=lambda c: (-c["score"], c["document_id"], c["position"]))
    return scored[:limit]
