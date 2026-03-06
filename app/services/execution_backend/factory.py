"""Execution backend factory."""

from __future__ import annotations

from config import EXECUTION_BACKEND

from .base import ExecutionBackend, ExecutionBackendError
from .local_backend import LocalExecutionBackend


def get_execution_backend(name: str | None = None) -> ExecutionBackend:
    """Return configured execution backend instance."""
    backend_name = (name or EXECUTION_BACKEND).strip().lower()
    if backend_name == "local":
        return LocalExecutionBackend()
    raise ExecutionBackendError(f"unsupported execution backend: {backend_name}")
