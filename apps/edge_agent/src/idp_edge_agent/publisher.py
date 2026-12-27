"""Stage 1 Console Publisher over the durable Outbox."""

from __future__ import annotations

import sys
from datetime import timedelta
from typing import TextIO

from idp_domain import utc_now

from idp_edge_agent.outbox import EdgeStore


class ConsolePublisher:
    """Print claimed payloads and treat a successful flush as acknowledgement."""

    def __init__(self, store: EdgeStore, *, stream: TextIO | None = None) -> None:
        self.store = store
        self.stream = stream or sys.stdout

    def publish_once(self) -> bool:
        """Publish one FIFO message, returning whether work was available."""
        message = self.store.claim_next()
        if message is None:
            return False
        try:
            self.stream.write(message.payload.decode("utf-8"))
            self.stream.write("\n")
            self.stream.flush()
        except (OSError, UnicodeError):
            retry_seconds = min(60, 2 ** min(message.retry_count, 6))
            self.store.mark_failed(
                message.id,
                error_code="CONSOLE_PUBLISH_FAILED",
                retry_at=utc_now() + timedelta(seconds=retry_seconds),
            )
            return True
        self.store.mark_sent(message.id)
        return True

    def drain(self, *, limit: int = 10_000) -> int:
        """Publish available messages in FIFO order up to a safety bound."""
        published = 0
        while published < limit and self.publish_once():
            published += 1
        return published
