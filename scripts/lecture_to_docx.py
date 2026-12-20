"""Convert the classroom lecture Markdown into a styled Word handout.

Usage:
    python scripts/lecture_to_docx.py <input.md> <output.docx>

Supports the subset used by docs/teaching/屏幕编码器陀螺仪_讲稿.md:
headings, fenced code (also inside blockquotes), pipe tables, blockquotes,
ordered/unordered lists, horizontal rules, bold and inline code.
"""

import re
import sys

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt, RGBColor

BODY_EA = "宋体"
BODY_LATIN = "Calibri"
HEAD_EA = "微软雅黑"
CODE_FONT = "Consolas"

BODY_SIZE = 10.5
QUOTE_SIZE = 10
CODE_SIZE = 8.6
TABLE_SIZE = 8.8
HEAD1_SIZE = 16
HEAD2_SIZE = 13
TITLE_SIZE = 22

ACCENT = RGBColor(0x0B, 0x4F, 0x6C)
ACCENT2 = RGBColor(0x1F, 0x6F, 0x8B)
BODY_COLOR = RGBColor(0x22, 0x2B, 0x33)
QUOTE_COLOR = RGBColor(0x33, 0x41, 0x4D)
CODE_COLOR = RGBColor(0x1F, 0x3A, 0x4D)
INLINE_CODE_COLOR = RGBColor(0xA3, 0x2B, 0x2B)
GRAY = RGBColor(0x6B, 0x7A, 0x88)

QUOTE_FILL = "F5F8FB"
CODE_FILL = "F3F5F8"
TABLE_HEAD_FILL = "E6EEF5"
TABLE_ZEBRA_FILL = "F7F9FB"

FENCE_RE = re.compile(r"^\s*```")
LIST_NUM_RE = re.compile(r"^(\d+)\.\s+(.*)$")
LIST_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")
SEP_RE = re.compile(r"^\|?[\s:|-]+\|?$")


# --------------------------------------------------------------------------
# low-level OOXML helpers
# --------------------------------------------------------------------------
def _rfonts(rpr, latin, ea):
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:eastAsia"), ea)
    rfonts.set(qn("w:cs"), latin)


def format_run(run, size=BODY_SIZE, bold=False, color=None,
               latin=BODY_LATIN, ea=BODY_EA, italic=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color
    _rfonts(run._element.get_or_add_rPr(), latin, ea)


def shade_run(run, fill):
    rpr = run._element.get_or_add_rPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    rpr.insert_element_before(
        shd,
        "w:fitText", "w:vertAlign", "w:rtl", "w:cs", "w:em",
        "w:lang", "w:eastAsianLayout", "w:specVanish", "w:oMath",
    )


def shade_paragraph(paragraph, fill):
    ppr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    ppr.insert_element_before(
        shd,
        "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
        "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE",
        "w:autoSpaceDN", "w:bidi", "w:adjustRightInd", "w:snapToGrid",
        "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents",
        "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment",
        "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle",
        "w:rPr", "w:sectPr", "w:pPrChange",
    )


def border_paragraph(paragraph, side, color, size=18, space=6):
    ppr = paragraph._p.get_or_add_pPr()
    pbdr = ppr.find(qn("w:pBdr"))
    if pbdr is None:
        pbdr = OxmlElement("w:pBdr")
        ppr.insert_element_before(
            pbdr,
            "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku",
            "w:wordWrap", "w:overflowPunct", "w:topLinePunct",
            "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi", "w:adjustRightInd",
            "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing",
            "w:mirrorIndents", "w:suppressOverlap", "w:jc",
            "w:textDirection", "w:textAlignment", "w:textboxTightWrap",
            "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr",
            "w:pPrChange",
        )
    el = OxmlElement("w:" + side)
    el.set(qn("w:val"), "single")
    el.set(qn("w:sz"), str(size))
    el.set(qn("w:space"), str(space))
    el.set(qn("w:color"), color)
    pbdr.append(el)


def shade_cell(cell, fill):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcpr.insert_element_before(
        shd, "w:noWrap", "w:tcMar", "w:textDirection",
        "w:tcFitText", "w:vAlign", "w:hideMark",
    )


def add_page_field(paragraph):
    run = paragraph.add_run()
    format_run(run, size=8.5, color=GRAY, ea=HEAD_EA)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    placeholder = OxmlElement("w:t")
    placeholder.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(sep)
    run._r.append(placeholder)
    run._r.append(end)


def keep_with_next(paragraph, value=True):
    paragraph.paragraph_format.keep_with_next = value


# --------------------------------------------------------------------------
# inline parser: **bold** and `code` (code may sit inside bold)
# --------------------------------------------------------------------------
def add_inline(paragraph, text, size=BODY_SIZE, color=BODY_COLOR, bold=False):
    for part in re.split(r"(\*\*.+?\*\*)", text):
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            add_inline(paragraph, part[2:-2], size=size, color=color, bold=True)
            continue
        for sub in re.split(r"(`[^`]+`)", part):
            if sub.startswith("`") and sub.endswith("`") and len(sub) > 2:
                run = paragraph.add_run(sub[1:-1])
                format_run(run, size=size - 0.8, bold=bold,
                           color=INLINE_CODE_COLOR, latin=CODE_FONT, ea=CODE_FONT)
                shade_run(run, "EDF1F5")
            elif sub:
                run = paragraph.add_run(sub)
                format_run(run, size=size, bold=bold, color=color)


def join_lines(lines):
    """Join hard-wrapped Markdown lines without adding spaces between CJK."""
    out = ""
    for line in lines:
        line = line.strip()
        if not out:
            out = line
        elif re.search(r"[\u4e00-\u9fff]$", out) and re.match(r"[\u4e00-\u9fff]", line):
            out += line
        else:
            out += " " + line
    return out


# --------------------------------------------------------------------------
# document builder
# --------------------------------------------------------------------------
class Builder:
    def __init__(self):
        self.doc = Document()
        self._setup_page()
        self._setup_styles()

    # ---- page / styles -----------------------------------------------------
    def _setup_page(self):
        section = self.doc.sections[0]
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.left_margin = Mm(21)
        section.right_margin = Mm(21)
        section.top_margin = Mm(20)
        section.bottom_margin = Mm(18)
        section.footer_distance = Mm(9)

        footer = section.footer
        p = footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run("《屏幕 · 编码器 · 陀螺仪》课堂讲稿　·　第 ")
        format_run(r, size=8.5, color=GRAY, ea=HEAD_EA)
        add_page_field(p)
        r2 = p.add_run(" 页")
        format_run(r2, size=8.5, color=GRAY, ea=HEAD_EA)

    def _setup_styles(self):
        styles = self.doc.styles

        normal = styles["Normal"]
        normal.font.name = BODY_LATIN
        normal.font.size = Pt(BODY_SIZE)
        normal.font.color.rgb = BODY_COLOR
        _rfonts(normal.element.get_or_add_rPr(), BODY_LATIN, BODY_EA)
        pf = normal.paragraph_format
        pf.line_spacing = 1.35
        pf.space_before = Pt(0)
        pf.space_after = Pt(4)

        h1 = styles["Heading 1"]
        h1.font.name = HEAD_EA
        h1.font.size = Pt(HEAD1_SIZE)
        h1.font.bold = True
        h1.font.color.rgb = ACCENT
        _rfonts(h1.element.get_or_add_rPr(), HEAD_EA, HEAD_EA)
        h1.paragraph_format.space_before = Pt(16)
        h1.paragraph_format.space_after = Pt(8)
        h1.paragraph_format.keep_with_next = True
        h1.paragraph_format.line_spacing = 1.15

        h2 = styles["Heading 2"]
        h2.font.name = HEAD_EA
        h2.font.size = Pt(HEAD2_SIZE)
        h2.font.bold = True
        h2.font.color.rgb = ACCENT2
        _rfonts(h2.element.get_or_add_rPr(), HEAD_EA, HEAD_EA)
        h2.paragraph_format.space_before = Pt(12)
        h2.paragraph_format.space_after = Pt(4)
        h2.paragraph_format.keep_with_next = True
        h2.paragraph_format.line_spacing = 1.15

        code = styles.add_style("Code Block", WD_STYLE_TYPE.PARAGRAPH)
        code.font.name = CODE_FONT
        code.font.size = Pt(CODE_SIZE)
        code.font.color.rgb = CODE_COLOR
        _rfonts(code.element.get_or_add_rPr(), CODE_FONT, CODE_FONT)
        cpf = code.paragraph_format
        cpf.space_before = Pt(0)
        cpf.space_after = Pt(0)
        cpf.line_spacing = 1.0
        cpf.left_indent = Cm(0.55)
        cpf.right_indent = Cm(0.2)

    # ---- primitives --------------------------------------------------------
    def add_title(self, text):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(text)
        format_run(r, size=TITLE_SIZE, bold=True, color=ACCENT, ea=HEAD_EA)
        border_paragraph(p, "bottom", "0B4F6C", size=14, space=8)

    def add_heading1(self, text):
        p = self.doc.add_paragraph(style="Heading 1")
        add_inline(p, text, size=HEAD1_SIZE, color=ACCENT, bold=True)
        # inline parser resets bold; enforce heading weight on all runs
        for r in p.runs:
            r.font.bold = True
        border_paragraph(p, "bottom", "C9DCE6", size=8, space=4)

    def add_heading2(self, text):
        p = self.doc.add_paragraph(style="Heading 2")
        add_inline(p, text, size=HEAD2_SIZE, color=ACCENT2, bold=True)
        for r in p.runs:
            r.font.bold = True

    def add_paragraph(self, text, quote=False):
        p = self.doc.add_paragraph()
        if quote:
            self._quote_format(p)
            add_inline(p, text, size=QUOTE_SIZE, color=QUOTE_COLOR)
        else:
            add_inline(p, text)
        return p

    def add_quote_block(self, lines):
        p = self.doc.add_paragraph()
        self._quote_format(p)
        p.paragraph_format.space_after = Pt(6)
        for idx, line in enumerate(lines):
            if idx:
                p.add_run().add_break()
            add_inline(p, line, size=QUOTE_SIZE, color=QUOTE_COLOR)
        return p

    def _quote_format(self, p):
        pf = p.paragraph_format
        pf.left_indent = Cm(0.55)
        pf.right_indent = Cm(0.15)
        pf.space_before = Pt(3)
        pf.space_after = Pt(3)
        pf.line_spacing = 1.3
        shade_paragraph(p, QUOTE_FILL)
        border_paragraph(p, "left", "8FB8CC", size=18, space=8)

    def add_list_item(self, text, marker="•", numbered=False, quote=False):
        p = self.doc.add_paragraph()
        pf = p.paragraph_format
        pf.left_indent = Cm(0.95 if quote else 0.8)
        pf.first_line_indent = Cm(-0.45)
        pf.space_before = Pt(2)
        pf.space_after = Pt(2)
        if quote:
            shade_paragraph(p, QUOTE_FILL)
            border_paragraph(p, "left", "8FB8CC", size=18, space=8)
            pf.left_indent = Cm(1.0)
        run = p.add_run(marker + " ")
        format_run(run, size=QUOTE_SIZE if quote else BODY_SIZE,
                   bold=False, color=ACCENT2)
        add_inline(p, text, size=QUOTE_SIZE if quote else BODY_SIZE,
                   color=QUOTE_COLOR if quote else BODY_COLOR)
        return p

    def add_code(self, code_lines, quote=False):
        indent = Cm(0.55 if not quote else 0.95)
        # ASCII-art diagrams rely on CJK glyphs being exactly two Latin cells wide,
        # so use a fixed-pitch CJK face for those blocks.
        diagram = any(
            any(ch in line for ch in "┌┐└┘│─├┤┬┴┼")
            for line in code_lines
        )
        font = "NSimSun" if diagram else CODE_FONT
        size = CODE_SIZE - 0.6 if diagram else CODE_SIZE
        if diagram:
            indent = Cm(0.3 if not quote else 0.8)
        for idx, line in enumerate(code_lines):
            p = self.doc.add_paragraph(style="Code Block")
            p.paragraph_format.left_indent = indent
            p.paragraph_format.space_before = Pt(3 if idx == 0 else 0)
            p.paragraph_format.space_after = Pt(6 if idx == len(code_lines) - 1 else 0)
            p.paragraph_format.keep_together = True
            shade_paragraph(p, CODE_FILL)
            border_paragraph(p, "left", "AFC4D2", size=12, space=6)
            text = line.replace("\t", "    ")
            run = p.add_run(text if text else " ")
            format_run(run, size=size, color=CODE_COLOR,
                       latin=font, ea=font)
            text_el = run._r.find(qn("w:t"))
            if text_el is not None:
                text_el.set(qn("xml:space"), "preserve")

    def add_hr(self):
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.0
        border_paragraph(p, "bottom", "D5E0E8", size=6, space=1)

    def add_table(self, rows):
        if not rows:
            return
        ncols = max(len(r) for r in rows)
        rows = [r + [""] * (ncols - len(r)) for r in rows]

        table = self.doc.add_table(rows=len(rows), cols=ncols)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "fixed")
        table._tbl.tblPr.append(layout)

        # column widths from display length (CJK counts double)
        def disp_len(s):
            s = re.sub(r"`|\*\*", "", s)
            return sum(2 if ord(ch) > 0x2E80 else 1 for ch in s)

        weights = []
        for c in range(ncols):
            w = max(disp_len(rows[r][c]) for r in range(len(rows)))
            weights.append(min(max(w, 6), 42))
        total = sum(weights)
        content_cm = 16.8
        widths = [max(content_cm * w / total, 1.6) for w in weights]
        scale = sum(widths)
        if scale > content_cm:
            widths = [w * content_cm / scale for w in widths]
        for ci, width in enumerate(widths):
            table.columns[ci].width = Cm(width)

        # repeat header row on page breaks, and never split a single row
        trpr = table.rows[0]._tr.get_or_add_trPr()
        th = OxmlElement("w:tblHeader")
        th.set(qn("w:val"), "true")
        trpr.append(th)

        for row in table.rows:
            row_trpr = row._tr.get_or_add_trPr()
            cant = OxmlElement("w:cantSplit")
            row_trpr.insert(0, cant)

        for ri, row in enumerate(rows):
            for ci, value in enumerate(row):
                cell = table.cell(ri, ci)
                cell.width = Cm(widths[ci])
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(1)
                p.paragraph_format.space_after = Pt(1)
                p.paragraph_format.line_spacing = 1.15
                add_inline(p, value, size=TABLE_SIZE,
                           color=RGBColor(0x1B, 0x25, 0x2E), bold=(ri == 0))
                if ri == 0:
                    shade_cell(cell, TABLE_HEAD_FILL)
                elif ri % 2 == 0:
                    shade_cell(cell, TABLE_ZEBRA_FILL)

        # small cell padding
        tblpr = table._tbl.tblPr
        mar = OxmlElement("w:tblCellMar")
        for side, value in (("top", 10), ("bottom", 10), ("left", 70), ("right", 70)):
            el = OxmlElement("w:" + side)
            el.set(qn("w:w"), str(value))
            el.set(qn("w:type"), "dxa")
            mar.append(el)
        tblpr.append(mar)

        spacer = self.doc.add_paragraph()
        spacer.paragraph_format.space_before = Pt(0)
        spacer.paragraph_format.space_after = Pt(0)
        spacer.paragraph_format.line_spacing = 1.0
        spacer.add_run().font.size = Pt(4)

    # ---- driver ------------------------------------------------------------
    def build(self, md_text):
        lines = md_text.splitlines()
        i, n = 0, len(lines)
        while i < n:
            raw = lines[i]
            stripped = raw.strip()
            if not stripped:
                i += 1
                continue

            quoted, content = split_quote(raw)

            # fenced code (also quoted)
            if FENCE_RE.match(content):
                code = []
                i += 1
                while i < n:
                    _, c2 = split_quote(lines[i])
                    if FENCE_RE.match(c2):
                        i += 1
                        break
                    code.append(c2)
                    i += 1
                self.add_code(code, quote=quoted)
                continue

            # blockquote block
            if quoted:
                i = self._consume_quote_block(lines, i)
                continue

            # table
            if stripped.startswith("|") and i + 1 < n and SEP_RE.match(lines[i + 1].strip()):
                rows = []
                while i < n and lines[i].strip().startswith("|"):
                    row = lines[i].strip()
                    if not SEP_RE.match(row):
                        rows.append(split_row(row))
                    i += 1
                self.add_table(rows)
                continue

            # headings
            if stripped.startswith("# "):
                self.add_title(stripped[2:].strip())
                i += 1
                continue
            if stripped.startswith("## "):
                self.add_heading1(stripped[3:].strip())
                i += 1
                continue
            if stripped.startswith("### "):
                self.add_heading2(stripped[4:].strip())
                i += 1
                continue
            if stripped.startswith("#### "):
                self.add_heading2(stripped[5:].strip())
                i += 1
                continue

            # horizontal rule (skip right before a section heading)
            if stripped == "---":
                j = i + 1
                while j < n and not lines[j].strip():
                    j += 1
                if not (j < n and lines[j].strip().startswith("## ")):
                    self.add_hr()
                i += 1
                continue

            # lists
            m = LIST_NUM_RE.match(stripped)
            if m:
                self.add_list_item(m.group(2), marker=m.group(1) + ".")
                i += 1
                continue
            m = LIST_BULLET_RE.match(stripped)
            if m:
                self.add_list_item(m.group(1))
                i += 1
                continue

            # ordinary paragraph: consume until the next blank or block start
            para = [stripped]
            i += 1
            while i < n:
                nxt = lines[i].strip()
                if (not nxt or nxt.startswith(("#", ">", "|", "```"))
                        or nxt == "---" or LIST_NUM_RE.match(nxt)
                        or LIST_BULLET_RE.match(nxt)):
                    break
                para.append(nxt)
                i += 1
            self.add_paragraph(join_lines(para))
        return self.doc

    def _consume_quote_block(self, lines, i):
        n = len(lines)
        blocks = []          # list of ("para", [lines]) or ("code", [lines])
        current = []
        while i < n:
            quoted, content = split_quote(lines[i])
            if not quoted:
                break
            if FENCE_RE.match(content):
                if current:
                    blocks.append(("para", current))
                    current = []
                code = []
                i += 1
                while i < n:
                    q2, c2 = split_quote(lines[i])
                    if FENCE_RE.match(c2):
                        i += 1
                        break
                    code.append(c2)
                    i += 1
                blocks.append(("code", code))
                continue
            if not content.strip():
                if current:
                    blocks.append(("para", current))
                    current = []
                i += 1
                continue
            current.append(content)
            i += 1
        if current:
            blocks.append(("para", current))

        for kind, payload in blocks:
            if kind == "code":
                self.add_code(payload, quote=True)
                continue

            # A quote paragraph can hold several list items back to back.
            segments = []          # (kind, marker, [lines])
            cur_kind, cur_marker, cur_lines = "para", None, []
            for raw_line in payload:
                s = raw_line.strip()
                m_num = LIST_NUM_RE.match(s)
                m_bullet = LIST_BULLET_RE.match(s)
                if m_num or m_bullet:
                    if cur_lines:
                        segments.append((cur_kind, cur_marker, cur_lines))
                    cur_kind = "item"
                    cur_marker = (m_num.group(1) + ".") if m_num else "•"
                    cur_lines = [(m_num.group(2) if m_num else m_bullet.group(1))]
                else:
                    if not cur_lines:
                        cur_lines = [s]
                    else:
                        cur_lines.append(s)
            if cur_lines:
                segments.append((cur_kind, cur_marker, cur_lines))

            for seg_kind, marker, seg_lines in segments:
                if seg_kind == "item":
                    self.add_list_item(" ".join(x.strip() for x in seg_lines),
                                       marker=marker, quote=True)
                else:
                    self.add_quote_block([x.strip() for x in seg_lines])
        return i


def split_quote(raw):
    s = raw.lstrip()
    if not s.startswith(">"):
        return False, raw
    s = s[1:]
    if s.startswith(" "):
        s = s[1:]
    return True, s


def split_row(row):
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [cell.strip() for cell in row.split("|")]


def main():
    if len(sys.argv) != 3:
        print("usage: python scripts/lecture_to_docx.py <input.md> <output.docx>")
        return 2
    src, dst = sys.argv[1], sys.argv[2]
    with open(src, encoding="utf-8") as fh:
        md = fh.read()

    builder = Builder()
    doc = builder.build(md)
    props = doc.core_properties
    props.title = "屏幕 · 编码器 · 陀螺仪 课堂讲稿"
    props.subject = "STM32F407 嵌入式实训课堂讲义"
    props.author = "STM32F407 教学"
    props.language = "zh-CN"
    doc.save(dst)
    print("saved:", dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
