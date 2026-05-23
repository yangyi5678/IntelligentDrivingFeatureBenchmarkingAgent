from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol


@dataclass(slots=True)
class ParsedEntity:
    """从自然语言查询中抽取出的规范化实体。"""

    canonical: str
    matched_text: str


@dataclass(slots=True)
class EvidencePolicy:
    """证据策略，约束后续 Research/Tool 层可以使用哪些来源。

    字段说明:
        allowed_sources: 允许使用的来源类型。需要它是为了让查询 Agent 优先使用官网、
            官方新闻稿、用户手册、官方 App 页面、监管文件等高可信来源。
        disallowed_sources: 禁止使用的来源类型。需要它是为了避免论坛、无引用博客、
            自媒体等低可信来源污染功能对标结论。
        citation_required: 是否要求引用来源。需要它是为了让报告中的关键结论可追溯。
        min_sources_per_target: 每个目标厂家/车型至少需要多少条来源。需要它是为了避免
            单一孤证支撑重要判断。
        require_official_source: 是否必须包含官方来源。需要它是因为智能驾驶功能状态经常
            随 OTA 和配置变化，官方材料通常是优先级最高的证据。
    """

    allowed_sources: list[str] = field(
        default_factory=lambda: [
            "official_website",
            "official_press_release",
            "official_user_manual",
            "official_app_page",
            "regulatory_filing",
        ]
    )
    disallowed_sources: list[str] = field(default_factory=lambda: ["forum", "uncited_blog", "self_media"])
    citation_required: bool = True
    min_sources_per_target: int = 1
    require_official_source: bool = True


@dataclass(slots=True)
class RuntimeConstraints:
    """运行约束，限制 Executor 和 Tool Layer 的资源消耗。

    字段说明:
        max_runtime_minutes: 整个任务最大运行分钟数。需要它是为了防止开放式搜索无限执行。
        max_tool_calls: 最大工具调用次数。需要它是为了控制搜索、抓取和解析成本。
        max_llm_calls: 最大 LLM 调用次数。需要它是为了控制费用和延迟。
        max_sources_per_manufacturer: 每个厂家最多保留多少条来源。需要它是为了让证据足够
            但不淹没后续 Evaluator 和 Report Writer。
        max_retries_per_step: 单步骤最大重试次数。需要它是为了在工具失败时有恢复空间，
            同时避免反复失败拖垮整次任务。
        timeout_per_tool_call_seconds: 单次工具调用超时秒数。需要它是为了隔离慢网页、
            慢接口或异常网络。
    """

    max_runtime_minutes: int = 20
    max_tool_calls: int = 50
    max_llm_calls: int = 30
    max_sources_per_manufacturer: int = 5
    max_retries_per_step: int = 2
    timeout_per_tool_call_seconds: int = 30


@dataclass(slots=True)
class Deliverable:
    """交付物定义，告诉 Report Writer 最终要产出什么。

    字段说明:
        type: 交付物类型。需要它是为了决定生成 Markdown 报告、表格、JSON 或 PPT 大纲。
        filename: 输出文件名。需要它是为了让 Executor 能稳定落盘并让用户找到结果。
        language: 输出语言。需要它是为了控制报告表达语言，默认面向中文业务读者。
        sections: 报告章节。需要它是为了让 Report Writer 输出结构稳定、可评审。
    """

    type: Literal["markdown_report", "table", "json", "ppt_outline"] = "markdown_report"
    filename: str = "competitor_report.md"
    language: str = "zh-CN"
    sections: list[str] = field(
        default_factory=lambda: [
            "executive_summary",
            "benchmark_table",
            "company_profiles",
            "capability_comparison",
            "gaps_and_risks",
            "conclusion",
        ]
    )


@dataclass(slots=True)
class SuccessCriteria:
    """成功标准，供 Verifier/Evaluator 判断任务是否完成。

    字段说明:
        required_manufacturer_count: 期望覆盖的厂家数量。需要它是为了检查市场扫描类任务
            是否覆盖足够多目标。
        required_dimensions: 必须覆盖的对标维度。需要它是为了保证报告没有遗漏用户关心的
            硬件、软件版本、价格、限制、证据等维度。
        require_all_targets_covered: 是否要求所有目标厂家/车型都有结果。需要它是为了避免
            对标表只覆盖部分对象却被误判成功。
        require_benchmark_table: 是否必须生成对标表。需要它是因为本系统核心场景是厂家
            功能情况对标，表格是最适合比较的载体。
        require_citations_for_key_claims: 关键结论是否必须有引用。需要它是为了降低过时或
            未证实信息进入报告的风险。
        allow_missing_with_reason: 是否允许“缺失但说明原因”。需要它是因为某些厂家功能
            信息可能未公开，不能强行编造。
    """

    required_manufacturer_count: int | None = None
    required_dimensions: list[str] = field(default_factory=list)
    require_all_targets_covered: bool = True
    require_benchmark_table: bool = True
    require_citations_for_key_claims: bool = True
    allow_missing_with_reason: bool = True


@dataclass(slots=True)
class BenchmarkScope:
    """对标范围，描述本次查询到底比较谁、比较什么、在哪个范围内比较。

    字段说明:
        manufacturers: 目标厂家列表。需要它是为了让 Planner 知道要为哪些厂家建查询任务。
        vehicle_models: 目标车型列表。需要它是为了支持车型级功能差异，例如同一厂家不同
            车型的硬件和 NOA 可用范围不同。
        features: 目标智能驾驶功能列表。需要它是为了明确查询 ACC、LCC、NOA、AEB、
            APA 等具体能力。
        region: 目标市场/地区。需要它是因为同一功能在中国、欧洲、美国的法规、可用性、
            命名和发布时间可能不同。
        time_range: 时间范围。需要它是因为智能驾驶能力会随 OTA 快速变化，需要区分
            latest、年份或半年度版本。
        comparison_dimensions: 对标维度。需要它是为了限定比较角度，例如支持情况、场景、
            硬件、软件版本、价格包、限制和证据来源。
    """

    manufacturers: list[str] = field(default_factory=list)
    vehicle_models: list[str] = field(default_factory=list)
    features: list[str] = field(default_factory=list)
    region: str = "中国"
    time_range: str = "latest"
    comparison_dimensions: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TaskSpec:
    """供 Planner、Executor、Evaluator 和 Report Writer 消费的结构化任务描述。

    字段说明:
        version: task spec schema 版本。需要它是为了未来升级字段时保持兼容。
        domain: 任务领域。需要它是为了区分智能驾驶对标、产品设计、股票研究等不同 Agent。
        raw_query: 用户原始查询。需要它是为了审计、回放和在报告中解释任务来源。
        intent: 用户意图。需要它是为了决定是直接查询、生成结构化对标，还是先澄清。
        query_type: 查询类型。需要它是为了让 Planner 选择 market_scan、feature_benchmark
            或 manufacturer_feature_lookup 等不同任务图。
        scope: 对标范围。需要它是为了集中管理厂家、车型、功能、地区、时间和维度。
        evidence_policy: 证据策略。需要它是为了约束来源质量和引用要求。
        runtime_constraints: 运行约束。需要它是为了控制工具调用、LLM 调用、超时和重试。
        success_criteria: 成功标准。需要它是为了让 Evaluator 判断任务是否真正完成。
        deliverables: 交付物列表。需要它是为了告诉 Report Writer 生成什么文件和章节。
        missing_slots: 缺失槽位。需要它是为了在信息不足时触发澄清，而不是盲目执行。
        parser: 解析元数据。需要它是为了追踪 rules-base 和 LLM-based 阶段如何生成该 spec。
    """

    version: str
    domain: str
    raw_query: str
    intent: str
    query_type: str

    scope: BenchmarkScope = field(default_factory=BenchmarkScope)
    evidence_policy: EvidencePolicy = field(default_factory=EvidencePolicy)
    runtime_constraints: RuntimeConstraints = field(default_factory=RuntimeConstraints)
    success_criteria: SuccessCriteria = field(default_factory=SuccessCriteria)
    deliverables: list[Deliverable] = field(default_factory=lambda: [Deliverable()])

    missing_slots: list[str] = field(default_factory=list)
    parser: dict[str, Any] = field(default_factory=dict)

    @property
    def manufacturers(self) -> list[str]:
        """兼容旧调用: 返回 `scope.manufacturers`。"""
        return self.scope.manufacturers

    @property
    def vehicle_models(self) -> list[str]:
        """兼容旧调用: 返回 `scope.vehicle_models`。"""
        return self.scope.vehicle_models

    @property
    def features(self) -> list[str]:
        """兼容旧调用: 返回 `scope.features`。"""
        return self.scope.features

    @property
    def region(self) -> str:
        """兼容旧调用: 返回 `scope.region`。"""
        return self.scope.region

    @property
    def time_range(self) -> str:
        """兼容旧调用: 返回 `scope.time_range`。"""
        return self.scope.time_range

    @property
    def comparison_dimensions(self) -> list[str]:
        """兼容旧调用: 返回 `scope.comparison_dimensions`。"""
        return self.scope.comparison_dimensions

    @property
    def output_format(self) -> str:
        """兼容旧调用: 返回第一个交付物对应的输出格式。"""
        if not self.deliverables:
            return "markdown_report"
        mapping = {
            "markdown_report": "report",
            "ppt_outline": "report",
            "table": "table",
            "json": "json",
        }
        return mapping.get(self.deliverables[0].type, self.deliverables[0].type)

    def to_dict(self) -> dict[str, Any]:
        """把任务描述转换成可 JSON 序列化的字典。

        返回:
            包含全部 task spec 字段的字典。
        """
        return asdict(self)

    def to_json(self) -> str:
        """把任务描述序列化为格式化 JSON 字符串。

        返回:
            保留中文字符的 JSON 字符串。
        """
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TaskSpec":
        """从字典恢复任务描述。

        参数:
            payload: 包含 task spec 字段的字典，未知字段会被忽略。

        返回:
            一个 `TaskSpec` 实例，缺失的可选字段会使用默认值。
        """
        payload = cls._upgrade_legacy_payload(payload)
        allowed = cls.__dataclass_fields__.keys()
        values = {key: value for key, value in payload.items() if key in allowed}
        if isinstance(values.get("scope"), dict):
            values["scope"] = BenchmarkScope(**values["scope"])
        if isinstance(values.get("evidence_policy"), dict):
            values["evidence_policy"] = EvidencePolicy(**values["evidence_policy"])
        if isinstance(values.get("runtime_constraints"), dict):
            values["runtime_constraints"] = RuntimeConstraints(**values["runtime_constraints"])
        if isinstance(values.get("success_criteria"), dict):
            values["success_criteria"] = SuccessCriteria(**values["success_criteria"])
        if isinstance(values.get("deliverables"), list):
            values["deliverables"] = [
                Deliverable(**item) if isinstance(item, dict) else item for item in values["deliverables"]
            ]
        return cls(**values)

    @classmethod
    def _upgrade_legacy_payload(cls, payload: dict[str, Any]) -> dict[str, Any]:
        """把旧版扁平 task spec 字段升级到新版嵌套结构。"""
        upgraded = dict(payload)
        if "scope" not in upgraded:
            upgraded["scope"] = {
                "manufacturers": upgraded.pop("manufacturers", []),
                "vehicle_models": upgraded.pop("vehicle_models", []),
                "features": upgraded.pop("features", []),
                "region": upgraded.pop("region", "中国"),
                "time_range": upgraded.pop("time_range", "latest"),
                "comparison_dimensions": upgraded.pop("comparison_dimensions", []),
            }
        output_format = upgraded.pop("output_format", None)
        if output_format and "deliverables" not in upgraded:
            upgraded["deliverables"] = [cls._deliverable_from_output_format(output_format)]
        legacy_policy = upgraded.get("evidence_policy")
        if isinstance(legacy_policy, dict) and "prefer_sources" in legacy_policy:
            upgraded["evidence_policy"] = {
                "allowed_sources": legacy_policy.get("prefer_sources", EvidencePolicy().allowed_sources),
                "citation_required": legacy_policy.get("require_source_url", True),
                "require_official_source": True,
            }
        return upgraded

    @staticmethod
    def _deliverable_from_output_format(output_format: str) -> dict[str, Any]:
        """把旧版 output_format 映射为新版 Deliverable。"""
        deliverable_type: Literal["markdown_report", "table", "json", "ppt_outline"]
        if output_format == "table":
            deliverable_type = "table"
        elif output_format == "json":
            deliverable_type = "json"
        else:
            deliverable_type = "markdown_report"
        filename_by_type = {
            "markdown_report": "competitor_report.md",
            "table": "benchmark_table.csv",
            "json": "benchmark_result.json",
            "ppt_outline": "competitor_report_outline.md",
        }
        return {"type": deliverable_type, "filename": filename_by_type[deliverable_type]}

    def save(self, path: Path | str) -> Path:
        """把任务描述写入磁盘。

        参数:
            path: 目标 JSON 文件路径。

        返回:
            实际写入的 `Path` 对象。
        """
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(self.to_json() + "\n", encoding="utf-8")
        return output_path


class LLMClient(Protocol):
    """注入任意聊天/补全模型客户端时需要满足的最小协议。"""

    def complete(self, prompt: str) -> str:
        """根据 prompt 返回模型原始响应。

        参数:
            prompt: 要求模型只输出 task spec JSON 的提示词。

        返回:
            模型原始文本响应。解析器会从中提取第一个 JSON object。
        """


class IntelligentDrivingGoalParser:
    """面向智能驾驶功能对标任务的 rules-base + LLM-based 混合 Goal Parser。

    调用过程:
        1. 用户输入自然语言查询，例如“对标特斯拉和小鹏的城市 NOA 功能情况”。
        2. `parse()` 先调用 `_normalize()` 清洗空白字符。
        3. `_parse_with_rules()` 使用厂家、车型、功能、维度词典和正则生成规则版 `TaskSpec`。
        4. 如果 `use_llm=False`，直接返回 rules-only 结果。
        5. 如果启用 LLM，则 `_get_llm_payload()` 优先读取外部传入的 `llm_response`；
           没有传入响应时，使用 `llm_client.complete(build_llm_prompt(...))` 调用模型。
        6. `_decode_llm_json()` 从模型响应中提取 JSON object。
        7. `_merge_rule_and_llm_specs()` 将规则结果和 LLM 结果合并:
           默认规则优先，LLM 只补充或扩展缺失字段；开启 `llm_overrides_rules` 后，
           LLM 的非空字段可以覆盖规则字段。
        8. 最终返回可保存为 `task_spec.json` 的结构化 `TaskSpec`。

    设计原则:
        rules-base 负责稳定、可解释、可测试的规范化抽取；
        LLM-based 负责补全新厂家、新功能、隐含范围和模糊表达。
    """

    version = "task-spec/v1"
    domain = "intelligent_driving_feature_benchmark"

    _manufacturer_aliases = {
        "Tesla": ("tesla", "特斯拉"),
        "Huawei": ("huawei", "华为", "鸿蒙智行", "问界", "智界", "享界", "尊界"),
        "Xpeng": ("xpeng", "小鹏"),
        "Li Auto": ("li auto", "理想"),
        "NIO": ("nio", "蔚来"),
        "BYD": ("byd", "比亚迪", "方程豹", "腾势", "仰望"),
        "Zeekr": ("zeekr", "极氪"),
        "Geely": ("geely", "吉利"),
        "SAIC": ("saic", "上汽", "智己", "飞凡"),
        "Great Wall": ("great wall", "长城", "魏牌", "坦克", "欧拉"),
        "Changan": ("changan", "长安", "深蓝", "阿维塔"),
        "Leapmotor": ("leapmotor", "零跑"),
        "Avatr": ("avatr", "阿维塔"),
        "Mercedes-Benz": ("mercedes", "benz", "奔驰"),
        "BMW": ("bmw", "宝马"),
        "Audi": ("audi", "奥迪"),
        "Toyota": ("toyota", "丰田"),
    }

    _feature_aliases = {
        "ACC": ("acc", "自适应巡航", "主动巡航", "全速域巡航"),
        "LCC": ("lcc", "车道居中", "车道保持", "车道巡航"),
        "NOA": ("noa", "导航辅助驾驶", "领航辅助", "高速领航", "城区领航", "城市领航", "高速noa", "城市noa"),
        "AEB": ("aeb", "自动紧急制动", "主动刹车", "紧急制动"),
        "APA": ("apa", "自动泊车", "泊车辅助", "智能泊车"),
        "AVP": ("avp", "代客泊车", "记忆泊车"),
        "HPA": ("hpa", "记忆泊车", "循迹倒车"),
        "BSD": ("bsd", "盲区监测", "盲点监测"),
        "DMS": ("dms", "驾驶员监测", "疲劳监测"),
        "OMS": ("oms", "乘员监测"),
        "TJA": ("tja", "交通拥堵辅助", "拥堵辅助"),
        "RPA": ("rpa", "遥控泊车"),
        "ALC": ("alc", "自动变道", "拨杆变道"),
        "ISA": ("isa", "智能限速", "限速识别"),
    }

    _dimension_aliases = {
        "availability": ("是否支持", "支持情况", "功能情况", "配置", "有无", "标配", "选配"),
        "scenario": ("场景", "高速", "城市", "城区", "泊车", "环岛", "匝道", "红绿灯"),
        "hardware": ("硬件", "传感器", "激光雷达", "毫米波", "摄像头", "orin", "算力"),
        "software_version": ("版本", "ota", "软件", "系统"),
        "price_package": ("价格", "订阅", "选装", "权益", "包"),
        "limitations": ("限制", "边界", "不可用", "接管", "风险"),
        "evidence": ("来源", "证据", "官网", "公告", "手册", "发布会"),
    }

    _model_patterns = (
        r"\b(?:model\s?[3ysx]|cybertruck)\b",
        r"\b(?:p7i|p7\+?|g6|g9|x9|mona\s?m03)\b",
        r"\b(?:l6|l7|l8|l9|mega)\b",
        r"\b(?:et5t?|et7|es6|es8|ec6|ec7)\b",
        r"\b(?:m5|m7|m8|m9|s7|r7)\b",
        r"\b(?:001|007|009|7x|001fr)\b",
        r"(?:问界|智界|享界|理想|小鹏|蔚来|极氪|比亚迪|腾势|阿维塔)\s?[A-Za-z0-9][A-Za-z0-9+-]{0,8}",
    )

    def parse(
        self,
        request: str,
        *,
        use_llm: bool = True,
        llm_client: LLMClient | None = None,
        llm_response: str | dict[str, Any] | None = None,
        llm_overrides_rules: bool = False,
    ) -> TaskSpec:
        """把用户自然语言查询解析成 `TaskSpec`。

        参数:
            request: 用户输入的自然语言查询，例如 `"对标特斯拉和小鹏的城市NOA功能情况"`。
            use_llm: 是否启用 LLM 增强阶段。无论该参数如何，规则阶段都会先执行。
            llm_client: 可选模型客户端，需要实现 `complete(prompt)`。
                仅在 `use_llm=True` 且没有传入 `llm_response` 时调用。
            llm_response: 可选的 LLM 原始响应文本，或已经解析好的 JSON 字典。
                常用于测试、回放、或由上游模型编排层传入结果。
            llm_overrides_rules: 为 `False` 时规则抽取结果优先，LLM 只填补或扩展字段；
                为 `True` 时，LLM 的非空字段可以覆盖 intent、query_type 等规则字段。

        返回:
            规范化后的 `TaskSpec`，可直接保存为 `task_spec.json`。

        异常:
            ValueError: 当 `request` 为空时抛出。
        """
        normalized = self._normalize(request)
        if not normalized:
            raise ValueError("A natural-language query is required.")

        rule_spec = self._parse_with_rules(normalized)
        if not use_llm:
            rule_spec.parser["type"] = "rules_only"
            return rule_spec

        llm_payload = self._get_llm_payload(normalized, rule_spec, llm_client, llm_response)
        if not llm_payload:
            rule_spec.parser["type"] = "hybrid_rules_only"
            rule_spec.parser["llm"] = {"enabled": True, "used": False, "reason": "no_llm_payload"}
            return rule_spec

        return self._merge_rule_and_llm_specs(
            rule_spec=rule_spec,
            llm_payload=llm_payload,
            llm_overrides_rules=llm_overrides_rules,
        )

    def parse_to_file(
        self,
        request: str,
        output_path: Path | str,
        *,
        use_llm: bool = True,
        llm_client: LLMClient | None = None,
        llm_response: str | dict[str, Any] | None = None,
        llm_overrides_rules: bool = False,
    ) -> TaskSpec:
        """解析查询并把结果写入 `task_spec.json`。

        参数:
            request: 用户输入的智能驾驶功能查询需求。
            output_path: 目标 JSON 文件路径。
            use_llm: 是否运行 LLM 增强阶段。
            llm_client: 可选模型客户端，需要实现 `complete(prompt)`。
            llm_response: 可选的 LLM 原始响应或已解码结果。
            llm_overrides_rules: 可信 LLM 字段是否允许覆盖规则字段。

        返回:
            已经保存到磁盘的 `TaskSpec`。
        """
        spec = self.parse(
            request,
            use_llm=use_llm,
            llm_client=llm_client,
            llm_response=llm_response,
            llm_overrides_rules=llm_overrides_rules,
        )
        spec.save(output_path)
        return spec

    def build_llm_prompt(self, request: str, rule_spec: TaskSpec | None = None) -> str:
        """构造 LLM 增强阶段使用的提示词。

        参数:
            request: 原始用户查询。
            rule_spec: 可选的规则解析初稿，用作模型上下文。

        返回:
            要求模型只返回 JSON object 的提示词。
        """
        base_spec = rule_spec.to_dict() if rule_spec else {}
        schema = {
            "intent": "query_intelligent_driving_feature_status | produce_structured_benchmark | clarify_intelligent_driving_query",
            "query_type": "feature_benchmark | market_scan | manufacturer_feature_lookup | feature_market_lookup | clarification_needed",
            "scope": {
                "manufacturers": ["canonical manufacturer names"],
                "vehicle_models": ["model names"],
                "features": ["ACC | LCC | NOA | AEB | APA | AVP | HPA | other canonical feature names"],
                "region": "中国 | 欧洲 | 美国 | 全球 | other",
                "time_range": "latest | YYYY | YYYY-H1 | YYYY-H2",
                "comparison_dimensions": [
                    "availability",
                    "scenario",
                    "hardware",
                    "software_version",
                    "price_package",
                    "limitations",
                    "evidence",
                ],
            },
            "deliverables": [{"type": "markdown_report | table | json | ppt_outline"}],
            "missing_slots": ["slot names that must be clarified before execution"],
        }
        return (
            "你是智能驾驶功能对标查询系统的 Goal Parser。"
            "请从用户自然语言中抽取 task_spec 字段，只返回一个 JSON object，不要输出解释。\n\n"
            f"用户请求:\n{request}\n\n"
            f"规则解析初稿:\n{json.dumps(base_spec, ensure_ascii=False, indent=2)}\n\n"
            f"目标 JSON schema 示例:\n{json.dumps(schema, ensure_ascii=False, indent=2)}\n\n"
            "要求: 保留厂家、车型、功能、地区、时间范围、对标维度、输出格式和缺失槽位。"
            "不要编造用户没有表达的具体事实。"
        )

    def _parse_with_rules(self, normalized: str) -> TaskSpec:
        """使用确定性规则解析用户请求。

        参数:
            normalized: 已完成空白字符清洗的自然语言查询。

        返回:
            仅由本地别名词典、正则和启发式规则生成的 `TaskSpec`。
        """
        manufacturers = self._extract_aliases(normalized, self._manufacturer_aliases)
        features = self._extract_aliases(normalized, self._feature_aliases)
        vehicle_models = self._extract_vehicle_models(normalized)
        dimensions = self._extract_dimensions(normalized)
        query_type = self._classify_query_type(normalized, manufacturers, features)
        intent = self._classify_intent(normalized, query_type)
        region = self._extract_region(normalized)
        time_range = self._extract_time_range(normalized)
        deliverable = self._extract_deliverable(normalized)
        missing_slots = self._missing_slots(query_type, manufacturers, features)
        comparison_dimensions = dimensions or ["availability", "scenario", "evidence"]

        return TaskSpec(
            version=self.version,
            domain=self.domain,
            raw_query=normalized,
            intent=intent,
            query_type=query_type,
            scope=BenchmarkScope(
                manufacturers=[item.canonical for item in manufacturers],
                vehicle_models=[item.canonical for item in vehicle_models],
                features=[item.canonical for item in features],
                region=region,
                time_range=time_range,
                comparison_dimensions=comparison_dimensions,
            ),
            success_criteria=SuccessCriteria(
                required_manufacturer_count=len(manufacturers) or None,
                required_dimensions=comparison_dimensions,
            ),
            deliverables=[deliverable],
            missing_slots=missing_slots,
            parser={
                "name": self.__class__.__name__,
                "type": "rules_base_stage",
                "matched_terms": {
                    "manufacturers": [asdict(item) for item in manufacturers],
                    "features": [asdict(item) for item in features],
                    "vehicle_models": [asdict(item) for item in vehicle_models],
                },
            },
        )

    def _get_llm_payload(
        self,
        request: str,
        rule_spec: TaskSpec,
        llm_client: LLMClient | None,
        llm_response: str | dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        """获取并解码 LLM 输出，供混合合并阶段使用。

        参数:
            request: 已清洗的用户查询。
            rule_spec: 规则解析生成的 `TaskSpec`，会作为 prompt 上下文。
            llm_client: 可选模型客户端，需要实现 `complete(prompt)`。
            llm_response: 可选的模型原始响应或已解码响应。

        返回:
            解码后的 LLM JSON 字典；如果没有模型输出或输出不是合法 JSON，则返回 `None`。
        """
        if isinstance(llm_response, dict):
            return dict(llm_response)
        raw_response = llm_response
        if raw_response is None and llm_client is not None:
            raw_response = llm_client.complete(self.build_llm_prompt(request, rule_spec))
        if not raw_response:
            return None
        return self._decode_llm_json(raw_response)

    def _decode_llm_json(self, raw_response: str) -> dict[str, Any] | None:
        """从 LLM 原始文本中解码第一个 JSON object。

        参数:
            raw_response: 模型原始文本响应。

        返回:
            解析后的 JSON object；解析失败时返回 `None`。
        """
        try:
            payload = json.loads(raw_response)
            return payload if isinstance(payload, dict) else None
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", raw_response, flags=re.DOTALL)
            if not match:
                return None
            try:
                payload = json.loads(match.group(0))
            except json.JSONDecodeError:
                return None
            return payload if isinstance(payload, dict) else None

    def _merge_rule_and_llm_specs(
        self,
        *,
        rule_spec: TaskSpec,
        llm_payload: dict[str, Any],
        llm_overrides_rules: bool,
    ) -> TaskSpec:
        """合并确定性规则结果和 LLM 抽取字段。

        参数:
            rule_spec: 本地规则生成的基准任务描述。
            llm_payload: 已解码的 LLM JSON 字典。
            llm_overrides_rules: LLM 非空标量字段是否可以替换规则字段。

        返回:
            合并后的 hybrid `TaskSpec`，其中 `parser` 元数据会记录两个阶段的使用情况。
        """
        spec = TaskSpec.from_dict(rule_spec.to_dict())
        scalar_fields = ("intent", "query_type", "region", "time_range", "output_format")
        list_fields = ("manufacturers", "vehicle_models", "features", "comparison_dimensions")

        for field_name in scalar_fields:
            value = self._clean_scalar(llm_payload.get(field_name))
            if value and (llm_overrides_rules or self._is_default_scalar(field_name, getattr(spec, field_name))):
                self._set_legacy_field(spec, field_name, value)

        for field_name in list_fields:
            llm_values = self._clean_list(llm_payload.get(field_name))
            if not llm_values:
                continue
            current_values = list(getattr(spec, field_name))
            if llm_overrides_rules:
                self._set_legacy_field(spec, field_name, llm_values)
            else:
                self._set_legacy_field(spec, field_name, self._dedupe([*current_values, *llm_values]))

        llm_scope = llm_payload.get("scope")
        if isinstance(llm_scope, dict):
            self._merge_scope(spec, llm_scope, llm_overrides_rules)

        llm_deliverables = llm_payload.get("deliverables")
        if isinstance(llm_deliverables, list) and llm_deliverables:
            cleaned_deliverables = self._clean_deliverables(llm_deliverables)
            if cleaned_deliverables and (
                llm_overrides_rules or not spec.deliverables or self._deliverables_are_default(spec.deliverables)
            ):
                spec.deliverables = cleaned_deliverables

        llm_missing = self._clean_list(llm_payload.get("missing_slots"))
        spec.missing_slots = self._dedupe(
            llm_missing
            if llm_overrides_rules and llm_missing
            else self._missing_slots_from_values(spec.query_type, spec.manufacturers, spec.features, llm_missing)
        )
        if not spec.scope.comparison_dimensions:
            spec.scope.comparison_dimensions = ["availability", "scenario", "evidence"]
        spec.success_criteria.required_manufacturer_count = len(spec.scope.manufacturers) or None
        spec.success_criteria.required_dimensions = list(spec.scope.comparison_dimensions)
        spec.parser = {
            **spec.parser,
            "type": "hybrid_rules_llm",
            "llm": {
                "enabled": True,
                "used": True,
                "overrides_rules": llm_overrides_rules,
                "raw_fields": sorted(llm_payload.keys()),
            },
        }
        return spec

    def _normalize(self, request: str) -> str:
        """在抽取前清洗用户输入。

        参数:
            request: 用户原始查询。

        返回:
            去掉首尾空白并折叠内部连续空白后的查询。
        """
        return " ".join(request.strip().split())

    def _extract_aliases(self, request: str, aliases: dict[str, tuple[str, ...]]) -> list[ParsedEntity]:
        """使用别名词典抽取规范化实体。

        参数:
            request: 已清洗的用户查询。
            aliases: 规范值到可接受别名的映射。

        返回:
            保持出现顺序且去重后的实体匹配结果。
        """
        entities: list[ParsedEntity] = []
        seen: set[str] = set()
        lowered = request.lower()
        for canonical, terms in aliases.items():
            for term in terms:
                if self._contains_term(lowered, term.lower()):
                    if canonical not in seen:
                        entities.append(ParsedEntity(canonical, term))
                        seen.add(canonical)
                    break
        return entities

    def _contains_term(self, text: str, term: str) -> bool:
        """判断别名是否出现在文本中。

        参数:
            text: 已转小写的查询文本。
            term: 已转小写的别名。

        返回:
            别名命中时返回 `True`。
        """
        if re.fullmatch(r"[a-z0-9+\-\s]+", term):
            return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None
        return term in text

    def _extract_vehicle_models(self, request: str) -> list[ParsedEntity]:
        """抽取车型名称。

        参数:
            request: 已清洗的用户查询。

        返回:
            保持出现顺序且去重后的车型匹配结果。
        """
        entities: list[ParsedEntity] = []
        seen: set[str] = set()
        for pattern in self._model_patterns:
            for match in re.finditer(pattern, request, flags=re.IGNORECASE):
                value = match.group(0).strip()
                canonical = re.sub(r"\s+", " ", value).upper() if re.fullmatch(r"[a-z0-9+\-\s]+", value, re.I) else value
                if canonical not in seen:
                    entities.append(ParsedEntity(canonical, value))
                    seen.add(canonical)
        return entities

    def _extract_dimensions(self, request: str) -> list[str]:
        """抽取用户要求的对标维度。

        参数:
            request: 已清洗的用户查询。

        返回:
            规范化后的对标维度名称。
        """
        dimensions: list[str] = []
        lowered = request.lower()
        for canonical, terms in self._dimension_aliases.items():
            if any(term.lower() in lowered for term in terms):
                dimensions.append(canonical)
        return dimensions

    def _classify_query_type(
        self,
        request: str,
        manufacturers: list[ParsedEntity],
        features: list[ParsedEntity],
    ) -> str:
        """把查询分类成下游可执行的任务类型。

        参数:
            request: 已清洗的用户查询。
            manufacturers: 规则抽取出的厂家实体。
            features: 规则抽取出的智能驾驶功能实体。

        返回:
            下游 Planner 使用的规范化 query type。
        """
        lowered = request.lower()
        comparison_markers = ("对标", "对比", "比较", "竞品", "benchmark", "compare", "vs", "差异")
        inventory_markers = ("各个厂家", "各家", "主流厂家", "有哪些厂商", "覆盖")
        if any(marker in lowered for marker in comparison_markers):
            return "feature_benchmark"
        if any(marker in lowered for marker in inventory_markers) or len(manufacturers) > 2:
            return "market_scan"
        if manufacturers and features:
            return "manufacturer_feature_lookup"
        if features:
            return "feature_market_lookup"
        return "clarification_needed"

    def _classify_intent(self, request: str, query_type: str) -> str:
        """识别面向用户目标的意图类型。

        参数:
            request: 已清洗的用户查询。
            query_type: 内部任务类型。

        返回:
            规范化后的 intent 字符串。
        """
        if query_type == "clarification_needed":
            return "clarify_intelligent_driving_query"
        if any(marker in request.lower() for marker in ("输出表", "表格", "矩阵", "清单", "列表")):
            return "produce_structured_benchmark"
        return "query_intelligent_driving_feature_status"

    def _extract_region(self, request: str) -> str:
        """抽取目标市场或地区。

        参数:
            request: 已清洗的用户查询。

        返回:
            规范化地区，默认值为 `中国`。
        """
        region_aliases = {
            "中国": ("中国", "国内", "中国市场", "大陆"),
            "欧洲": ("欧洲", "欧盟", "eu"),
            "美国": ("美国", "北美", "usa", "us"),
            "全球": ("全球", "海外", "worldwide", "global"),
        }
        lowered = request.lower()
        for region, aliases in region_aliases.items():
            if any(alias.lower() in lowered for alias in aliases):
                return region
        return "中国"

    def _extract_time_range(self, request: str) -> str:
        """抽取用户要求的时间范围。

        参数:
            request: 已清洗的用户查询。

        返回:
            `latest`、`YYYY`、`YYYY-H1` 或 `YYYY-H2`。
        """
        lowered = request.lower()
        year_match = re.search(r"(20[2-3][0-9])", lowered)
        if "最新" in lowered or "当前" in lowered or "现在" in lowered or "latest" in lowered:
            return "latest"
        if year_match:
            year = year_match.group(1)
            if any(marker in lowered for marker in ("上半年", "h1")):
                return f"{year}-H1"
            if any(marker in lowered for marker in ("下半年", "h2")):
                return f"{year}-H2"
            return year
        return "latest"

    def _extract_output_format(self, request: str) -> str:
        """抽取用户期望的输出格式。

        参数:
            request: 已清洗的用户查询。

        返回:
            `table`、`json` 或 `report`。
        """
        lowered = request.lower()
        if any(marker in lowered for marker in ("json", "task spec", "task_spec")):
            return "json"
        if any(marker in lowered for marker in ("表格", "矩阵", "table", "excel", "csv")):
            return "table"
        if any(marker in lowered for marker in ("报告", "分析", "brief", "report")):
            return "report"
        return "table"

    def _extract_deliverable(self, request: str) -> Deliverable:
        """根据用户表达构造默认交付物。

        参数:
            request: 已清洗的用户查询。

        返回:
            与用户期望输出格式匹配的 `Deliverable`。
        """
        output_format = self._extract_output_format(request)
        return Deliverable(**TaskSpec._deliverable_from_output_format(output_format))

    def _missing_slots(
        self,
        query_type: str,
        manufacturers: list[ParsedEntity],
        features: list[ParsedEntity],
    ) -> list[str]:
        """根据规则抽取结果计算缺失槽位。

        参数:
            query_type: 内部任务类型。
            manufacturers: 规则抽取出的厂家实体。
            features: 规则抽取出的功能实体。

        返回:
            执行前需要向用户澄清的槽位名称。
        """
        return self._missing_slots_from_values(
            query_type,
            [item.canonical for item in manufacturers],
            [item.canonical for item in features],
        )

    def _missing_slots_from_values(
        self,
        query_type: str,
        manufacturers: list[str],
        features: list[str],
        extra_missing_slots: list[str] | None = None,
    ) -> list[str]:
        """根据规范化字段计算缺失槽位。

        参数:
            query_type: 内部任务类型。
            manufacturers: 规范化厂家名称。
            features: 规范化功能名称。
            extra_missing_slots: 可选的 LLM 补充缺失槽位，需要保留。

        返回:
            去重后的缺失槽位名称。
        """
        missing: list[str] = []
        if query_type in {"feature_benchmark", "manufacturer_feature_lookup"} and not manufacturers:
            missing.append("manufacturers")
        if query_type in {"feature_benchmark", "manufacturer_feature_lookup", "feature_market_lookup"} and not features:
            missing.append("features")
        if query_type == "clarification_needed":
            missing.extend(["manufacturers_or_scope", "features"])
        return self._dedupe([*missing, *(extra_missing_slots or [])])

    def _clean_scalar(self, value: Any) -> str | None:
        """清洗 LLM 返回的标量字段。

        参数:
            value: 原始 JSON 值。

        返回:
            去掉首尾空白后的字符串；空值或非标量值返回 `None`。
        """
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return None

    def _clean_list(self, value: Any) -> list[str]:
        """清洗 LLM 返回的列表字段。

        参数:
            value: 原始 JSON 值，通常是字符串列表。

        返回:
            去重后的非空字符串列表。
        """
        if isinstance(value, str):
            return [value.strip()] if value.strip() else []
        if not isinstance(value, list):
            return []
        return self._dedupe([str(item).strip() for item in value if str(item).strip()])

    def _clean_deliverables(self, value: list[Any]) -> list[Deliverable]:
        """清洗 LLM 返回的交付物列表。

        参数:
            value: LLM 返回的 deliverables 原始列表。

        返回:
            可放入 `TaskSpec.deliverables` 的交付物列表。
        """
        deliverables: list[Deliverable] = []
        valid_types = {"markdown_report", "table", "json", "ppt_outline"}
        for item in value:
            if not isinstance(item, dict):
                continue
            deliverable_type = item.get("type", "markdown_report")
            if deliverable_type not in valid_types:
                continue
            payload = {
                "type": deliverable_type,
                "filename": item.get("filename", TaskSpec._deliverable_from_output_format(deliverable_type)["filename"]),
                "language": item.get("language", "zh-CN"),
                "sections": item.get("sections", Deliverable().sections),
            }
            deliverables.append(Deliverable(**payload))
        return deliverables

    def _deliverables_are_default(self, deliverables: list[Deliverable]) -> bool:
        """判断当前交付物是否仍是解析器默认值。

        参数:
            deliverables: 当前任务描述中的交付物列表。

        返回:
            如果当前交付物仍是默认表格或默认报告，则返回 `True`，允许 LLM 补全更明确的交付物。
        """
        if len(deliverables) != 1:
            return False
        current = deliverables[0]
        default_table = Deliverable(**TaskSpec._deliverable_from_output_format("table"))
        default_report = Deliverable()
        return current == default_table or current == default_report

    def _set_legacy_field(self, spec: TaskSpec, field_name: str, value: str | list[str]) -> None:
        """把旧版扁平字段名写入新版嵌套结构。

        参数:
            spec: 需要修改的任务描述。
            field_name: 旧版字段名，例如 manufacturers、region、output_format。
            value: 要写入的字段值。

        返回:
            无返回值，直接修改 `spec`。
        """
        if field_name in {"manufacturers", "vehicle_models", "features", "comparison_dimensions"} and isinstance(value, list):
            setattr(spec.scope, field_name, value)
            return
        if field_name in {"region", "time_range"} and isinstance(value, str):
            setattr(spec.scope, field_name, value)
            return
        if field_name in {"intent", "query_type"} and isinstance(value, str):
            setattr(spec, field_name, value)
            return
        if field_name == "output_format" and isinstance(value, str):
            spec.deliverables = [Deliverable(**TaskSpec._deliverable_from_output_format(value))]

    def _merge_scope(self, spec: TaskSpec, llm_scope: dict[str, Any], llm_overrides_rules: bool) -> None:
        """把 LLM 返回的 scope 合并到规则版 scope。

        参数:
            spec: 当前任务描述。
            llm_scope: LLM 返回的 scope 字典。
            llm_overrides_rules: 是否允许 LLM 覆盖规则结果。

        返回:
            无返回值，直接修改 `spec.scope`。
        """
        for field_name in ("manufacturers", "vehicle_models", "features", "comparison_dimensions"):
            llm_values = self._clean_list(llm_scope.get(field_name))
            if not llm_values:
                continue
            current_values = list(getattr(spec.scope, field_name))
            setattr(
                spec.scope,
                field_name,
                llm_values if llm_overrides_rules else self._dedupe([*current_values, *llm_values]),
            )
        for field_name in ("region", "time_range"):
            value = self._clean_scalar(llm_scope.get(field_name))
            if value and (llm_overrides_rules or self._is_default_scalar(field_name, getattr(spec.scope, field_name))):
                setattr(spec.scope, field_name, value)

    def _dedupe(self, values: list[str]) -> list[str]:
        """在保持顺序的同时去重字符串列表。

        参数:
            values: 候选字符串列表。

        返回:
            保持原顺序的唯一值列表。
        """
        seen: set[str] = set()
        output: list[str] = []
        for value in values:
            if value not in seen:
                output.append(value)
                seen.add(value)
        return output

    def _is_default_scalar(self, field_name: str, value: str) -> bool:
        """判断某个标量字段是否仍是默认值。

        参数:
            field_name: `TaskSpec` 中的标量字段名。
            value: 当前字段值。

        返回:
            如果没有开启覆盖模式时 LLM 仍允许填补该字段，则返回 `True`。
        """
        defaults = {
            "intent": {"clarify_intelligent_driving_query"},
            "query_type": {"clarification_needed"},
            "region": {"中国"},
            "time_range": {"latest"},
            "output_format": {"table"},
        }
        return value in defaults.get(field_name, set())
