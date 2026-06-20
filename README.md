# Exam Review Factory / 期末考试复习提纲制作

<p>
  <a href="#english"><img alt="English" src="https://img.shields.io/badge/README-English-blue"></a>
  <a href="#简体中文"><img alt="简体中文" src="https://img.shields.io/badge/README-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-red"></a>
</p>

## English

`exam-review-factory` is a Codex skill for turning course materials into exam review deliverables:

- review outlines
- written self-check questions
- OCR and image notes
- source-confidence reports for no-material starts
- optional mock papers and answer keys
- printable PDF exports

The intended workflow is operator-led. One person runs Codex with this skill, classmates send source materials, and the operator returns Markdown/PDF documents. Classmates do not need Codex.

### Install

Clone the repository, then copy the skill folder into your Codex skills directory:

```powershell
Copy-Item -Recurse .\exam-review-factory "$env:USERPROFILE\.codex\skills\exam-review-factory"
```

Install Python dependencies in the environment you will use for extraction and PDF export:

```powershell
python -m pip install -r requirements.txt
```

Python 3.10-3.13 is recommended for the OCR dependencies. If you are using the Codex desktop bundled Python, use that Python executable for the commands below.

### Use The Skill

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

### No-Material Bootstrap Mode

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

### Extract Materials

```powershell
python .\exam-review-factory\scripts\extract_materials.py --input .\input_materials --out .\outputs\course-materials
```

This writes:

- `materials.md`
- `manifest.json`
- extracted or rendered images under `images/`

### OCR Images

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

### Render PDF

```powershell
python .\exam-review-factory\scripts\render_pdf.py --input .\outputs\course-materials\review-outline.md --output .\outputs\course-materials\review-outline.pdf
```

Markdown remains the editable master copy.

### Public Repository Safety

Do not commit:

- real course materials from classmates
- generated outputs
- OCR intermediate images
- API keys or `.env` files
- personal information

Use the repository for the skill, scripts, and templates only.

## 简体中文

`exam-review-factory` 是一个 Codex skill，用来把课程资料整理成可打印、可继续编辑的期末复习文档。

它适合这样的场景：一个同学或助教负责收集课程文件，在 Codex 中运行本 skill，然后把 Markdown/PDF 复习资料发给其他同学。其他同学不需要使用 Codex。

### 能生成什么

- `review-outline.md`：结构化复习提纲和高频考点
- `self-check-questions.md`：闭卷自测追问
- `image-notes.md`：OCR 文本、图片说明和不确定性标记
- `source-confidence.md`：无资料启动或低置信材料场景下的来源置信说明
- `mock-paper-01.md` 和 `answer-key-01.md`：可选模拟卷和答案要点
- PDF：适合打印或平板批注的导出版

### 安装

克隆仓库后，把 skill 文件夹复制到你的 Codex skills 目录：

```powershell
Copy-Item -Recurse .\exam-review-factory "$env:USERPROFILE\.codex\skills\exam-review-factory"
```

安装提取、OCR 和 PDF 导出依赖：

```powershell
python -m pip install -r requirements.txt
```

OCR 依赖建议使用 Python 3.10-3.13。如果你使用 Codex 桌面端自带 Python，请用该 Python 可执行文件运行脚本。

### 使用方式

在 Codex 中调用：

```text
Use $exam-review-factory to turn these course materials into a review outline, self-check questions, and OCR/image notes.
```

最好同时提供：

- 课程名
- 专业或年级
- 考试日期
- 课程文件
- 考试范围
- 期望输出：提纲、自测题、模拟卷或全部

### 无资料启动模式

如果暂时没有课件、笔记或截图，至少需要提供：

- 课程名
- 教材名
- 章节范围

此模式会默认生成 `review-outline.md`、`self-check-questions.md` 和 `source-confidence.md`。由于没有真实课堂材料，它不会默认生成模拟卷。

示例：

```text
Use $exam-review-factory in no-material mode.
课程：美学
教材：指定美学教材
章节：审美经验、美与崇高
输出：复习提纲和自测题
```

### 提取资料

```powershell
python .\exam-review-factory\scripts\extract_materials.py --input .\input_materials --out .\outputs\course-materials
```

会写出：

- `materials.md`
- `manifest.json`
- `images/` 下的提取图片或渲染页面

### OCR 图片

```powershell
python .\exam-review-factory\scripts\ocr_images.py --image-dir .\outputs\course-materials\images --out .\outputs\course-materials\image-notes.md
```

OCR 命令默认可恢复：每识别完一页都会写入页面级缓存，刷新合并版 Markdown，并在缓存目录下写出 manifest。

常用参数：

```powershell
# 按排序后的图片序号处理一小批。
python .\exam-review-factory\scripts\ocr_images.py --image-dir .\outputs\course-materials\images --out .\outputs\course-materials\image-notes.md --start-index 1 --end-index 10

# 使用确定性的单 worker OCR。
python .\exam-review-factory\scripts\ocr_images.py --image-dir .\outputs\course-materials\images --out .\outputs\course-materials\image-notes.md --workers 1

# 忽略缓存，强制重跑 OCR。
python .\exam-review-factory\scripts\ocr_images.py --image-dir .\outputs\course-materials\images --out .\outputs\course-materials\image-notes.md --no-resume
```

默认 `--workers auto` 会先抽样 benchmark 保守 worker 数。如果并发 OCR 没有更快或出现失败，会回退到单 worker。低置信或可疑 OCR 不应直接作为答案依据，需要人工核对。

### 导出 PDF

```powershell
python .\exam-review-factory\scripts\render_pdf.py --input .\outputs\course-materials\review-outline.md --output .\outputs\course-materials\review-outline.pdf
```

Markdown 是主版本，PDF 适合打印和批注。

### 公开仓库安全

不要提交：

- 同学提供的真实课程资料
- 生成的复习输出
- OCR 中间图片
- API key 或 `.env` 文件
- 个人隐私信息

仓库只保存 skill、脚本、模板和说明文档。
