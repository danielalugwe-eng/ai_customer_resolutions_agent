"""Development-only live record of what the support workflow did for one customer.

Events stay in this process's memory, separated by shop and customer, and are
redacted as they are stored. Nothing here is written to the database.
"""

import re
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import event
from sqlalchemy.orm import Session

from retail.errors import BusinessError
from retail.support import redact_message

SCENARIO_ID = re.compile(r"[A-Z0-9][A-Z0-9-]{0,23}")
OWNER_LIMIT = 20
EVENT_LIMIT = 400
RETENTION = timedelta(hours=2)

# What the inspector cannot show, so an empty field is never mistaken for "nothing happened".
NOT_EXPOSED = [
    "Model reasoning or chain-of-thought: the deterministic workflow has none, and model output is never shown.",
    "Customer confirmation steps: this build has no confirmation workflow.",
    "Staff actions (claims, notes, replies): the inspector follows the customer chat only.",
    "Requests rejected before the chat workflow starts (signed out, invalid input, CSRF).",
    "Database row-level security decisions, which PostgreSQL applies without reporting them.",
]

Owner = tuple[str, str]


@dataclass
class Timeline:
    events: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=EVENT_LIMIT))
    runs: int = 0
    sequence: int = 0
    scenario_id: str | None = None
    touched: datetime = field(default_factory=lambda: datetime.now(UTC))
    # Run numbers restart when a timeline expires; this tells the old and new runs apart.
    timeline_id: str = field(default_factory=lambda: str(uuid4()))


def _redacted(value: Any) -> Any:
    if isinstance(value, str):
        return redact_message(value)
    if isinstance(value, dict):
        return {key: _redacted(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_redacted(item) for item in value]
    return value


class ExecutionInspector:
    def __init__(self, execution_mode: str) -> None:
        self.execution_mode = execution_mode
        self._lock = threading.Lock()
        self._timelines: OrderedDict[Owner, Timeline] = OrderedDict()

    def _timeline(self, owner: Owner) -> Timeline:
        # The caller holds the lock.
        now = datetime.now(UTC)
        for key in [key for key, item in self._timelines.items() if now - item.touched > RETENTION]:
            del self._timelines[key]
        timeline = self._timelines.pop(owner, None) or Timeline()
        timeline.touched = now
        self._timelines[owner] = timeline
        while len(self._timelines) > OWNER_LIMIT:
            self._timelines.popitem(last=False)
        return timeline

    def snapshot(self, owner: Owner) -> dict[str, Any]:
        with self._lock:
            timeline = self._timeline(owner)
            return {
                "environment_notice": "Development inspector: test data only",
                "execution_mode": self.execution_mode,
                "timeline_id": timeline.timeline_id,
                "scenario_id": timeline.scenario_id,
                "events": list(timeline.events),
                "events_dropped": timeline.sequence - len(timeline.events),
                "not_exposed": NOT_EXPOSED,
            }

    def choose_scenario(self, owner: Owner, scenario_id: str | None) -> dict[str, Any]:
        if scenario_id is not None and not SCENARIO_ID.fullmatch(scenario_id):
            raise BusinessError(422, "INVALID_SCENARIO", "Use a scenario ID such as OA-02.")
        with self._lock:
            self._timeline(owner).scenario_id = scenario_id
        return self.snapshot(owner)

    def clear(self, owner: Owner) -> None:
        with self._lock:
            # Run numbers continue, so a verdict recorded for run 1 never matches a later run 1.
            self._timelines[owner] = Timeline(runs=self._timeline(owner).runs)

    @contextmanager
    def record(
        self, db: Session, owner: Owner, conversation_id: str, content: str
    ) -> Iterator[Any]:
        with self._lock:
            timeline = self._timeline(owner)
            timeline.runs += 1
            run, scenario_id = timeline.runs, timeline.scenario_id
        started = time.perf_counter()

        def emit(
            stage: str, status: str, summary: str, source: str = "recorded", **details: Any
        ) -> None:
            with self._lock:
                # If it was cleared or expired during this run, late events go with the old timeline.
                timeline.sequence += 1
                timeline.events.append(
                    {
                        "sequence": timeline.sequence,
                        "run": run,
                        "scenario_id": scenario_id,
                        "conversation_id": conversation_id,
                        "at": datetime.now(UTC).isoformat(),
                        "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                        "stage": stage,
                        "status": status,
                        "source": source,
                        "summary": summary,
                        "details": _redacted(details),
                    }
                )

        # Summaries are fixed text written by the code; customer text only ever goes in details.
        emit("message", "received", "Customer message received", message=content)
        # The request's transaction ends after the route returns; report its real outcome.
        event.listen(
            db,
            "after_commit",
            lambda _: emit("saved", "completed", "Request committed"),
            once=True,
        )
        event.listen(
            db,
            "after_rollback",
            lambda _: emit("saved", "failed", "Nothing from this request was saved"),
            once=True,
        )
        try:
            yield emit
        except BusinessError as error:
            emit("request", "failed", error.message, code=error.code, http_status=error.status)
            raise
        except Exception as error:
            emit("request", "failed", "Unexpected server error", code=type(error).__name__)
            raise
