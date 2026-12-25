from app import report
from app.textutil import best_passages, find_quote, in_context, plain


def test_quote_matches_despite_case_spacing_punctuation_and_markdown():
    page = "The **model** picks a [tool](https://example.com), the program\n runs it — and returns."
    assert in_context(page, "the model picks a tool, the program runs it and returns")


def test_changed_number_or_word_is_not_a_match():
    page = "Accuracy rose to 91% on the benchmark last year."
    assert find_quote(page, "Accuracy rose to 91% on the benchmark")
    assert not find_quote(page, "Accuracy rose to 97% on the benchmark")
    assert not find_quote(page, "Accuracy fell to 91% on the benchmark")
    assert not find_quote(page, "Accuracy rose to 91% on the bench")


def test_short_quotes_prove_nothing():
    assert not find_quote("It rose to 91% in May.", "91%")


def test_quote_with_ellipsis_needs_every_part_in_order():
    page = plain("First comes planning of the task. Then the agent acts. Finally it reviews the result.")
    assert find_quote(page, "First comes planning ... it reviews the result")
    assert not find_quote(page, "it reviews the result ... First comes planning")


def test_quotes_work_in_hindi():
    page = "कृत्रिम बुद्धिमत्ता का उपयोग तेज़ी से बढ़ रहा है और नए उपकरण आ रहे हैं।"
    assert find_quote(page, "का उपयोग तेज़ी से बढ़ रहा है")


def test_best_passages_keeps_relevant_text_in_order():
    text = "\n\n".join(
        ["filler words here " * 20, "solar panels cost less", "more filler " * 30, "solar output rose"]
    )
    assert best_passages(text, "solar panels output", 60) == "solar panels cost less\n\nsolar output rose"


def claim(claim_id: str, text: str, **extra) -> dict:
    evidence = [{"quote": text, "title": "T", "url": "https://example.com", "site": "example.com"}]
    return {
        "id": claim_id, "text": text, "verdict": "supported", "importance": "medium",
        "confidence": "medium", "evidence": evidence, **extra,
    }  # fmt: skip


def test_audit_finds_each_kind_of_problem():
    claims = [
        claim("C1", "Sales rose 12% in 2024"),
        claim("C2", "The market is large", importance="high"),
        claim("C3", "A rejected claim", verdict="unsupported"),
    ]
    draft = (
        "## Summary\n\nSales rose 12% in 2024 [C1].\n\nSales rose 15% [C1].\n\nAlso this [C3] and that [C9].\n\n"
        "This paragraph makes a long statement about the market but it never says where any of that came from."
    )
    found = report.audit(draft, claims, "Sales")
    assert found["unknown_citations"] == ["C3", "C9"]
    assert len(found["unexplained_numbers"]) == 1 and found["unexplained_numbers"][0].startswith("15")
    assert len(found["uncited"]) == 1
    assert found["missing_key_claims"] == ["C2: The market is large"]


def test_audit_accepts_a_clean_draft_and_open_questions():
    claims = [claim("C1", "Sales rose 1,200 units")]
    draft = (
        "## Summary\n\nSales rose 1200 units [C1].\n\n## What this report could not establish\n\n"
        "- How sales will change over the next ten years in markets that this research did not look at"
    )
    assert not any(report.audit(draft, claims, "Sales").values())


def test_finalise_numbers_notes_in_reading_order_and_drops_fake_citations():
    claims = [claim("C1", "One"), claim("C2", "Two"), claim("C3", "Bad", verdict="contradicted")]
    body, notes = report.finalise("B [C2]. A [C1, C2]. Fake [C7]. Rejected [C3].", claims)
    assert body == "B[1](#note-1). A[2](#note-2)[1](#note-1). Fake. Rejected."
    assert [(n["n"], n["claim"]) for n in notes] == [(1, "Two"), (2, "One")]
