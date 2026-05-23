from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from product_design_agent.intelligent_driving_goal_parser import IntelligentDrivingGoalParser


class FakeLLMClient:
    def __init__(self, response: str) -> None:
        self.response = response
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response


class IntelligentDrivingGoalParserTests(unittest.TestCase):
    def test_parse_multi_manufacturer_feature_benchmark(self) -> None:
        spec = IntelligentDrivingGoalParser().parse(
            "对标特斯拉、小鹏、理想在中国市场最新城市NOA、AEB和自动泊车的功能情况，输出表格"
        )

        self.assertEqual(spec.domain, "intelligent_driving_feature_benchmark")
        self.assertEqual(spec.intent, "produce_structured_benchmark")
        self.assertEqual(spec.query_type, "feature_benchmark")
        self.assertEqual(spec.region, "中国")
        self.assertEqual(spec.time_range, "latest")
        self.assertEqual(spec.output_format, "table")
        self.assertEqual(spec.deliverables[0].type, "table")
        self.assertEqual(spec.manufacturers, ["Tesla", "Xpeng", "Li Auto"])
        self.assertEqual(spec.features, ["NOA", "AEB", "APA"])
        self.assertIn("availability", spec.comparison_dimensions)
        self.assertEqual(spec.scope.manufacturers, ["Tesla", "Xpeng", "Li Auto"])
        self.assertTrue(spec.evidence_policy.require_official_source)
        self.assertEqual(spec.runtime_constraints.max_tool_calls, 50)
        self.assertTrue(spec.success_criteria.require_benchmark_table)
        self.assertEqual(spec.missing_slots, [])
        self.assertEqual(spec.parser["type"], "hybrid_rules_only")

    def test_parse_market_scan_when_scope_is_mainstream_vendors(self) -> None:
        spec = IntelligentDrivingGoalParser().parse("查询国内主流厂家高速领航辅助和记忆泊车的覆盖情况")

        self.assertEqual(spec.query_type, "market_scan")
        self.assertEqual(spec.manufacturers, [])
        self.assertEqual(spec.features, ["NOA", "AVP", "HPA"])
        self.assertEqual(spec.missing_slots, [])

    def test_parse_vehicle_models_and_hardware_dimension(self) -> None:
        spec = IntelligentDrivingGoalParser().parse("比较问界M9、理想L9、小鹏G9的激光雷达硬件和城市NOA限制")

        self.assertEqual(spec.query_type, "feature_benchmark")
        self.assertEqual(spec.manufacturers, ["Huawei", "Xpeng", "Li Auto"])
        self.assertIn("问界M9", spec.vehicle_models)
        self.assertIn("理想L9", spec.vehicle_models)
        self.assertIn("小鹏G9", spec.vehicle_models)
        self.assertIn("NOA", spec.features)
        self.assertIn("hardware", spec.comparison_dimensions)
        self.assertIn("limitations", spec.comparison_dimensions)

    def test_missing_slots_for_underspecified_query(self) -> None:
        spec = IntelligentDrivingGoalParser().parse("帮我查一下智驾能力")

        self.assertEqual(spec.query_type, "clarification_needed")
        self.assertIn("manufacturers_or_scope", spec.missing_slots)
        self.assertIn("features", spec.missing_slots)

    def test_parse_to_file_writes_task_spec_json(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "task_spec.json"
            spec = IntelligentDrivingGoalParser().parse_to_file("对比蔚来和极氪的ACC和LCC", output, use_llm=False)
            payload = json.loads(output.read_text(encoding="utf-8"))

            self.assertEqual(payload["version"], "task-spec/v1")
            self.assertEqual(payload["scope"]["manufacturers"], ["NIO", "Zeekr"])
            self.assertEqual(payload["scope"]["features"], ["ACC", "LCC"])
            self.assertEqual(payload["evidence_policy"]["allowed_sources"][0], "official_website")
            self.assertEqual(payload["runtime_constraints"]["max_runtime_minutes"], 20)
            self.assertEqual(payload["success_criteria"]["required_dimensions"], ["availability", "scenario", "evidence"])
            self.assertEqual(payload["deliverables"][0]["type"], "table")
            self.assertEqual(payload, spec.to_dict())

    def test_hybrid_parser_merges_llm_fields_without_overriding_rules(self) -> None:
        llm_payload = {
            "scope": {
                "manufacturers": ["Momenta Partner Brand"],
                "features": ["NOA", "Urban Memory Driving"],
                "comparison_dimensions": ["hardware", "evidence"],
                "region": "全球",
            },
            "deliverables": [{"type": "markdown_report", "filename": "smart_driving_report.md"}],
        }

        spec = IntelligentDrivingGoalParser().parse(
            "对比小鹏城市NOA的硬件和来源",
            llm_response=llm_payload,
        )

        self.assertEqual(spec.parser["type"], "hybrid_rules_llm")
        self.assertEqual(spec.region, "全球")
        self.assertEqual(spec.output_format, "report")
        self.assertEqual(spec.deliverables[0].filename, "smart_driving_report.md")
        self.assertIn("Xpeng", spec.manufacturers)
        self.assertIn("Momenta Partner Brand", spec.manufacturers)
        self.assertIn("NOA", spec.features)
        self.assertIn("Urban Memory Driving", spec.features)
        self.assertIn("hardware", spec.comparison_dimensions)
        self.assertIn("evidence", spec.comparison_dimensions)

    def test_hybrid_parser_can_use_injected_llm_client(self) -> None:
        client = FakeLLMClient(
            """
            模型输出如下：
            {
              "query_type": "feature_benchmark",
              "scope": {
                "manufacturers": ["BYD"],
                "features": ["NOA"],
                "vehicle_models": ["腾势N7"]
              },
              "missing_slots": []
            }
            """
        )

        spec = IntelligentDrivingGoalParser().parse("帮我查腾势N7智驾能力", llm_client=client)

        self.assertEqual(len(client.prompts), 1)
        self.assertIn("规则解析初稿", client.prompts[0])
        self.assertEqual(spec.query_type, "feature_benchmark")
        self.assertIn("BYD", spec.manufacturers)
        self.assertIn("腾势N7", spec.vehicle_models)
        self.assertIn("NOA", spec.features)
        self.assertEqual(spec.missing_slots, [])

    def test_hybrid_parser_can_disable_llm_stage(self) -> None:
        spec = IntelligentDrivingGoalParser().parse(
            "对比蔚来和极氪的ACC和LCC",
            use_llm=False,
            llm_response={"features": ["NOA"]},
        )

        self.assertEqual(spec.parser["type"], "rules_only")
        self.assertEqual(spec.features, ["ACC", "LCC"])

    def test_task_spec_from_dict_upgrades_legacy_flat_payload(self) -> None:
        spec = IntelligentDrivingGoalParser().parse(
            "ignored",
            llm_response={
                "manufacturers": ["Legacy OEM"],
                "features": ["NOA"],
                "output_format": "json",
            },
            llm_overrides_rules=True,
        )

        payload = spec.to_dict()
        self.assertIn("scope", payload)
        self.assertNotIn("manufacturers", payload)
        self.assertEqual(payload["scope"]["manufacturers"], ["Legacy OEM"])
        self.assertEqual(payload["deliverables"][0]["type"], "json")


if __name__ == "__main__":
    unittest.main()
