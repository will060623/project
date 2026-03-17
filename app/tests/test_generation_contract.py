from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from llm.generator import _compose_selection_seed, _format_generation_context  # noqa: E402
from routes.scenario import (  # noqa: E402
    GenerateRequest,
    _build_generation_metadata,
    _hydrate_generation_context_with_observed_environment,
)

from shared.generation_contract import (  # noqa: E402
    AslrLevel,
    AttackGoal,
    AttackGoalType,
    BinaryProtectionConfig,
    EnvironmentFact,
    EnvironmentProfile,
    FactConfidence,
    FactSource,
    OptimizationTarget,
    RelroLevel,
    StackCanaryLevel,
    ToggleState,
    WebSurfaceConfig,
)


def test_generate_request_defaults_to_privilege_escalation_context() -> None:
    req = GenerateRequest(attack_type="web foothold to root")

    context = req.to_generation_context()

    assert context.campaign_theme == "web foothold to root"
    assert context.attack_goal.primary_goal == AttackGoalType.PRIVILEGE_ESCALATION
    assert context.optimization_target == OptimizationTarget.BALANCED
    assert context.environment_profile is None


def test_generate_request_accepts_extended_generation_contract() -> None:
    req = GenerateRequest(
        attack_type="ignored legacy field",
        campaign_theme="public-facing web foothold to root shell",
        attack_goal=AttackGoal(
            primary_goal=AttackGoalType.PRIVILEGE_ESCALATION,
            sub_goals=["reconnaissance", "credential_access", "reconnaissance"],
        ),
        environment_profile=EnvironmentProfile.DOCKER_DEFENDED,
        environment_facts=[
            EnvironmentFact(
                key="cgi_enabled",
                value=False,
                source=FactSource.SETUP,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="sudo_nopasswd",
                value=["/usr/bin/find"],
                source=FactSource.SCAN,
            ),
        ],
        must_validate=["sudo -l output", "sudo -l output", "SUID binaries"],
        optimization_target=OptimizationTarget.SUCCESS_RATE,
    )

    context = req.to_generation_context()

    assert context.campaign_theme == "public-facing web foothold to root shell"
    assert context.attack_goal.sub_goals == ["reconnaissance", "credential_access"]
    assert context.environment_profile == EnvironmentProfile.DOCKER_DEFENDED
    assert context.must_validate == ["sudo -l output", "SUID binaries"]
    assert context.optimization_target == OptimizationTarget.SUCCESS_RATE


def test_generation_context_formatter_exposes_profile_facts_and_validation_targets() -> None:
    req = GenerateRequest(
        attack_type="web foothold",
        environment_profile=EnvironmentProfile.DOCKER_DEFENDED,
        environment_facts=[
            EnvironmentFact(
                key="cgi_enabled",
                value=False,
                source=FactSource.SETUP,
                confidence=FactConfidence.OBSERVED,
            )
        ],
        must_validate=["sudo -l output", "SUID binaries"],
    )

    block = _format_generation_context("Linux server", req.to_generation_context())

    assert "Primary Goal: privilege_escalation" in block
    assert "Environment Profile: docker_defended" in block
    assert "cgi_enabled = false" in block
    assert "Must Validate During Reconnaissance:" in block
    assert "- sudo -l output" in block


def test_selection_seed_includes_primary_and_sub_goals() -> None:
    req = GenerateRequest(
        attack_type="web foothold",
        campaign_theme="weak ssh foothold",
        attack_goal=AttackGoal(
            primary_goal=AttackGoalType.PRIVILEGE_ESCALATION,
            sub_goals=["credential_access", "lateral_movement"],
        ),
    )

    seed = _compose_selection_seed(req.attack_type, req.to_generation_context())

    assert "weak ssh foothold" in seed
    assert "privilege escalation" in seed
    assert "credential access" in seed
    assert "lateral movement" in seed


def test_build_generation_metadata_embeds_profile_and_facts() -> None:
    req = GenerateRequest(
        attack_type="web foothold",
        campaign_theme="privilege escalation from foothold",
        attack_goal=AttackGoal(
            primary_goal=AttackGoalType.PRIVILEGE_ESCALATION,
            sub_goals=["reconnaissance"],
            success_condition="uid=0",
        ),
        environment_profile=EnvironmentProfile.DOCKER_DEFENDED,
        environment_facts=[
            EnvironmentFact(
                key="cgi_enabled",
                value=False,
                source=FactSource.SETUP,
                confidence=FactConfidence.OBSERVED,
            )
        ],
        web_surface=WebSurfaceConfig(
            cgi_enabled=False,
            ssh_root_login=False,
            ssh_password_auth=True,
        ),
        binary_protections=BinaryProtectionConfig(
            nx=ToggleState.ON,
            stack_canary=StackCanaryLevel.STRONG,
            pie=ToggleState.ON,
            relro=RelroLevel.FULL,
        ),
        must_validate=["sudo -l output"],
        optimization_target=OptimizationTarget.SUCCESS_RATE,
    )

    metadata = _build_generation_metadata(
        generation_context=req.to_generation_context(),
        generation_profile="lab_safe",
        target_os="Ubuntu 22.04",
    )

    assert metadata["environment_profile"] == "docker_defended"
    assert metadata["attack_goal"]["primary_goal"] == "privilege_escalation"
    assert metadata["environment_facts"][0]["key"] == "cgi_enabled"
    assert metadata["web_surface"]["cgi_enabled"] is False
    assert metadata["binary_protections"]["stack_canary"] == "strong"
    assert metadata["must_validate"] == ["sudo -l output"]


@pytest.mark.asyncio
async def test_generation_context_is_hydrated_from_observed_environment(monkeypatch) -> None:
    req = GenerateRequest(
        attack_type="web foothold",
        environment_profile=EnvironmentProfile.DOCKER_DEFENDED,
        web_surface=WebSurfaceConfig(
            cgi_enabled=False,
            ssh_root_login=False,
            ssh_password_auth=True,
        ),
        binary_protections=BinaryProtectionConfig(
            nx=ToggleState.ON,
            stack_canary=StackCanaryLevel.STRONG,
            pie=ToggleState.ON,
            relro=RelroLevel.FULL,
        ),
    )

    calls: list[tuple[str, str, dict[str, object] | None]] = []

    def fake_request(method: str, path: str, *, json_body=None):
        calls.append((method, path, json_body))
        return {
            "profile": "docker_defended",
            "web_surface": {
                "cgi_enabled": False,
                "ssh_root_login": False,
                "ssh_password_auth": True,
            },
            "binary_protections": {
                "requested": {
                    "nx": "on",
                    "stack_canary": "strong",
                    "pie": "on",
                    "relro": "full",
                },
                "observed": {
                    "aslr": "full",
                    "nx": "on",
                    "stack_canary": "strong",
                    "pie": "on",
                    "relro": "full",
                },
            },
            "facts": [
                {
                    "key": "cgi_enabled",
                    "value": False,
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "relro",
                    "value": "full",
                    "source": "scan",
                    "confidence": "observed",
                },
            ],
        }

    monkeypatch.setattr("routes.scenario._request_execution_service_json", fake_request)

    hydrated = await _hydrate_generation_context_with_observed_environment(
        req.to_generation_context()
    )

    assert calls == [
        (
            "POST",
            "/api/environments/setup",
            {
                "profile": "docker_defended",
                "web_surface": {
                    "cgi_enabled": False,
                    "ssh_root_login": False,
                    "ssh_password_auth": True,
                },
                "binary_protections": {
                    "nx": "on",
                    "stack_canary": "strong",
                    "pie": "on",
                    "relro": "full",
                },
            },
        )
    ]
    assert [fact.key for fact in hydrated.environment_facts] == ["cgi_enabled", "relro"]
    assert hydrated.binary_protections.aslr == AslrLevel.FULL
    assert hydrated.binary_protections.relro == RelroLevel.FULL


@pytest.mark.asyncio
async def test_generation_context_requires_profile_when_toggles_are_requested() -> None:
    req = GenerateRequest(
        attack_type="web foothold",
        web_surface=WebSurfaceConfig(cgi_enabled=False),
    )

    with pytest.raises(HTTPException, match="environment_profile"):
        await _hydrate_generation_context_with_observed_environment(req.to_generation_context())
