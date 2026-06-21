---
name: exam-review-factory
description: Produce exam-review outlines, self-check Socratic questions, OCR/image notes, source-confidence reports, mock papers, and answer keys from course materials or no-material course anchors. Use for final-exam revision workflows involving PDF, DOCX, PPTX, screenshots, scanned pages, formula images, diagrams, textbook chapter ranges, bootstrap/no-material review starts, or mixed humanities/engineering course files.
---

# Exam Review Factory

## Overview

Use this skill when the user is an operator who receives classmates' course files and needs to return printable revision documents. The classmate does not need Codex; Codex produces Markdown/PDF deliverables for them.

Default deliverables:

- `review-outline.md`: structured course outline with high-frequency points.
- `review-outline.pdf`: printable version of the review outline.
- `self-check-questions.md`: written Socratic self-check questions.
- `self-check-questions.pdf`: printable version when self-check questions are generated.
- `image-notes.md`: OCR text, visual interpretation notes, and uncertainty flags.
- `source-confidence.md` or `ocr-confidence.md`: required when OCR, scanned pages, or no-material mode affect reliability.
- Optional: `mock-paper-01.md` and `answer-key-01.md`.

## Workflow Decision

Choose one mode before generating outputs:

- Use material mode when the user provides course files, screenshots, scanned pages, or OCR targets.
- Use bootstrap/no-material mode when the user has no files but provides course, textbook, and chapter range.
- Refuse to treat "course name only" as normal bootstrap input. Ask for textbook and chapters, or produce only a low-confidence "materials to collect" checklist.

## Intake

Before processing, collect or infer:

- Course name, major, exam date, exam scope, target difficulty, and preferred output language.
- Source files: PDF, DOCX, PPTX, PNG, JPG, JPEG, TIFF, or BMP.
- Bootstrap anchors when no files exist: course name, textbook name, and chapter range. Exam type, grade level, major, and teacher emphasis are optional weighting hints.
- Whether the user needs a concise outline, an intensive outline, a mock paper, or all outputs.

If the user provides incomplete requirements, ask only for missing high-impact details. Default to a concise outline plus self-check questions when time is short.

## Material Extraction

For PDFs, especially textbooks, inspect the text layer before rendering pages or running OCR:

```bash
python exam-review-factory/scripts/inspect_pdf_text_layer.py --input <pdf_or_dir> --out outputs/<course>/pdf-text-diagnostics.json
```

If the diagnostics report high text-layer coverage, continue with normal extraction. If the PDF is mostly scanned or image-only, prefer the searchable PDF cache workflow before RapidOCR.

Use `scripts/extract_materials.py` when files are available on disk:

```bash
python exam-review-factory/scripts/extract_materials.py --input <file_or_dir> --out outputs/<course>/materials
```

The script writes `materials.md`, `manifest.json`, and extracted/rendered images. The manifest includes page-level diagnostics for PDFs: text character count, suspected scanned pages, page image path, text-layer coverage, and OCR recommendation. Use `materials.enriched.md` as the main source when it exists; otherwise use `materials.md`.

For text-layer PDFs, `materials.md` is usually enough. For scanned or mixed PDFs, run the OCR workflow before generating review outputs.

For PPTX whole-slide layout or visual-heavy pages, prefer asking the user to export the PPTX as PDF or slide images. Direct PPTX extraction can read text boxes, tables, and embedded images, but not always visual layout.

## Searchable PDF Cache

For mostly scanned PDFs, prefer creating a reusable searchable PDF before generating review outputs. This is a long-term cache layer: the first OCR pass may be slow, but later runs can read the generated text layer directly and avoid repeating OCR.

1. Check OCRmyPDF tooling:

```bash
python exam-review-factory/scripts/check_searchable_pdf_tools.py
```

The checker verifies `ocrmypdf`, `tesseract`, Ghostscript, and the `chi_sim`/`eng` Tesseract language data. The default check is diagnostic-only and must not install anything. If tools are missing and the user wants guided setup, run:

```bash
python exam-review-factory/scripts/check_searchable_pdf_tools.py --offer-install
```

`--offer-install` prints the missing dependencies, asks for confirmation, then performs best-effort setup: Tesseract via `winget` on Windows, OCRmyPDF in a user-level virtual environment, and required Tesseract language data in a safe tessdata location. Ghostscript may still require manual installation from the official Ghostscript download page; if it is missing, report that as a remaining blocker and rerun the check after installation. For automation only, `--install --yes` skips the interactive confirmation. Use `--dry-run` to show the install plan without changing the machine.

2. Create or reuse the searchable PDF cache:

```bash
python exam-review-factory/scripts/make_searchable_pdf.py \
  --input <scan.pdf> \
  --out outputs/<course>/searchable \
  --language chi_sim+eng
```

The script writes cache files under `outputs/<course>/searchable/`:

- `<safe-stem>-<hash8>.searchable.pdf`
- `<safe-stem>-<hash8>.sidecar.txt`
- `<safe-stem>-<hash8>.searchable-report.json`

Default OCRmyPDF behavior uses `--skip-text`, `--deskew`, `--rotate-pages`, `--sidecar`, and `--output-type pdf`. The original PDF is never overwritten. If the same source PDF hash already has a searchable PDF and sidecar, the script reuses the cache unless `--force` is set.

The searchable PDF is a reusable cache layer, not a final review deliverable. After installing or repairing OCR dependencies, always run a small page range first, such as `--pages 4-9`, then inspect the generated searchable PDF text layer before running broader OCR.

3. Extract materials from the searchable PDF:

```bash
python exam-review-factory/scripts/extract_materials.py --input outputs/<course>/searchable/<file>.searchable.pdf --out outputs/<course>/materials
```

Use `--pages 1-20,35-40` with `make_searchable_pdf.py` when the exam scope or table of contents lets you OCR only relevant page ranges. For large scanned textbooks, prefer scope-first searchable PDF generation when the user needs fast exam materials; run whole-book OCR only when broad coverage is needed.

## OCR And Image Understanding

OCR is part of the material pipeline, not just a side note. Prefer the searchable PDF cache workflow for scanned PDFs when OCRmyPDF is available. Use the RapidOCR image workflow below as a fallback when OCRmyPDF is unavailable, when the user does not consent to installing external tools, when OCRmyPDF quality is poor, or when only a small set of page images needs OCR:

1. Check OCR runtime:

```bash
python exam-review-factory/scripts/check_ocr.py
```

If OCR is unavailable, report the install command from the script and continue only with a confidence warning. Do not invent OCR text.

2. Run bulk OCR with Markdown and JSON output:

```bash
python exam-review-factory/scripts/ocr_images.py \
  --image-dir outputs/<course>/materials/images \
  --out outputs/<course>/image-notes.md \
  --json-out outputs/<course>/ocr-results.json \
  --engine auto \
  --skip-existing \
  --checkpoint-every 1
```

Use `--page-filter 1,3-5,10` to OCR only selected pages when the document is large, when the manifest identifies a few missing-text pages, or when an exam scope lets you prioritize chapters. For large scanned textbooks, prefer a scope-first pass based on the table of contents, then run whole-book OCR only if the user needs broad coverage.

`ocr_images.py` writes page-level progress and checkpoints after each new OCR page by default. If a long OCR job is interrupted, rerun it with `--skip-existing` to reuse completed JSON records instead of starting over.

3. Merge OCR into missing-text material pages:

```bash
python exam-review-factory/scripts/merge_ocr_materials.py \
  --materials outputs/<course>/materials/materials.md \
  --manifest outputs/<course>/materials/manifest.json \
  --ocr-json outputs/<course>/ocr-results.json \
  --out outputs/<course>/materials
```

The merge script writes `materials.enriched.md` and `ocr-confidence.md`. It inserts OCR text only where the PDF text layer is missing or too thin. It does not overwrite usable embedded text.

4. Treat low-confidence or suspicious OCR as uncertain. Do not use uncertain OCR as the only basis for an answer key.
5. Use Codex visual understanding for key formula images, optical-path diagrams, structure diagrams, and OCR-low-confidence pages.
6. Record visual explanations, suspicious OCR, and unresolved uncertainty in `image-notes.md` and `ocr-confidence.md`.

Codex can read important images in context, but this skill must not assume a hidden batch `codex_ocr()` API. Bulk OCR should be handled by script; Codex vision should be used selectively for meaning.

## Bootstrap / No-Material Mode

Use bootstrap mode only when no course files are available and the user provides at least:

- Course name.
- Textbook name.
- Chapter range.

Read `references/bootstrap-mode.md` before generating bootstrap outputs. Network search may be used only as a low-weight supplement; textbook chapters are the primary scope boundary.

Default bootstrap outputs:

- `review-outline.md`
- `self-check-questions.md`
- `source-confidence.md` using `assets/source-confidence-template.md`

Do not generate `mock-paper-01.md` or `answer-key-01.md` in bootstrap mode unless the user explicitly asks. If a mock paper is requested in bootstrap mode, add this line at the top of the file:

Use the exact Chinese bootstrap warning defined in `references/bootstrap-mode.md`.

Every bootstrap outline item must include:

- Confidence: use the Chinese confidence labels defined in `references/bootstrap-mode.md`.
- Basis: textbook chapter anchor, general disciplinary core, public-source supplement, or user hint.
- Calibration note: whether classroom notes, syllabus, teacher emphasis, or real materials are still needed.

## Outline Generation

Create `review-outline.md` using `assets/outline-template.md`.

Before generating, choose the source in this order:

1. `outputs/<course>/materials/materials.enriched.md`
2. `outputs/<course>/materials/materials.md`
3. `image-notes.md` only as a supplement, never as the sole source for firm answer keys when OCR confidence is low.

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

Markdown remains the editable master copy, but user-facing review deliverables should include printable PDFs by default. After creating each final Markdown deliverable, export it with `scripts/render_pdf.py`:

```bash
python exam-review-factory/scripts/render_pdf.py --input outputs/<course>/review-outline.md --output outputs/<course>/review-outline.pdf
```

Do not export draft or partial Markdown. Export the final `review-outline.md`, `self-check-questions.md`, and any requested mock paper or answer key.
