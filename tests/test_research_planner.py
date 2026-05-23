from __future__ import annotations

import unittest

from product_design_agent.research_planner import (
    EXAMPLE_TASK_SPEC,
    Deliverable,
    SuccessCriteria,
    TaskSpec,
    build_research_plan,
    validate_research_plan,
)


class ResearchPlannerTests(unittest.TestCase):
    def test_competitor_benchmark_builds_research_groups_and_report(self) -> None:
        task_spec = TaskSpec.from_dict(EXAMPLE_TASK_SPEC)

        plan = build_research_plan(task_spec, task_id="task-demo")

        self.assertEqual(validate_research_plan(plan), [])
        self.assertEqual(plan.task_id, "task-demo")
        self.assertEqual(plan.task_type, "competitor_benchmark")
        self.assertEqual(plan.steps[0].step_id, 1)
        self.assertEqual([step.step_id for step in plan.steps], list(range(1, len(plan.steps) + 1)))
        action_types = [step.action_type for step in plan.steps]
        self.assertEqual(action_types.count("search_sources"), 3)
        self.assertEqual(action_types.count("read_source"), 3)
        self.assertEqual(action_types.count("extract_feature_profile"), 3)
        self.assertEqual(action_types.count("verify_evidence"), 3)
        self.assertIn("build_comparison_matrix", action_types)
        self.assertIn("evaluate_coverage", action_types)
        self.assertEqual(action_types[-1], "generate_report")
        self.assertTrue(all(step.status == "pending" for step in plan.steps))

    def test_competitor_benchmark_search_steps_include_official_source_constraints(self) -> None:
        task_spec = TaskSpec.from_dict(EXAMPLE_TASK_SPEC)

        plan = build_research_plan(task_spec)
        search_steps = [step for step in plan.steps if step.action_type == "search_sources"]

        self.assertTrue(search_steps)
        for step in search_steps:
            self.assertIn("官方来源", step.description)
            self.assertTrue(step.target["require_official_source"])
            self.assertEqual(step.target["max_sources_per_target"], 5)
            self.assertIn("official_website", step.target["allowed_sources"])
        self.assertEqual(plan.global_constraints["max_tool_calls"], 50)
        self.assertEqual(plan.global_constraints["max_retries_per_step"], 2)

    def test_single_feature_research_skips_matrix_when_not_required(self) -> None:
        payload = dict(EXAMPLE_TASK_SPEC)
        payload["task_type"] = "single_feature_research"
        payload["scope"] = {
            **payload["scope"],
            "manufacturers": ["小鹏"],
            "features": ["城市 NOA"],
        }
        payload["success_criteria"] = {
            **payload["success_criteria"],
            "required_target_count": 1,
            "require_benchmark_table": False,
        }
        payload["deliverables"] = [
            {
                **payload["deliverables"][0],
                "include_benchmark_table": False,
                "type": "markdown_report",
            }
        ]
        task_spec = TaskSpec.from_dict(payload)

        plan = build_research_plan(task_spec)

        self.assertEqual(validate_research_plan(plan), [])
        self.assertNotIn("build_comparison_matrix", [step.action_type for step in plan.steps])
        self.assertEqual(plan.steps[-1].action_type, "generate_report")

    def test_evidence_extraction_does_not_generate_search_steps(self) -> None:
        payload = dict(EXAMPLE_TASK_SPEC)
        payload["task_type"] = "evidence_extraction"
        task_spec = TaskSpec.from_dict(payload)

        plan = build_research_plan(task_spec)

        self.assertEqual(validate_research_plan(plan), [])
        self.assertNotIn("search_sources", [step.action_type for step in plan.steps])
        self.assertIn("read_source", [step.action_type for step in plan.steps])
        self.assertIn("verify_evidence", [step.action_type for step in plan.steps])

    def test_report_generation_does_not_generate_search_or_read_steps(self) -> None:
        payload = dict(EXAMPLE_TASK_SPEC)
        payload["task_type"] = "report_generation"
        task_spec = TaskSpec.from_dict(payload)

        plan = build_research_plan(task_spec)
        action_types = [step.action_type for step in plan.steps]

        self.assertEqual(validate_research_plan(plan), [])
        self.assertNotIn("search_sources", action_types)
        self.assertNotIn("read_source", action_types)
        self.assertIn("build_comparison_matrix", action_types)
        self.assertIn("evaluate_coverage", action_types)
        self.assertEqual(action_types[-1], "generate_report")

    def test_generate_report_schema_matches_deliverable_type(self) -> None:
        payload = dict(EXAMPLE_TASK_SPEC)
        payload["deliverables"] = [
            {
                "type": "json",
                "filename": "result.json",
                "language": "zh-CN",
                "include_benchmark_table": True,
                "include_executive_summary": False,
                "include_citations": True,
                "sections": [],
            }
        ]
        task_spec = TaskSpec.from_dict(payload)

        plan = build_research_plan(task_spec)
        report_step = plan.steps[-1]

        self.assertEqual(report_step.action_type, "generate_report")
        self.assertEqual(report_step.expected_output_schema, "StructuredJSON")

    def test_validate_research_plan_reports_invalid_dependency(self) -> None:
        task_spec = TaskSpec.from_dict(EXAMPLE_TASK_SPEC)
        plan = build_research_plan(task_spec)
        plan.steps[0].depends_on = [999]

        errors = validate_research_plan(plan)

        self.assertTrue(any("依赖非法" in error for error in errors))

    def test_validate_research_plan_requires_report_step(self) -> None:
        task_spec = TaskSpec.from_dict(EXAMPLE_TASK_SPEC)
        plan = build_research_plan(task_spec)
        plan.steps = [step for step in plan.steps if step.action_type != "generate_report"]

        errors = validate_research_plan(plan)

        self.assertTrue(any("generate_report" in error for error in errors))


if __name__ == "__main__":
    unittest.main()

