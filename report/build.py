"""Build report.docx (python-docx) and report.pdf (Word via docx2pdf) from report.md; print page count.
Usage: python report/build.py [--no-pdf]

Design system = the GUI's "SCOUT NOTE" tokens (scouting/gui/theme.py), so the report and the app read as one product:
PRIMARY blue for headings, numbers and table headers, INK text, MUTED captions, RULE lines, PAPER (light grey) fills for
code and zebra rows, FILL (the light blue of a selected row) for takeaway callouts and the best values in a table.
Markdown subset: # title, Author: line, ## / ### headings, paragraphs, "- " bullets, "> " takeaway callouts,
pipe tables, ``` code fences, ![w=<fraction> caption](path), and one "%glance n|label;n|label;..." headline strip.
"""
import re, sys
from pathlib import Path
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

HERE = Path(__file__).resolve().parent
BODY_PT, CODE_PT, TAB_PT, CAP_PT = 11, 7, 8.5, 8.5   # tuned so the document is exactly 6 A4 pages
MARGIN_CM = 2.0
TEXT_W_CM = 21.0 - 2 * MARGIN_CM
BODY_FONT, SANS, CODE_FONT = "Calibri", "Calibri", "Consolas"
SHORT_TITLE = "Finding Undervalued Football Prospects"

# theme.py: PRIMARY, INK, MUTED, BORDER_STRONG, HOVER, PRIMARY_FILL
PRIMARY, INK, MUTED, RULE, PAPER, FILL = "1A56DB", "0F172A", "64748B", "CBD5E1", "F1F5F9", "E8F0FE"
WHITE = "FFFFFF"
rgb = lambda h: RGBColor.from_string(h)

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
for a in ("left_margin", "right_margin"):
    setattr(sec, a, Cm(MARGIN_CM))
for a in ("top_margin", "bottom_margin"):
    setattr(sec, a, Cm(1.8))
sec.header_distance = sec.footer_distance = Cm(0.9)


def setfont(run, name=BODY_FONT, size=None, bold=None, italic=None, color=None):
    run.font.name = name
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), name)
    if size: run.font.size = Pt(size)
    if bold is not None: run.bold = bold
    if italic is not None: run.italic = italic
    if color: run.font.color.rgb = rgb(color)
    return run


st = doc.styles["Normal"]; st.font.name = BODY_FONT; st.font.size = Pt(BODY_PT); st.font.color.rgb = rgb(INK)
st.paragraph_format.space_after = Pt(3); st.paragraph_format.space_before = Pt(0)
st.paragraph_format.line_spacing = Pt(13)   # exact leading for 11 pt Calibri (its natural gap is ~13.4 pt)

TOK = re.compile(r"(\*\*.+?\*\*|\*.+?\*|`.+?`)")


def add_inline(p, text, size=None, font=BODY_FONT, color=None, label_style=False):
    """Inline **bold**, *italic*, `code`. label_style: a leading **Label.** becomes a sans PRIMARY run-in heading."""
    for k, part in enumerate(t for t in TOK.split(text) if t):
        if part.startswith("**"):
            if label_style and k == 0:
                setfont(p.add_run(part[2:-2]), SANS, size, bold=True, color=PRIMARY)
            else:
                setfont(p.add_run(part[2:-2]), font, size, bold=True, color=color)
        elif part.startswith("`"):
            setfont(p.add_run(part[1:-1]), CODE_FONT, (size or BODY_PT) - 1.2, color=color)
        elif part.startswith("*"):
            setfont(p.add_run(part[1:-1]), font, size, italic=True, color=color)
        else:
            setfont(p.add_run(part), font, size, color=color)


P_AFTER_SHD = ("w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap", "w:overflowPunct", "w:topLinePunct",
               "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi", "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind",
               "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap", "w:jc", "w:textDirection",
               "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr",
               "w:sectPr", "w:pPrChange")
TC_AFTER_SHD = ("w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark")


def shade(cell_or_p, fill):
    """Background fill, inserted at its schema position so Word accepts the file."""
    sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), fill)
    if hasattr(cell_or_p, "_tc"):
        cell_or_p._tc.get_or_add_tcPr().insert_element_before(sh, *TC_AFTER_SHD)
    else:
        cell_or_p._p.get_or_add_pPr().insert_element_before(sh, *P_AFTER_SHD)


def border_el(tag, color, sz, space=0, val="single"):
    b = OxmlElement(f"w:{tag}")
    b.set(qn("w:val"), val); b.set(qn("w:sz"), str(sz)); b.set(qn("w:space"), str(space)); b.set(qn("w:color"), color)
    return b


def p_border(p, **sides):
    """Paragraph borders, e.g. p_border(p, bottom=(RULE, 6, 1)); sz in eighths of a point, space in pt."""
    bdr = OxmlElement("w:pBdr")
    for side in ("top", "left", "bottom", "right"):
        if side in sides:
            color, sz, space = sides[side]
            bdr.append(border_el(side, color, sz, space))
    p._p.get_or_add_pPr().insert_element_before(bdr, "w:shd", *P_AFTER_SHD)


def table_borders(t, **sides):
    bdr = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        if side in sides:
            color, sz = sides[side]
            bdr.append(border_el(side, color, sz))
        else:
            bdr.append(border_el(side, "auto", 0, val="nil"))
    t._tbl.tblPr.insert_element_before(bdr, "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook", "w:tblCaption",
                                       "w:tblDescription", "w:tblPrChange")


def keep_rows(t, header_repeat=True):
    for ri, row in enumerate(t.rows):     # rows never split across pages; the header repeats if the table does
        trPr = row._tr.get_or_add_trPr()
        for tag in (("w:cantSplit", "w:tblHeader") if ri == 0 and header_repeat else ("w:cantSplit",)):
            trPr.append(OxmlElement(tag))


def text_pt(text, size, bold=False):
    """Rough rendered width in pt: Consolas ~0.55 em at size-1.2 for `code`, Calibri ~0.5 em (0.55 bold) otherwise."""
    w = 0.0
    for part in TOK.split(text):
        if part.startswith("`"): w += len(part[1:-1]) * 0.55 * (size - 1.2)
        elif part: w += len(part.strip("*")) * (0.55 if bold or part.startswith("**") else 0.5) * size
    return w


def col_widths(rows, total, pad=13.0, step=2.0):
    """Column widths (pt) that greedily minimise the table's estimated height (lines as a continuous quantity, so the
    search never stalls on a plateau). Each column starts at its longest word; if those do not fit, only the widest
    columns are capped (water-filling), so short columns such as "GUI" never wrap."""
    n = len(rows[0])
    cells = [[text_pt(r[c], TAB_PT, ri == 0) for c in range(n)] for ri, r in enumerate(rows)]
    def longest_word(text, bold):
        parts = [(p, p.startswith("`")) for p in TOK.split(text) if p]
        return max(text_pt(("`%s`" % wd) if code else wd, TAB_PT, bold)
                   for p, code in parts for wd in p.strip("`*").split())
    words = [1.08 * max(longest_word(r[c], ri == 0) for ri, r in enumerate(rows)) + pad for c in range(n)]
    lo, hi = 0.0, max(words)
    for _ in range(50):
        cap = (lo + hi) / 2
        lo, hi = (cap, hi) if sum(min(x, cap) for x in words) <= 0.97 * total else (lo, cap)
    w = [min(x, lo) for x in words]
    height = lambda ws: sum(max(max(1.0, 1.1 * row[c] / max(ws[c] - pad, 1)) for c in range(n)) for row in cells)
    while sum(w) + step <= total:
        best = min(range(n), key=lambda c: height(w[:c] + [w[c] + step] + w[c + 1:]))
        w[best] += step
    w[-1] += total - sum(w)
    return w


NUMERIC = re.compile(r"[\s\d.,()x→\-–*]+")
def is_numeric(txt):
    return txt.strip() == "-" or bool(NUMERIC.fullmatch(txt) and re.search(r"\d", txt))


def field_run(p, instr, size, color):
    """A Word field (PAGE, NUMPAGES) as a simple field with a placeholder result."""
    fld = OxmlElement("w:fldSimple"); fld.set(qn("w:instr"), instr)
    r = OxmlElement("w:r"); rPr = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    for a in ("w:ascii", "w:hAnsi", "w:cs"): fonts.set(qn(a), SANS)
    col = OxmlElement("w:color"); col.set(qn("w:val"), color)
    sz = OxmlElement("w:sz"); sz.set(qn("w:val"), str(int(size * 2)))
    rPr.extend([fonts, col, sz]); r.append(rPr)
    t = OxmlElement("w:t"); t.text = "1"; r.append(t); fld.append(r)
    p._p.append(fld)


def header_footer():
    """Running header (short title left, course right, thin rule) from page 2; "Page X of N" footer on every page."""
    sec.different_first_page_header_footer = True
    for name in ("Header", "Footer"):   # field results (page numbers) take the style font, so style it too
        s = doc.styles[name]; s.font.name = SANS; s.font.size = Pt(8); s.font.color.rgb = rgb(MUTED)
        s.paragraph_format.line_spacing = 1.0
    h = sec.header.paragraphs[0]
    ts = h.paragraph_format.tab_stops   # the Header style has centre/right stops at 8.25/16.5 cm; clear them
    ts.add_tab_stop(Cm(8.255), WD_TAB_ALIGNMENT.CLEAR); ts.add_tab_stop(Cm(16.51), WD_TAB_ALIGNMENT.CLEAR)
    ts.add_tab_stop(Cm(TEXT_W_CM), WD_TAB_ALIGNMENT.RIGHT)
    setfont(h.add_run(SHORT_TITLE + "\t"), SANS, 8, color=MUTED)
    setfont(h.add_run("Database Term Project"), SANS, 8, color=MUTED)
    p_border(h, bottom=(RULE, 4, 2))
    for f in (sec.footer, sec.first_page_footer):
        p = f.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        setfont(p.add_run("Page "), SANS, 8, color=MUTED)
        field_run(p, "PAGE", 8, MUTED)
        setfont(p.add_run(" of "), SANS, 8, color=MUTED)
        field_run(p, "NUMPAGES", 8, MUTED)


def glance(spec):
    """Headline strip: one row of PAPER cells, big PRIMARY number over a small MUTED label, a PRIMARY top rule."""
    items = [s.split("|", 1) for s in spec.split(";")]
    t = doc.add_table(rows=1, cols=len(items)); t.alignment = WD_TABLE_ALIGNMENT.CENTER; t.autofit = False
    table_borders(t, top=(PRIMARY, 18), insideV=(WHITE, 36))
    for c, (num, label) in enumerate(items):
        cell = t.cell(0, c); cell.width = Cm(TEXT_W_CM / len(items)); shade(cell, PAPER)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
        p = cell.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(4); p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.0
        setfont(p.add_run(num.strip()), SANS, 17, bold=True, color=PRIMARY)
        q = cell.add_paragraph(); q.alignment = WD_ALIGN_PARAGRAPH.CENTER
        q.paragraph_format.space_after = Pt(4); q.paragraph_format.line_spacing = 1.0
        setfont(q.add_run(label.strip()), SANS, 8, color=MUTED)
    keep_rows(t, header_repeat=False)
    gap = doc.add_paragraph(); gap.paragraph_format.space_after = Pt(0); gap.paragraph_format.line_spacing = Pt(6)


def data_table(rows):
    """PRIMARY header with white bold sans text, PAPER zebra rows, horizontal RULE lines only, numbers right-aligned,
    bold numeric cells (the best values) on the light-blue FILL."""
    t = doc.add_table(rows=len(rows), cols=len(rows[0])); t.alignment = WD_TABLE_ALIGNMENT.CENTER; t.autofit = False
    table_borders(t, top=(PRIMARY, 8), bottom=(PRIMARY, 8), insideH=(RULE, 4))
    for c, w in enumerate(col_widths(rows, TEXT_W_CM / 2.54 * 72)):
        for cell in t.columns[c].cells: cell.width = Pt(w)
    keep_rows(t)
    numeric_col = [all(is_numeric(r[c]) for r in rows[1:]) for c in range(len(rows[0]))]
    for ri, row in enumerate(rows):
        for ci, txt in enumerate(row):
            cell = t.cell(ri, ci); cp = cell.paragraphs[0]
            cp.paragraph_format.space_after = Pt(0); cp.paragraph_format.line_spacing = 1.0
            cp.paragraph_format.space_before = Pt(1)
            cp.paragraph_format.keep_with_next = len(rows) <= 8 and ri < len(rows) - 1   # short tables stay whole
            if numeric_col[ci]: cp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            if ri == 0:
                shade(cell, PRIMARY)
                setfont(cp.add_run(txt.replace("**", "")), SANS, TAB_PT, bold=True, color=WHITE)
                continue
            add_inline(cp, txt, TAB_PT, SANS, INK)
            if numeric_col[ci] and "**" in txt: shade(cell, FILL)
            elif ri % 2 == 0: shade(cell, PAPER)
    sp = doc.add_paragraph(); sp.paragraph_format.space_after = Pt(0); sp.paragraph_format.line_spacing = Pt(4)


header_footer()
lines = (HERE / "report.md").read_text(encoding="utf-8").split("\n")
i = 0
while i < len(lines):
    ln = lines[i].rstrip("\r")
    if ln.startswith("```"):
        j = i + 1; buf = []
        while not lines[j].startswith("```"): buf.append(lines[j].rstrip("\r")); j += 1
        p = doc.add_paragraph(); pf = p.paragraph_format
        pf.space_before = Pt(1); pf.space_after = Pt(4); pf.line_spacing = 1.0
        pf.keep_together = True   # never split a code excerpt
        pf.left_indent = Cm(0.15)
        p_border(p, left=(RULE, 12, 6))
        shade(p, PAPER)
        for k, b in enumerate(buf):
            setfont(p.add_run(b + ("\n" if k < len(buf) - 1 else "")), CODE_FONT, CODE_PT, color=INK)
        i = j + 1; continue
    if ln.startswith("# "):
        p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(3); p.paragraph_format.line_spacing = 1.0
        setfont(p.add_run(ln[2:]), SANS, 19, bold=True, color=PRIMARY)
        q = doc.add_paragraph(); q.paragraph_format.space_after = Pt(0)
        setfont(q.add_run("Database Term Project  ·  SQLite + Python  ·  Transfermarkt data"), SANS, 9.5, color=MUTED)
    elif ln.startswith("Author:"):   # the author line keeps its text verbatim; the title rule sits under it
        q = doc.add_paragraph(); q.paragraph_format.space_after = Pt(8)
        setfont(q.add_run(ln), SANS, 9.5, color=MUTED)
        p_border(q, bottom=(PRIMARY, 12, 5))
    elif ln.startswith("%glance "):
        glance(ln[len("%glance "):])
    elif ln.startswith("## "):
        p = doc.add_paragraph(); setfont(p.add_run(ln[3:]), SANS, 14, bold=True, color=PRIMARY)
        pf = p.paragraph_format; pf.space_before = Pt(7); pf.space_after = Pt(4); pf.keep_with_next = True
        pf.line_spacing = 1.0
        p_border(p, bottom=(RULE, 6, 1))
    elif ln.startswith("### "):
        p = doc.add_paragraph(); setfont(p.add_run(ln[4:]), SANS, 11.5, bold=True, color=INK)
        pf = p.paragraph_format; pf.space_before = Pt(6); pf.space_after = Pt(2); pf.keep_with_next = True
        pf.line_spacing = 1.0
    elif ln.startswith("> "):
        p = doc.add_paragraph(); pf = p.paragraph_format
        pf.left_indent = Cm(0.2); pf.right_indent = Cm(0.1); pf.space_before = Pt(1); pf.space_after = Pt(5)
        pf.keep_with_next = False   # the heading stays with the callout; the callout may end a page
        p_border(p, left=(PRIMARY, 24, 7))
        shade(p, FILL)
        add_inline(p, ln[2:], 10.5, SANS, INK)
    elif ln.startswith("!["):
        m = re.match(r"!\[w=([\d.]+) (.*)\]\((.*)\)", ln)
        w, cap, path = float(m[1]), m[2], m[3]
        p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_before = Pt(2); p.paragraph_format.line_spacing = 1.0   # exact leading would clip
        p.add_run().add_picture(str(HERE / path), width=Cm(TEXT_W_CM * w))
        c = doc.add_paragraph(); c.alignment = WD_ALIGN_PARAGRAPH.CENTER; c.paragraph_format.space_after = Pt(5)
        c.paragraph_format.line_spacing = 1.0
        mm = re.match(r"(Figure \d+\.)\s*(.*)", cap)
        setfont(c.add_run(mm[1] + " "), SANS, CAP_PT, bold=True, color=PRIMARY)
        add_inline(c, mm[2], CAP_PT, SANS, MUTED)
    elif ln.startswith("|"):
        rows = []
        while i < len(lines) and lines[i].startswith("|"):
            if not re.match(r"^\|[\s\-|]+\|$", lines[i].rstrip("\r")):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
            i += 1
        data_table(rows)
        continue
    elif ln.startswith("- "):
        p = doc.add_paragraph(style="List Bullet"); p.paragraph_format.space_after = Pt(2)
        add_inline(p, ln[2:], label_style=True)
    elif ln.strip():
        p = doc.add_paragraph(); add_inline(p, ln, label_style=True)
        p.paragraph_format.keep_with_next = ln.rstrip().endswith(":")   # a lead-in stays with its table or code
    i += 1

out = HERE / "report.docx"; doc.save(out); print("saved", out)
if "--no-pdf" not in sys.argv:
    from docx2pdf import convert
    convert(str(out), str(HERE / "report.pdf"))
    import fitz
    print("PDF pages:", fitz.open(str(HERE / "report.pdf")).page_count)
