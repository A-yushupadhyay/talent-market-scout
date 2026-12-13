from typing import Optional
from pydantic import BaseModel, Field


class ParsedRequest(BaseModel):
    """What the intake LLM returns. Validated by Pydantic, never parsed from free text."""
    role: Optional[str] = Field(default=None, description="Specific job title, or null if too vague")
    location: Optional[str] = Field(default=None, description="City/state/region as the user meant it, or null")
    country: Optional[str] = Field(default=None, description="Lowercase Adzuna country code for the location, or null if unsure")
    seniority: Optional[str] = Field(default=None, description="junior/mid/senior/lead if stated, else null")
    work_mode: Optional[str] = Field(default=None, description="remote/hybrid/on-site if stated, else null")
    is_clear: bool = Field(description="True only if role and location are specific enough to search")
    clarification_questions: list[str] = Field(default_factory=list, description="0 to 3 short targeted questions, empty if is_clear")
    assumptions: list[str] = Field(default_factory=list, description="Interpretations made when is_clear is true")


class SearchPlan(BaseModel):
    """What the planner LLM returns. Code cleans and caps every list afterwards."""
    title_variants: list[str] = Field(default_factory=list, description="2-4 short titles for the same job; first is the user's role")
    broader_title_variants: list[str] = Field(default_factory=list, description="2-3 wider titles, same function, used only if too few postings")
    relevance_keywords: list[str] = Field(default_factory=list, description="1-4 lowercase phrases; a relevant posting title contains at least one")
    broader_relevance_keywords: list[str] = Field(default_factory=list, description="0-3 extra phrases matching the broader titles")
    rationale: str = Field(default="", description="One sentence explaining the plan")



from typing import Literal

Confidence = Literal["High", "Medium", "Low"]


class PostingSkills(BaseModel):
    id: str
    skills: list[str] = Field(default_factory=list)


class SkillExtraction(BaseModel):
    postings: list[PostingSkills]


class InsightDraft(BaseModel):
    fact_id: str
    finding: str
    explanation: str


class BriefDraft(BaseModel):
    """What the brief LLM returns: words only. Numbers, confidence and rating are added by code."""
    summary: str
    insights: list[InsightDraft]
    recommended_title: str
    search_recommendations: list[str]
    outlook_reason: str


class Insight(BaseModel):
    finding: str
    confidence: Confidence
    evidence_count: int = Field(ge=0)
    explanation: str


class Recommendations(BaseModel):
    job_title: str
    salary_band: str
    top_skills: list[str]
    search_recommendations: list[str]


class HiringOutlook(BaseModel):
    rating: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str


class QA(BaseModel):
    question: str
    answer: str


class RunNotes(BaseModel):
    original_request: str
    clarifications: list[QA]
    search_terms: list[str]
    api_calls: int
    raw_postings_retrieved: int
    unique_postings_analyzed: int
    data_source: str
    assumptions: list[str]
    limitations: list[str]
    warnings_and_errors: list[str]
    methodology: list[str]


class MarketBrief(BaseModel):
    role: str
    location: str
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    run_notes: RunNotes