from __future__ import annotations

from .models import Artifact, Task, VerificationResult


class Verifier:
    def verify(self, task: Task, artifact: Artifact | None) -> VerificationResult:
        if artifact is None:
            return VerificationResult(False, ["Tool returned no artifact."])
        issues = [
            f"Missing required section: {section}."
            for section in task.required_sections
            if not artifact.sections.get(section)
        ]
        if artifact.task_id != task.id:
            issues.append(f"Artifact task id {artifact.task_id} does not match {task.id}.")
        if not artifact.summary.strip():
            issues.append("Artifact summary is empty.")
        return VerificationResult(not issues, issues)

