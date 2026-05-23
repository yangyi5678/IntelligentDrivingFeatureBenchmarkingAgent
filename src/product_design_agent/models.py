from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(slots=True)
class ProductGoal:
    raw: str
    product_name: str
    objective: str
    audience: str
    constraints: list[str] = field(default_factory=list)
    requested_artifacts: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Task:
    id: str
    title: str
    tool_name: str
    description: str
    dependencies: tuple[str, ...] = ()
    required_sections: tuple[str, ...] = ()
    optional: bool = False
    max_attempts: int = 2


@dataclass(slots=True)
class Artifact:
    task_id: str
    title: str
    sections: dict[str, Any]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Artifact":
        return cls(**payload)


@dataclass(slots=True)
class VerificationResult:
    passed: bool
    issues: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ToolResult:
    artifact: Artifact | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.artifact is not None and self.error is None


@dataclass(slots=True)
class TaskRecord:
    task_id: str
    status: TaskStatus = TaskStatus.PENDING
    attempts: int = 0
    last_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["status"] = self.status.value
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TaskRecord":
        payload = dict(payload)
        payload["status"] = TaskStatus(payload["status"])
        return cls(**payload)

