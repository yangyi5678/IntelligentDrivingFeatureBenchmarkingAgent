from __future__ import annotations

from dataclasses import dataclass

from .models import Task, TaskRecord, TaskStatus
from .recovery import RecoveryAction, RecoveryPolicy
from .state_store import RunState, StateStore
from .task_graph import TaskGraph
from .tool_layer import ToolContext, ToolRegistry
from .trace_system import TraceSystem
from .verifier import Verifier


class ExecutionError(RuntimeError):
    pass


@dataclass(slots=True)
class Executor:
    tools: ToolRegistry
    verifier: Verifier
    recovery_policy: RecoveryPolicy
    state_store: StateStore
    trace: TraceSystem

    def execute(self, graph: TaskGraph, state: RunState) -> RunState:
        self._ensure_records(graph, state)
        self._recover_interrupted_tasks(state)
        self.state_store.save(state)

        while True:
            ready = graph.ready_tasks(state.status_map())
            if not ready:
                break
            for task in ready:
                self._execute_task(task, state)

        incomplete = [
            task.id
            for task in graph.ordered_tasks()
            if state.records[task.id].status != TaskStatus.COMPLETED and not task.optional
        ]
        if incomplete:
            raise ExecutionError(f"Required tasks did not complete: {', '.join(incomplete)}")
        return state

    def _ensure_records(self, graph: TaskGraph, state: RunState) -> None:
        for task in graph.ordered_tasks():
            state.records.setdefault(task.id, TaskRecord(task.id))

    def _recover_interrupted_tasks(self, state: RunState) -> None:
        for record in state.records.values():
            if record.status == TaskStatus.RUNNING:
                record.status = TaskStatus.PENDING
                record.last_error = "Recovered interrupted task."
                self.trace.emit("task_recovered", task_id=record.task_id)

    def _execute_task(self, task: Task, state: RunState) -> None:
        record = state.records[task.id]
        while record.status != TaskStatus.COMPLETED:
            record.status = TaskStatus.RUNNING
            record.attempts += 1
            self.state_store.save(state)
            self.trace.emit("task_started", task_id=task.id, attempt=record.attempts)

            result = self.tools.run(
                ToolContext(
                    goal=state.goal,
                    task=task,
                    artifacts=state.artifacts,
                    attempt=record.attempts,
                )
            )
            verification = self.verifier.verify(task, result.artifact)
            if result.ok and verification.passed:
                state.artifacts[task.id] = result.artifact  # type: ignore[assignment]
                record.status = TaskStatus.COMPLETED
                record.last_error = None
                self.state_store.save(state)
                self.trace.emit(
                    "task_completed",
                    task_id=task.id,
                    attempt=record.attempts,
                    summary=result.artifact.summary if result.artifact else "",
                )
                return

            error = result.error or "; ".join(verification.issues)
            record.status = TaskStatus.FAILED
            record.last_error = error
            self.trace.emit("task_failed", task_id=task.id, attempt=record.attempts, error=error)
            decision = self.recovery_policy.decide(task, record.attempts, error)
            self.trace.emit(
                "recovery_decision",
                task_id=task.id,
                action=decision.action.value,
                reason=decision.reason,
            )
            if decision.action == RecoveryAction.RETRY:
                self.state_store.save(state)
                continue
            if decision.action == RecoveryAction.SKIP:
                record.status = TaskStatus.SKIPPED
                self.state_store.save(state)
                return
            self.state_store.save(state)
            raise ExecutionError(decision.reason)

