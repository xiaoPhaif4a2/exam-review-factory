# Question Blueprints

Use these patterns when generating optional mock papers or answer keys. Keep every question anchored to provided course material, or clearly label it as bootstrap/no-material content.

## Humanities Courses

Typical fields: Chinese language and literature, ancient Chinese, aesthetics, linguistics, ancient literature history, modern literature history.

### 名词解释

- Target: test accurate definition and boundary.
- Include: concept, period/person/school if relevant, core meaning, and one sentence on exam value.
- Answer key: 3-5 scoring points.

### 简答题

- Target: test structured recall and comparison.
- Use prompts such as "简述...", "比较...", "说明...".
- Answer key: numbered points, not a long essay.

### 论述题

- Target: test argument construction.
- Require a thesis, evidence, comparison, and conclusion.
- Answer key: thesis angle, required evidence, optional extension points.

### 材料分析题

- Target: apply concepts to quoted text or a case.
- Include a short passage only when supplied by the source.
- Answer key: identify material, explain concept, connect to broader framework.

## Engineering Courses

Typical fields: optoelectronic information engineering, optics, circuits, signals, sensors, lasers, photoelectric detection.

### 概念辨析

- Target: distinguish close concepts.
- Use pairs such as coherence/interference, sensitivity/responsivity, noise/SNR.
- Answer key: definition, difference, application condition.

### 公式说明

- Target: understand formula meaning, variables, assumptions, and units.
- Require the student to state each variable and valid condition.
- Answer key: formula, variable meanings, assumptions, common misuse.

### 计算/推导题

- Target: reproduce method, not only the final result.
- Include known quantities, requested quantity, and required precision when available.
- Answer key: setup, substitution, computation, unit, conclusion.

### 图像/光路分析题

- Target: interpret diagrams, optical paths, device structures, and signal flow.
- Require identifying components, direction, principle, and likely measurement result.
- Answer key: component roles, physical process, possible failure or error source.

## Bootstrap / No-Material Mock Paper Constraints

Generate a mock paper in bootstrap mode only if the user explicitly requests it.

Add this warning at the top:

`无资料模式生成，不能视为押题或真实考试重点。`

For each question include:

- Confidence label: `高置信度`, `中置信度`, or `低置信度`.
- Basis: textbook chapter, general disciplinary core, public-source supplement, or user hint.
- Verification need: what classroom material should confirm before the user trusts the item.

## Socratic Self-Check Patterns

Use these inside review documents, not as live chat:

- Definition: "If you cover the notes, can you state the definition in one minute?"
- Contrast: "Which adjacent concept is easiest to confuse with this, and why?"
- Transfer: "What new example or problem would require this idea?"
- Assumption: "What condition must hold before this formula/argument can be used?"
- Error: "What answer would look plausible but be wrong?"
