# 习惯养成 Product Design Package

## Goal
为新手健身用户设计一款习惯养成 App，需要用户流程、线框说明和验证计划

## Audience
新手健身用户

## Execution Summary
- Frame product brief: completed after 1 attempt(s)
- Synthesize discovery hypotheses: completed after 1 attempt(s)
- Define user model: completed after 1 attempt(s)
- Derive requirements: completed after 1 attempt(s)
- Shape design concept: completed after 1 attempt(s)
- Map task flow: completed after 1 attempt(s)
- Draft wireframe specification: completed after 1 attempt(s)
- Create validation plan: completed after 1 attempt(s)

## Frame product brief
Brief for 习惯养成 framed around 新手健身用户.

### Problem
为新手健身用户设计一款习惯养成 App，需要用户流程、线框说明和验证计划

### Audience
新手健身用户

### Constraints
- 需要用户流程、线框说明和验证计划

### Success
- Users can reach the core outcome with a clear first path.
- The concept exposes assumptions before high-fidelity design work.
- The design package is reviewable by product, design, and engineering.

## Synthesize discovery hypotheses
Discovery hypotheses and research questions prepared.

### Assumptions
- 新手健身用户 need a shorter path from intent to first useful outcome.
- Current alternatives create friction through ambiguity, repetition, or missing trust cues.
- The highest-value workflow can be represented as one primary journey plus recovery states.

### Research Questions
- What triggers the user to start this workflow?
- Which information must be visible before the user commits?
- Where do users abandon, hesitate, or ask for help today?

### Risks
- Designing from internal assumptions without field evidence.
- Expanding scope before the core journey is proven.
- Missing accessibility, privacy, or operational edge cases.

## Define user model
Primary and collaborative user jobs defined.

### Personas
```json
[
  {
    "name": "Primary operator",
    "context": "新手健身用户",
    "need": "Complete the central task with confidence and low cognitive load."
  },
  {
    "name": "Reviewer or collaborator",
    "context": "Checks output quality, status, or exceptions.",
    "need": "See rationale, progress, and next action quickly."
  }
]
```

### Jobs
- Understand whether the product fits the immediate situation.
- Move through the main workflow without losing context.
- Recover from missing data, errors, or uncertainty.

### Pain Points
- Unclear next step.
- Too much information before the user knows what matters.
- Weak feedback after a meaningful action.

## Derive requirements
Requirements prioritized for concept design.

### Must Have
- One explicit primary workflow with entry, progress, success, and recovery states.
- Information hierarchy aligned to user decisions.
- Reviewable deliverables: User flow, Validation plan, Wireframe spec.

### Should Have
- Accessible defaults and keyboard-safe interactions.
- Traceable rationale for product scope decisions.
- Analytics hooks for key conversion and hesitation points.

### Non Goals
- Pixel-perfect visual design before the workflow is validated.
- Every edge-case feature in the first concept pass.

## Shape design concept
Concept direction and design principles selected.

### Principles
- Make the first useful action obvious.
- Keep decisions close to the evidence needed to make them.
- Expose recovery paths without overwhelming the happy path.

### Feature Set
- Goal-focused start surface.
- Guided primary workflow with visible progress.
- Review surface summarizing output, rationale, and next steps.
- One explicit primary workflow with entry, progress, success, and recovery states.

### Tradeoffs
- Guidance improves completion but reduces open-ended exploration.
- A focused MVP improves validation speed but delays secondary workflows.

## Map task flow
Primary flow mapped from entry to success and recovery.

### Entry
- User arrives with a goal or selects a known template.
- System captures only information required to begin.

### Steps
- Confirm goal and constraints.
- Present the next best action.
- Collect task data with inline validation.
- Show progress and allow review before commitment.
- Deliver the result with follow-up actions.

### Exit
- Success state: outcome produced and shareable.
- Recovery state: missing input, error, or uncertainty has a clear next action.

## Draft wireframe specification
Wireframe-level screen and state specification drafted.

### Screens
```json
[
  {
    "name": "Start",
    "modules": [
      "Goal input",
      "Template chooser",
      "Constraint summary"
    ]
  },
  {
    "name": "Workflow",
    "modules": [
      "Progress rail",
      "Focused task panel",
      "Context sidebar"
    ]
  },
  {
    "name": "Review",
    "modules": [
      "Outcome summary",
      "Rationale",
      "Edit and share actions"
    ]
  }
]
```

### States
- Empty, loading, valid input, validation error, interrupted run, completed run.

### Interactions
- Flow step 1: Confirm goal and constraints.
- Flow step 2: Present the next best action.
- Flow step 3: Collect task data with inline validation.
- Flow step 4: Show progress and allow review before commitment.
- Flow step 5: Deliver the result with follow-up actions.

## Create validation plan
Validation plan prepared for the concept package.

### Scenarios
- A first-time user completes the main workflow from an incomplete brief.
- A user corrects a validation error without restarting.
- A reviewer understands the output and identifies the next decision.

### Metrics
- Time to first useful outcome.
- Primary-flow completion rate.
- Critical usability issue count.
- Confidence rating after review.

### Open Questions
- Which assumptions require customer evidence before implementation?
- Which secondary workflow deserves the next design pass?
- What operational or policy checks must be designed into the handoff?
