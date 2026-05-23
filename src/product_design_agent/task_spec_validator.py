from __future__ import annotations

"""TaskSpec 合理性校验器。

调用位置和数据流顺序:
    1. Goal Parser 阶段:
       `IntelligentDrivingGoalParser.parse(...)` 把用户自然语言解析成 `TaskSpec`。
    2. Validator 阶段:
       `TaskSpecValidator.validate(spec)` 对结构、字段取值、依赖关系和执行约束做校验。
       这个文件先只提供独立能力，暂不接入主流程；后续会由 Planner 或 State Manager 统一调用。
    3. Planner 阶段:
       如果校验结果没有 error，Planner 才根据 `scope`、`query_type`、`deliverables`
       生成任务图；如果存在 error，应先进入澄清或修复流程。
    4. State 管理阶段:
       后续接入状态管理时，会把校验结果写入 run state，便于恢复、追踪和调试。

设计原则:
    - error: 会阻止任务继续执行的问题，例如缺少厂家/功能、非法 schema version、运行预算无效。
    - warning: 不一定阻止执行，但会影响结果质量的问题，例如证据来源较少、未要求引用。
    - 不做外部事实判断: Validator 只校验 spec 的结构和执行合理性，不判断厂家功能事实是否真实。
"""

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from .intelligent_driving_goal_parser import (
    BenchmarkScope,
    Deliverable,
    EvidencePolicy,
    RuntimeConstraints,
    SuccessCriteria,
    TaskSpec,
)

Severity = Literal["error", "warning"]


@dataclass(slots=True)
class ValidationIssue:
    """单条校验问题。

    字段说明:
        severity: 问题严重程度。`error` 表示阻止进入 Planner，`warning` 表示可继续但有风险。
        field: 问题所在字段路径，例如 `scope.features`。
        message: 面向开发者和用户的中文问题说明。
        suggestion: 可选修复建议，用于后续 Recovery Policy 或澄清问题生成。
    """

    severity: Severity
    field: str
    message: str
    suggestion: str | None = None


@dataclass(slots=True)
class ValidationResult:
    """TaskSpec 校验结果。

    字段说明:
        valid: 是否可以进入 Planner。只有没有 error 时才为 `True`。
        issues: 全部校验问题，包含 error 和 warning。
        normalized_spec: 已转换为 `TaskSpec` 的对象，方便后续调用方复用。
    """

    valid: bool
    issues: list[ValidationIssue] = field(default_factory=list)
    normalized_spec: TaskSpec | None = None

    @property
    def errors(self) -> list[ValidationIssue]:
        """返回所有 error 级别问题。

        返回:
            `severity == "error"` 的问题列表。
        """
        return [issue for issue in self.issues if issue.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        """返回所有 warning 级别问题。

        返回:
            `severity == "warning"` 的问题列表。
        """
        return [issue for issue in self.issues if issue.severity == "warning"]

    def to_dict(self) -> dict[str, Any]:
        """把校验结果转换为可 JSON 序列化的字典。

        返回:
            包含 valid、issues 和 normalized_spec 的字典。
        """
        return {
            "valid": self.valid,
            "issues": [
                {
                    "severity": issue.severity,
                    "field": issue.field,
                    "message": issue.message,
                    "suggestion": issue.suggestion,
                }
                for issue in self.issues
            ],
            "normalized_spec": self.normalized_spec.to_dict() if self.normalized_spec else None,
        }


class TaskSpecValidator:
    """校验智能驾驶对标 TaskSpec 是否足够合理，可以进入后续规划。

    主要校验:
        - schema version、domain、intent、query_type 是否在允许范围内。
        - scope 是否包含执行所需的厂家、车型、功能、地区、时间和维度。
        - evidence_policy 是否能保障关键结论可引用、来源可信。
        - runtime_constraints 是否是正数，且不会明显过小。
        - deliverables 是否至少包含一个可生成的交付物。
        - success_criteria 是否和 scope、deliverables 保持一致。
    """

    allowed_version = "task-spec/v1"
    allowed_domain = "intelligent_driving_feature_benchmark"
    allowed_intents = {
        "query_intelligent_driving_feature_status",
        "produce_structured_benchmark",
        "clarify_intelligent_driving_query",
    }
    allowed_query_types = {
        "feature_benchmark",
        "market_scan",
        "manufacturer_feature_lookup",
        "feature_market_lookup",
        "clarification_needed",
    }
    allowed_regions = {"中国", "欧洲", "美国", "全球"}
    allowed_time_ranges = {"latest"}
    allowed_dimensions = {
        "availability",
        "scenario",
        "hardware",
        "software_version",
        "price_package",
        "limitations",
        "evidence",
    }
    allowed_deliverable_types = {"markdown_report", "table", "json", "ppt_outline"}
    required_official_sources = {
        "official_website",
        "official_press_release",
        "official_user_manual",
        "official_app_page",
        "regulatory_filing",
    }

    def validate(self, spec: TaskSpec | dict[str, Any]) -> ValidationResult:
        """校验 TaskSpec 或字典形式的 task spec。

        参数:
            spec: `TaskSpec` 实例，或从 JSON 读取出的字典。传入字典时会先调用
                `TaskSpec.from_dict()` 做结构升级和类型恢复。

        返回:
            `ValidationResult`。当 `valid=False` 时，调用方不应直接进入 Planner。
        """
        normalized_spec = self._coerce_spec(spec)
        issues: list[ValidationIssue] = []
        self._validate_identity(normalized_spec, issues)
        self._validate_scope(normalized_spec.query_type, normalized_spec.scope, issues)
        self._validate_evidence_policy(normalized_spec.evidence_policy, issues)
        self._validate_runtime_constraints(normalized_spec.runtime_constraints, issues)
        self._validate_deliverables(normalized_spec.deliverables, issues)
        self._validate_success_criteria(normalized_spec.success_criteria, normalized_spec, issues)
        self._validate_missing_slots(normalized_spec, issues)
        return ValidationResult(
            valid=not any(issue.severity == "error" for issue in issues),
            issues=issues,
            normalized_spec=normalized_spec,
        )

    def _coerce_spec(self, spec: TaskSpec | dict[str, Any]) -> TaskSpec:
        """把输入统一转换为 `TaskSpec`。

        参数:
            spec: `TaskSpec` 实例或字典。

        返回:
            可供校验的 `TaskSpec`。

        异常:
            TypeError: 当输入不是 `TaskSpec` 或字典时抛出。
        """
        if isinstance(spec, TaskSpec):
            return spec
        if isinstance(spec, dict):
            return TaskSpec.from_dict(spec)
        raise TypeError("spec 必须是 TaskSpec 或 dict。")

    def _validate_identity(self, spec: TaskSpec, issues: list[ValidationIssue]) -> None:
        """校验顶层身份字段。

        参数:
            spec: 待校验任务描述。
            issues: 问题收集列表，会在函数内追加问题。

        返回:
            无返回值。
        """
        if spec.version != self.allowed_version:
            self._add_error(issues, "version", f"不支持的 spec version: {spec.version}。", f"请使用 {self.allowed_version}。")
        if spec.domain != self.allowed_domain:
            self._add_error(issues, "domain", f"不支持的任务领域: {spec.domain}。", f"请使用 {self.allowed_domain}。")
        if not spec.raw_query.strip():
            self._add_error(issues, "raw_query", "原始查询为空。", "请保留用户原始自然语言需求。")
        if spec.intent not in self.allowed_intents:
            self._add_error(issues, "intent", f"未知 intent: {spec.intent}。", "请使用允许的 intent 枚举值。")
        if spec.query_type not in self.allowed_query_types:
            self._add_error(issues, "query_type", f"未知 query_type: {spec.query_type}。", "请使用允许的 query_type 枚举值。")

    def _validate_scope(self, query_type: str, scope: BenchmarkScope, issues: list[ValidationIssue]) -> None:
        """校验对标范围是否足以支撑任务执行。

        参数:
            query_type: 查询类型。
            scope: 对标范围。
            issues: 问题收集列表，会在函数内追加问题。

        返回:
            无返回值。
        """
        if query_type in {"feature_benchmark", "manufacturer_feature_lookup"} and not scope.manufacturers:
            self._add_error(issues, "scope.manufacturers", "该查询类型缺少目标厂家。", "请指定至少一个厂家或把任务改成 market_scan。")
        if query_type in {"feature_benchmark", "manufacturer_feature_lookup", "feature_market_lookup"} and not scope.features:
            self._add_error(issues, "scope.features", "该查询类型缺少目标智能驾驶功能。", "请指定 NOA、AEB、APA 等功能。")
        if query_type == "market_scan" and not scope.features:
            self._add_error(issues, "scope.features", "市场扫描任务缺少要扫描的功能。", "请指定需要扫描覆盖情况的功能。")
        if query_type == "clarification_needed" and not scope.features and not scope.manufacturers and not scope.vehicle_models:
            self._add_warning(issues, "scope", "当前 spec 信息过少，只能进入澄清流程。", "请向用户追问厂家范围和目标功能。")
        if scope.region not in self.allowed_regions:
            self._add_warning(issues, "scope.region", f"未识别的地区: {scope.region}。", "请确认该地区是否需要额外法规或市场规则。")
        if not self._is_valid_time_range(scope.time_range):
            self._add_error(issues, "scope.time_range", f"非法时间范围: {scope.time_range}。", "请使用 latest、YYYY、YYYY-H1 或 YYYY-H2。")
        if not scope.comparison_dimensions:
            self._add_error(issues, "scope.comparison_dimensions", "缺少对标维度。", "请至少包含 availability、scenario 或 evidence。")
        unknown_dimensions = [item for item in scope.comparison_dimensions if item not in self.allowed_dimensions]
        if unknown_dimensions:
            self._add_warning(
                issues,
                "scope.comparison_dimensions",
                f"存在未登记的对标维度: {', '.join(unknown_dimensions)}。",
                "如为新维度，请在 Planner 和 Report Writer 中同步支持。",
            )

    def _validate_evidence_policy(self, policy: EvidencePolicy, issues: list[ValidationIssue]) -> None:
        """校验证据策略是否能支撑可信报告。

        参数:
            policy: 证据策略。
            issues: 问题收集列表，会在函数内追加问题。

        返回:
            无返回值。
        """
        if not policy.allowed_sources:
            self._add_error(issues, "evidence_policy.allowed_sources", "允许来源为空。", "请至少允许一种官方或监管来源。")
        if policy.min_sources_per_target < 1:
            self._add_error(issues, "evidence_policy.min_sources_per_target", "每个目标的最少来源数必须大于等于 1。", "建议设置为 1 或更高。")
        if policy.require_official_source and not set(policy.allowed_sources).intersection(self.required_official_sources):
            self._add_error(
                issues,
                "evidence_policy.allowed_sources",
                "要求官方来源，但 allowed_sources 中没有官方来源类型。",
                "请加入 official_website、official_press_release、official_user_manual、official_app_page 或 regulatory_filing。",
            )
        if not policy.citation_required:
            self._add_warning(issues, "evidence_policy.citation_required", "当前未要求引用来源。", "智能驾驶功能结论建议强制引用。")
        overlap = sorted(set(policy.allowed_sources).intersection(policy.disallowed_sources))
        if overlap:
            self._add_error(
                issues,
                "evidence_policy",
                f"同一来源同时出现在允许和禁止列表中: {', '.join(overlap)}。",
                "请从其中一个列表移除冲突来源。",
            )

    def _validate_runtime_constraints(self, constraints: RuntimeConstraints, issues: list[ValidationIssue]) -> None:
        """校验运行约束是否为可执行的正数配置。

        参数:
            constraints: 运行约束。
            issues: 问题收集列表，会在函数内追加问题。

        返回:
            无返回值。
        """
        numeric_fields = {
            "max_runtime_minutes": constraints.max_runtime_minutes,
            "max_tool_calls": constraints.max_tool_calls,
            "max_llm_calls": constraints.max_llm_calls,
            "max_sources_per_manufacturer": constraints.max_sources_per_manufacturer,
            "max_retries_per_step": constraints.max_retries_per_step,
            "timeout_per_tool_call_seconds": constraints.timeout_per_tool_call_seconds,
        }
        for field_name, value in numeric_fields.items():
            if value < 0:
                self._add_error(issues, f"runtime_constraints.{field_name}", f"{field_name} 不能为负数。", "请设置为 0 或正整数。")
        if constraints.max_runtime_minutes == 0:
            self._add_error(issues, "runtime_constraints.max_runtime_minutes", "最大运行时间不能为 0。", "请设置为至少 1 分钟。")
        if constraints.max_tool_calls == 0:
            self._add_error(issues, "runtime_constraints.max_tool_calls", "最大工具调用次数不能为 0。", "请设置为至少 1 次。")
        if constraints.timeout_per_tool_call_seconds < 5:
            self._add_warning(issues, "runtime_constraints.timeout_per_tool_call_seconds", "单次工具超时时间偏短。", "网页查询建议至少 5 秒以上。")

    def _validate_deliverables(self, deliverables: list[Deliverable], issues: list[ValidationIssue]) -> None:
        """校验交付物配置。

        参数:
            deliverables: 交付物列表。
            issues: 问题收集列表，会在函数内追加问题。

        返回:
            无返回值。
        """
        if not deliverables:
            self._add_error(issues, "deliverables", "缺少交付物定义。", "请至少定义一个 markdown_report、table、json 或 ppt_outline。")
            return
        for index, deliverable in enumerate(deliverables):
            prefix = f"deliverables[{index}]"
            if deliverable.type not in self.allowed_deliverable_types:
                self._add_error(issues, f"{prefix}.type", f"不支持的交付物类型: {deliverable.type}。", "请使用 markdown_report、table、json 或 ppt_outline。")
            if not deliverable.filename.strip():
                self._add_error(issues, f"{prefix}.filename", "交付物文件名为空。", "请提供可写入的文件名。")
            if not deliverable.language.strip():
                self._add_error(issues, f"{prefix}.language", "交付物语言为空。", "请提供 zh-CN 或其他语言代码。")
            if deliverable.type in {"markdown_report", "ppt_outline"} and not deliverable.sections:
                self._add_warning(issues, f"{prefix}.sections", "报告类交付物没有章节定义。", "建议补充 executive_summary、benchmark_table 等章节。")

    def _validate_success_criteria(
        self,
        criteria: SuccessCriteria,
        spec: TaskSpec,
        issues: list[ValidationIssue],
    ) -> None:
        """校验成功标准和任务范围、交付物是否一致。

        参数:
            criteria: 成功标准。
            spec: 完整任务描述。
            issues: 问题收集列表，会在函数内追加问题。

        返回:
            无返回值。
        """
        if criteria.required_manufacturer_count is not None and criteria.required_manufacturer_count < 0:
            self._add_error(issues, "success_criteria.required_manufacturer_count", "厂家数量要求不能为负数。", "请设置为 None、0 或正整数。")
        if criteria.required_manufacturer_count and spec.scope.manufacturers:
            if criteria.required_manufacturer_count > len(spec.scope.manufacturers):
                self._add_warning(
                    issues,
                    "success_criteria.required_manufacturer_count",
                    "成功标准要求的厂家数量大于当前 scope 中的厂家数量。",
                    "请补充厂家列表，或降低 required_manufacturer_count。",
                )
        missing_dimensions = [item for item in criteria.required_dimensions if item not in spec.scope.comparison_dimensions]
        if missing_dimensions:
            self._add_warning(
                issues,
                "success_criteria.required_dimensions",
                f"成功标准要求的维度未出现在 scope 中: {', '.join(missing_dimensions)}。",
                "请把这些维度加入 scope.comparison_dimensions。",
            )
        has_table = any(deliverable.type == "table" for deliverable in spec.deliverables)
        has_report_with_table = any(
            deliverable.type in {"markdown_report", "ppt_outline"} and "benchmark_table" in deliverable.sections
            for deliverable in spec.deliverables
        )
        if criteria.require_benchmark_table and not has_table and not has_report_with_table:
            self._add_error(
                issues,
                "success_criteria.require_benchmark_table",
                "成功标准要求对标表，但交付物中没有 table，也没有包含 benchmark_table 章节的报告。",
                "请增加 table 交付物或在报告章节中加入 benchmark_table。",
            )

    def _validate_missing_slots(self, spec: TaskSpec, issues: list[ValidationIssue]) -> None:
        """校验缺失槽位和 query_type 是否一致。

        参数:
            spec: 完整任务描述。
            issues: 问题收集列表，会在函数内追加问题。

        返回:
            无返回值。
        """
        if spec.query_type == "clarification_needed" and not spec.missing_slots:
            self._add_warning(issues, "missing_slots", "query_type 表示需要澄清，但 missing_slots 为空。", "请补充需要追问的槽位。")
        if spec.query_type != "clarification_needed" and spec.missing_slots:
            self._add_warning(issues, "missing_slots", "当前任务仍存在缺失槽位。", "建议先澄清缺失信息，或确认这些槽位不是执行必需。")

    def _is_valid_time_range(self, value: str) -> bool:
        """判断时间范围格式是否合法。

        参数:
            value: 待检查的时间范围。

        返回:
            合法时返回 `True`，否则返回 `False`。
        """
        return value in self.allowed_time_ranges or bool(re.fullmatch(r"20[2-3][0-9](?:-H[12])?", value))

    def _add_error(
        self,
        issues: list[ValidationIssue],
        field: str,
        message: str,
        suggestion: str | None = None,
    ) -> None:
        """追加 error 级别问题。

        参数:
            issues: 问题收集列表。
            field: 问题字段路径。
            message: 问题说明。
            suggestion: 可选修复建议。

        返回:
            无返回值。
        """
        issues.append(ValidationIssue("error", field, message, suggestion))

    def _add_warning(
        self,
        issues: list[ValidationIssue],
        field: str,
        message: str,
        suggestion: str | None = None,
    ) -> None:
        """追加 warning 级别问题。

        参数:
            issues: 问题收集列表。
            field: 问题字段路径。
            message: 问题说明。
            suggestion: 可选修复建议。

        返回:
            无返回值。
        """
        issues.append(ValidationIssue("warning", field, message, suggestion))
