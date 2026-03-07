from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_DASHBOARD_ROOT = Path(__file__).resolve().parents[1]
_DASHBOARD_APP = _DASHBOARD_ROOT / "app.py"

if str(_DASHBOARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD_ROOT))

_spec = importlib.util.spec_from_file_location("dashboard_local_app", _DASHBOARD_APP)
if _spec is None or _spec.loader is None:  # pragma: no cover - test boot guard
    raise RuntimeError(f"cannot load dashboard app module from {_DASHBOARD_APP}")
dashboard_app = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dashboard_app)

if "boom_for_test" not in dashboard_app.app.view_functions:

    @dashboard_app.app.get("/_boom-for-test")
    def boom_for_test() -> str:
        raise RuntimeError("boom")


@pytest.fixture
def mock_api(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(dashboard_app, "_api_client", lambda: mock)
    return mock


@pytest.fixture
def client(mock_api: MagicMock):
    dashboard_app.app.config.update(
        TESTING=False,
        PROPAGATE_EXCEPTIONS=False,
        SECRET_KEY="dashboard-test-secret",  # pragma: allowlist secret
    )
    with dashboard_app.app.test_client() as test_client:
        yield test_client
