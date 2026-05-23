# Product Design Agent

这是一个可直接运行、可恢复的产品设计 Agent 骨架。它把多步骤任务拆成稳定的架构部件，而不是把所有逻辑塞进一次自由生成。

## 架构

| 部件 | 实现 |
| --- | --- |
| Goal Parser | `GoalParser` 把原始目标解析成 `ProductGoal` |
| Planner | `Planner` 产出固定依赖关系的产品设计工作流 |
| Task Graph | `TaskGraph` 做依赖校验、拓扑排序和 ready task 选择 |
| Executor | `Executor` 按状态推进任务并封装工具失败 |
| Tool Layer | `ToolRegistry` 和默认产品设计工具 |
| Verifier | `Verifier` 检查 artifact 必填 section 和任务归属 |
| State Store | `StateStore` 将 `state.json` 写入 run 目录 |
| Recovery Policy | `RecoveryPolicy` 决定 retry、skip 或 stop |
| Trace System | `TraceSystem` 追加 `trace.jsonl` 事件 |
| Final Composer | `FinalComposer` 合成最终设计包 Markdown |

## 默认工作流

```mermaid
flowchart LR
  brief["Product brief"] --> research["Discovery hypotheses"]
  brief --> users["User model"]
  research --> users
  brief --> requirements["Requirements"]
  users --> requirements
  requirements --> concept["Design concept"]
  concept --> flow["User flow"]
  users --> flow
  flow --> wireframe["Wireframe spec"]
  concept --> wireframe
  wireframe --> validation["Validation plan"]
  requirements --> validation
```

每个节点都会输出一个结构化 artifact。最终会生成：

- `state.json`: 当前状态、尝试次数、任务产物
- `trace.jsonl`: 可追踪的执行事件
- `final_design_package.md`: 产品设计交付包

## 运行

```bash
python3 -m product_design_agent.cli \
  "为新手健身用户设计一款习惯养成 App，需要用户流程、线框说明和验证计划" \
  --workspace runs \
  --run-id fitness-habit-v1
```

恢复一个中断的 run：

```bash
python3 -m product_design_agent.cli \
  "goal text is ignored after state exists" \
  --workspace runs \
  --run-id fitness-habit-v1 \
  --resume
```

开发态可以先安装当前包：

```bash
python3 -m pip install -e .
```

## 智能驾驶 Task Spec 解析

当前系统的第一层使用 hybrid Goal Parser：先用 rules-base 规则解析器做确定性抽取，再可选使用 LLM-based 解析结果增强或补全，最终生成稳定的 `task_spec.json`，用于后续 Planner 和工具层查询各厂家智能驾驶功能对标信息。

```bash
PYTHONPATH=src python3 -m product_design_agent.task_spec_cli \
  "对标特斯拉、小鹏、理想在中国市场最新城市NOA、AEB和自动泊车的功能情况，输出表格" \
  --output runs/task_spec.json
```

只用规则层：

```bash
PYTHONPATH=src python3 -m product_design_agent.task_spec_cli \
  "对比蔚来和极氪的ACC和LCC" \
  --output runs/task_spec.json \
  --no-llm
```

合并一份上游 LLM JSON 响应：

```bash
PYTHONPATH=src python3 -m product_design_agent.task_spec_cli \
  "帮我查腾势N7智驾能力" \
  --llm-response-file runs/llm_response.json \
  --output runs/task_spec.json
```

输出字段包括：

- `intent`: 查询意图
- `query_type`: `feature_benchmark`、`market_scan`、`manufacturer_feature_lookup`、`feature_market_lookup` 或 `clarification_needed`
- `scope`: 对标范围，包含 `manufacturers`、`vehicle_models`、`features`、`region`、`time_range`、`comparison_dimensions`
- `evidence_policy`: 证据策略，约束允许来源、禁止来源、引用要求和官方来源要求
- `runtime_constraints`: 运行约束，控制总时长、工具调用次数、LLM 调用次数、重试次数和超时
- `success_criteria`: 成功标准，供 Evaluator 检查目标覆盖、维度覆盖、引用和对标表要求
- `deliverables`: 交付物定义，说明输出类型、文件名、语言和报告章节
- `missing_slots`: 信息不足时需要追问的槽位
- `parser`: 记录 rules-base 和 LLM-based 阶段是否启用、是否合并以及命中的原始词

## 接入真实模型或外部工具

默认工具是离线、确定性的产品设计工具，适合验证 Agent 架构。要接入 LLM、Figma、用户研究库或工单系统，只需要向 `ToolRegistry` 注册同名或新工具，并让工具返回 `ToolResult(Artifact(...))`。执行器、校验、恢复、状态和 trace 不需要跟着改写。
