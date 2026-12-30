"""The form of every answer. Gemini receives it as a JSON Schema, and what comes back is checked against it.

Limits on length and numbers are applied where an answer is saved, because Gemini ignores them in a schema.
"""
from typing import Any, Literal

from pydantic import BaseModel, Field

Basis = Literal["fact", "interpretation"]


class Event(BaseModel):
    date: str = Field(description="As precise as the sources allow, for example 29 May 1453, 1453, or 15th century")
    title: str
    description: str
    uncertain: bool = Field(description="True if the date or the event itself is disputed, approximate, or weakly supported")
    source_urls: list[str]


class ResearchClaim(BaseModel):
    text: str
    category: Literal["fact", "interpretation", "estimate", "opinion"]
    source_urls: list[str]
    supporting_source_urls: list[str]
    contradicting_source_urls: list[str]
    evidence: str = Field(description="The words of the source that bear on the claim, in one or two short sentences. Empty without a source")
    uncertainty: str = Field(description="Why the claim may be wrong or is disputed. Empty if there is no particular doubt")


class SourceNote(BaseModel):
    url: str
    title: str
    publisher: str = Field(description="Empty if the page does not say")
    published: str = Field(description="Date of publication, empty if the page does not say")
    summary: str = Field(description="What this page contributes to the topic, in your own words, at most 120 words")


class ResearchAnswer(BaseModel):
    overview: str
    perspectives: list[str]
    events: list[Event]
    claims: list[ResearchClaim]
    sources: list[SourceNote]


class Sections(BaseModel):
    hook: str
    introduction: str
    historical_background: str
    main_developments: str
    turning_points: str
    geopolitical_implications: str
    conclusion: str


class ScriptAnswer(BaseModel):
    sections: Sections


class SectionAnswer(BaseModel):
    content: str


class MapPlace(BaseModel):
    name: str
    latitude: float
    longitude: float
    note: str = Field(description="What the marker stands for in this scene")


class SceneAnswer(BaseModel):
    title: str
    script_section_key: str
    narration_text: str
    description: str
    duration_seconds: int
    visual_direction: str
    historical_events: list[str]
    geographic_references: list[str]
    claim_ids: list[int]
    source_ids: list[int]
    transition_suggestion: str
    map_places: list[MapPlace]
    map_route: bool = Field(description="True only if the places are the stops of one journey, in order")
    map_instructions: str
    camera: Literal["global_overview", "country_focus", "regional_focus", "city_focus", "migration_route", "trade_route", "movement_overview", "none"]


class StoryboardAnswer(BaseModel):
    scenes: list[SceneAnswer]


class ClaimCheckAnswer(BaseModel):
    suggested_status: Literal["supported", "partially_supported", "disputed", "contradicted", "insufficient_evidence"]
    confidence: float
    supporting_evidence: list[str]
    contradicting_evidence: list[str]


class Development(BaseModel):
    title: str
    period: str
    description: str
    basis: Basis
    claim_ids: list[int]


class Relationship(BaseModel):
    cause: str
    effect: str
    explanation: str
    basis: Basis
    claim_ids: list[int]


class AnalysisAnswer(BaseModel):
    title: str
    summary: str
    context: str
    developments: list[Development]
    relationships: list[Relationship]
    interpretations: list[str]
    open_questions: list[str]


class Finding(BaseModel):
    quote: str
    verdict: Literal["supported", "unsupported", "contradicted", "possibly_inaccurate"]
    explanation: str
    claim_ids: list[int]
    source_ids: list[int]


class VerificationAnswer(BaseModel):
    summary: str
    findings: list[Finding]


def schema(shape: type[BaseModel]) -> dict[str, Any]:
    """A plain JSON Schema: references written out, nothing optional, and no keywords that Gemini ignores."""
    full = shape.model_json_schema()
    definitions = full.pop("$defs", {})

    def clean(node: dict[str, Any]) -> dict[str, Any]:
        if "$ref" in node:
            node = {**definitions[node["$ref"].rsplit("/", 1)[-1]], **{key: value for key, value in node.items() if key != "$ref"}}
        result = {key: node[key] for key in ("type", "enum", "description") if key in node and not (key == "description" and node.get("type") == "object")}
        if "properties" in node:
            result["properties"] = {name: clean(value) for name, value in node["properties"].items()}
            result["required"] = list(node["properties"])
        if "items" in node:
            result["items"] = clean(node["items"])
        return result

    return clean(full)
