from __future__ import annotations

import json
from typing import Any

from .models import ProductGoal
from .task_graph import TaskGraph
from .state_store import RunState


class FinalComposer:
    def compose(self, goal: ProductGoal, graph: TaskGraph, state: RunState) -> str:
        lines = [
            f"# {goal.product_name} Product Design Package",
            "",
            "## Goal",
            goal.objective,
            "",
            "## Audience",
            goal.audience,
            "",
            "## Execution Summary",
        ]
        for task in graph.ordered_tasks():
            record = state.records[task.id]
            lines.append(f"- {task.title}: {record.status.value} after {record.attempts} attempt(s)")

        for task in graph.ordered_tasks():
            artifact = state.artifacts.get(task.id)
            if artifact is None:
                continue
            lines.extend(["", f"## {artifact.title}", artifact.summary])
            for section, value in artifact.sections.items():
                lines.extend(["", f"### {section}", self._render(value)])
        return "\n".join(lines).strip() + "\n"

    def _render(self, value: Any) -> str:
        if isinstance(value, list):
            if all(isinstance(item, str) for item in value):
                return "\n".join(f"- {item}" for item in value)
            return f"```json\n{json.dumps(value, ensure_ascii=False, indent=2)}\n```"
        if isinstance(value, dict):
            return f"```json\n{json.dumps(value, ensure_ascii=False, indent=2)}\n```"
        return str(value)

