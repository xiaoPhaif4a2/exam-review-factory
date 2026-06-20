# Exam Review Factory

[简体中文 README](README.zh-CN.md) · [About / 关于](ABOUT.md)

`exam-review-factory` is a Codex skill for turning course materials into exam review deliverables:

- review outlines
- written self-check questions
- OCR and image notes
- source-confidence reports for no-material starts
- optional mock papers and answer keys
- printable PDF exports

The intended workflow is operator-led. One person runs Codex with this skill, classmates send source materials, and the operator returns Markdown/PDF documents. Classmates do not need Codex.

## Install

Clone the repository, then copy the skill folder into your Codex skills directory:

```powershell
Copy-Item -Recurse .\exam-review-factory "$env:USERPROFILE\.codex\skills\exam-review-factory"
```

Install Python dependencies in the environment you will use for extraction and PDF export:

```powershell
python -m pip install -r requirements.txt
```

Python 3.10-3.13 is recommended for the OCR dependencies. If you are using the Codex desktop bundled Python, use that Python executable for the commands below.

## Use The Skill

In Codex, invoke:

```text
Use $exam-review-factory to turn these course materials into a review outline, self-check questions, and OCR/image notes.
```

Provide:

- course name
- major
- exam date
- source files
- exam scope if known
- desired output: outline, self-check questions, mock paper, or all

## No-Material Bootstrap Mode

When no files are available, provide at least:

- course name
- textbook name
- chapter range

The skill will generate `review-outline.md`, `self-check-questions.md`, and `source-confidence.md`. It will not generate a mock paper by default because the source confidence is lower than real course materials.

Example:

```text
Use $exam-review-factory in no-material mode.
Course: Aesthetics
Textbook: my assigned aesthetics textbook
Chapters: aesthetic experience, beauty and sublimity
Output: review outline and self-check questions
```

## Extract Materials

```powershell
python .\exam-review-factory\scripts\extract_materials.py --input .\input_materials --out .\outputs\course-materials
```

This writes:

- `materials.md`
- `manifest.json`
- extracted or rendered images under `images/`

## OCR Images

```powershell
python .\exam-review-factory\scripts\ocr_images.py --image-dir .\outputs\course-materials\images --out .\outputs\course-materials\image-notes.md
```

The OCR command is resumable. It writes page-level cache files beside the output, updates the combined Markdown after each page, and writes a manifest with progress and timing information.

Useful options:

```powershell
# Process a small batch by sorted image index.
python .\exam-review-factory\scripts\ocr_images.py --image-dir .\outputs\course-materials\images --out .\outputs\course-materials\image-notes.md --start-index 1 --end-index 10

# Force deterministic single-worker OCR.
python .\exam-review-factory\scripts\ocr_images.py --image-dir .\outputs\course-materials\images --out .\outputs\course-materials\image-notes.md --workers 1

# Rerun OCR instead of resuming from cache.
python .\exam-review-factory\scripts\ocr_images.py --image-dir .\outputs\course-materials\images --out .\outputs\course-materials\image-notes.md --no-resume
```

`--workers auto` is the default. It samples a few pages, compares conservative worker counts, and falls back to one worker if parallel OCR is not faster or fails. Low-confidence or suspicious OCR should be verified before it is used in an answer key.

## Render PDF

```powershell
python .\exam-review-factory\scripts\render_pdf.py --input .\outputs\course-materials\review-outline.md --output .\outputs\course-materials\review-outline.pdf
```

Markdown remains the editable master copy.

## Public Repository Safety

Do not commit:

- real course materials from classmates
- generated outputs
- OCR intermediate images
- API keys or `.env` files
- personal information

Use the repository for the skill, scripts, and templates only.
