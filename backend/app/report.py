"""Citations, handled in code rather than left to the writer.

The writer cites checked claims, as in [C4]. That gives an exact link from a sentence to a claim, its
verdict and the quotes behind it. Code then audits those citations and turns them into numbered notes,
so a report can never cite a source that no agent retrieved.
"""

import re
from typing import Any

Claim = dict[str, Any]

_REF = re.compile(r"\[\s*(C\d+(?:\s*[,;]\s*C\d+)*)\s*\]")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# These sections describe what is missing or disputed, so they need no citations.
_OPEN_SECTIONS = ("could not establish", "disagree")


def usable(claims: list[Claim]) -> list[Claim]:
    return [c for c in claims if c["verdict"] in ("supported", "partly")]


def _ids(match: re.Match[str]) -> list[str]:
    return re.findall(r"C\d+", match.group(1))


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER.findall(text)}


def _blocks(markdown: str) -> list[str]:
    """Splits into paragraphs and single list items."""
    blocks: list[str] = []
    for block in re.split(r"\n\s*\n", markdown.strip()):
        blocks += re.split(r"\n(?=\s*(?:[-*+]|\d+\.)\s)", block)
    return [b.strip() for b in blocks if b.strip()]


def audit(draft: str, claims: list[Claim], topic: str) -> dict[str, list[str]]:
    """Checks that need no model: made-up citations, uncited statements and unexplained numbers."""
    by_id = {c["id"]: c for c in usable(claims)}
    found: dict[str, list[str]] = {"unknown_citations": [], "uncited": [], "unexplained_numbers": []}
    section = ""
    cited_anywhere: set[str] = set()
    for block in _blocks(draft):
        if block.startswith("#"):
            section = block.lower()
            continue
        ids = [i for m in _REF.finditer(block) for i in _ids(m)]
        cited_anywhere.update(ids)
        found["unknown_citations"] += [i for i in ids if i not in by_id]
        if any(name in section for name in _OPEN_SECTIONS):
            continue
        text = re.sub(r"^\s*\d+\.\s", "", _REF.sub("", block))
        if not ids:
            if len(text.split()) > 14 and not text.startswith("|"):
                found["uncited"].append(text[:140])
            continue
        evidence = topic + " ".join(
            c["text"] + " " + " ".join(e["quote"] for e in c["evidence"])
            for c in (by_id[i] for i in ids if i in by_id)
        )
        for number in sorted(_numbers(text) - _numbers(evidence)):
            if len(number) > 1:  # single digits are mostly counts, such as "3 themes"
                found["unexplained_numbers"].append(f"{number} in “{text[:100]}”")
    found["missing_key_claims"] = [
        f"{c['id']}: {c['text']}"
        for c in by_id.values()
        if c["importance"] == "high" and c["id"] not in cited_anywhere
    ]
    return found


def finalise(draft: str, claims: list[Claim]) -> tuple[str, list[dict[str, Any]]]:
    """Swaps claim ids for note numbers in reading order, and builds the notes."""
    by_id = {c["id"]: c for c in usable(claims)}
    order: dict[str, int] = {}

    def number(match: re.Match[str]) -> str:
        links = []
        for claim_id in _ids(match):
            if claim_id in by_id:
                n = order.setdefault(claim_id, len(order) + 1)
                links.append(f"[{n}](#note-{n})")
        return "".join(links)

    body = re.sub(rf"[ \t]*{_REF.pattern}", number, draft).strip()  # numbers sit close to the text
    notes = [
        {
            "n": n,
            "claim": by_id[claim_id]["text"],
            "confidence": by_id[claim_id]["confidence"],
            "evidence": by_id[claim_id]["evidence"],
        }
        for claim_id, n in order.items()
    ]
    return body, notes


def section(markdown: str, heading: str) -> str:
    """Returns the text under a second-level heading, without citations."""
    match = re.search(rf"^##\s+{re.escape(heading)}\s*\n(.*?)(?=^##\s|\Z)", markdown, re.S | re.M | re.I)
    return re.sub(r"\s+", " ", _REF.sub("", match.group(1))).strip() if match else ""


def to_markdown(run: dict[str, Any]) -> str:
    """The downloadable report: title, body and numbered notes with their sources."""
    lines = [f"# {run['title'] or run['topic']}", ""]
    if run["demo"]:
        lines += ["> Sample report made in demo mode from built-in sources.", ""]
    lines += [re.sub(r"\[(\d+)\]\(#note-\d+\)", r"[\1]", run["report"] or ""), "", "## Notes", ""]
    for note in run["notes"] or []:
        sources = "; ".join(f"[{e['title']}]({e['url']})" for e in note["evidence"])
        lines.append(f"{note['n']}. {sources}")
    lines += ["", f"Researched on {run['created_at']:%d %B %Y}. Topic: {run['topic']}", ""]
    return "\n".join(lines)
