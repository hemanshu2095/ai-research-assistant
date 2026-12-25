"""Small text helpers used to pick relevant passages and to check quotes."""

import re
from urllib.parse import urlsplit

_STOPWORDS = frozenset(
    "a an and are as at be been but by can did do does for from had has have how in into is it its "
    "of on or our than that the their them then there these they this to was were what when where "
    "which who why will with would you your".split()
)


def keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2 and w not in _STOPWORDS}


def count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def domain(url: str) -> str:
    host = urlsplit(url).hostname or url
    return host.removeprefix("www.")


def plain(text: str) -> str:
    """Drops the markdown that page extractors add, so quotes can be matched against real words."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[*_`#>|]+", " ", text)


def best_passages(text: str, query: str, limit: int) -> str:
    """Returns the paragraphs that share most words with the query, kept in reading order."""
    text = text.strip()
    if len(text) <= limit:
        return text
    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        # Very long blocks are cut up so that one of them cannot fill the whole budget.
        paragraphs += [block[i : i + 1200] for i in range(0, len(block), 1200)]
    wanted = keywords(query)
    ranked = sorted(range(len(paragraphs)), key=lambda i: (-len(wanted & keywords(paragraphs[i])), i))
    chosen, used = [], 0
    for i in ranked:
        if used + len(paragraphs[i]) > limit:
            continue
        chosen.append(i)
        used += len(paragraphs[i]) + 2
    return "\n\n".join(paragraphs[i] for i in sorted(chosen))


def find_quote(text: str, quote: str) -> tuple[int, int] | None:
    """Finds a quote in text that has been through `plain`, ignoring case, spacing and punctuation.

    A quote with an ellipsis matches only if every part appears, in order.
    """
    first = last = None
    position = 0
    for part in re.split(r"\.\.\.|…", plain(quote)):
        words = re.findall(r"\w+", part)
        if not words:
            continue
        if len("".join(words)) < 12:
            return None  # too short to prove anything
        pattern = r"(?<!\w)" + r"\W+".join(map(re.escape, words)) + r"(?!\w)"
        match = re.compile(pattern, re.IGNORECASE).search(text, position)
        if not match:
            return None
        first = match.start() if first is None else first
        last = position = match.end()
    return None if first is None else (first, last)


def in_context(text: str, quote: str, width: int = 350) -> str | None:
    """Returns the quote with the text around it, or None if the source does not contain it."""
    text = plain(text)
    span = find_quote(text, quote)
    if span is None:
        return None
    start, end = max(0, span[0] - width), min(len(text), span[1] + width)
    return re.sub(r"\s+", " ", text[start:end]).strip()
