from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .executor import Executor
from .final_composer import FinalComposer
from .goal_parser import GoalParser
from .planner import Planner
from .recovery import RecoveryPolicy
from .state_store import RunState, StateStore
from .tool_layer import ToolRegistry, default_product_design_tools
from .trace_system import TraceSystem
from .verifier import Verifier


@dataclass(slots=True)
class AgentRun:
    run_id: str
    run_dir: Path
    state: RunState
    final_path: Path


class ProductDesignAgent:
    def __init__(
        self,
        workspace: Path | str = "runs",
        parser: GoalParser | None = None,
        planner: Planner | None = None,
        tools: ToolRegistry | None = None,
        verifier: Verifier | None = None,
        recovery_policy: RecoveryPolicy | None = None,
        composer: FinalComposer | None = None,
    ) -> None:
        self.workspace = Path(workspace)
        self.parser = parser or GoalParser()
        self.planner = planner or Planner()
        self.tools = tools or default_product_design_tools()
        self.verifier = verifier or Verifier()
        self.recovery_policy = recovery_policy or RecoveryPolicy()
        self.composer = composer or FinalComposer()

    def run(self, request: str, run_id: str | None = None, resume: bool = False) -> AgentRun:
        run_id = run_id or self._new_run_id(request)
        run_dir = self.workspace / run_id
        state_store = StateStore(run_dir)
        trace = TraceSystem(run_dir / "trace.jsonl")

        if resume:
            if not state_store.exists():
                raise FileNotFoundError(f"Cannot resume missing run state: {state_store.state_path}")
            state = state_store.load()
            trace.emit("run_resumed", run_id=run_id)
        else:
            state = RunState(run_id=run_id, goal=self.parser.parse(request))
            state_store.save(state)
            trace.emit("run_started", run_id=run_id, goal=state.goal.objective)

        graph = self.planner.plan(state.goal)
        executor = Executor(self.tools, self.verifier, self.recovery_policy, state_store, trace)
        state = executor.execute(graph, state)
        state.final_markdown = self.composer.compose(state.goal, graph, state)
        final_path = run_dir / "final_design_package.md"
        final_path.write_text(state.final_markdown, encoding="utf-8")
        state_store.save(state)
        trace.emit("run_completed", run_id=run_id, final_path=str(final_path))
        return AgentRun(run_id=run_id, run_dir=run_dir, state=state, final_path=final_path)

    def _new_run_id(self, request: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", request.lower()).strip("-")[:32] or "design"
        timestamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        return f"{timestamp}-{slug}-{uuid4().hex[:8]}"

