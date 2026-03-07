from __future__ import annotations

import json

import pytest

from api_client import ApiClientError, ExecutionApiClient


class DummyResponse:
    def __init__(self, *, status_code: int, content_type: str, body: str) -> None:
        self.status_code = status_code
        self.headers = {"content-type": content_type}
        self.text = body
        self.content = body.encode("utf-8")

    def json(self):
        return json.loads(self.text)


def test_request_rejects_success_html_response() -> None:
    client = ExecutionApiClient("http://example.test")
    client.session.request = lambda *args, **kwargs: DummyResponse(  # type: ignore[method-assign]
        status_code=200,
        content_type="text/html; charset=utf-8",
        body="<!doctype html><title>404</title>",
    )

    with pytest.raises(ApiClientError, match="non-JSON response"):
        client.health()


def test_request_rejects_invalid_json_body() -> None:
    client = ExecutionApiClient("http://example.test")
    client.session.request = lambda *args, **kwargs: DummyResponse(  # type: ignore[method-assign]
        status_code=200,
        content_type="application/json",
        body="{invalid",
    )

    with pytest.raises(ApiClientError, match="invalid JSON"):
        client.health()
