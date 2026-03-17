"""Shared generation-time contracts for Core/LLM/DSL integration."""

from __future__ import annotations

import enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class AttackGoalType(str, enum.Enum):
    """Top-level attack goals supported by the simulator."""

    PRIVILEGE_ESCALATION = "privilege_escalation"


class OptimizationTarget(str, enum.Enum):
    """Primary optimization direction for generation."""

    BALANCED = "balanced"
    SUCCESS_RATE = "success_rate"
    STEALTH = "stealth"
    SPEED = "speed"


class EnvironmentProfile(str, enum.Enum):
    """Runtime x security posture combinations."""

    DOCKER_VULNERABLE = "docker_vulnerable"
    DOCKER_DEFENDED = "docker_defended"
    VM_VULNERABLE = "vm_vulnerable"
    VM_DEFENDED = "vm_defended"


class FactSource(str, enum.Enum):
    """Where an environment fact came from."""

    SYSTEM = "system"
    SETUP = "setup"
    SCAN = "scan"
    USER = "user"


class FactConfidence(str, enum.Enum):
    """How trustworthy the fact is."""

    OBSERVED = "observed"
    DECLARED = "declared"
    ASSUMED = "assumed"


class EnvironmentFact(BaseModel):
    """Structured fact about the current target environment."""

    key: str = Field(..., min_length=1, max_length=120)
    value: Any
    source: FactSource = Field(default=FactSource.SYSTEM)
    confidence: FactConfidence = Field(default=FactConfidence.DECLARED)
    rationale: str | None = Field(default=None, max_length=500)


class AttackGoal(BaseModel):
    """Normalized attack goal used by the planner/generator."""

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
    """Extended generation context shared between Core and App."""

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
    """Prefer the explicit campaign theme while keeping legacy attack_type compatibility."""

    explicit = str(campaign_theme or "").strip()
    if explicit:
        return explicit
    legacy = str(attack_type or "").strip()
    if legacy:
        return legacy
    return "privilege escalation campaign"
