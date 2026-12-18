"""AgentRun: one execution of the investigation graph on a case (S9). It records what ran
(graph, model, prompt versions) and its trace, and it ends exactly once."""

import dataclasses
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class RunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    INCONCLUSIVE = "inconclusive"  # the evidence was missing or contradictory (S5)
    FAILED = "failed"


class RunFinished(Exception):
    """The run already ended: it takes no more evidence, findings or ends."""


@dataclass(frozen=True, slots=True)
class AgentRun:
    id: uuid.UUID
    case_id: uuid.UUID
    thread_id: str  # the LangGraph thread whose checkpoints belong to this run
    graph_version: str
    model: str
    prompt_version: str
    trace_id: str  # always set: a run without tracing configured still gets one (S9)
    started_at: datetime
    status: RunStatus = RunStatus.RUNNING
    input_tokens: int | None = None
    output_tokens: int | None = None
    finished_at: datetime | None = None

    def __post_init__(self) -> None:
        for name in ("thread_id", "graph_version", "model", "prompt_version", "trace_id"):
            if not getattr(self, name).strip():
                raise ValueError(f"an agent run's {name} must not be blank")
        if (self.status is RunStatus.RUNNING) != (self.finished_at is None):
            raise ValueError("a run has a finish time exactly when it is no longer running")
        if any(t is not None and t < 0 for t in (self.input_tokens, self.output_tokens)):
            raise ValueError("token counts are not negative")

    def finish(
        self,
        status: RunStatus,
        at: datetime,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> AgentRun:
        self.ensure_running()
        if status is RunStatus.RUNNING:
            raise ValueError("a run cannot end as running")
        return dataclasses.replace(
            self,
            status=status,
            finished_at=at,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

    def ensure_running(self) -> None:
        if self.status is not RunStatus.RUNNING:
            raise RunFinished(f"agent run {self.id} already ended as {self.status}")
