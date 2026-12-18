"""Render the bilingual Markdown specifications as deterministic, paginated PDFs."""
from __future__ import annotations

import argparse
import html
import os
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#17384f")
TEAL = colors.HexColor("#176b68")
TEXT = colors.HexColor("#26343d")
MUTED = colors.HexColor("#65727b")
RULE = colors.HexColor("#9dabb3")
PALE = colors.HexColor("#f3f6f7")
LINK = re.compile(r"\[([^]]+)\]\((https?://[^)]+)\)")
TOKEN = re.compile(r"(\[[^]]+\]\(https?://[^)]+\)|\*\*[^*]+\*\*|`[^`]+`)")
SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
SUBSCRIPT = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def escaped(text: str) -> str:
    value = html.escape(text)
    value = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda match: f"<super>{match.group().translate(SUPERSCRIPT)}</super>", value)
    return re.sub(r"[₀₁₂₃₄₅₆₇₈₉]+", lambda match: f"<sub>{match.group().translate(SUBSCRIPT)}</sub>", value)


def display_width(text: str) -> int:
    return sum(2 if ord(char) > 255 else 1 for char in re.sub(r"[`*\[\]]", "", text))


def inline(text: str) -> str:
    """Convert the small inline-Markdown subset used by the specifications."""
    output = []
    for part in TOKEN.split(text):
        if not part:
            continue
        link = LINK.fullmatch(part)
        if link:
            label, url = link.groups()
            output.append(f'<link href="{html.escape(url, quote=True)}" color="#176b68">{escaped(label)}</link>')
        elif part.startswith("**") and part.endswith("**"):
            output.append(f"<b>{escaped(part[2:-2])}</b>")
        elif part.startswith("`") and part.endswith("`"):
            output.append(f'<font color="#17384f">{escaped(part[1:-1])}</font>')
        else:
            output.append(escaped(part))
    return "".join(output)


def styles_for(chinese: bool):
    base = getSampleStyleSheet()
    wrap = "CJK" if chinese else None
    return {
        "title": ParagraphStyle("SpecTitle", parent=base["Title"], fontName="AerBold", fontSize=25,
                                leading=33, textColor=NAVY, alignment=TA_CENTER, spaceAfter=8 * mm),
        "subtitle": ParagraphStyle("SpecSubtitle", parent=base["Normal"], fontName="AerBold", fontSize=15,
                                   leading=22, textColor=TEAL, alignment=TA_CENTER, wordWrap=wrap, spaceAfter=5 * mm),
        "h2": ParagraphStyle("SpecH2", parent=base["Heading2"], fontName="AerBold", fontSize=16,
                             leading=22, textColor=NAVY, wordWrap=wrap, spaceBefore=3 * mm,
                             spaceAfter=4 * mm, keepWithNext=True),
        "h3": ParagraphStyle("SpecH3", parent=base["Heading3"], fontName="AerBold", fontSize=11.5,
                             leading=17, textColor=TEAL, wordWrap=wrap, spaceBefore=4 * mm,
                             spaceAfter=2 * mm, keepWithNext=True),
        "body": ParagraphStyle("SpecBody", parent=base["BodyText"], fontName="Aer", fontSize=9.6,
                               leading=15.3, textColor=TEXT, wordWrap=wrap, spaceAfter=2.7 * mm,
                               allowWidows=0, allowOrphans=0),
        "bullet": ParagraphStyle("SpecBullet", parent=base["BodyText"], fontName="Aer", fontSize=9.6,
                                 leading=15.3, textColor=TEXT, wordWrap=wrap, leftIndent=6 * mm,
                                 firstLineIndent=-4 * mm, spaceAfter=1.8 * mm),
        "quote": ParagraphStyle("SpecQuote", parent=base["BodyText"], fontName="Aer", fontSize=9.2,
                                leading=14.5, textColor=TEXT, wordWrap=wrap, leftIndent=5 * mm,
                                rightIndent=3 * mm, borderColor=TEAL, borderWidth=0,
                                borderPadding=6, backColor=PALE, spaceBefore=2 * mm, spaceAfter=3 * mm),
        "table": ParagraphStyle("SpecTable", parent=base["BodyText"], fontName="Aer", fontSize=8.1,
                                leading=11.2, textColor=TEXT, wordWrap=wrap),
        "table_head": ParagraphStyle("SpecTableHead", parent=base["BodyText"], fontName="AerBold", fontSize=8.1,
                                     leading=11.2, textColor=TEXT, wordWrap=wrap),
        "code": ParagraphStyle("SpecCode", parent=base["Code"], fontName="Aer", fontSize=7.9,
                               leading=11.2, textColor=TEXT, backColor=PALE, leftIndent=3 * mm,
                               rightIndent=3 * mm, borderPadding=6, spaceBefore=2 * mm, spaceAfter=3 * mm),
        "caption": ParagraphStyle("SpecCaption", parent=base["BodyText"], fontName="Aer", fontSize=8.5,
                                  leading=12, textColor=MUTED, alignment=TA_CENTER, wordWrap=wrap,
                                  spaceAfter=4 * mm),
    }


def table_flowable(rows, styles, available_width):
    columns = len(rows[0])
    separators = rows[1]
    data_rows = [rows[0], *rows[2:]]
    aligns = ["RIGHT" if sep.endswith(":") else "LEFT" for sep in separators]
    weights = []
    for column in range(columns):
        longest = max(display_width(row[column]) for row in data_rows)
        numeric = aligns[column] == "RIGHT"
        weights.append(min(max(longest, 5), 16 if numeric else 40))
    widths = [available_width * weight / sum(weights) for weight in weights]
    minimum = min(25 * mm, available_width / columns)
    widths = [max(minimum, width) for width in widths]
    widths = [width * available_width / sum(widths) for width in widths]
    cooked = []
    for r, row in enumerate(data_rows):
        style = styles["table_head"] if r == 0 else styles["table"]
        cooked.append([Paragraph(inline(cell), style) for cell in row])
    commands = [
        ("LINEABOVE", (0, 0), (-1, 0), 1.2, NAVY),
        ("LINEBELOW", (0, 0), (-1, 0), 0.65, RULE),
        ("LINEBELOW", (0, -1), (-1, -1), 1.2, NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    commands += [("ALIGN", (column, 1), (column, -1), align) for column, align in enumerate(aligns)]
    table = Table(cooked, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle(commands))
    return table


def markdown_story(text: str, styles, available_width: float):
    lines = text.splitlines()
    story = []
    index = 0
    chapter = 0
    title_seen = False
    while index < len(lines):
        raw = lines[index]
        line = raw.strip()
        if not line:
            index += 1
            continue
        if line.startswith("```"):
            code = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code.append(lines[index])
                index += 1
            index += 1
            story.append(Preformatted("\n".join(code), styles["code"], maxLineLength=110))
            continue
        if line.startswith("|") and index + 1 < len(lines) and re.fullmatch(r"\|(?:\s*:?-+:?\s*\|)+", lines[index + 1].strip()):
            rows = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                rows.append([cell.strip() for cell in lines[index].strip().strip("|").split("|")])
                index += 1
            if any(len(row) != len(rows[0]) for row in rows):
                raise ValueError("inconsistent Markdown table")
            story.extend([table_flowable(rows, styles, available_width), Spacer(1, 3 * mm)])
            continue
        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading:
            level, label = len(heading.group(1)), heading.group(2)
            if level == 1 and not title_seen:
                story.append(Paragraph(inline(label), styles["title"]))
                title_seen = True
            elif level == 2:
                if chapter:
                    story.append(CondPageBreak(55 * mm))
                story.append(Paragraph(inline(label), styles["h2"]))
                chapter += 1
            elif level == 3:
                story.append(Paragraph(inline(label), styles["h3"]))
            else:
                story.append(Paragraph(inline(label), styles["subtitle"]))
            index += 1
            continue
        if line.startswith(">"):
            story.append(Paragraph(inline(line[1:].strip()), styles["quote"]))
        elif re.match(r"^-\s+", line):
            story.append(Paragraph("• " + inline(re.sub(r"^-\s+", "", line)), styles["bullet"]))
        elif re.match(r"^\d+\.\s+", line):
            match = re.match(r"^(\d+\.)\s+(.+)$", line)
            story.append(Paragraph(f"{match.group(1)} {inline(match.group(2))}", styles["bullet"]))
        else:
            # The source uses one logical paragraph per line. Adjacent plain lines
            # are joined only when Markdown itself continues the same paragraph.
            paragraph = line
            while index + 1 < len(lines):
                nxt = lines[index + 1].strip()
                if not nxt or nxt.startswith(("#", "|", ">", "```", "- ")) or re.match(r"^\d+\.\s+", nxt):
                    break
                paragraph += " " + nxt
                index += 1
            style = styles["subtitle"] if title_seen and not chapter and len(story) < 3 else styles["body"]
            story.append(Paragraph(inline(paragraph), style))
        index += 1
    return story


def render(source: Path, output: Path, chinese: bool, font_regular=None, font_bold=None):
    regular = font_regular or os.environ.get("AER_CJK_FONT_REGULAR") or os.environ.get("DAIMON_CJK_FONT_REGULAR")
    bold = font_bold or os.environ.get("AER_CJK_FONT_BOLD") or os.environ.get("DAIMON_CJK_FONT_BOLD")
    for name, path in (("Aer", regular), ("AerBold", bold)):
        if not path:
            raise RuntimeError("provide --font-regular/--font-bold or set AER_CJK_FONT_REGULAR/AER_CJK_FONT_BOLD")
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, path))
    pdfmetrics.registerFontFamily("Aer", normal="Aer", bold="AerBold", italic="Aer", boldItalic="AerBold")
    styles = styles_for(chinese)
    width, height = A4
    left = right = 23 * mm
    top, bottom = 23 * mm, 21 * mm
    output.parent.mkdir(parents=True, exist_ok=True)
    doc = BaseDocTemplate(str(output), pagesize=A4, leftMargin=left, rightMargin=right,
                          topMargin=top, bottomMargin=bottom, title=f"AER-NC 4.0 — {source.stem}",
                          author="Junpai Chen", subject="Wire revision 4 binary format specification",
                          creator="AER-NC tools/document.py", invariant=1)
    frame = Frame(left, bottom, width - left - right, height - top - bottom, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

    def decorate(canvas, document):
        canvas.saveState()
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.45)
        canvas.line(left, height - 15 * mm, width - right, height - 15 * mm)
        canvas.line(left, 14 * mm, width - right, 14 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont("Aer", 8)
        canvas.drawString(left, height - 12 * mm, "AER-NC  /  BINARY FORMAT SPECIFICATION")
        canvas.drawRightString(width - right, height - 12 * mm, "WIRE REVISION 4  /  SOFTWARE 5.0.1")
        canvas.drawString(left, 9 * mm, "2026-12-17")
        canvas.drawRightString(width - right, 9 * mm, f"PAGE {document.page}")
        canvas.restoreState()

    doc.addPageTemplates([PageTemplate(id="spec", frames=[frame], onPage=decorate)])
    story = markdown_story(source.read_text(encoding="utf-8"), styles, frame.width)
    doc.build(story)
    print(f"Rendered {source.name} -> {output.name}: {output.stat().st_size} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("docs"))
    parser.add_argument("--font-regular", help="TrueType font with full specification glyph coverage")
    parser.add_argument("--font-bold", help="bold TrueType font with full specification glyph coverage")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    for language in ("CN", "EN"):
        source = root / "docs" / f"AER-NC-4.0-{language}.md"
        render(source, args.output_dir / f"AER-NC-4.0-{language}.pdf", language == "CN",
               args.font_regular, args.font_bold)


if __name__ == "__main__":
    main()
