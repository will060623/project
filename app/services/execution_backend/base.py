"""Execution backend abstraction for app routes."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any


class ExecutionBackendError(RuntimeError):
    """Backend selection or runtime error."""


class ExecutionBackend(ABC):
    """Common execution backend contract."""

    name: str

    @abstractmethod
    async def stream_events(
        self,
        *,
        run_id: str,
        playbook_ir: dict[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield execution events in streaming order."""
