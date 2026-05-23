from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from product_design_agent.agent import ProductDesignAgent
from product_design_agent.goal_parser import GoalParser
from product_design_agent.models import Artifact, TaskStatus, ToolResult
from product_design_agent.planner import Planner
from product_design_agent.tool_layer import ToolContext, default_product_design_tools


class ProductDesignAgentTests(unittest.TestCase):
    def test_goal_parser_extracts_chinese_audience_and_artifacts(self) -> None:
        goal = GoalParser().parse("为新手健身用户设计一款习惯养成 App，需要用户流程、线框和验证计划")

        self.assertEqual(goal.audience, "新手健身用户")
        self.assertIn("User flow", goal.requested_artifacts)
        self.assertIn("Wireframe spec", goal.requested_artifacts)
        self.assertIn("Validation plan", goal.requested_artifacts)

    def test_planner_builds_dependency_order(self) -> None:
        graph = Planner().plan(GoalParser().parse("Design a team handoff product for designers"))
        ids = [task.id for task in graph.ordered_tasks()]

        self.assertLess(ids.index("brief"), ids.index("requirements"))
        self.assertLess(ids.index("requirements"), ids.index("wireframe"))
        self.assertLess(ids.index("wireframe"), ids.index("validation"))

    def test_agent_writes_state_trace_and_final_package(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run = ProductDesignAgent(workspace=directory).run(
                "Design a review workspace for product designers",
                run_id="review-workspace",
            )

            self.assertTrue(run.final_path.exists())
            self.assertTrue((run.run_dir / "state.json").exists())
            trace = (run.run_dir / "trace.jsonl").read_text(encoding="utf-8")
            self.assertIn('"event": "task_completed"', trace)
            self.assertIn("Wireframe", run.final_path.read_text(encoding="utf-8"))
            self.assertTrue(all(record.status == TaskStatus.COMPLETED for record in run.state.records.values()))

    def test_executor_retries_verification_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tools = default_product_design_tools()

            def flaky_brief(context: ToolContext) -> ToolResult:
                if context.attempt == 1:
                    return ToolResult(Artifact("brief", "Frame product brief", {}, "incomplete"))
                return ToolResult(
                    Artifact(
                        "brief",
                        "Frame product brief",
                        {
                            "Problem": context.goal.objective,
                            "Audience": context.goal.audience,
                            "Success": ["Recovered on retry."],
                        },
                        "Recovered brief.",
                    )
                )

            tools.register("brief", flaky_brief)
            run = ProductDesignAgent(workspace=directory, tools=tools).run(
                "Design a launch checklist app for PMs",
                run_id="retry-run",
            )

            self.assertEqual(run.state.records["brief"].attempts, 2)
            trace_records = [
                json.loads(line)
                for line in (Path(directory) / "retry-run" / "trace.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertTrue(
                any(record["event"] == "recovery_decision" and record["action"] == "retry" for record in trace_records)
            )

    def test_resume_recovers_running_task(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agent = ProductDesignAgent(workspace=directory)
            first = agent.run("Design a backlog triage tool for support leads", run_id="resume-run")
            state_path = first.run_dir / "state.json"
            payload = json.loads(state_path.read_text(encoding="utf-8"))
            payload["records"]["validation"]["status"] = "running"
            payload["artifacts"].pop("validation")
            payload["final_markdown"] = None
            state_path.write_text(json.dumps(payload), encoding="utf-8")

            resumed = agent.run("ignored", run_id="resume-run", resume=True)

            self.assertEqual(resumed.state.records["validation"].status, TaskStatus.COMPLETED)
            self.assertIn('"event": "task_recovered"', (resumed.run_dir / "trace.jsonl").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
