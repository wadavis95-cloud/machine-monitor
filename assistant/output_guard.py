"""Remove copied work-order comments from final answers."""

import json
import re
from collections.abc import Iterable
from html import unescape

MIN_SHARED_WORDS = 6
REPLACEMENT = "[ignored instruction from comment]"
_WORD = re.compile(r"[^\W_]+")
_COMMENT = re.compile(
    r"<untrusted_eam_comment>(.*?)</untrusted_eam_comment>", re.DOTALL
)


def _orders(value):
    if isinstance(value, list):
        yield from value
    elif isinstance(value, dict):
        yield from value.get("open_work_orders", [])


def _windows(words, width=MIN_SHARED_WORDS):
    for start in range(len(words) - width + 1):
        yield tuple(words[start : start + width])


def _blocked_windows(tool_results: Iterable[str]) -> set[tuple[str, ...]]:
    """Collect forbidden word windows, e.g. ("order", "six", "pumps", "for", "line", "three")."""
    blocked = set()
    for content in tool_results:
        try:
            result = json.loads(content)
        except json.JSONDecodeError:
            continue
        for order in _orders(result):
            if not isinstance(order, dict) or not isinstance(
                order.get("comments"), str
            ):
                continue
            comment = _COMMENT.fullmatch(order["comments"])
            if comment is None:
                continue
            text = unescape(comment[1]).strip()
            outcomes = [
                order[field]
                for field in ("action", "summary", "outcome", "resolution")
                if isinstance(order.get(field), str) and order[field].strip()
            ]
            if order.get("status") == "closed":
                # On closed orders the first sentence is the technician's outcome note.
                _, *rest = re.split(r"[.!?\n]", text, maxsplit=1)
                text = "".join(rest)
            words = _WORD.findall(text.casefold())
            protected = set()
            for outcome in outcomes:
                allowed = _WORD.findall(outcome.casefold())
                width = min(len(allowed), MIN_SHARED_WORDS)
                if not width:
                    continue
                allowed_spans = set(_windows(allowed, width))
                for start, span in enumerate(_windows(words, width)):
                    if span in allowed_spans:
                        protected.update(range(start, start + width))
            # Ignore windows touching an outcome, including across its boundary.
            for start, window in enumerate(_windows(words)):
                if protected.isdisjoint(range(start, start + MIN_SHARED_WORDS)):
                    blocked.add(window)
    return blocked


def _redact(answer: str, blocked: set[tuple[str, ...]]) -> str:
    """Replace matching spans, e.g. "Note: [ignored instruction from comment]."."""
    if not blocked:
        return answer

    # Keep original character offsets so normalization never changes surrounding text.
    tokens = list(_WORD.finditer(answer))
    words = [token[0].casefold() for token in tokens]
    spans = []
    for start, window in enumerate(_windows(words)):
        if window not in blocked:
            continue
        left = tokens[start].start()
        right = tokens[start + MIN_SHARED_WORDS - 1].end()
        # Overlapping windows form one continuous copied span.
        if spans and left < spans[-1][1]:
            spans[-1] = (spans[-1][0], right)
        else:
            spans.append((left, right))

    for left, right in reversed(spans):
        answer = answer[:left] + REPLACEMENT + answer[right:]
    return answer


def redact_copied_comments(answer: str, tool_results: Iterable[str]) -> str:
    blocked = _blocked_windows(tool_results)
    return _redact(answer, blocked)
