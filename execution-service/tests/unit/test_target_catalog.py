"""Target catalog validation tests."""

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from shared.generation_contract import (  # noqa: E402
    BinaryProtectionConfig,
    ToggleState,
    WebSurfaceConfig,
)


def test_load_juice_shop_target_spec() -> None:
    from common.target_catalog import load_target_spec

    spec = load_target_spec("juice_shop_admin")

    assert spec["source_ref"] == "bkimminich/juice-shop"
    assert spec["version"] == "v19.2.1"
    assert spec["target_type"] == "web_privilege_escalation"


def test_validate_target_request_rejects_unsupported_juice_overrides() -> None:
    from common.target_catalog import load_target_spec, validate_target_request

    spec = load_target_spec("juice_shop_admin")

    with pytest.raises(Exception, match="web_surface override"):
        validate_target_request(
            spec,
            web_surface=WebSurfaceConfig(cgi_enabled=True),
            binary_protections=BinaryProtectionConfig(),
        )

    with pytest.raises(Exception, match="binary protection override"):
        validate_target_request(
            spec,
            web_surface=WebSurfaceConfig(),
            binary_protections=BinaryProtectionConfig(nx=ToggleState.ON),
        )


def test_target_facts_from_spec_exposes_base_url() -> None:
    from common.target_catalog import target_facts_from_spec

    facts = target_facts_from_spec("juice_shop_admin")
    by_key = {fact["key"]: fact["value"] for fact in facts}

    assert by_key["target_id"] == "juice_shop_admin"
    assert by_key["target_base_url"] == "http://sim-juice-shop:3000"
    assert by_key["juice_shop_admin_verify_api_path"] == "/rest/user/authentication-details/"
    assert by_key["juice_shop_admin_ui_title"] == "Administration"
