from __future__ import annotations

"""智能驾驶 Research Planner。

调用位置和数据流顺序:
    1. User Query:
       用户输入自然语言需求，例如“对比华为 ADS、小鹏 XNGP、理想 AD Max 的城市 NOA”。
    2. TaskSpecParser:
       前置解析器把自然语言转换为结构化 `TaskSpec`，并完成厂家、功能、地区、时间范围等归一化。
    3. TaskSpecValidator:
       前置校验器确认 `TaskSpec` 合理，没有阻止执行的 error。
    4. Planner:
       本文件的 `build_research_plan(task_spec, task_id)` 只根据已校验的 `TaskSpec`
       生成结构化 `ResearchPlan`。
    5. Executor:
       后续 Executor 会消费 `ResearchPlan.steps`，逐步调用搜索、网页读取、信息抽取、
       证据校验、对比矩阵构建、覆盖率评估和报告生成工具。

边界说明:
    - Planner 不读取网页。
    - Planner 不调用真实搜索工具。
    - Planner 不调用真实 LLM。
    - Planner 不生成最终报告。
    - Planner 只生成可执行计划和全局约束。

实现说明:
    当前运行环境未安装 Pydantic v2，因此这里使用标准库 dataclass 实现；
    字段、类型和 JSON 输出仍按用户要求的 Pydantic 风格结构设计。
"""

import json
from dataclasses import asdict, dataclass, field
from hashlib import sha1
from typing import Any, Literal


TaskType = Literal[
    "competitor_benchmark",
    "single_feature_research",
    "evidence_extraction",
    "report_generation",
]
DeliverableType = Literal["markdown_report", "table", "json", "ppt_outline"]
ActionType = Literal[
    "search_sources",
    "read_source",
    "extract_feature_profile",
    "verify_evidence",
    "build_comparison_matrix",
    "evaluate_coverage",
    "generate_report",
]
StepStatus = Literal["pending", "running", "completed", "failed", "skipped"]


@dataclass(slots=True)
class BenchmarkScope:
    """研究范围，描述本次 ResearchPlan 要覆盖的对象和维度。

    字段说明:
        manufacturers: 目标厂家或方案方。Planner 用它生成每个厂家的调研步骤。
        vehicle_models: 目标车型。为空时表示厂家/方案级对标，不限定具体车型。
        features: 目标智能驾驶功能。Planner 用它确定抽取画像的功能范围。
        region: 目标市场区域。Planner 会把它传给搜索和抽取步骤。
        time_range: 时间范围。Planner 会把它传给搜索步骤，便于 Executor 限定资料时效。
        comparison_dimensions: 对比维度。Planner 会把它作为抽取和矩阵构建的 required fields。
    """

    manufacturers: list[str] = field(default_factory=list)
    vehicle_models: list[str] = field(default_factory=list)
    features: list[str] = field(default_factory=list)
    region: str = "中国"
    time_range: str = "latest"
    comparison_dimensions: list[str] = field(default_factory=list)


@dataclass(slots=True)
class EvidencePolicy:
    """证据策略，告诉 Planner 后续工具应优先查找和验证哪些来源。

    字段说明:
        allowed_sources: 允许来源类型，例如官网、官方新闻稿、用户手册。
        disallowed_sources: 禁止来源类型，例如论坛、自媒体、无引用博客。
        citation_required: 是否要求引用。为真时 Planner 必须生成证据校验或覆盖率评估步骤。
        require_official_source: 是否要求官方来源。为真时搜索步骤 target 和 description 会体现官方来源。
        min_sources_per_target: 每个目标至少需要多少条来源。Planner 会传给搜索/读取步骤。
    """

    allowed_sources: list[str] = field(default_factory=list)
    disallowed_sources: list[str] = field(default_factory=list)
    citation_required: bool = True
    require_official_source: bool = True
    min_sources_per_target: int = 1


@dataclass(slots=True)
class RuntimeConstraints:
    """运行约束，Planner 原样传递给 ResearchPlan 的全局约束。

    字段说明:
        max_runtime_minutes: 最大运行分钟数。
        max_tool_calls: 最大工具调用次数。
        max_sources_per_target: 每个厂家/目标最多保留多少来源。
        max_retries_per_step: 单步骤最大重试次数。
        timeout_per_tool_call_seconds: 单次工具调用超时时间。
    """

    max_runtime_minutes: int = 20
    max_tool_calls: int = 50
    max_sources_per_target: int = 5
    max_retries_per_step: int = 2
    timeout_per_tool_call_seconds: int = 30


@dataclass(slots=True)
class SuccessCriteria:
    """成功标准，影响 Planner 是否生成矩阵、证据校验和覆盖率评估步骤。

    字段说明:
        required_target_count: 期望覆盖目标数量。Planner 会放入覆盖率评估 target。
        required_dimensions: 必须覆盖的对比维度。Planner 会作为抽取步骤 required_fields。
        require_all_targets_covered: 是否要求覆盖所有目标厂家。
        require_benchmark_table: 是否要求横向对比表。为真时 Planner 必须生成矩阵步骤。
        require_citations_for_key_claims: 是否要求关键结论有引用。
        allow_missing_with_reason: 是否允许缺失信息但说明原因。
        textual_criteria: 自然语言成功标准，原样传递给 evaluate_coverage。
    """

    required_target_count: int | None = None
    required_dimensions: list[str] = field(default_factory=list)
    require_all_targets_covered: bool = True
    require_benchmark_table: bool = True
    require_citations_for_key_claims: bool = True
    allow_missing_with_reason: bool = True
    textual_criteria: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Deliverable:
    """交付物要求，影响最后的 generate_report 步骤。

    字段说明:
        type: 交付物类型，决定 expected_output_schema。
        filename: 输出文件名，Executor 后续会按此落盘。
        language: 输出语言。
        include_benchmark_table: 是否在交付物中包含对标表。
        include_executive_summary: 是否包含管理摘要。
        include_citations: 是否包含引用。
        sections: 报告章节列表。
    """

    type: DeliverableType = "markdown_report"
    filename: str = "competitor_report.md"
    language: str = "zh-CN"
    include_benchmark_table: bool = True
    include_executive_summary: bool = True
    include_citations: bool = True
    sections: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TaskSpec:
    """Planner 的输入对象。

    字段说明:
        version: 输入 spec 版本。
        domain: 任务领域。
        raw_query: 用户原始查询，用于计划 objective 和 trace。
        intent_summary: 归一化后的意图摘要。
        task_type: 任务类型，决定 Planner 使用哪套步骤模板。
        scope: 研究范围。
        evidence_policy: 证据策略。
        runtime_constraints: 运行约束。
        success_criteria: 成功标准。
        deliverables: 交付物要求。
        missing_slots: 缺失槽位。通常 validator 应在 Planner 前处理。
        parser: 解析元数据，原样传入 plan 的 global constraints。
    """

    version: str
    domain: str
    raw_query: str
    intent_summary: str
    task_type: TaskType
    scope: BenchmarkScope
    evidence_policy: EvidencePolicy
    runtime_constraints: RuntimeConstraints
    success_criteria: SuccessCriteria
    deliverables: list[Deliverable]
    missing_slots: list[str] = field(default_factory=list)
    parser: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TaskSpec":
        """从字典构造 Planner TaskSpec。

        参数:
            payload: 与用户给定 schema 对齐的 task spec 字典。

        返回:
            `TaskSpec` 实例，嵌套字段会恢复成对应 dataclass。
        """
        return cls(
            version=payload["version"],
            domain=payload["domain"],
            raw_query=payload["raw_query"],
            intent_summary=payload["intent_summary"],
            task_type=payload["task_type"],
            scope=BenchmarkScope(**payload["scope"]),
            evidence_policy=EvidencePolicy(**payload["evidence_policy"]),
            runtime_constraints=RuntimeConstraints(**payload["runtime_constraints"]),
            success_criteria=SuccessCriteria(**payload["success_criteria"]),
            deliverables=[Deliverable(**item) for item in payload["deliverables"]],
            missing_slots=list(payload.get("missing_slots", [])),
            parser=dict(payload.get("parser", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        """转换为可 JSON 序列化的字典。

        返回:
            包含完整 TaskSpec 字段的字典。
        """
        return asdict(self)


@dataclass(slots=True)
class PlanStep:
    """ResearchPlan 中的一步可执行动作。

    字段说明:
        step_id: 连续递增步骤 ID，从 1 开始。
        action_type: 动作类型，Executor 后续据此选择工具。
        description: 中文步骤说明。
        target: 该步骤的目标参数，例如厂家、功能、来源限制。
        required_fields: 该步骤必须产出的字段。
        tool_hint: 工具提示，不绑定真实工具，只给 Executor 选择工具用。
        expected_output: 期望输出说明。
        expected_output_schema: 期望输出 schema 名称。
        depends_on: 依赖的已存在 step_id。
        status: 执行状态，Planner 默认置为 pending。
    """

    step_id: int
    action_type: ActionType
    description: str
    target: dict[str, Any]
    required_fields: list[str]
    tool_hint: str | None
    expected_output: str
    expected_output_schema: str | None
    depends_on: list[int] = field(default_factory=list)
    status: StepStatus = "pending"


@dataclass(slots=True)
class ResearchPlan:
    """Planner 的输出对象。

    字段说明:
        plan_id: 计划 ID，基于 task_id 和任务内容稳定生成。
        task_id: 外部任务 ID；未传入时由 Planner 生成。
        task_type: 任务类型。
        objective: 计划目标，来自 intent_summary 或 raw_query。
        steps: 可执行步骤列表。
        global_constraints: 全局约束，包含证据策略、运行约束、成功标准和交付物要求。
    """

    plan_id: str
    task_id: str
    task_type: str
    objective: str
    steps: list[PlanStep]
    global_constraints: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """转换为可 JSON 序列化的字典。

        返回:
            包含 ResearchPlan 全部字段的字典。
        """
        return asdict(self)

    def to_json(self) -> str:
        """转换为格式化 JSON 字符串。

        返回:
            保留中文字符的 ResearchPlan JSON。
        """
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)


class _StepBuilder:
    """内部步骤构造器，负责保证 step_id 连续递增。

    参数:
        无外部参数，初始化后通过 `add(...)` 追加步骤。
    """

    def __init__(self) -> None:
        self.steps: list[PlanStep] = []

    def add(
        self,
        action_type: ActionType,
        description: str,
        target: dict[str, Any],
        required_fields: list[str],
        tool_hint: str | None,
        expected_output: str,
        expected_output_schema: str | None,
        depends_on: list[int] | None = None,
    ) -> int:
        """追加计划步骤并返回新步骤 ID。

        参数:
            action_type: 动作类型。
            description: 中文步骤说明。
            target: 步骤目标参数。
            required_fields: 必须产出的字段。
            tool_hint: 工具选择提示。
            expected_output: 期望输出说明。
            expected_output_schema: 期望输出 schema。
            depends_on: 依赖步骤 ID 列表。

        返回:
            新增步骤的 step_id。
        """
        step_id = len(self.steps) + 1
        self.steps.append(
            PlanStep(
                step_id=step_id,
                action_type=action_type,
                description=description,
                target=target,
                required_fields=required_fields,
                tool_hint=tool_hint,
                expected_output=expected_output,
                expected_output_schema=expected_output_schema,
                depends_on=depends_on or [],
            )
        )
        return step_id


def build_research_plan(task_spec: TaskSpec, task_id: str | None = None) -> ResearchPlan:
    """根据已校验的 TaskSpec 构建 ResearchPlan。

    参数:
        task_spec: 已通过前置校验和归一化的 Planner `TaskSpec`。
        task_id: 可选外部任务 ID。为空时 Planner 会基于任务内容生成稳定 ID。

    返回:
        可被 Executor 消费的结构化 `ResearchPlan`。
    """
    resolved_task_id = task_id or _stable_id("task", task_spec.raw_query)
    builder = _StepBuilder()
    if task_spec.task_type == "competitor_benchmark":
        _build_competitor_benchmark_steps(task_spec, builder)
    elif task_spec.task_type == "single_feature_research":
        _build_single_feature_research_steps(task_spec, builder)
    elif task_spec.task_type == "evidence_extraction":
        _build_evidence_extraction_steps(task_spec, builder)
    elif task_spec.task_type == "report_generation":
        _build_report_generation_steps(task_spec, builder)
    else:
        raise ValueError(f"不支持的 task_type: {task_spec.task_type}")

    return ResearchPlan(
        plan_id=_stable_id("plan", f"{resolved_task_id}:{task_spec.raw_query}:{len(builder.steps)}"),
        task_id=resolved_task_id,
        task_type=task_spec.task_type,
        objective=task_spec.intent_summary or task_spec.raw_query,
        steps=builder.steps,
        global_constraints=_build_global_constraints(task_spec),
    )


def validate_research_plan(plan: ResearchPlan) -> list[str]:
    """校验 ResearchPlan 的结构和关键业务约束。

    参数:
        plan: Planner 输出的 `ResearchPlan`。

    返回:
        错误信息列表。空列表表示计划结构合理。
    """
    errors: list[str] = []
    step_ids = [step.step_id for step in plan.steps]
    expected_ids = list(range(1, len(plan.steps) + 1))
    if step_ids != expected_ids:
        errors.append(f"step_id 必须从 1 开始连续递增，当前为 {step_ids}。")

    known_ids: set[int] = set()
    allowed_actions = set(ActionType.__args__)  # type: ignore[attr-defined]
    for step in plan.steps:
        if step.action_type not in allowed_actions:
            errors.append(f"step {step.step_id} 使用了非法 action_type: {step.action_type}。")
        for dependency in step.depends_on:
            if dependency not in known_ids:
                errors.append(f"step {step.step_id} 依赖非法或尚未出现的 step_id: {dependency}。")
        known_ids.add(step.step_id)

    constraints = plan.global_constraints
    success_criteria = constraints.get("success_criteria", {})
    evidence_policy = constraints.get("evidence_policy", {})
    scope = constraints.get("scope", {})
    action_types = [step.action_type for step in plan.steps]

    if plan.task_type == "competitor_benchmark":
        manufacturers = set(scope.get("manufacturers", []))
        planned_manufacturers = {
            step.target.get("manufacturer")
            for step in plan.steps
            if step.target.get("manufacturer") is not None
        }
        missing = sorted(manufacturers - planned_manufacturers)
        if missing:
            errors.append(f"competitor_benchmark 未覆盖所有 manufacturers: {', '.join(missing)}。")

    if success_criteria.get("require_benchmark_table") and "build_comparison_matrix" not in action_types:
        errors.append("success_criteria.require_benchmark_table=true，但计划缺少 build_comparison_matrix 步骤。")

    if evidence_policy.get("citation_required") and not (
        "verify_evidence" in action_types or "evaluate_coverage" in action_types
    ):
        errors.append("evidence_policy.citation_required=true，但计划缺少 verify_evidence 或 evaluate_coverage 步骤。")

    if "generate_report" not in action_types:
        errors.append("计划缺少 generate_report 步骤。")

    return errors


def _build_competitor_benchmark_steps(task_spec: TaskSpec, builder: _StepBuilder) -> None:
    """为 competitor_benchmark 任务生成厂家级调研步骤和汇总步骤。

    参数:
        task_spec: 已校验任务描述。
        builder: 步骤构造器。

    返回:
        无返回值，直接向 builder 追加步骤。
    """
    manufacturer_terminal_steps: list[int] = []
    for manufacturer in task_spec.scope.manufacturers:
        manufacturer_terminal_steps.append(_add_target_research_group(task_spec, builder, manufacturer))
    matrix_step = _add_matrix_step_if_needed(task_spec, builder, manufacturer_terminal_steps)
    coverage_step = _add_coverage_step(task_spec, builder, [matrix_step] if matrix_step else manufacturer_terminal_steps)
    _add_report_step(task_spec, builder, [coverage_step])


def _build_single_feature_research_steps(task_spec: TaskSpec, builder: _StepBuilder) -> None:
    """为 single_feature_research 任务生成单对象或单功能研究步骤。

    参数:
        task_spec: 已校验任务描述。
        builder: 步骤构造器。

    返回:
        无返回值，直接向 builder 追加步骤。
    """
    targets = task_spec.scope.manufacturers or ["feature_scope"]
    terminal_steps = [_add_target_research_group(task_spec, builder, target) for target in targets]
    matrix_step = _add_matrix_step_if_needed(task_spec, builder, terminal_steps)
    coverage_dependencies = [matrix_step] if matrix_step else terminal_steps
    coverage_step = _add_coverage_step(task_spec, builder, coverage_dependencies)
    _add_report_step(task_spec, builder, [coverage_step])


def _build_evidence_extraction_steps(task_spec: TaskSpec, builder: _StepBuilder) -> None:
    """为 evidence_extraction 任务生成读取、抽取和证据校验步骤。

    参数:
        task_spec: 已校验任务描述，假设资料来源已经存在。
        builder: 步骤构造器。

    返回:
        无返回值，直接向 builder 追加步骤。
    """
    targets = task_spec.scope.manufacturers or task_spec.scope.vehicle_models or ["existing_sources"]
    terminal_steps: list[int] = []
    for target_name in targets:
        read_step = builder.add(
            "read_source",
            f"读取已存在资料来源，目标: {target_name}",
            _base_target(task_spec, target_name) | {"source_mode": "existing_sources"},
            ["source_text", "source_metadata"],
            "source_reader",
            "已读取的来源正文和元数据",
            "SourceReadResult",
        )
        extract_step = builder.add(
            "extract_feature_profile",
            f"从已读取资料中抽取 {target_name} 的功能画像",
            _base_target(task_spec, target_name),
            _required_profile_fields(task_spec),
            "feature_profile_extractor",
            "结构化功能画像",
            "FeatureProfile",
            [read_step],
        )
        terminal_steps.append(_add_verify_step_if_needed(task_spec, builder, target_name, extract_step))
    matrix_step = _add_matrix_step_if_needed(task_spec, builder, terminal_steps)
    coverage_step = _add_coverage_step(task_spec, builder, [matrix_step] if matrix_step else terminal_steps)
    _add_report_step(task_spec, builder, [coverage_step])


def _build_report_generation_steps(task_spec: TaskSpec, builder: _StepBuilder) -> None:
    """为 report_generation 任务生成矩阵、覆盖率评估和报告步骤。

    参数:
        task_spec: 已校验任务描述，假设 evidence_store 或结构化数据已经存在。
        builder: 步骤构造器。

    返回:
        无返回值，直接向 builder 追加步骤。
    """
    dependencies: list[int] = []
    matrix_step = _add_matrix_step_if_needed(task_spec, builder, dependencies, source_mode="existing_structured_data")
    coverage_step = _add_coverage_step(task_spec, builder, [matrix_step] if matrix_step else dependencies)
    _add_report_step(task_spec, builder, [coverage_step])


def _add_target_research_group(task_spec: TaskSpec, builder: _StepBuilder, manufacturer: str) -> int:
    """为单个厂家或目标生成搜索、读取、抽取、校验步骤。

    参数:
        task_spec: 已校验任务描述。
        builder: 步骤构造器。
        manufacturer: 当前厂家或目标名称。

    返回:
        该目标研究组最后一个步骤的 step_id。
    """
    official_text = "官方来源" if task_spec.evidence_policy.require_official_source else "允许来源"
    search_step = builder.add(
        "search_sources",
        f"检索 {manufacturer} 关于 {', '.join(task_spec.scope.features)} 的{official_text}",
        _base_target(task_spec, manufacturer)
        | {
            "require_official_source": task_spec.evidence_policy.require_official_source,
            "allowed_sources": task_spec.evidence_policy.allowed_sources,
            "disallowed_sources": task_spec.evidence_policy.disallowed_sources,
            "max_sources_per_target": task_spec.runtime_constraints.max_sources_per_target,
            "min_sources_per_target": task_spec.evidence_policy.min_sources_per_target,
        },
        ["candidate_sources"],
        "official_source_search",
        "候选来源列表",
        "CandidateSourceList",
    )
    read_step = builder.add(
        "read_source",
        f"读取 {manufacturer} 的候选{official_text}",
        _base_target(task_spec, manufacturer)
        | {
            "max_sources_per_target": task_spec.runtime_constraints.max_sources_per_target,
            "timeout_seconds": task_spec.runtime_constraints.timeout_per_tool_call_seconds,
        },
        ["source_text", "source_metadata", "source_url"],
        "web_page_reader",
        "来源正文、元数据和 URL",
        "SourceReadResult",
        [search_step],
    )
    extract_step = builder.add(
        "extract_feature_profile",
        f"抽取 {manufacturer} 的功能画像和对标维度",
        _base_target(task_spec, manufacturer),
        _required_profile_fields(task_spec),
        "feature_profile_extractor",
        "厂家级结构化功能画像",
        "FeatureProfile",
        [read_step],
    )
    return _add_verify_step_if_needed(task_spec, builder, manufacturer, extract_step)


def _add_verify_step_if_needed(task_spec: TaskSpec, builder: _StepBuilder, target_name: str, dependency: int) -> int:
    """按证据策略决定是否追加 verify_evidence 步骤。

    参数:
        task_spec: 已校验任务描述。
        builder: 步骤构造器。
        target_name: 当前厂家或目标名称。
        dependency: 证据校验所依赖的抽取步骤 ID。

    返回:
        最后一个步骤 ID。如果不需要校验，则返回原 dependency。
    """
    if not (task_spec.evidence_policy.citation_required or task_spec.success_criteria.require_citations_for_key_claims):
        return dependency
    return builder.add(
        "verify_evidence",
        f"校验 {target_name} 的功能画像是否有有效证据和引用",
        _base_target(task_spec, target_name)
        | {
            "citation_required": task_spec.evidence_policy.citation_required,
            "require_official_source": task_spec.evidence_policy.require_official_source,
            "allowed_sources": task_spec.evidence_policy.allowed_sources,
            "disallowed_sources": task_spec.evidence_policy.disallowed_sources,
        },
        ["verified_claims", "citations", "missing_evidence"],
        "evidence_verifier",
        "已校验结论、引用和缺失证据清单",
        "VerifiedEvidenceSet",
        [dependency],
    )


def _add_matrix_step_if_needed(
    task_spec: TaskSpec,
    builder: _StepBuilder,
    dependencies: list[int],
    source_mode: str = "extracted_profiles",
) -> int | None:
    """根据成功标准和交付物要求决定是否生成对比矩阵步骤。

    参数:
        task_spec: 已校验任务描述。
        builder: 步骤构造器。
        dependencies: 矩阵构建依赖的步骤 ID。
        source_mode: 输入数据来源模式。

    返回:
        新增矩阵步骤 ID；如果不需要矩阵，则返回 `None`。
    """
    if not _requires_benchmark_table(task_spec):
        return None
    return builder.add(
        "build_comparison_matrix",
        "构建横向对比矩阵",
        {
            "source_mode": source_mode,
            "manufacturers": task_spec.scope.manufacturers,
            "vehicle_models": task_spec.scope.vehicle_models,
            "features": task_spec.scope.features,
            "comparison_dimensions": task_spec.scope.comparison_dimensions,
        },
        task_spec.scope.comparison_dimensions,
        "comparison_matrix_builder",
        "横向对比矩阵",
        "ComparisonMatrix",
        dependencies,
    )


def _add_coverage_step(task_spec: TaskSpec, builder: _StepBuilder, dependencies: list[int]) -> int:
    """生成覆盖率和完整性评估步骤。

    参数:
        task_spec: 已校验任务描述。
        builder: 步骤构造器。
        dependencies: 评估步骤依赖的步骤 ID。

    返回:
        新增 evaluate_coverage 步骤 ID。
    """
    return builder.add(
        "evaluate_coverage",
        "检查目标覆盖率、维度覆盖率和引用完整性",
        {
            "required_target_count": task_spec.success_criteria.required_target_count,
            "required_dimensions": task_spec.success_criteria.required_dimensions,
            "require_all_targets_covered": task_spec.success_criteria.require_all_targets_covered,
            "require_citations_for_key_claims": task_spec.success_criteria.require_citations_for_key_claims,
            "allow_missing_with_reason": task_spec.success_criteria.allow_missing_with_reason,
            "textual_criteria": task_spec.success_criteria.textual_criteria,
            "citation_required": task_spec.evidence_policy.citation_required,
            "manufacturers": task_spec.scope.manufacturers,
        },
        ["coverage_summary", "dimension_coverage", "citation_coverage", "missing_with_reason"],
        "coverage_evaluator",
        "覆盖率、维度完整性和引用完整性评估",
        "CoverageEvaluation",
        dependencies,
    )


def _add_report_step(task_spec: TaskSpec, builder: _StepBuilder, dependencies: list[int]) -> int:
    """生成最终交付物步骤。

    参数:
        task_spec: 已校验任务描述。
        builder: 步骤构造器。
        dependencies: 报告生成依赖的步骤 ID。

    返回:
        新增 generate_report 步骤 ID。
    """
    return builder.add(
        "generate_report",
        "根据已验证证据、对比矩阵和覆盖率评估生成最终交付物",
        {
            "deliverables": [asdict(deliverable) for deliverable in task_spec.deliverables],
            "language": task_spec.deliverables[0].language if task_spec.deliverables else "zh-CN",
            "include_citations": any(deliverable.include_citations for deliverable in task_spec.deliverables),
            "include_benchmark_table": any(deliverable.include_benchmark_table for deliverable in task_spec.deliverables),
        },
        ["final_deliverables"],
        "report_writer",
        "最终交付物文件",
        _deliverable_schema(task_spec.deliverables[0]) if task_spec.deliverables else "MarkdownReport",
        dependencies,
    )


def _base_target(task_spec: TaskSpec, manufacturer: str) -> dict[str, Any]:
    """构造厂家/目标级步骤通用 target。

    参数:
        task_spec: 已校验任务描述。
        manufacturer: 厂家或目标名称。

    返回:
        包含厂家、车型、功能、地区和时间范围的 target 字典。
    """
    return {
        "manufacturer": manufacturer,
        "vehicle_models": task_spec.scope.vehicle_models,
        "features": task_spec.scope.features,
        "region": task_spec.scope.region,
        "time_range": task_spec.scope.time_range,
    }


def _required_profile_fields(task_spec: TaskSpec) -> list[str]:
    """计算功能画像抽取步骤必须产出的字段。

    参数:
        task_spec: 已校验任务描述。

    返回:
        去重后的 required fields。
    """
    fields = [
        "manufacturer",
        "features",
        *task_spec.success_criteria.required_dimensions,
        *task_spec.scope.comparison_dimensions,
    ]
    return _dedupe(fields)


def _requires_benchmark_table(task_spec: TaskSpec) -> bool:
    """判断任务是否需要构建横向对比矩阵。

    参数:
        task_spec: 已校验任务描述。

    返回:
        需要矩阵时返回 `True`。
    """
    return task_spec.success_criteria.require_benchmark_table or any(
        deliverable.include_benchmark_table or deliverable.type == "table" for deliverable in task_spec.deliverables
    )


def _deliverable_schema(deliverable: Deliverable) -> str:
    """把交付物类型映射为 expected_output_schema。

    参数:
        deliverable: 交付物定义。

    返回:
        schema 名称字符串。
    """
    mapping = {
        "markdown_report": "MarkdownReport",
        "table": "ComparisonTable",
        "json": "StructuredJSON",
        "ppt_outline": "PPTOutline",
    }
    return mapping[deliverable.type]


def _build_global_constraints(task_spec: TaskSpec) -> dict[str, Any]:
    """构造 ResearchPlan 全局约束。

    参数:
        task_spec: 已校验任务描述。

    返回:
        Executor 后续可读取的全局约束字典。
    """
    return {
        "scope": asdict(task_spec.scope),
        "evidence_policy": asdict(task_spec.evidence_policy),
        "runtime_constraints": asdict(task_spec.runtime_constraints),
        "success_criteria": asdict(task_spec.success_criteria),
        "deliverables": [asdict(deliverable) for deliverable in task_spec.deliverables],
        "missing_slots": task_spec.missing_slots,
        "parser": task_spec.parser,
        "max_sources_per_target": task_spec.runtime_constraints.max_sources_per_target,
        "max_retries_per_step": task_spec.runtime_constraints.max_retries_per_step,
        "max_tool_calls": task_spec.runtime_constraints.max_tool_calls,
    }


def _stable_id(prefix: str, value: str) -> str:
    """根据文本生成稳定短 ID。

    参数:
        prefix: ID 前缀。
        value: 用于生成 hash 的文本。

    返回:
        形如 `prefix-xxxxxxxxxxxx` 的 ID。
    """
    digest = sha1(value.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{digest}"


def _dedupe(values: list[str]) -> list[str]:
    """保持顺序去重。

    参数:
        values: 候选字符串列表。

    返回:
        去重后的字符串列表。
    """
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        if value not in seen:
            output.append(value)
            seen.add(value)
    return output


EXAMPLE_TASK_SPEC: dict[str, Any] = {
    "version": "1.0",
    "domain": "intelligent_driving",
    "raw_query": "帮我对比华为 ADS、小鹏 XNGP、理想 AD Max 的城市 NOA，要求只用官方资料，输出表格和结论。",
    "intent_summary": "对比多个智能驾驶方案的城市 NOA 能力，并生成包含表格和结论的对标结果",
    "task_type": "competitor_benchmark",
    "scope": {
        "manufacturers": ["华为", "小鹏", "理想"],
        "vehicle_models": [],
        "features": ["城市 NOA"],
        "region": "中国",
        "time_range": "latest",
        "comparison_dimensions": ["支持车型", "开通城市", "功能边界", "ODD", "收费模式", "OTA版本", "官方来源"],
    },
    "evidence_policy": {
        "allowed_sources": ["official_website", "official_press_release", "official_user_manual", "official_app_page"],
        "disallowed_sources": ["forum", "self_media", "uncited_blog"],
        "citation_required": True,
        "require_official_source": True,
        "min_sources_per_target": 1,
    },
    "runtime_constraints": {
        "max_runtime_minutes": 20,
        "max_tool_calls": 50,
        "max_sources_per_target": 5,
        "max_retries_per_step": 2,
        "timeout_per_tool_call_seconds": 30,
    },
    "success_criteria": {
        "required_target_count": 3,
        "required_dimensions": ["支持车型", "开通城市", "功能边界", "ODD", "收费模式", "OTA版本", "官方来源"],
        "require_all_targets_covered": True,
        "require_benchmark_table": True,
        "require_citations_for_key_claims": True,
        "allow_missing_with_reason": True,
        "textual_criteria": ["覆盖所有目标厂商", "所有关键结论必须有官方来源引用", "输出横向对比表和结论"],
    },
    "deliverables": [
        {
            "type": "markdown_report",
            "filename": "competitor_report.md",
            "language": "zh-CN",
            "include_benchmark_table": True,
            "include_executive_summary": True,
            "include_citations": True,
            "sections": [
                "executive_summary",
                "benchmark_table",
                "company_profiles",
                "capability_comparison",
                "risks_and_limitations",
                "conclusion",
            ],
        }
    ],
    "missing_slots": [],
    "parser": {"confidence": 0.92, "normalized": True},
}


def main() -> None:
    """示例入口: 使用示例 TaskSpec 构建并打印 ResearchPlan JSON。

    返回:
        无返回值。函数会把 ResearchPlan JSON 打印到标准输出。
    """
    task_spec = TaskSpec.from_dict(EXAMPLE_TASK_SPEC)
    plan = build_research_plan(task_spec)
    errors = validate_research_plan(plan)
    if errors:
        raise SystemExit("\n".join(errors))
    print(plan.to_json())


if __name__ == "__main__":
    main()

