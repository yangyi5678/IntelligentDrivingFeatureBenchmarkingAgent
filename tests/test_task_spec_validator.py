from __future__ import annotations

import unittest

from product_design_agent.intelligent_driving_goal_parser import (
    BenchmarkScope,
    Deliverable,
    EvidencePolicy,
    IntelligentDrivingGoalParser,
    RuntimeConstraints,
    SuccessCriteria,
    TaskSpec,
)
from product_design_agent.task_spec_validator import TaskSpecValidator


class TaskSpecValidatorTests(unittest.TestCase):
    def test_valid_parser_output_can_enter_planner(self) -> None:
        spec = IntelligentDrivingGoalParser().parse("对标特斯拉和小鹏在中国最新城市NOA和AEB的功能情况，输出表格")

        result = TaskSpecValidator().validate(spec)

        self.assertTrue(result.valid)
        self.assertEqual(result.errors, [])
        self.assertIs(result.normalized_spec, spec)

    def test_missing_required_scope_fields_blocks_planning(self) -> None:
        spec = TaskSpec(
            version="task-spec/v1",
            domain="intelligent_driving_feature_benchmark",
            raw_query="对比功能情况",
            intent="query_intelligent_driving_feature_status",
            query_type="feature_benchmark",
            scope=BenchmarkScope(manufacturers=[], features=[], comparison_dimensions=["availability"]),
        )

        result = TaskSpecValidator().validate(spec)

        self.assertFalse(result.valid)
        fields = {issue.field for issue in result.errors}
        self.assertIn("scope.manufacturers", fields)
        self.assertIn("scope.features", fields)

    def test_validator_accepts_dict_and_upgrades_legacy_payload(self) -> None:
        payload = {
            "version": "task-spec/v1",
            "domain": "intelligent_driving_feature_benchmark",
            "raw_query": "对比蔚来和极氪的ACC",
            "intent": "query_intelligent_driving_feature_status",
            "query_type": "feature_benchmark",
            "manufacturers": ["NIO", "Zeekr"],
            "features": ["ACC"],
            "comparison_dimensions": ["availability"],
            "output_format": "table",
        }

        result = TaskSpecValidator().validate(payload)

        self.assertTrue(result.valid)
        self.assertIsNotNone(result.normalized_spec)
        self.assertEqual(result.normalized_spec.scope.manufacturers, ["NIO", "Zeekr"])
        self.assertEqual(result.normalized_spec.deliverables[0].type, "table")

    def test_evidence_policy_conflict_is_error(self) -> None:
        spec = TaskSpec(
            version="task-spec/v1",
            domain="intelligent_driving_feature_benchmark",
            raw_query="查询小鹏NOA",
            intent="query_intelligent_driving_feature_status",
            query_type="manufacturer_feature_lookup",
            scope=BenchmarkScope(manufacturers=["Xpeng"], features=["NOA"], comparison_dimensions=["availability"]),
            evidence_policy=EvidencePolicy(
                allowed_sources=["official_website", "forum"],
                disallowed_sources=["forum"],
            ),
        )

        result = TaskSpecValidator().validate(spec)

        self.assertFalse(result.valid)
        self.assertTrue(any(issue.field == "evidence_policy" for issue in result.errors))

    def test_runtime_and_deliverable_errors_are_reported(self) -> None:
        spec = TaskSpec(
            version="task-spec/v1",
            domain="intelligent_driving_feature_benchmark",
            raw_query="查询理想NOA",
            intent="query_intelligent_driving_feature_status",
            query_type="manufacturer_feature_lookup",
            scope=BenchmarkScope(manufacturers=["Li Auto"], features=["NOA"], comparison_dimensions=["availability"]),
            runtime_constraints=RuntimeConstraints(max_runtime_minutes=0, max_tool_calls=0),
            deliverables=[Deliverable(type="markdown_report", filename="", language="")],
        )

        result = TaskSpecValidator().validate(spec)

        self.assertFalse(result.valid)
        fields = {issue.field for issue in result.errors}
        self.assertIn("runtime_constraints.max_runtime_minutes", fields)
        self.assertIn("runtime_constraints.max_tool_calls", fields)
        self.assertIn("deliverables[0].filename", fields)
        self.assertIn("deliverables[0].language", fields)

    def test_success_criteria_mismatch_can_warn_without_blocking(self) -> None:
        spec = TaskSpec(
            version="task-spec/v1",
            domain="intelligent_driving_feature_benchmark",
            raw_query="查询主流厂家NOA",
            intent="query_intelligent_driving_feature_status",
            query_type="market_scan",
            scope=BenchmarkScope(features=["NOA"], comparison_dimensions=["availability"]),
            success_criteria=SuccessCriteria(required_dimensions=["hardware"]),
        )

        result = TaskSpecValidator().validate(spec)

        self.assertTrue(result.valid)
        self.assertTrue(any(issue.field == "success_criteria.required_dimensions" for issue in result.warnings))


if __name__ == "__main__":
    unittest.main()

