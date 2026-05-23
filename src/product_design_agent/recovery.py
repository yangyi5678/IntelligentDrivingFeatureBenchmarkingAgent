from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .models import Task


class RecoveryAction(StrEnum):
    RETRY = "retry"
    SKIP = "skip"
    STOP = "stop"


@dataclass(slots=True)
class RecoveryDecision:
    action: RecoveryAction
    reason: str


class RecoveryPolicy:
    def decide(self, task: Task, attempts: int, error: str) -> RecoveryDecision:
        if attempts < task.max_attempts:
            return RecoveryDecision(RecoveryAction.RETRY, f"Retry after failure: {error}")
        if task.optional:
            return RecoveryDecision(RecoveryAction.SKIP, f"Optional task exhausted retries: {error}")
        return RecoveryDecision(RecoveryAction.STOP, f"Required task exhausted retries: {error}")

