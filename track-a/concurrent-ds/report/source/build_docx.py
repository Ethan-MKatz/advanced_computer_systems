"""Convert report.html (simple structure) into a Google-Docs-style .docx."""
import sys
from bs4 import BeautifulSoup
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

src, plots, out = sys.argv[1:4]
soup = BeautifulSoup(open(src, encoding="utf-8").read(), "html.parser")

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
for m in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
    setattr(sec, m, Inches(1))

normal = doc.styles["Normal"]
normal.font.name = "Times New Roman"
normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
normal.font.size = Pt(12)
normal.paragraph_format.line_spacing = 1.15
normal.paragraph_format.space_after = Pt(10)
for name, size, before in (("Heading 1", 20, 18), ("Heading 2", 15, 14)):
    st = doc.styles[name]
    st.font.name = "Arial"
    st.element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    st.element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    st.font.size = Pt(size)
    st.font.bold = False
    st.font.color.rgb = RGBColor(0, 0, 0)
    st.paragraph_format.space_before = Pt(before)
    st.paragraph_format.space_after = Pt(6)
    st.paragraph_format.keep_with_next = True


def text_of(el):
    return " ".join(el.get_text().split())


def page_break():
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def set_cell_border(table):
    tbl = table._tbl
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:color"), "000000")
        borders.append(e)
    tbl.tblPr.append(borders)


def add_runs(p, el):
    """Paragraph text with <b> children as bold runs; whitespace collapsed like text_of."""
    from bs4 import NavigableString
    parts = []
    for ch in el.children:
        bold = getattr(ch, "name", None) == "b"
        txt = str(ch) if isinstance(ch, NavigableString) else ch.get_text()
        parts.append((" ".join(txt.split()) if txt.strip() else " ", bold, txt))
    out = []
    for i, (t, bold, raw) in enumerate(parts):
        if t == " ":
            out.append((" ", False)); continue
        lead = " " if raw[:1].isspace() and i > 0 else ""
        trail = " " if raw[-1:].isspace() and i < len(parts) - 1 else ""
        out.append((lead + t + trail, bold))
    text = ""
    for t, bold in out:
        if text.endswith(" ") and t.startswith(" "):
            t = t[1:]
        if t:
            p.add_run(t).bold = bold
            text += t


body = soup.body
for el in body.find_all(recursive=False):
    cls = el.get("class") or []
    if el.name == "p" and "title" in cls:
        for _ in range(12):
            doc.add_paragraph()
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(text_of(el))
        r.font.name, r.font.size = "Arial", Pt(26)
    elif el.name == "p" and "author" in cls:
        doc.add_paragraph()
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(text_of(el))
        r.font.name, r.font.size = "Arial", Pt(13)
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    elif el.name in ("h1", "h2"):
        if "brk" in cls:
            page_break()
        doc.add_heading(text_of(el), level=1 if el.name == "h1" else 2)
    elif el.name == "p" and ("toc1" in cls or "toc2" in cls):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(5)
        r = p.add_run(text_of(el))
        r.font.size = Pt(11)
        if "toc1" in cls:
            r.bold = True
        else:
            p.paragraph_format.left_indent = Inches(0.5)
    elif el.name == "p" and el.find("img"):
        img = el.find("img")
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_after = Pt(2)
        width = min(6.5, int(img.get("width", 624)) / 96)
        p.add_run().add_picture(img["src"].replace("PLOTS/", plots + "/"), width=Inches(width))
    elif el.name == "p" and "code" in cls:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.5)
        r = p.add_run(text_of(el))
        r.font.name, r.font.size = "Courier New", Pt(10)
    elif el.name == "p" and "caption" in cls:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(14)
        r = p.add_run(text_of(el))
        r.font.name, r.font.size = "Arial", Pt(10)
    elif el.name == "p":
        p = doc.add_paragraph()
        add_runs(p, el)
        if "noindent" not in cls:
            p.paragraph_format.first_line_indent = Inches(0.5)
    elif el.name == "ul":
        for li in el.find_all("li", recursive=False):
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_after = Pt(3)
            add_runs(p, li)
    elif el.name == "table":
        rows = el.find_all("tr")
        ncol = max(len(tr.find_all(["th", "td"])) for tr in rows)
        kv = ncol == 2 and all(tr.find("th") and tr.find("td") for tr in rows)  # key/value table
        if kv:
            widths = (1.2, 5.3)
        elif ncol >= 4:
            widths = tuple([2.0] + [4.5 / (ncol - 1)] * (ncol - 1))
        else:
            widths = tuple([6.5 / ncol] * ncol)
        t = doc.add_table(rows=len(rows), cols=ncol)
        set_cell_border(t)
        t.autofit = False
        for j, w in enumerate(widths):
            t.columns[j].width = Inches(w)
        for j, gc in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
            gc.set(qn("w:w"), str(int(widths[j] * 1440)))
        for i, tr in enumerate(rows):
            for j, cell_el in enumerate(tr.find_all(["th", "td"])):
                c = t.cell(i, j)
                c.width = Inches(widths[j])
                para = c.paragraphs[0]
                para.paragraph_format.space_after = Pt(2)
                para.paragraph_format.line_spacing = 1.0
                r = para.add_run(text_of(cell_el))
                r.font.size = Pt(10.5 if kv else 10)
                r.bold = cell_el.name == "th"
        doc.add_paragraph()

doc.core_properties.title = soup.title.get_text()
doc.core_properties.author = "Ethan Katz"
doc.save(out)
print("wrote", out)
