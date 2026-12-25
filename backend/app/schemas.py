"""The structured outputs each agent must return.

Fields have no defaults on purpose: OpenAI's strict structured outputs require every field to be
present, so an agent cannot quietly leave one out.
"""

from typing import Literal

from pydantic import BaseModel, Field


class SubQuestion(BaseModel):
    question: str = Field(description="A specific question that a web search can answer")
    why: str = Field(description="What this adds to the report, in under 15 words")


class Plan(BaseModel):
    title: str = Field(description="Report title, under 12 words")
    questions: list[SubQuestion]
    sections: list[str] = Field(description="Two to five section headings for the report body")


class ExtractedFinding(BaseModel):
    claim: str = Field(description="One factual statement, in your own words")
    source: int = Field(description="The number of the source, as shown in square brackets")
    quote: str = Field(description="8 to 40 words copied exactly from that source, proving the claim")


class FindingSet(BaseModel):
    findings: list[ExtractedFinding]
    unanswered: str = Field(description="What the sources did not answer, or an empty string")


class AnalysedClaim(BaseModel):
    claim: str = Field(description="One checkable statement that a report could make")
    theme: str = Field(description="Two to four words naming the theme it belongs to")
    finding_ids: list[str] = Field(description="Ids of every finding that supports it, such as Q1.2")
    importance: Literal["high", "medium", "low"]


class Analysis(BaseModel):
    summary: str = Field(description="What the evidence says overall, in two or three sentences")
    claims: list[AnalysedClaim]
    conflicts: list[str] = Field(description="Points on which sources disagree")
    gaps: list[str] = Field(description="Important questions still unanswered, phrased as questions")


Verdict = Literal["supported", "partly", "unsupported", "contradicted"]


class ClaimCheck(BaseModel):
    claim_id: str
    verdict: Verdict
    reason: str = Field(description="One sentence on what the evidence does or does not show")
    corrected_claim: str = Field(
        description="If the verdict is partly, the claim reworded so the evidence fully supports it. "
        "Otherwise an empty string"
    )


class FactCheck(BaseModel):
    checks: list[ClaimCheck]


class ReviewIssue(BaseModel):
    severity: Literal["must_fix", "minor"]
    problem: str
    fix: str = Field(description="What the writer should do about it")


class Review(BaseModel):
    coverage: int = Field(description="1 to 5: does it answer the topic and the planned questions?")
    accuracy: int = Field(description="1 to 5: does it say only what the checked claims say?")
    clarity: int = Field(description="1 to 5: is it easy to read?")
    structure: int = Field(description="1 to 5: is it well organised?")
    issues: list[ReviewIssue]
    comment: str = Field(description="One or two sentences on the overall quality")
