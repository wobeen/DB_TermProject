# report/

Final 6-page term-project report (English, paper format) and a Korean companion project report (`report_ko.*`, report format).

| File | Purpose |
|---|---|
| `report.md` | Source text (subset of Markdown: headings, paragraphs, bullets, `> ` takeaway callouts, pipe tables, code fences, `![w=<fraction> caption](path)`, one `%glance num|label;...` headline strip, and an `Author:` line under the title) |
| `build.py` | `report.md` -> `report.docx` (python-docx) -> `report.pdf` (docx2pdf, needs Microsoft Word); prints the PDF page count |
| `make_figures.py` | Draws `figures/er.png`, `figures/perf.png` (latency from `bench/results/*.csv`, v2 growth ranking from `bench/v2/results/final_mv.json` and `baselines_val_test_rerun.json`), the three report diagrams `figures/arch.png` (architecture and data flow in layer bands), `figures/v2flow.png` (v2 ranking pipeline) and `figures/leak.png` (leak-free evaluation timeline), all drawn at printed size in the kit palette and Calibri, and composes `figures/gui.png` from `gui_search.png`, `gui_career.png` and `gui_undervalued.png` (PIL). For the Korean report it also draws `figures/er_ko.png` (Korean legend) and the two `perf.png` panels as `latency_ko.png` and `growth_ko.png` (Korean labels, Malgun Gothic); the English figures are unchanged |
| `report_ko.md` | Korean project report (결과 보고서): cover, TOC, 10 numbered sections. Same Markdown subset plus `%sub`/`%meta` cover lines, `[[COVER]]`, `[[TOC]]`, `[[PAGEBREAK]]`, `####`, `> ` callouts, nested `  - ` bullets and `console`/`diagram` fences (GulimChe, so Hangul stays aligned in CLI transcripts) |
| `build_ko.py` | `report_ko.md` -> `report_ko.docx` (python-docx) -> `report_ko.pdf` (Word via COM: fills the TOC field, then exports); prints the PDF page count |
| `console/` | Raw CLI transcripts shown in the report (`drive.py` feeds scripted input to `python -m scouting`; run on a copy of `data/scouting.sqlite` with an admin account `demo`) |

## Build

```bash
pip install python-docx docx2pdf pymupdf matplotlib   # installed only for this report tool; not in requirements.txt
python report/make_figures.py
python report/build.py            # add --no-pdf to skip the Word conversion
python report/build_ko.py         # Korean report; needs Word + pywin32 for the TOC and PDF (--no-pdf: DOCX only, TOC empty until F9)
```

Layout: A4, 2.0 cm margins, Calibri 11 pt body on a 13 pt exact line pitch, 3 pt after each paragraph (code Consolas 7 pt, tables 8.5 pt), single column. Design system = the GUI's matchday-kit palette (`scouting/gui/theme.py`): TURF title, H2 headings with a RULE underline and tables with a TURF header row; INK text; MUTED captions, running header and "Page X of N" footer (no header on page 1); PAPER fills for callouts, code and zebra rows; CARD_YELLOW only for the headline strip's top rule and the tint behind the best table values (bold numeric cells). Each section opens with a takeaway callout. Table column widths are sized to their content; numeric columns are right-aligned; short tables and code excerpts are never split across pages. The page count is measured on the PDF exported by Word (`PDF pages: 6` is printed by `build.py`). If Word is not available, `build.py --no-pdf` still produces the DOCX, but the page count must then be checked in Word.
Every number in `report.md` comes from `bench/results/*`, `bench/v2/results/summary.md`, `bench/v2/ITERATIONS.md` or `docs/CONTRACT.md` §1 (see the source list in the hand-off note).

Korean report layout: A4, 2.0 cm margins, Malgun Gothic 10.5 pt body on a 16 pt line pitch (tables 8.5 pt, code Consolas up to 8.5 pt and shrunk per block so no line wraps, CLI transcripts GulimChe 8 pt), full-width figures, page numbers from page 2. It has no page limit (22 pages at the time of writing). Its numbers come from the same sources as `report.md` plus `bench/results/SUMMARY.md` (v1 backtest, EXPLAIN counts) and `bench/results/golden_summary.md`; console excerpts are copied from `console/*.txt`, code excerpts from the source files (elisions marked `...`).
