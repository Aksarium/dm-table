"""
Read the official Italian SRD 5.2.1 PDF into an ordered stream of lines and blocks.

The PDF is typeset in two columns with full-width tables. PyMuPDF gives us spans with
font, size and baseline; this module puts them back into reading order:

  page -> bands (two-column text, or a full-width table) -> column -> baseline -> spans

and then groups lines into blocks: headings, paragraphs (with optional run-in bold label),
bullet items and table rows. The extractors in build_compendium.py work on these.
"""
import re
from dataclasses import dataclass, field

import pymupdf

GUTTER = 297.0          # x that separates the two text columns (page width 594)
FOOTER_Y = 740.0
HEADING_COLOR = 0x8C2220
SOFT_HYPHEN = "­"


@dataclass
class Span:
    text: str
    font: str
    size: float
    color: int
    x0: float
    x1: float
    base: float

    @property
    def bold(self):
        return "Bold" in self.font or "SemiBold" in self.font

    @property
    def italic(self):
        return "Italic" in self.font

    @property
    def family(self):
        return self.font.split("-")[0]


@dataclass
class Line:
    page: int
    col: int                      # 0 left, 1 right, 2 full-width
    base: float
    spans: list = field(default_factory=list)

    @property
    def x0(self):
        return self.spans[0].x0

    @property
    def first(self):
        return self.spans[0]

    @property
    def text(self):
        return join_spans(self.spans)

    def is_heading(self, min_size=11.5):
        s = self.first
        if "SC700" in s.font and s.size >= 10.5 and s.color != HEADING_COLOR:
            return True   # sidebar title
        return s.color == HEADING_COLOR and s.bold and s.size >= min_size and "GillSans" in s.font


def join_spans(spans, cell_gap=None):
    out = ""
    prev = None
    for s in spans:
        t = s.text
        if prev is not None:
            gap = s.x0 - prev.x1
            if cell_gap is not None and gap > cell_gap:
                out = out.rstrip() + " | "
                t = t.lstrip()
            elif gap > 1.2 and not out.endswith(" ") and not t.startswith(" "):
                out += " "
        out += t
        prev = s
    return re.sub(r"[ \t]+", " ", out).strip()


def norm_text(t):
    return (t.replace("−", "-").replace("–", "–").replace("ﬁ", "fi").replace("ﬂ", "fl")
             .replace(" ", " "))


def _page_spans(page, pno):
    spans = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                t = s["text"]
                if not t.strip():
                    continue
                base = s["origin"][1]
                if base > FOOTER_Y:
                    continue
                spans.append(Span(norm_text(t), s["font"], round(s["size"], 1), s["color"],
                                  s["bbox"][0], s["bbox"][2], base))
    return spans


def _fullwidth_bands(spans):
    """Baseline ranges covered by tables that span both columns."""
    by_base = {}
    for s in spans:
        by_base.setdefault(round(s.base), []).append(s)
    bases = sorted(by_base)
    bands = []
    i = 0
    while i < len(bases):
        row = by_base[bases[i]]
        is_header = all(s.font.startswith("GillSans-SemiBold") and s.size <= 9.6 for s in row)
        crosses = min(s.x0 for s in row) < GUTTER - 20 and max(s.x0 for s in row) > GUTTER + 20
        if is_header and crosses:
            start = bases[i]
            # include a table title (GillSans-SemiBold 10.5) just above
            for j in range(i - 1, max(-1, i - 3), -1):
                prev = by_base[bases[j]]
                if start - bases[j] < 20 and all(s.font.startswith("GillSans") and s.size >= 10 for s in prev):
                    start = bases[j]
            end = bases[i]
            k = i + 1
            while k < len(bases):
                row2 = by_base[bases[k]]
                table_like = all(s.font.startswith("GillSans") and s.size <= 10.6 for s in row2)
                if not table_like or bases[k] - end > 30:
                    break
                end = bases[k]
                k += 1
            bands.append((start - 1, end + 1))
            i = k
        else:
            i += 1
    return bands


def page_lines(doc, pno):
    """Lines of one page (1-based page number) in reading order."""
    page = doc[pno - 1]
    spans = _page_spans(page, pno)
    bands = _fullwidth_bands(spans)

    def region(s):
        for bi, (a, b) in enumerate(bands):
            if a <= s.base <= b:
                return ("band", bi)
        return None

    # split the page vertically: text above band 0, band 0, text between, band 1, ...
    cuts = [b for band in bands for b in band]
    def segment(s):
        seg = 0
        for c in cuts:
            if s.base > c:
                seg += 1
        return seg

    groups = {}
    for s in spans:
        if region(s):
            key = (segment(s), 2)
        else:
            key = (segment(s), 0 if s.x0 < GUTTER else 1)
        groups.setdefault(key, []).append(s)

    lines = []
    for key in sorted(groups):
        seg_spans = sorted(groups[key], key=lambda s: (s.base, s.x0))
        cur = []
        for s in seg_spans:
            if cur and abs(s.base - cur[-1].base) > 2.2:
                lines.append(Line(pno, key[1], cur[0].base, sorted(cur, key=lambda z: z.x0)))
                cur = []
            cur.append(s)
        if cur:
            lines.append(Line(pno, key[1], cur[0].base, sorted(cur, key=lambda z: z.x0)))
    return lines


def read_lines(doc, first, last):
    out = []
    for p in range(first, last + 1):
        out.extend(page_lines(doc, p))
    return out


# ---------------------------------------------------------------- blocks

@dataclass
class Block:
    kind: str                 # 'h1'..'h4', 'p', 'li', 'row', 'caption'
    text: str
    label: str = ""           # run-in bold/italic label of a paragraph
    page: int = 0
    lines: list = field(default_factory=list)
    style: str = ""           # font of first span (for extractors)
    size: float = 0.0
    cells: list = field(default_factory=list)   # table rows: [[x0, text], ...]


def heading_level(span):
    if span.size >= 24:
        return "h1"
    if span.size >= 17:
        return "h2"
    if span.size >= 13.5:
        return "h3"
    return "h4"


def _is_table_line(line):
    fams = {s.font for s in line.spans}
    return all(f.startswith("GillSans") for f in fams) and all(s.size <= 10.6 for s in line.spans) \
        and not any(s.color == HEADING_COLOR for s in line.spans)


def _is_table_row(line, cell_gap):
    """Full-width table lines, or in-column tables (cells 9.2–9.6 pt with clear gaps).
    Sidebar prose is GillSans 9.0 and is not a table."""
    if not _is_table_line(line):
        return False
    if line.col == 2:
        return True
    if not all(9.15 <= s.size <= 9.65 for s in line.spans) or len(line.spans) < 2:
        return False
    return any(b.x0 - a.x1 > cell_gap for a, b in zip(line.spans, line.spans[1:]))


def _cells(line, gap):
    cells, cur, prev = [], [], None
    for s in line.spans:
        if prev is not None and s.x0 - prev.x1 > gap:
            cells.append([cur[0].x0, join_spans(cur)])
            cur = []
        cur.append(s)
        prev = s
    if cur:
        cells.append([cur[0].x0, join_spans(cur)])
    return cells


def _append(text, more):
    if not text:
        return more
    if text.endswith(SOFT_HYPHEN):
        return text[:-1] + more.lstrip(SOFT_HYPHEN)
    if text.endswith("-") and not text.endswith(" -"):
        return text + more.lstrip(SOFT_HYPHEN)
    return text + " " + more.lstrip(SOFT_HYPHEN)


def clean(text):
    return re.sub(r"\s+", " ", text.replace(SOFT_HYPHEN, "")).strip()


def to_blocks(lines, table_cell_gap=6.0):
    """Group lines into blocks. Paragraphs join across columns and pages until a new
    paragraph starts (indent, bullet, run-in label, heading or different style)."""
    blocks = []
    cur = None
    last_x = None

    def flush():
        nonlocal cur
        if cur is not None:
            cur.text = clean(cur.text)
            cur.label = clean(cur.label)
            blocks.append(cur)
        cur = None

    for ln in lines:
        s0 = ln.first
        raw = ln.text
        if ln.is_heading():
            flush()
            # multi-line headings (same size, consecutive) are merged
            if blocks and blocks[-1].kind == heading_level(s0) and blocks[-1].size == s0.size \
                    and blocks[-1].page == ln.page and ln.base - blocks[-1].lines[-1].base < s0.size * 1.6:
                blocks[-1].text = clean(_append(blocks[-1].text, raw))
                blocks[-1].lines.append(ln)
                continue
            blocks.append(Block(heading_level(s0), clean(raw), page=ln.page, lines=[ln], style=s0.font, size=s0.size))
            last_x = None
            continue
        prev = blocks[-1] if blocks else None
        prev_row = cur is None and prev is not None and prev.kind == "row" and prev.page == ln.page and prev.cells
        if prev_row and _is_table_line(ln) and not s0.italic:
            gap = ln.base - prev.lines[-1].base
            cells = _cells(ln, table_cell_gap)
            # wrapped cell text sits ~11-12.5pt below; a new row ~15pt below
            if gap <= 12.8 or (gap < 14.7 and cells[0][0] > prev.cells[0][0] + 25):
                for x, t in cells:
                    j = min(range(len(prev.cells)), key=lambda k: abs(prev.cells[k][0] - x))
                    prev.cells[j][1] = clean(_append(prev.cells[j][1], t))
                prev.text = " | ".join(clean(c[1]) for c in prev.cells)
                prev.lines.append(ln)
                continue
        if _is_table_row(ln, table_cell_gap):
            flush()
            cells = _cells(ln, table_cell_gap)
            if False:
                # a cell wrapped onto the next line: add each piece to the nearest column
                for x, t in cells:
                    j = min(range(len(prev.cells)), key=lambda k: abs(prev.cells[k][0] - x))
                    prev.cells[j][1] = clean(_append(prev.cells[j][1], t))
                prev.text = " | ".join(c[1] for c in prev.cells)
                prev.lines.append(ln)
            else:
                blocks.append(Block("row", " | ".join(clean(c[1]) for c in cells), page=ln.page, lines=[ln],
                                    style=s0.font, size=s0.size, cells=cells))
            last_x = None
            continue
        bullet = raw.startswith("•")
        run_in = (s0.bold and s0.italic) or (s0.bold and s0.font.startswith(("Cambria-Bold", "Optima-Bold"))
                                               and len(ln.spans) > 1)
        style_change = cur is not None and (s0.family != cur.style.split("-")[0] or abs(s0.size - cur.size) > 0.6) \
            and not (s0.italic and not s0.bold)
        same_col = cur is not None and ln.col == cur._col
        indented = last_x is not None and same_col and ln.x0 > last_x + 4.5
        # hanging indent: second line of a bullet or numbered item sits to the right of the first
        hanging = indented and cur is not None and len(cur.lines) == 1 and (cur.kind == "li" or cur.label)             and ln.x0 - last_x <= 16
        new_par = cur is None or bullet or run_in or (indented and not hanging) or style_change
        if new_par:
            flush()
            label = ""
            body_spans = ln.spans
            if run_in:
                lab = []
                for sp in ln.spans:
                    if sp.bold:
                        lab.append(sp)
                    else:
                        break
                label = join_spans(lab)
                body_spans = ln.spans[len(lab):]
            text = join_spans(body_spans) if body_spans else ""
            if bullet:
                text = text.lstrip("•").strip()
            cur = Block("li" if bullet else "p", text, label=label, page=ln.page, lines=[ln],
                        style=(body_spans[0].font if body_spans else s0.font), size=s0.size)
            cur._col = ln.col
            last_x = ln.x0
        else:
            cur.text = _append(cur.text, raw)
            cur.lines.append(ln)
            if ln.col != cur._col or hanging:
                cur._col = ln.col
                last_x = ln.x0          # continued in the next column (or hanging indent)
            else:
                last_x = min(last_x, ln.x0)
    flush()
    return blocks


def open_doc(path):
    return pymupdf.open(path)
