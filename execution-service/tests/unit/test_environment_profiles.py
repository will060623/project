"""Environment profile loader tests."""

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))


def test_load_docker_defended_profile() -> None:
    from common.environment_profiles import load_environment_profile

    profile = load_environment_profile("docker_defended")

    assert profile["id"] == "docker_defended"
    assert profile["runtime"] == "docker"
    assert profile["toggles"]["cgi_enabled"] is False
    assert profile["restricted_paths"] == ["/home/victim/confidential/**"]


def test_environment_facts_from_profile_include_expected_fact_shape() -> None:
    from common.environment_profiles import environment_facts_from_profile

    facts = environment_facts_from_profile("docker_vulnerable")
    by_key = {fact["key"]: fact for fact in facts}

    assert by_key["environment_profile"]["value"] == "docker_vulnerable"
    assert by_key["cgi_enabled"]["value"] is True
    assert by_key["ssh_password_auth"]["value"] is True
    assert by_key["sudo_nopasswd_commands"]["value"] == []


def test_normalize_environment_profile_rejects_cross_runtime_values() -> None:
    from common.environment_profiles import EnvironmentProfileError, normalize_environment_profile

    with pytest.raises(EnvironmentProfileError, match="지원하지 않는 docker profile"):
        normalize_environment_profile("vm_defended", runtime="docker")
