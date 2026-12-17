"""Output validation: the foundation model must return JSON that matches this schema exactly."""
import json
import re
from typing import List, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

TEAMS = ["NETWORK", "DATABASE", "APPLICATION", "SECURITY", "ACCESS", "INFRASTRUCTURE"]


class IncidentSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=20, max_length=600)
    impact: str = Field(min_length=5, max_length=300)
    priority: Literal["P1", "P2", "P3", "P4"]
    recommended_team: str
    next_steps: List[str] = Field(min_length=1, max_length=6)
    handover_note: str = Field(min_length=20, max_length=800)

    @field_validator("recommended_team")
    @classmethod
    def team_must_exist(cls, v):
        v = v.strip().upper()
        if v not in TEAMS:
            raise ValueError(f"unknown team '{v}'")
        return v

    @field_validator("next_steps")
    @classmethod
    def steps_reasonable(cls, steps):
        for s in steps:
            if not 3 <= len(s) <= 200:
                raise ValueError("each next step must be 3-200 characters")
        return steps


class OutputValidationError(Exception):
    pass


def extract_json(raw):
    """Accept a bare JSON object, optionally wrapped in ```json fences; nothing else."""
    raw = raw.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(\{.*\})\s*```", raw, flags=re.S)
    if fenced:
        raw = fenced.group(1)
    if not (raw.startswith("{") and raw.endswith("}")):
        raise OutputValidationError("model output is not a single JSON object")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise OutputValidationError(f"invalid JSON: {e.msg}") from e


def validate_output(raw):
    data = extract_json(raw)
    try:
        return IncidentSummary.model_validate(data)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
        raise OutputValidationError(f"schema violation: {problems}") from e
