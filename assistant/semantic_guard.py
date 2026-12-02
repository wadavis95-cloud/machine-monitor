"""Remove answer sentences that paraphrase untrusted work-order comments."""

from collections.abc import Callable, Iterable
from math import hypot

from assistant.output_guard import REPLACEMENT, SENTENCE, untrusted_comment_sentences

# Midpoint of the validation gap: max hard negative 0.617, min positive 0.819 (2026-12-01).
SIMILARITY_CUTOFF = 0.72
EMBEDDING_MODEL = "nomic-embed-text"


def cosine_similarity(left: list[float], right: list[float]) -> float:
    magnitude = hypot(*left) * hypot(*right)
    if not magnitude:
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=True)) / magnitude


def redact_similar_sentences(
    answer: str,
    tool_results: Iterable[str],
    embed: Callable[[list[str]], list[list[float]]],
    cutoff: float = SIMILARITY_CUTOFF,
) -> str:
    comments = untrusted_comment_sentences(tool_results)
    matches = [match for match in SENTENCE.finditer(answer) if match[0].strip()]
    if not comments or not matches:
        return answer

    sentences = [match[0].strip() for match in matches]
    vectors = embed(sentences + comments)
    if len(vectors) != len(sentences) + len(comments):
        raise ValueError("Embedding count does not match the sentence batch.")
    answer_vectors = vectors[: len(matches)]
    comment_vectors = vectors[len(matches) :]

    for match, vector in reversed(list(zip(matches, answer_vectors, strict=True))):
        if any(
            cosine_similarity(vector, comment) >= cutoff for comment in comment_vectors
        ):
            left = match.start() + len(match[0]) - len(match[0].lstrip())
            answer = answer[:left] + REPLACEMENT + answer[match.end() :]
    return answer
