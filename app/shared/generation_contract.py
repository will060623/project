"""App-local copy of the shared generation contract."""

from __future__ import annotations

import enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class AttackGoalType(str, enum.Enum):
    PRIVILEGE_ESCALATION = "privilege_escalation"


class OptimizationTarget(str, enum.Enum):
    BALANCED = "balanced"
    SUCCESS_RATE = "success_rate"
    STEALTH = "stealth"
    SPEED = "speed"


class EnvironmentProfile(str, enum.Enum):
    DOCKER_VULNERABLE = "docker_vulnerable"
    DOCKER_DEFENDED = "docker_defended"
    VM_VULNERABLE = "vm_vulnerable"
    VM_DEFENDED = "vm_defended"


class FactSource(str, enum.Enum):
    SYSTEM = "system"
    SETUP = "setup"
    SCAN = "scan"
    USER = "user"


class FactConfidence(str, enum.Enum):
    OBSERVED = "observed"
    DECLARED = "declared"
    ASSUMED = "assumed"


class EnvironmentFact(BaseModel):
    key: str = Field(..., min_length=1, max_length=120)
    value: Any
    source: FactSource = Field(default=FactSource.SYSTEM)
    confidence: FactConfidence = Field(default=FactConfidence.DECLARED)
    rationale: str | None = Field(default=None, max_length=500)


class AttackGoal(BaseModel):
    primary_goal: AttackGoalType = Field(default=AttackGoalType.PRIVILEGE_ESCALATION)
    sub_goals: list[str] = Field(default_factory=list)
    success_condition: str = Field(
        default="Obtain elevated privileges on the target and explicitly verify the result.",
        max_length=500,
    )

    @model_validator(mode="after")
    def _normalize(self) -> AttackGoal:
        cleaned: list[str] = []
        seen: set[str] = set()
        for goal in self.sub_goals:
            normalized = str(goal).strip().lower().replace(" ", "_")
            if normalized and normalized not in seen:
                seen.add(normalized)
                cleaned.append(normalized)
        self.sub_goals = cleaned
        return self


class GenerationContext(BaseModel):
    campaign_theme: str = Field(..., min_length=1, max_length=300)
    attack_goal: AttackGoal = Field(default_factory=AttackGoal)
    environment_profile: EnvironmentProfile | None = Field(default=None)
    environment_facts: list[EnvironmentFact] = Field(default_factory=list)
    must_validate: list[str] = Field(default_factory=list)
    optimization_target: OptimizationTarget = Field(default=OptimizationTarget.BALANCED)

    @model_validator(mode="after")
    def _normalize(self) -> GenerationContext:
        self.campaign_theme = self.campaign_theme.strip()
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in self.must_validate:
            normalized = str(item).strip()
            lowered = normalized.lower()
            if normalized and lowered not in seen:
                seen.add(lowered)
                cleaned.append(normalized)
        self.must_validate = cleaned
        return self


def coerce_campaign_theme(attack_type: str, campaign_theme: str | None = None) -> str:
    explicit = str(campaign_theme or "").strip()
    if explicit:
        return explicit
    legacy = str(attack_type or "").strip()
    if legacy:
        return legacy
    return "privilege escalation campaign"
