from __future__ import annotations

from dataclasses import dataclass

from .models import Task, TaskStatus


@dataclass(slots=True)
class TaskGraph:
    tasks: dict[str, Task]

    def validate(self) -> None:
        for task in self.tasks.values():
            unknown = set(task.dependencies) - self.tasks.keys()
            if unknown:
                raise ValueError(f"Task {task.id} has unknown dependencies: {sorted(unknown)}")
        self._topological_order()

    def ready_tasks(self, statuses: dict[str, TaskStatus]) -> list[Task]:
        return [
            task
            for task in self._topological_order()
            if statuses.get(task.id, TaskStatus.PENDING) in {TaskStatus.PENDING, TaskStatus.FAILED}
            and all(statuses.get(dep) == TaskStatus.COMPLETED for dep in task.dependencies)
        ]

    def ordered_tasks(self) -> list[Task]:
        return self._topological_order()

    def _topological_order(self) -> list[Task]:
        ordered: list[Task] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in visited:
                return
            if task_id in visiting:
                raise ValueError(f"Task graph contains a cycle at {task_id}.")
            visiting.add(task_id)
            for dependency in self.tasks[task_id].dependencies:
                visit(dependency)
            visiting.remove(task_id)
            visited.add(task_id)
            ordered.append(self.tasks[task_id])

        for task_id in self.tasks:
            visit(task_id)
        return ordered

