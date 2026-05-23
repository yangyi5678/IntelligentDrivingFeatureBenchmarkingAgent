from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .models import Artifact, ProductGoal, TaskRecord, TaskStatus


@dataclass(slots=True)
class RunState:
    run_id: str
    goal: ProductGoal
    records: dict[str, TaskRecord] = field(default_factory=dict)
    artifacts: dict[str, Artifact] = field(default_factory=dict)
    final_markdown: str | None = None

    def status_map(self) -> dict[str, TaskStatus]:
        return {task_id: record.status for task_id, record in self.records.items()}

    def to_dict(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "goal": asdict(self.goal),
            "records": {key: value.to_dict() for key, value in self.records.items()},
            "artifacts": {key: value.to_dict() for key, value in self.artifacts.items()},
            "final_markdown": self.final_markdown,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> "RunState":
        return cls(
            run_id=str(payload["run_id"]),
            goal=ProductGoal(**payload["goal"]),  # type: ignore[arg-type]
            records={
                key: TaskRecord.from_dict(value)
                for key, value in dict(payload.get("records", {})).items()
            },
            artifacts={
                key: Artifact.from_dict(value)
                for key, value in dict(payload.get("artifacts", {})).items()
            },
            final_markdown=payload.get("final_markdown"),  # type: ignore[arg-type]
        )


class StateStore:
    def __init__(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.run_dir / "state.json"

    def save(self, state: RunState) -> None:
        self.state_path.write_text(
            json.dumps(state.to_dict(), ensure_ascii=True, indent=2, sort_keys=True),
            encoding="utf-8",
        )

    def load(self) -> RunState:
        return RunState.from_dict(json.loads(self.state_path.read_text(encoding="utf-8")))

    def exists(self) -> bool:
        return self.state_path.exists()

