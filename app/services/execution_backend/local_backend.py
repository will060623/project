"""Local execution backend (demo mode)."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator
from typing import Any

from executor.local_executor import execute_playbook

from .base import ExecutionBackend


class LocalExecutionBackend(ExecutionBackend):
    """Stream local executor events in real time."""

    name = "local"

    async def stream_events(
        self,
        *,
        run_id: str,
        playbook_ir: dict[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[object] = asyncio.Queue()
        sentinel = object()

        def _push(item: object) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, item)

        def _worker() -> None:
            try:
                for event in execute_playbook(playbook_ir):
                    _push(event)
            except Exception as exc:  # pragma: no cover - defensive guard
                _push(
                    {
                        "type": "error",
                        "message": f"local backend execution failed: {exc}",
                    }
                )
            finally:
                _push(sentinel)

        thread = threading.Thread(
            target=_worker,
            name=f"local-exec-{run_id[:8]}",
            daemon=True,
        )
        thread.start()

        while True:
            item = await queue.get()
            if item is sentinel:
                break
            if isinstance(item, dict):
                yield item
            else:
                yield {
                    "type": "error",
                    "message": "invalid event payload from local backend",
                }
