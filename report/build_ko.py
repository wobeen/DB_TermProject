"""Build report_ko.docx (python-docx) and report_ko.pdf (Word via COM) from report_ko.md; print the page count.

The Korean companion report is a project report, not the 6-page paper: cover page, Word TOC, numbered sections,
tables and bullet lists, full-width figures. Word updates the TOC field before exporting the PDF.
Usage: python report/build_ko.py [--no-pdf]

Markdown subset (report_ko.md):
  # title / %sub subtitle / %meta line     cover page (title, subtitle, centred meta lines)
  [[TOC]]  [[PAGEBREAK]]                    table of contents field / page break
  ## / ### / ####                           Heading 1 / 2 (in the TOC) / 3 (not in the TOC)
  paragraphs, "- " and "  - " bullets, "> " callout box, pipe tables, ``` fences
  ```console / ```diagram                   terminal text in GulimChe (Hangul is exactly two Latin cells wide)
  ![w=<fraction> caption](path)             centred figure, width as a fraction of the text width
  inline **bold**, *italic*, `code`
"""
import re, sys
from pathlib import Path
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

HERE = Path(__file__).resolve().parent
SRC, DOCX, PDF = HERE / "report_ko.md", HERE / "report_ko.docx", HERE / "report_ko.pdf"
FONT, CODE_FONT, TERM_FONT = "Malgun Gothic", "Consolas", "GulimChe"
BODY_PT, TAB_PT, CODE_PT, TERM_PT, CAP_PT = 10.5, 8.5, 8.5, 8, 9
MARGIN_CM = 2.0
TEXT_W_PT = (21.0 - 2 * MARGIN_CM) / 2.54 * 72
ACCENT = RGBColor(0x1F, 0x3A, 0x5F)

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(MARGIN_CM)
sec.top_margin, sec.bottom_margin = Cm(2.0), Cm(2.0)
sec.different_first_page_header_footer = True     # no page number on the cover


def set_rfonts(rpr, name, east=None):
    """Set every script slot of a w:rPr to fixed fonts and drop theme fonts, which would otherwise win."""
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts"); rpr.insert(0, rf)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rf.get(qn(a)) is not None: del rf.attrib[qn(a)]
    for a in ("w:ascii", "w:hAnsi", "w:cs"): rf.set(qn(a), name)
    rf.set(qn("w:eastAsia"), east or name)


def setfont(run, name=FONT, size=None, bold=None, italic=None, color=None, east=None):
    run.font.name = name
    set_rfonts(run._element.get_or_add_rPr(), name, east or (FONT if name == CODE_FONT else name))
    if size: run.font.size = Pt(size)
    if bold is not None: run.bold = bold
    if italic is not None: run.italic = italic
    if color is not None: run.font.color.rgb = color


def style_font(style, size, bold=False, color=None, before=0, after=0):
    style.font.name = FONT; style.font.size = Pt(size); style.font.bold = bold; style.font.italic = False
    style.font.color.rgb = color or RGBColor(0, 0, 0)
    set_rfonts(style.element.get_or_add_rPr(), FONT)
    pf = style.paragraph_format; pf.space_before = Pt(before); pf.space_after = Pt(after)


st = doc.styles["Normal"]
style_font(st, BODY_PT, after=3)
st.paragraph_format.line_spacing = Pt(16)        # Malgun's own leading is ~1.7 em; 16 pt = about 1.5 lines
for tag in ("w:autoSpaceDE", "w:autoSpaceDN"):    # no extra gap between Hangul and Latin/digits ("107명", not "107 명")
    e = OxmlElement(tag); e.set(qn("w:val"), "0")
    ppr = st.element.get_or_add_pPr(); spc = ppr.find(qn("w:spacing"))
    spc.addprevious(e) if spc is not None else ppr.append(e)
dd = doc.styles.element.find(qn("w:docDefaults"))          # defaults too, so Word-made styles inherit
if dd is not None:
    rpr = dd.find(qn("w:rPrDefault") + "/" + qn("w:rPr"))
    if rpr is not None: set_rfonts(rpr, FONT)
for name, size, before, after in (("Heading 1", 15, 12, 5), ("Heading 2", 12.5, 8, 3), ("Heading 3", 11, 6, 2)):
    h = doc.styles[name]; style_font(h, size, True, ACCENT, before, after)
    h.paragraph_format.keep_with_next = True; h.paragraph_format.line_spacing = Pt(round(size * 1.4))
TOC_STYLE = {-20: (True, 3), -21: (False, 0)}   # wdStyleTOC1/2 -> (bold, space before pt); Word owns these styles


def bottom_border(p, color="1F3A5F", sz="8"):
    ppr = p._p.get_or_add_pPr(); b = OxmlElement("w:pBdr"); e = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", sz), ("w:space", "2"), ("w:color", color)): e.set(qn(k), v)
    b.append(e); ppr.append(b)


def left_border(p, color="1F3A5F"):
    ppr = p._p.get_or_add_pPr(); b = OxmlElement("w:pBdr"); e = OxmlElement("w:left")
    for k, v in (("w:val", "single"), ("w:sz", "24"), ("w:space", "6"), ("w:color", color)): e.set(qn(k), v)
    b.append(e); ppr.append(b)


def shade(cell_or_p, fill):
    el = cell_or_p._tc if hasattr(cell_or_p, "_tc") else cell_or_p._p
    pr = el.get_or_add_tcPr() if hasattr(cell_or_p, "_tc") else el.get_or_add_pPr()
    sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), fill)
    pr.append(sh)


def field(p, instr, placeholder=""):
    """Complex field (begin, instruction, separate, placeholder, end); Word fills it in."""
    def fc(kind):
        r = p.add_run(); e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), kind); r._r.append(e); return r
    fc("begin")
    r = p.add_run(); t = OxmlElement("w:instrText"); t.set(qn("xml:space"), "preserve"); t.text = instr; r._r.append(t)
    fc("separate")
    if placeholder: setfont(p.add_run(placeholder), size=BODY_PT, color=RGBColor(0x80, 0x80, 0x80))
    fc("end")


TOK = re.compile(r"(\*\*.+?\*\*|`.+?`|(?<![\w*])\*[^*\s][^*]*?\*(?![\w*]))")


def add_inline(p, text, size=None, bold=None, color=None):
    for part in TOK.split(text):
        if not part: continue
        if part.startswith("**"): setfont(p.add_run(part[2:-2]), size=size, bold=True, color=color)
        elif part.startswith("`"): setfont(p.add_run(part[1:-1]), CODE_FONT, (size or BODY_PT) - 0.5, color=color)
        elif part.startswith("*") and len(part) > 2: setfont(p.add_run(part[1:-1]), size=size, italic=True, bold=bold, color=color)
        else: setfont(p.add_run(part), size=size, bold=bold, color=color)


def text_pt(text, size, bold=False):
    """Rough rendered width in pt: Hangul and wide symbols (→, ≤, ×) ~0.92-1 em, Latin and Consolas ~0.56 em."""
    w = 0.0
    for part in TOK.split(text):
        if not part: continue
        s = part.strip("`*")
        w += sum(0.92 if "\uac00" <= ch <= "\ud7a3" or "\u3131" <= ch <= "\u318e" else 1.0 if ch > "\u2000" else 0.56
                 for ch in s) * size
    return w * (1.06 if bold else 1.0)


def col_widths(rows, total, pad=12.0, step=2.0):
    """Column widths (pt) that greedily minimise the estimated table height; every column starts at its longest
    word and only the widest columns are capped when those do not fit (same scheme as build.py)."""
    n = len(rows[0])
    cells = [[text_pt(r[c], TAB_PT, ri == 0) for c in range(n)] for ri, r in enumerate(rows)]
    def longest_word(text, bold):
        return max([text_pt(wd, TAB_PT, bold) for wd in re.split(r"[ \t]+", text.replace("`", "").replace("**", "")) if wd] or [0])
    words = [1.08 * max(longest_word(r[c], ri == 0) for ri, r in enumerate(rows)) + pad for c in range(n)]
    lo, hi = 0.0, max(words)
    for _ in range(50):
        cap = (lo + hi) / 2
        lo, hi = (cap, hi) if sum(min(x, cap) for x in words) <= 0.97 * total else (lo, cap)
    w = [min(x, lo) for x in words]
    height = lambda ws: sum(max(max(1.0, 1.1 * row[c] / max(ws[c] - pad, 1)) for c in range(n)) for row in cells)
    natural = [max(row[c] for row in cells) + pad for c in range(n)]
    while sum(w) + step <= total:   # ties (no height gain) go to the column with the least room for its text
        best = min(range(n), key=lambda c: (round(height(w[:c] + [w[c] + step] + w[c + 1:]), 4), w[c] / natural[c]))
        w[best] += step
    w[-1] += total - sum(w)
    return w


NUM = re.compile(r"^[-+−]?[\d,.]+\s*(x|배|%|ms|s|초|MB|명|건)?(\s*\([\d,.]+\))?(,\s*[\d,.]+x)?$")


def add_table(rows):
    rows = [[c.replace(" → ", "\u00a0→\u00a0") for c in r] for r in rows]     # "0.592 → 0.791" never wraps
    t = doc.add_table(rows=len(rows), cols=len(rows[0])); t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for c, w in enumerate(col_widths(rows, TEXT_W_PT)):
        for cell in t.columns[c].cells: cell.width = Pt(w)
    for ri, row in enumerate(t.rows):       # rows never split; the header repeats when a long table breaks
        trPr = row._tr.get_or_add_trPr()
        for tag in (("w:cantSplit", "w:tblHeader") if ri == 0 else ("w:cantSplit",)):
            trPr.append(OxmlElement(tag))
    is_num = lambda s: s in ("-", "") or NUM.match(s) is not None
    num_col = [all(is_num(r[c].replace("**", "").strip()) for r in rows[1:]) for c in range(len(rows[0]))]
    for ri, row in enumerate(rows):
        for ci, txt in enumerate(row):
            cell = t.cell(ri, ci); cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cp = cell.paragraphs[0]; pf = cp.paragraph_format
            pf.space_before = Pt(1); pf.space_after = Pt(1); pf.line_spacing = Pt(TAB_PT * 1.45)
            pf.keep_with_next = ri == 0 or (len(rows) <= 6 and ri < len(rows) - 1)   # small tables stay whole
            if ri == 0:
                cp.alignment = WD_ALIGN_PARAGRAPH.CENTER; shade(cell, "DCE3EC")
                add_inline(cp, txt.replace("**", ""), TAB_PT, bold=True)
            else:
                if num_col[ci]: cp.alignment = WD_ALIGN_PARAGRAPH.RIGHT     # whole numeric columns only
                add_inline(cp, txt, TAB_PT)
    sp = doc.add_paragraph(); sp.paragraph_format.space_after = Pt(0); sp.paragraph_format.line_spacing = Pt(6)


def add_code(buf, lang):
    """Shaded block, one run per line. The font shrinks (to 6.5 pt at most) so the longest line never wraps; the
    exact line pitch keeps lines with Hangul (Malgun fallback) as tall as pure-Consolas lines."""
    term = lang in ("console", "diagram")
    wide = lambda ch: "\uac00" <= ch <= "\ud7a3" or "\u3131" <= ch <= "\u318e" or ch > "\u2000"
    em = max((sum(1.0 if wide(ch) else (0.5 if term else 0.55) for ch in b) for b in buf), default=1)
    size = max(6.5, min(TERM_PT if term else CODE_PT, int((TEXT_W_PT - 16) / em * 2) / 2))
    p = doc.add_paragraph(); pf = p.paragraph_format
    pf.space_before = Pt(2); pf.space_after = Pt(6); pf.line_spacing = Pt(round(size * 1.35, 1)); pf.keep_together = True
    pf.left_indent = Cm(0.15); pf.right_indent = Cm(0.15)
    shade(p, "F3F4F6" if not term else "F7F7F2")
    for k, b in enumerate(buf):
        r = p.add_run(b + ("\n" if k < len(buf) - 1 else ""))
        if term: setfont(r, TERM_FONT, size, east=TERM_FONT)
        else: setfont(r, CODE_FONT, size)


def cover(title, sub, meta):
    def centred(before=0, after=0):
        p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; pf = p.paragraph_format
        pf.line_spacing = 1.0; pf.space_before = Pt(before); pf.space_after = Pt(after); return p
    for _ in range(9): doc.add_paragraph()
    setfont(centred().add_run("데이터베이스 텀프로젝트 결과 보고서"), size=13, color=RGBColor(0x55, 0x55, 0x55))
    p = centred(14, 4); setfont(p.add_run(title), size=24, bold=True, color=ACCENT)
    if sub:
        p = centred(0, 10); setfont(p.add_run(sub), size=13, color=RGBColor(0x33, 0x33, 0x33))
    bottom_border(p, sz="12")
    for _ in range(11): doc.add_paragraph()
    for m in meta:
        setfont(centred(0, 6).add_run(m), size=12.5)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def toc():
    """TOC field; the first Heading 1 after it starts a new page (a break paragraph here could spill onto a blank
    page when the TOC fills its page)."""
    global after_toc
    p = doc.add_paragraph(); setfont(p.add_run("목차"), size=16, bold=True, color=ACCENT)
    p.paragraph_format.space_after = Pt(10); p.paragraph_format.line_spacing = 1.0; bottom_border(p)
    field(doc.add_paragraph(), 'TOC \\o "1-2" \\h \\z \\u', "(Word에서 열고 F9를 누르면 목차가 채워진다)")
    after_toc = True


fp = sec.footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
field(fp, "PAGE", "1")
for r in fp.runs: setfont(r, size=9)

lines = SRC.read_text(encoding="utf-8").split("\n")
title = sub = None; meta = []; after_toc = False
i = 0
while i < len(lines):
    ln = lines[i]
    if ln.startswith("```"):
        lang = ln[3:].strip(); j = i + 1; buf = []
        while not lines[j].startswith("```"): buf.append(lines[j]); j += 1
        add_code(buf, lang); i = j + 1; continue
    if ln.startswith("|"):
        rows = []
        while i < len(lines) and lines[i].startswith("|"):
            if not re.match(r"^\|[\s\-:|]+\|$", lines[i]):
                rows.append([c.strip() for c in re.split(r"(?<!\\)\|", lines[i].strip()[1:-1])])
                rows[-1] = [c.replace("\\|", "|") for c in rows[-1]]
            i += 1
        add_table(rows); continue
    if ln.startswith("# "): title = ln[2:].strip()
    elif ln.startswith("%sub "): sub = ln[5:].strip()
    elif ln.startswith("%meta "): meta.append(ln[6:].strip())
    elif ln.strip() == "[[COVER]]": cover(title, sub, meta)
    elif ln.strip() == "[[TOC]]": toc()
    elif ln.strip() == "[[PAGEBREAK]]": doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    elif ln.startswith("#### "): add_inline(doc.add_paragraph(style="Heading 3"), ln[5:], 11, color=ACCENT)
    elif ln.startswith("### "): add_inline(doc.add_paragraph(style="Heading 2"), ln[4:], 12.5, color=ACCENT)
    elif ln.startswith("## "):
        p = doc.add_paragraph(style="Heading 1"); add_inline(p, ln[3:], 15, color=ACCENT); bottom_border(p)
        p.paragraph_format.page_break_before = after_toc; after_toc = False
    elif ln.startswith("!["):
        m = re.match(r"!\[w=([\d.]+) (.*)\]\((.*)\)", ln)
        p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True; p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.line_spacing = 1.0                 # an exact pitch would clip the picture
        p.add_run().add_picture(str(HERE / m[3]), width=Pt(TEXT_W_PT * float(m[1])))
        c = doc.add_paragraph(); c.alignment = WD_ALIGN_PARAGRAPH.CENTER; c.paragraph_format.space_after = Pt(10)
        c.paragraph_format.line_spacing = Pt(CAP_PT * 1.45)
        add_inline(c, m[2], CAP_PT, color=RGBColor(0x40, 0x40, 0x40))
    elif ln.startswith("> "):
        p = doc.add_paragraph(); left_border(p); shade(p, "EEF2F7")
        pf = p.paragraph_format; pf.left_indent = Cm(0.3); pf.space_before = Pt(4); pf.space_after = Pt(8)
        add_inline(p, ln[2:])
    elif ln.startswith("  - "):
        p = doc.add_paragraph(style="List Bullet 2"); p.paragraph_format.space_after = Pt(1); add_inline(p, ln[4:])
    elif ln.startswith("- "):
        p = doc.add_paragraph(style="List Bullet"); p.paragraph_format.space_after = Pt(2); add_inline(p, ln[2:])
    elif ln.strip():
        p = doc.add_paragraph(); add_inline(p, ln)
        p.paragraph_format.keep_with_next = ln.rstrip().endswith(":")   # a lead-in stays with its table or code
    i += 1

doc.save(DOCX); print("saved", DOCX)
if "--no-pdf" not in sys.argv:
    import win32com.client
    word = win32com.client.DispatchEx("Word.Application"); word.Visible = False; word.DisplayAlerts = 0
    try:
        d = word.Documents.Open(str(DOCX))
        for sid, (bold, before) in TOC_STYLE.items():
            s = d.Styles(sid); s.Font.Name = FONT; s.Font.Bold = bold; s.Font.Size = 10
            s.ParagraphFormat.SpaceBefore = before; s.ParagraphFormat.SpaceAfter = 0
            s.ParagraphFormat.LineSpacingRule = 4; s.ParagraphFormat.LineSpacing = 12.5   # wdLineSpaceExactly
        for _ in range(2):                      # second pass: page numbers after the TOC itself is laid out
            for k in range(1, d.TablesOfContents.Count + 1): d.TablesOfContents(k).Update()
        d.Fields.Update(); d.Save()
        d.ExportAsFixedFormat(str(PDF), 17)    # wdExportFormatPDF
        d.Close(0)
    finally:
        word.Quit()
    import pymupdf
    print("PDF pages:", pymupdf.open(str(PDF)).page_count)
