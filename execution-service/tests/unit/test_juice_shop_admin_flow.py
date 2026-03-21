"""Unit tests for the Juice Shop attacker-side helper."""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from types import SimpleNamespace

SCRIPT_DIR = Path(__file__).resolve().parents[2] / "docker" / "attacker" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import juice_shop_admin_flow as flow  # noqa: E402


def _admin_token(email: str = "admin@juice-sh.op") -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').decode("ascii").rstrip("=")
    payload = (
        base64.urlsafe_b64encode(json.dumps({"email": email, "role": "admin"}).encode("utf-8"))
        .decode("ascii")
        .rstrip("=")
    )
    return f"{header}.{payload}.signature"


class _FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")

    def json(self) -> dict:
        return self._payload


def test_cmd_verify_admin_calls_api_and_emits_marker(monkeypatch, tmp_path, capsys) -> None:
    token_path = tmp_path / "admin.token"
    token_path.write_text(_admin_token(), encoding="utf-8")
    monkeypatch.setattr(flow, "TOKEN_PATH", token_path)
    monkeypatch.setattr(
        flow,
        "_get_json",
        lambda url, *, token=None: _FakeResponse(
            {
                "data": [
                    {"email": "admin@juice-sh.op"},
                    {"email": "demo@juice-sh.op"},
                ]
            }
        ),
    )

    assert (
        flow.cmd_verify_admin(
            "http://sim-juice-shop:3000",
            "/rest/user/authentication-details/",
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "ADMIN_API_ACCESS_VERIFIED" in out
    assert "records=2" in out


def test_cmd_verify_admin_ui_emits_ui_marker(monkeypatch, tmp_path, capsys) -> None:
    token_path = tmp_path / "admin.token"
    token_path.write_text(_admin_token(), encoding="utf-8")
    monkeypatch.setattr(flow, "TOKEN_PATH", token_path)

    class _FakeWaitable:
        def wait_for(self, timeout: int = 0) -> None:
            assert timeout > 0

        def filter(self, **_kwargs):
            return self

    class _FakePage:
        def goto(self, url: str, **_kwargs) -> None:
            assert url in {
                "http://sim-juice-shop:3000",
                "http://sim-juice-shop:3000/#/administration",
            }

        def get_by_text(self, text: str, exact: bool = False):
            assert text in {"Administration", "Registered Users"}
            _ = exact
            return _FakeWaitable()

    class _FakeContext:
        def add_init_script(self, script: str) -> None:
            assert "localStorage.setItem('token'" in script

        def new_page(self):
            return _FakePage()

    class _FakeBrowser:
        def new_context(self):
            return _FakeContext()

        def close(self) -> None:
            return None

    class _FakePlaywrightContext:
        def __enter__(self):
            return SimpleNamespace(
                chromium=SimpleNamespace(launch=lambda **_kwargs: _FakeBrowser())
            )

        def __exit__(self, exc_type, exc, tb) -> None:
            _ = (exc_type, exc, tb)

    monkeypatch.setattr(flow, "_playwright_context", lambda: _FakePlaywrightContext())

    assert (
        flow.cmd_verify_admin_ui(
            "http://sim-juice-shop:3000",
            "/#/administration",
            "Administration",
            "Registered Users",
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "ADMIN_UI_ACCESS_VERIFIED" in out
