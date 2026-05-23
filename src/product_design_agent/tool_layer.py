from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .models import Artifact, ProductGoal, Task, ToolResult

ToolCallable = Callable[["ToolContext"], ToolResult]


@dataclass(slots=True)
class ToolContext:
    goal: ProductGoal
    task: Task
    artifacts: dict[str, Artifact]
    attempt: int

    def section(self, task_id: str, name: str, default: Any = None) -> Any:
        artifact = self.artifacts.get(task_id)
        return artifact.sections.get(name, default) if artifact else default


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolCallable] = {}

    def register(self, name: str, tool: ToolCallable) -> None:
        self._tools[name] = tool

    def run(self, context: ToolContext) -> ToolResult:
        tool = self._tools.get(context.task.tool_name)
        if tool is None:
            return ToolResult(error=f"No tool registered for {context.task.tool_name}.")
        try:
            return tool(context)
        except Exception as exc:  # noqa: BLE001 - a tool boundary must contain tool failures.
            return ToolResult(error=f"{type(exc).__name__}: {exc}")


def default_product_design_tools() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register("brief", _brief)
    registry.register("research", _research)
    registry.register("users", _users)
    registry.register("requirements", _requirements)
    registry.register("concept", _concept)
    registry.register("flow", _flow)
    registry.register("wireframe", _wireframe)
    registry.register("validation", _validation)
    return registry


def _artifact(context: ToolContext, sections: dict[str, Any], summary: str) -> ToolResult:
    return ToolResult(Artifact(context.task.id, context.task.title, sections, summary))


def _brief(context: ToolContext) -> ToolResult:
    constraints = context.goal.constraints or ["Confirm platform, business constraints, and policy limits."]
    return _artifact(
        context,
        {
            "Problem": context.goal.objective,
            "Audience": context.goal.audience,
            "Constraints": constraints,
            "Success": [
                "Users can reach the core outcome with a clear first path.",
                "The concept exposes assumptions before high-fidelity design work.",
                "The design package is reviewable by product, design, and engineering.",
            ],
        },
        f"Brief for {context.goal.product_name} framed around {context.goal.audience}.",
    )


def _research(context: ToolContext) -> ToolResult:
    audience = context.section("brief", "Audience", context.goal.audience)
    return _artifact(
        context,
        {
            "Assumptions": [
                f"{audience} need a shorter path from intent to first useful outcome.",
                "Current alternatives create friction through ambiguity, repetition, or missing trust cues.",
                "The highest-value workflow can be represented as one primary journey plus recovery states.",
            ],
            "Research Questions": [
                "What triggers the user to start this workflow?",
                "Which information must be visible before the user commits?",
                "Where do users abandon, hesitate, or ask for help today?",
            ],
            "Risks": [
                "Designing from internal assumptions without field evidence.",
                "Expanding scope before the core journey is proven.",
                "Missing accessibility, privacy, or operational edge cases.",
            ],
        },
        "Discovery hypotheses and research questions prepared.",
    )


def _users(context: ToolContext) -> ToolResult:
    return _artifact(
        context,
        {
            "Personas": [
                {
                    "name": "Primary operator",
                    "context": context.goal.audience,
                    "need": "Complete the central task with confidence and low cognitive load.",
                },
                {
                    "name": "Reviewer or collaborator",
                    "context": "Checks output quality, status, or exceptions.",
                    "need": "See rationale, progress, and next action quickly.",
                },
            ],
            "Jobs": [
                "Understand whether the product fits the immediate situation.",
                "Move through the main workflow without losing context.",
                "Recover from missing data, errors, or uncertainty.",
            ],
            "Pain Points": [
                "Unclear next step.",
                "Too much information before the user knows what matters.",
                "Weak feedback after a meaningful action.",
            ],
        },
        "Primary and collaborative user jobs defined.",
    )


def _requirements(context: ToolContext) -> ToolResult:
    requested = context.goal.requested_artifacts or ["Product spec", "Flow", "Wireframe spec"]
    return _artifact(
        context,
        {
            "Must Have": [
                "One explicit primary workflow with entry, progress, success, and recovery states.",
                "Information hierarchy aligned to user decisions.",
                f"Reviewable deliverables: {', '.join(requested)}.",
            ],
            "Should Have": [
                "Accessible defaults and keyboard-safe interactions.",
                "Traceable rationale for product scope decisions.",
                "Analytics hooks for key conversion and hesitation points.",
            ],
            "Non Goals": [
                "Pixel-perfect visual design before the workflow is validated.",
                "Every edge-case feature in the first concept pass.",
            ],
        },
        "Requirements prioritized for concept design.",
    )


def _concept(context: ToolContext) -> ToolResult:
    must_have = context.section("requirements", "Must Have", [])
    return _artifact(
        context,
        {
            "Principles": [
                "Make the first useful action obvious.",
                "Keep decisions close to the evidence needed to make them.",
                "Expose recovery paths without overwhelming the happy path.",
            ],
            "Feature Set": [
                "Goal-focused start surface.",
                "Guided primary workflow with visible progress.",
                "Review surface summarizing output, rationale, and next steps.",
                *must_have[:1],
            ],
            "Tradeoffs": [
                "Guidance improves completion but reduces open-ended exploration.",
                "A focused MVP improves validation speed but delays secondary workflows.",
            ],
        },
        "Concept direction and design principles selected.",
    )


def _flow(context: ToolContext) -> ToolResult:
    return _artifact(
        context,
        {
            "Entry": [
                "User arrives with a goal or selects a known template.",
                "System captures only information required to begin.",
            ],
            "Steps": [
                "Confirm goal and constraints.",
                "Present the next best action.",
                "Collect task data with inline validation.",
                "Show progress and allow review before commitment.",
                "Deliver the result with follow-up actions.",
            ],
            "Exit": [
                "Success state: outcome produced and shareable.",
                "Recovery state: missing input, error, or uncertainty has a clear next action.",
            ],
        },
        "Primary flow mapped from entry to success and recovery.",
    )


def _wireframe(context: ToolContext) -> ToolResult:
    steps = context.section("flow", "Steps", [])
    return _artifact(
        context,
        {
            "Screens": [
                {
                    "name": "Start",
                    "modules": ["Goal input", "Template chooser", "Constraint summary"],
                },
                {
                    "name": "Workflow",
                    "modules": ["Progress rail", "Focused task panel", "Context sidebar"],
                },
                {
                    "name": "Review",
                    "modules": ["Outcome summary", "Rationale", "Edit and share actions"],
                },
            ],
            "States": [
                "Empty, loading, valid input, validation error, interrupted run, completed run.",
            ],
            "Interactions": [
                f"Flow step {index + 1}: {step}" for index, step in enumerate(steps)
            ],
        },
        "Wireframe-level screen and state specification drafted.",
    )


def _validation(context: ToolContext) -> ToolResult:
    return _artifact(
        context,
        {
            "Scenarios": [
                "A first-time user completes the main workflow from an incomplete brief.",
                "A user corrects a validation error without restarting.",
                "A reviewer understands the output and identifies the next decision.",
            ],
            "Metrics": [
                "Time to first useful outcome.",
                "Primary-flow completion rate.",
                "Critical usability issue count.",
                "Confidence rating after review.",
            ],
            "Open Questions": [
                "Which assumptions require customer evidence before implementation?",
                "Which secondary workflow deserves the next design pass?",
                "What operational or policy checks must be designed into the handoff?",
            ],
        },
        "Validation plan prepared for the concept package.",
    )

