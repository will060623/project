from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import app as dashboard_app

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
