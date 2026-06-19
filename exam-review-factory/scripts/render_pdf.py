#!/usr/bin/env python3
"""Render simple Markdown review documents to printable PDF."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape


def require_reportlab():
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Preformatted

        return {
            "colors": colors,
            "TA_LEFT": TA_LEFT,
            "A4": A4,
            "ParagraphStyle": ParagraphStyle,
            "getSampleStyleSheet": getSampleStyleSheet,
            "mm": mm,
            "pdfmetrics": pdfmetrics,
            "TTFont": TTFont,
            "SimpleDocTemplate": SimpleDocTemplate,
            "Paragraph": Paragraph,
            "Spacer": Spacer,
            "Table": Table,
            "TableStyle": TableStyle,
            "Preformatted": Preformatted,
        }
    except ImportError as exc:
        raise SystemExit(
            "Missing reportlab. Install dependencies with: python -m pip install -r requirements.txt"
        ) from exc


def register_font(rl) -> str:
    candidates = [
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/simsun.ttc"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    ]
    for font_path in candidates:
        if font_path.exists():
            try:
                rl["pdfmetrics"].registerFont(rl["TTFont"]("CJKBody", str(font_path)))
                return "CJKBody"
            except Exception:
                continue
    return "Helvetica"


def build_styles(rl, font_name: str):
    styles = rl["getSampleStyleSheet"]()
    ParagraphStyle = rl["ParagraphStyle"]
    TA_LEFT = rl["TA_LEFT"]
    return {
        "h1": ParagraphStyle(
            "h1",
            parent=styles["Heading1"],
            fontName=font_name,
            fontSize=18,
            leading=24,
            spaceAfter=10,
            alignment=TA_LEFT,
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=styles["Heading2"],
            fontName=font_name,
            fontSize=14,
            leading=20,
            spaceBefore=8,
            spaceAfter=6,
            alignment=TA_LEFT,
        ),
        "h3": ParagraphStyle(
            "h3",
            parent=styles["Heading3"],
            fontName=font_name,
            fontSize=12,
            leading=18,
            spaceBefore=6,
            spaceAfter=4,
            alignment=TA_LEFT,
        ),
        "body": ParagraphStyle(
            "body",
            parent=styles["BodyText"],
            fontName=font_name,
            fontSize=10.5,
            leading=16,
            spaceAfter=4,
            alignment=TA_LEFT,
        ),
        "code": ParagraphStyle(
            "code",
            parent=styles["Code"],
            fontName="Courier",
            fontSize=8,
            leading=11,
            spaceAfter=6,
        ),
    }


def inline_markdown(text: str) -> str:
    escaped = escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"`([^`]+)`", '<font name="Courier">\\1</font>', escaped)
    return escaped


def parse_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    table_lines = []
    index = start
    while index < len(lines) and lines[index].strip().startswith("|"):
        table_lines.append(lines[index].strip())
        index += 1

    rows = []
    for raw in table_lines:
        cells = [cell.strip() for cell in raw.strip("|").split("|")]
        if all(set(cell) <= {"-", ":", " "} for cell in cells):
            continue
        rows.append(cells)
    return rows, index


def markdown_to_story(markdown: str, rl, styles):
    Paragraph = rl["Paragraph"]
    Spacer = rl["Spacer"]
    Table = rl["Table"]
    TableStyle = rl["TableStyle"]
    Preformatted = rl["Preformatted"]
    colors = rl["colors"]
    mm = rl["mm"]

    story = []
    lines = markdown.splitlines()
    index = 0
    in_code = False
    code_lines: list[str] = []

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if stripped.startswith("```"):
            if in_code:
                story.append(Preformatted("\n".join(code_lines), styles["code"]))
                story.append(Spacer(1, 2 * mm))
                code_lines = []
                in_code = False
            else:
                in_code = True
            index += 1
            continue

        if in_code:
            code_lines.append(line)
            index += 1
            continue

        if not stripped:
            story.append(Spacer(1, 2 * mm))
            index += 1
            continue

        if stripped.startswith("|"):
            rows, next_index = parse_table(lines, index)
            if rows:
                table = Table([[Paragraph(inline_markdown(cell), styles["body"]) for cell in row] for row in rows])
                table.setStyle(
                    TableStyle(
                        [
                            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ]
                    )
                )
                story.append(table)
                story.append(Spacer(1, 2 * mm))
            index = next_index
            continue

        if stripped.startswith("# "):
            story.append(Paragraph(inline_markdown(stripped[2:].strip()), styles["h1"]))
        elif stripped.startswith("## "):
            story.append(Paragraph(inline_markdown(stripped[3:].strip()), styles["h2"]))
        elif stripped.startswith("### "):
            story.append(Paragraph(inline_markdown(stripped[4:].strip()), styles["h3"]))
        elif re.match(r"^[-*]\s+", stripped):
            story.append(Paragraph("• " + inline_markdown(stripped[2:].strip()), styles["body"]))
        elif re.match(r"^\d+\.\s+", stripped):
            story.append(Paragraph(inline_markdown(stripped), styles["body"]))
        else:
            story.append(Paragraph(inline_markdown(stripped), styles["body"]))
        index += 1

    if code_lines:
        story.append(Preformatted("\n".join(code_lines), styles["code"]))
    return story


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a Markdown review document to PDF.")
    parser.add_argument("--input", required=True, help="Markdown input file.")
    parser.add_argument("--output", required=True, help="PDF output file.")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    if not input_path.exists():
        print(f"Input does not exist: {input_path}", file=sys.stderr)
        return 2

    rl = require_reportlab()
    font_name = register_font(rl)
    styles = build_styles(rl, font_name)
    markdown = input_path.read_text(encoding="utf-8")
    story = markdown_to_story(markdown, rl, styles)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = rl["SimpleDocTemplate"](
        str(output_path),
        pagesize=rl["A4"],
        leftMargin=18 * rl["mm"],
        rightMargin=18 * rl["mm"],
        topMargin=18 * rl["mm"],
        bottomMargin=18 * rl["mm"],
        title=input_path.stem,
    )
    doc.build(story)
    print(f"Wrote {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
