---
name: exam-review-factory
description: Produce exam-review outlines, self-check Socratic questions, OCR/image notes, mock papers, and answer keys from course materials. Use for final-exam revision workflows involving PDF, DOCX, PPTX, screenshots, scanned pages, formula images, diagrams, or mixed humanities/engineering course files.
---

# Exam Review Factory

## Overview

Use this skill when the user is an operator who receives classmates' course files and needs to return printable revision documents. The classmate does not need Codex; Codex produces Markdown/PDF deliverables for them.

Default deliverables:

- `review-outline.md`: structured course outline with high-frequency points.
- `self-check-questions.md`: written Socratic self-check questions.
- `image-notes.md`: OCR text, visual interpretation notes, and uncertainty flags.
- Optional: `mock-paper-01.md` and `answer-key-01.md`.

## Intake

Before processing, collect or infer:

- Course name, major, exam date, exam scope, target difficulty, and preferred output language.
- Source files: PDF, DOCX, PPTX, PNG, JPG, JPEG, TIFF, or BMP.
- Whether the user needs a concise outline, an intensive outline, a mock paper, or all outputs.

If the user provides incomplete requirements, ask only for missing high-impact details. Default to a concise outline plus self-check questions when time is short.

## Material Extraction

Use `scripts/extract_materials.py` when files are available on disk:

```bash
python exam-review-factory/scripts/extract_materials.py --input <file_or_dir> --out outputs/<course>/materials
```

The script writes `materials.md`, `manifest.json`, and extracted/rendered images. Use the extracted Markdown as the main source, then inspect images when the material depends on diagrams, formulas, scanned pages, or slide screenshots.

For PPTX whole-slide layout or visual-heavy pages, prefer asking the user to export the PPTX as PDF or slide images. Direct PPTX extraction can read text boxes, tables, and embedded images, but not always visual layout.

## OCR And Image Understanding

Use a mixed approach:

1. Run bulk OCR with `scripts/ocr_images.py`:

```bash
python exam-review-factory/scripts/ocr_images.py --image-dir outputs/<course>/materials/images --out outputs/<course>/image-notes.md
```

2. Treat low-confidence or suspicious OCR as uncertain. Do not use uncertain OCR as the only basis for an answer key.
3. Use Codex visual understanding for key formula images, optical-path diagrams, structure diagrams, and OCR-low-confidence pages.
4. Record visual explanations, suspicious OCR, and unresolved uncertainty in `image-notes.md`.

Codex can read important images in context, but this skill must not assume a hidden batch `codex_ocr()` API. Bulk OCR should be handled by script; Codex vision should be used selectively for meaning.

## Outline Generation

Create `review-outline.md` using `assets/outline-template.md`.

For each section, include:

- High-frequency exam points.
- Core concepts and definitions.
- Important relations, formulas, or argument chains.
- Easy-confusion points and likely traps.
- Typical exam question forms.
- Source trace, such as file name, page, slide, heading, or image note.

For humanities courses, emphasize terminology, schools, authors, texts, historical context, comparison, and argument angles.

For engineering courses, emphasize definitions, formulas, variables, assumptions, derivation steps, diagram meaning, and common calculation templates.

## Self-Check Questions

Create `self-check-questions.md` using `assets/self-check-template.md`.

Use written Socratic prompts rather than live dialogue. For each core point, include:

- Definition check: "Can you define it without reading notes?"
- Transfer check: "Can you apply it to a new example/problem?"
- Error check: "What is the most likely confusion or wrong step?"

Keep questions answerable from the outline and source materials. The classmate should be able to use the document without Codex.

## Optional Mock Paper

Read `references/question-blueprints.md` before generating a mock paper or answer key.

Each answer key must include:

- Reference answer.
- Scoring points.
- Common mistakes.
- Source trace.

If OCR or image interpretation was uncertain, mark the item as "needs source verification" instead of presenting it as a firm answer.

## PDF Export

Use `scripts/render_pdf.py` for printable Chinese PDF output:

```bash
python exam-review-factory/scripts/render_pdf.py --input outputs/<course>/review-outline.md --output outputs/<course>/review-outline.pdf
```

Export only after the Markdown is acceptable. Markdown is the editable master copy.
