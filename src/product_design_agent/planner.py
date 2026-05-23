from __future__ import annotations

from .models import ProductGoal, Task
from .task_graph import TaskGraph


class Planner:
    """Creates a dependable product-design workflow instead of a free-form todo list."""

    def plan(self, goal: ProductGoal) -> TaskGraph:
        tasks = [
            Task(
                id="brief",
                title="Frame product brief",
                tool_name="brief",
                description="Clarify the design challenge, audience, constraints, and success signal.",
                required_sections=("Problem", "Audience", "Success"),
            ),
            Task(
                id="research",
                title="Synthesize discovery hypotheses",
                tool_name="research",
                description="Turn the brief into research assumptions and questions.",
                dependencies=("brief",),
                required_sections=("Assumptions", "Research Questions", "Risks"),
            ),
            Task(
                id="users",
                title="Define user model",
                tool_name="users",
                description="Describe primary users, jobs, pains, and context.",
                dependencies=("brief", "research"),
                required_sections=("Personas", "Jobs", "Pain Points"),
            ),
            Task(
                id="requirements",
                title="Derive requirements",
                tool_name="requirements",
                description="Prioritize product and experience requirements.",
                dependencies=("brief", "users"),
                required_sections=("Must Have", "Should Have", "Non Goals"),
            ),
            Task(
                id="concept",
                title="Shape design concept",
                tool_name="concept",
                description="Create product principles, scope, and feature direction.",
                dependencies=("requirements",),
                required_sections=("Principles", "Feature Set", "Tradeoffs"),
            ),
            Task(
                id="flow",
                title="Map task flow",
                tool_name="flow",
                description="Describe the main user journey and decision points.",
                dependencies=("concept", "users"),
                required_sections=("Entry", "Steps", "Exit"),
            ),
            Task(
                id="wireframe",
                title="Draft wireframe specification",
                tool_name="wireframe",
                description="Specify screens, modules, states, and interaction notes.",
                dependencies=("flow", "concept"),
                required_sections=("Screens", "States", "Interactions"),
            ),
            Task(
                id="validation",
                title="Create validation plan",
                tool_name="validation",
                description="Define usability checks and acceptance criteria.",
                dependencies=("wireframe", "requirements"),
                required_sections=("Scenarios", "Metrics", "Open Questions"),
            ),
        ]
        graph = TaskGraph({task.id: task for task in tasks})
        graph.validate()
        return graph

