# Bootstrap / No-Material Mode

Use this reference when the user has no files but needs a first-pass revision outline. This mode is useful for starting review, not for claiming real teacher emphasis.

## Minimum Input

Require all three:

- Course name.
- Textbook name.
- Chapter range.

If any of these are missing, ask for the missing anchor. If the user cannot provide them, produce only a "materials to collect" checklist and mark the result as very low confidence.

Optional weighting hints:

- Major and grade level.
- Exam date and available review time.
- Exam type, such as closed-book, open-book, essay-heavy, calculation-heavy.
- Known teacher preferences, past exam style, or syllabus keywords.

## Source Weight

Use these weights as reasoning guidance, not as exact arithmetic:

| Source type | Weight | Use |
| --- | ---: | --- |
| User-provided textbook and chapter range | 0.75 | Primary scope boundary |
| Official syllabus, publisher table of contents, course description | 0.55 | Scope confirmation |
| Authoritative encyclopedia, university open course, academic web page | 0.40 | Concept clarification |
| Ordinary blog, Q&A site, unsourced summary | 0.20 | Background only |

Network search is allowed only as a low-weight supplement. It may fill definitions, context, or common frameworks, but it must not override the chapter range.

## Importance Score

Rank candidate review points using:

- Chapter relevance: 40%.
- Disciplinary foundational value: 25%.
- Examability: 20%.
- Multi-source agreement: 10%.
- User-provided exam-type fit: 5%.

Apply these rules:

- Content directly named in a selected chapter title, section heading, or known core concept should be promoted.
- Content outside the selected chapter range should be demoted or marked as extension.
- A point that is easy to ask as definition, comparison, formula explanation, derivation, or diagram interpretation should be promoted.
- Web-only points without a chapter anchor should stay low confidence.

## Confidence Labels

Use exactly these labels:

- `高置信度`: strongly tied to the specified textbook chapters and a core disciplinary concept.
- `中置信度`: chapter-relevant, but mainly clarified or expanded through public sources.
- `低置信度`: mostly inferred from public or general knowledge; needs classroom-material calibration.

Every item in `review-outline.md` must include a confidence label and basis.

## Required Outputs

### `review-outline.md`

Group by textbook chapter. For each point include:

- Review point.
- Confidence label.
- Basis.
- Why it is likely examable.
- What classroom material should later confirm.

### `self-check-questions.md`

For each high or medium confidence point, write:

- Definition check.
- Transfer/application check.
- Error/confusion check.

For low-confidence points, ask verification-oriented questions such as "Did the teacher emphasize this term?" or "Does this appear in the chapter exercises?"

### `source-confidence.md`

Record:

- Course, textbook, chapter range.
- Whether network search was used.
- Source categories used, not long pasted source text.
- High-risk gaps that need real materials.
- Items excluded or demoted because they were outside the chapter range.

## Mock Paper Rule

Do not generate a mock paper or answer key by default.

If the user explicitly requests one, place this warning at the top:

`无资料模式生成，不能视为押题或真实考试重点。`

Also mark every question with a confidence label and source basis.
