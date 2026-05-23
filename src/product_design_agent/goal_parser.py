from __future__ import annotations

import re

from .models import ProductGoal


class GoalParser:
    """Turns a raw product-design request into stable execution inputs."""

    _artifact_keywords = {
        "prd": "PRD",
        "原型": "Prototype spec",
        "prototype": "Prototype spec",
        "用户旅程": "User journey",
        "journey": "User journey",
        "流程": "User flow",
        "wireframe": "Wireframe spec",
        "线框": "Wireframe spec",
        "测试": "Validation plan",
        "验证": "Validation plan",
        "validation": "Validation plan",
    }

    def parse(self, request: str) -> ProductGoal:
        normalized = " ".join(request.strip().split())
        if not normalized:
            raise ValueError("A product design goal is required.")

        product_name = self._extract_product_name(normalized)
        audience = self._extract_audience(normalized)
        constraints = self._extract_constraints(normalized)
        artifacts = self._extract_artifacts(normalized)

        return ProductGoal(
            raw=normalized,
            product_name=product_name,
            objective=normalized,
            audience=audience,
            constraints=constraints,
            requested_artifacts=artifacts,
        )

    def _extract_product_name(self, request: str) -> str:
        patterns = (
            r"(?:设计|制作|打造|build|design)\s*(?:一个|一款|an?|the)?\s*([^，。,.;:]{2,40}?)(?:产品|应用|app|平台|工具)",
            r"(?:for|面向)\s*([^，。,.;:]{2,40}?)(?:的)?\s*([^，。,.;:]{2,30}?)(?:app|应用|工具|平台)",
        )
        for pattern in patterns:
            match = re.search(pattern, request, flags=re.IGNORECASE)
            if match:
                candidate = " ".join(part for part in match.groups() if part)
                return candidate.strip(" 的")
        return "Product Design Concept"

    def _extract_audience(self, request: str) -> str:
        patterns = (
            r"(?:为)\s*([^，。,.;:]{2,40}?)(?:设计|打造|制作)",
            r"(?:面向|给|服务于)\s*([^，。,.;:]{2,40})",
            r"(?:for)\s+([^,.;:]{2,40})",
            r"(?:用户是|目标用户[:：]?)\s*([^，。,.;:]{2,40})",
        )
        for pattern in patterns:
            match = re.search(pattern, request, flags=re.IGNORECASE)
            if match:
                return match.group(1).strip()
        return "primary target users"

    def _extract_constraints(self, request: str) -> list[str]:
        fragments = re.split(r"[，,。.;；]", request)
        markers = ("必须", "需要", "不能", "避免", "约束", "预算", "合规", "mobile", "web")
        return [fragment.strip() for fragment in fragments if any(marker in fragment.lower() for marker in markers)]

    def _extract_artifacts(self, request: str) -> list[str]:
        found = {
            artifact
            for keyword, artifact in self._artifact_keywords.items()
            if keyword.lower() in request.lower()
        }
        return sorted(found)
