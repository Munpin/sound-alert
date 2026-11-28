"""보고서 HTML(docs/progress/report2_1128.html) → Word(docx). PDF와 같은 내용을 고칠 수 있는 판으로.

이 보고서 HTML에 쓰인 태그만 다룬다: h1~h3, p, ul/li, table(tr/th/td, colspan), pre, figure/img/figcaption,
div.box / div.kpi / div.flow / div.two / div.who / div.sub, 글자 안의 b, code, br, span.
사용법: python docs/progress/html_to_docx.py
"""

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
SRC = HERE / "report2_1128.html"
OUT = HERE / "progress_report2_1128.docx"
FONT = "Malgun Gothic"
BLUE = RGBColor(0x1C, 0x3D, 0x6E)
GRAY = RGBColor(0x55, 0x55, 0x55)
VOID = {"br", "img", "meta"}


class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.kids = tag, dict(attrs), parent, []

    def cls(self):
        return self.attrs.get("class", "").split()


class P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {})
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_endtag(self, tag):
        c = self.cur
        while c is not None and c.tag != tag:
            c = c.parent
        if c is not None and c.parent is not None:
            self.cur = c.parent

    def handle_data(self, data):
        self.cur.kids.append(data)


def shade(cell_or_par, hexcolor):
    el = cell_or_par._tc.get_or_add_tcPr() if hasattr(cell_or_par, "_tc") else cell_or_par._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hexcolor)
    el.append(shd)


def set_font(run, size=None, bold=None, color=None, mono=False):
    name = "Consolas" if mono else FONT
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    rf.set(qn("w:eastAsia"), FONT)
    rf.set(qn("w:ascii"), name)
    rf.set(qn("w:hAnsi"), name)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def inline(par, node, size=10, bold=False, color=None):
    """글자 노드를 문단에 붙인다(b, code, br, span)"""
    for k in node.kids:
        if isinstance(k, str):
            t = re.sub(r"\s+", " ", k)
            if t.strip() or t == " ":
                r = par.add_run(t)
                set_font(r, size, bold, color)
        elif k.tag == "br":
            par.add_run().add_break()
        elif k.tag in ("b", "strong"):
            inline(par, k, size, True, color)
        elif k.tag == "code":
            for s in k.kids:
                if isinstance(s, str):
                    r = par.add_run(s)
                    set_font(r, size - 1, bold, RGBColor(0x33, 0x33, 0x33), mono=True)
        elif k.tag == "span":
            c = RGBColor(0xAA, 0x33, 0x33) if "warn" in k.cls() else color
            inline(par, k, size, bold or "warn" in k.cls(), c)
        else:
            inline(par, k, size, bold, color)


def text_of(node):
    return "".join(k if isinstance(k, str) else text_of(k) for k in node.kids)


def trim(par):
    if par.runs:
        par.runs[0].text = par.runs[0].text.lstrip()
        par.runs[-1].text = par.runs[-1].text.rstrip()


class Builder:
    def __init__(self):
        self.doc = Document()
        sec = self.doc.sections[0]
        sec.page_width, sec.page_height = Cm(21), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(1.6)
        sec.top_margin = sec.bottom_margin = Cm(1.6)
        st = self.doc.styles["Normal"]
        st.font.name = FONT
        st.font.size = Pt(10)
        st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        st.paragraph_format.space_after = Pt(3)
        self.width = Cm(17.8)

    def para(self, node, size=10, color=None, style=None):
        par = self.doc.add_paragraph(style=style)
        inline(par, node, size, False, color)
        trim(par)
        return par

    def heading(self, node, level):
        par = self.doc.add_paragraph()
        par.paragraph_format.space_before = Pt(12 if level == 1 else 7)
        par.paragraph_format.space_after = Pt(4)
        par.paragraph_format.keep_with_next = True
        inline(par, node, {0: 19, 1: 14, 2: 11.5}[level], True, BLUE)
        trim(par)

    def table(self, node, size=9):
        rows = [r for r in self.walk(node, "tr")]
        ncol = max(sum(int(c.attrs.get("colspan", 1)) for c in r.kids if not isinstance(c, str)) for r in rows)
        t = self.doc.add_table(rows=len(rows), cols=ncol)
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, r in enumerate(rows):
            j = 0
            total = "total" in r.cls()
            for c in [c for c in r.kids if not isinstance(c, str)]:
                span = int(c.attrs.get("colspan", 1))
                cell = t.cell(i, j)
                if span > 1:
                    cell = cell.merge(t.cell(i, j + span - 1))
                cell.text = ""
                par = cell.paragraphs[0]
                inline(par, c, size, c.tag == "th" or total)
                trim(par)
                if "n" in c.cls():
                    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                if c.tag == "th":
                    shade(cell, "EEF2F8")
                elif total:
                    shade(cell, "F6F8FB")
                j += span
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def walk(self, node, tag):
        for k in node.kids:
            if isinstance(k, str):
                continue
            if k.tag == tag:
                yield k
            else:
                yield from self.walk(k, tag)

    def pre(self, node):
        t = self.doc.add_table(rows=1, cols=1)
        t.style = "Table Grid"
        cell = t.cell(0, 0)
        shade(cell, "F7F7F9")
        par = cell.paragraphs[0]
        lines = text_of(node).strip("\n").split("\n")
        for i, line in enumerate(lines):
            r = par.add_run(line)
            set_font(r, 7.5, False, RGBColor(0x22, 0x22, 0x22), mono=True)
            if i < len(lines) - 1:
                r.add_break()
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def figure(self, node, width=None):
        img = next(self.walk(node, "img"))
        path = (SRC.parent / img.attrs["src"]).resolve()
        par = self.doc.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.add_run().add_picture(str(path), width=width or self.width)
        cap = next(self.walk(node, "figcaption"), None)
        if cap is not None:
            cp = self.para(cap, 8.5, GRAY)
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER

    def box(self, node):
        t = self.doc.add_table(rows=1, cols=1)
        t.style = "Table Grid"
        cell = t.cell(0, 0)
        shade(cell, "F6F8FB")
        inline(cell.paragraphs[0], node, 10)
        trim(cell.paragraphs[0])
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def kpi(self, node):
        items = [k for k in node.kids if not isinstance(k, str)]
        t = self.doc.add_table(rows=1, cols=len(items))
        t.style = "Table Grid"
        for i, it in enumerate(items):
            cell = t.cell(0, i)
            par = cell.paragraphs[0]
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
            spans = [k for k in it.kids if not isinstance(k, str)]
            r = par.add_run(text_of(spans[0]).strip())
            set_font(r, 15, True, BLUE)
            par.add_run().add_break()
            inline(par, spans[1], 8.5, False, GRAY)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def flow(self, node):
        steps = [k for k in node.kids if not isinstance(k, str) and "s" in k.cls()]
        t = self.doc.add_table(rows=1, cols=len(steps))
        t.style = "Table Grid"
        for i, st in enumerate(steps):
            cell = t.cell(0, i)
            shade(cell, "EEF2F8")
            par = cell.paragraphs[0]
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
            inline(par, st, 8.5)
            trim(par)
            if i < len(steps) - 1:
                r = par.add_run("  →")
                set_font(r, 9, True, BLUE)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def block(self, node, half=False):
        for k in node.kids:
            if isinstance(k, str):
                continue
            tag, cls = k.tag, k.cls()
            if tag == "style":
                continue
            if tag == "h1":
                self.heading(k, 0)
            elif tag == "h2":
                self.heading(k, 1)
            elif tag == "h3":
                self.heading(k, 2)
            elif tag == "p":
                self.para(k, 8.5 if "note" in cls else 10, GRAY if "note" in cls else None)
            elif tag == "ul":
                for li in self.walk(k, "li"):
                    par = self.doc.add_paragraph(style="List Bullet")
                    inline(par, li, 10)
                    trim(par)
            elif tag == "table":
                self.table(k)
            elif tag == "pre":
                self.pre(k)
            elif tag == "figure":
                self.figure(k, Cm(11) if half else None)
            elif tag == "div" and "who" in cls:
                self.para(k, 11).runs[0].bold = True
            elif tag == "div" and "sub" in cls:
                self.para(k, 9, GRAY)
            elif tag == "div" and "box" in cls:
                self.box(k)
            elif tag == "div" and "kpi" in cls:
                self.kpi(k)
            elif tag == "div" and "flow" in cls:
                self.flow(k)
            elif tag == "div" and "two" in cls:
                self.block(k, half=True)
            else:
                self.block(k, half)


def main():
    p = P()
    p.feed(SRC.read_text(encoding="utf-8"))
    body = next(n for n in p.root.kids[-1].kids if not isinstance(n, str) and n.tag == "body") \
        if p.root.kids and not isinstance(p.root.kids[-1], str) and p.root.kids[-1].tag == "html" else p.root
    b = Builder()
    b.block(body)
    b.doc.core_properties.title = "2차 진도보고서"
    b.doc.save(OUT)
    print(f"[저장] {OUT}")


if __name__ == "__main__":
    main()
