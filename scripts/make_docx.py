#!/usr/bin/env python3
"""Build one Word file from the section drafts (markdown), using only the Python standard library.

What it does
  * reads the section files in the order given and drops the HTML-comment author notes;
  * numbers the references by order of first citation across all files (the IEEE rule) and writes one
    reference list, so "[9]-[13]" style groups are rewritten when the numbers change;
  * writes real Word tables, embeds the figure PNGs, and formats the text like an IEEE conference paper
    (A4, two columns, Times New Roman 10 pt, numbered headings, table captions above and figure captions
    below; wide tables run across both columns);
  * leaves "[TODO ...]" placeholders in the text, highlighted yellow, so an open decision cannot be missed.

It is not the official IEEE template. If you are given that template, paste the text into it (the style names
Heading 1, Heading 2, Body Text, Figure Caption, Table Head and References match the template's).

Usage
  python3 scripts/make_docx.py docs/paper/section2_related_work_v3.md docs/paper/section3_design_draft2.md \
      docs/paper/section4_results_draft1.md --out docs/paper/sections_II-IV.docx

The first heading is numbered II because Section I (Introduction) is written later (Week 13); use --first-section 1
to start at I. Image paths in the markdown are relative to the markdown file.
"""
import argparse
import datetime
import re
import struct
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

# ----------------------------------------------------------------------------------------------- geometry
# Twips (1 inch = 1440). A4 page; margins and column gap follow the IEEE conference layout.
PAGE_W, PAGE_H = 11906, 16838
MAR_L = MAR_R = 812            # 14.3 mm
MAR_T, MAR_B = 1077, 1247      # 19 mm, 22 mm
COL_GAP = 240
TEXT_W = PAGE_W - MAR_L - MAR_R
COL_W = (TEXT_W - COL_GAP) // 2
EMU_PER_TWIP = 635

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')

SUP = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
       "⁻": "−", "⁺": "+"}
ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV"]


# ----------------------------------------------------------------------------------------------- parsing
def parse_markdown(path):
    """Return (blocks, refs). Blocks are dicts with a key "t" (type)."""
    path = Path(path)
    raw = path.read_text(encoding="utf-8")
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    lines = raw.split("\n")
    blocks, refs = [], {}
    para = []
    in_refs = False

    def flush():
        nonlocal para
        if para:
            blocks.append({"t": "p", "text": " ".join(para)})
            para = []

    i = 0
    while i < len(lines):
        s = lines[i].strip()
        i += 1
        if not s:
            flush()
            continue
        if s.startswith("## "):
            flush()
            title = s[3:].strip()
            in_refs = title.lower().startswith("references")
            if not in_refs:
                blocks.append({"t": "h1", "text": title})
            continue
        if s.startswith("### "):
            flush()
            blocks.append({"t": "h2", "text": s[4:].strip()})
            continue
        if in_refs:
            m = re.match(r"\[(\d+)\] (.*)", s)
            if not m:
                raise SystemExit(f"{path}: unexpected line in the reference list: {s[:60]}")
            refs[int(m.group(1))] = m.group(2)
            continue
        m = re.match(r"!\[(.*?)\]\((.*?)\)$", s)
        if m:
            flush()
            blocks.append({"t": "image", "alt": m.group(1), "path": (path.parent / m.group(2)).resolve()})
            continue
        m = re.match(r"TABLE ([IVX]+)\.\s+(.*)", s)
        if m:
            flush()
            blocks.append({"t": "tcap", "roman": m.group(1), "title": m.group(2)})
            continue
        m = re.match(r"Fig\. (\d+)\.\s+(.*)", s)
        if m:
            flush()
            blocks.append({"t": "fcap", "n": int(m.group(1)), "text": m.group(2)})
            continue
        if s.startswith("|"):
            flush()
            rows = [s]
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
            body = [c for c in cells if not all(re.fullmatch(r":?-{2,}:?", x) for x in c)]
            width = len(body[0])
            for r in body:
                if len(r) != width:
                    raise SystemExit(f"{path}: table row with {len(r)} cells, header has {width}: {r[:2]}")
            blocks.append({"t": "table", "rows": body})
            continue
        m = re.match(r"[-*] (.*)", s)
        if m and not s.startswith("**"):
            flush()
            blocks.append({"t": "ul", "text": m.group(1)})
            continue
        m = re.match(r"\d+\. (.*)", s)
        if m:
            flush()
            blocks.append({"t": "ol", "text": m.group(1)})
            continue
        para.append(s)
    flush()
    return blocks, refs


def group_tables(blocks):
    """Merge a table caption, its table and the note lines under it into one block."""
    out, i = [], 0
    while i < len(blocks):
        b = blocks[i]
        if b["t"] == "tcap":
            if i + 1 >= len(blocks) or blocks[i + 1]["t"] != "table":
                raise SystemExit(f"TABLE {b['roman']} has no table under its caption")
            g = {"t": "tgroup", "roman": b["roman"], "title": b["title"], "rows": blocks[i + 1]["rows"], "notes": []}
            i += 2
            while i < len(blocks) and blocks[i]["t"] == "p" and is_note(blocks[i]["text"]):
                g["notes"].append(blocks[i]["text"])
                i += 1
            out.append(g)
            continue
        out.append(b)
        i += 1
    return out


def is_note(text):
    # A note under a table: "Key: ..." or a footnote line that starts with a literal asterisk (no closing one).
    return text.startswith("Key:") or (text.startswith("*") and "*" not in text[1:])


# ----------------------------------------------------------------------------------------------- citations
CITE = re.compile(r"\[(\d+)\](?:(?:, | and |–)\[(\d+)\])*")
CITE_PART = re.compile(r"(, | and |–)\[(\d+)\]")


class Citations:
    """Assign new reference numbers in order of first citation and rewrite citation groups."""

    def __init__(self, old_refs):
        self.old_refs = old_refs
        self.new_of = {}          # old number -> new number
        self.where = {}           # old number -> where it was first cited

    def _number(self, old, where):
        if old not in self.old_refs:
            raise SystemExit(f"citation [{old}] ({where}) has no entry in the reference lists")
        if old not in self.new_of:
            self.new_of[old] = len(self.new_of) + 1
            self.where[old] = where
        return self.new_of[old]

    def rewrite(self, text, where):
        def one_group(m):
            group = m.group(0)
            olds = [int(m.group(1))]
            seps = []
            for sep, num in CITE_PART.findall(group):
                seps.append(sep)
                olds.append(int(num))
            if "–" in seps:                                  # a range such as [9]–[13]
                expanded = []
                for k, num in enumerate(olds):
                    if k > 0 and seps[k - 1] == "–":
                        expanded.extend(range(olds[k - 1] + 1, num + 1))
                    else:
                        expanded.append(num)
                olds = expanded
            news = [self._number(o, where) for o in olds]
            if " and " in seps:
                items = [f"[{n}]" for n in sorted(set(news))]
                return " and ".join(items) if len(items) == 2 else ", ".join(items[:-1]) + " and " + items[-1]
            return render_group(sorted(set(news)))
        return CITE.sub(one_group, text)


def render_group(nums):
    """[1], [3]   or   [4]–[6] for three or more consecutive numbers (IEEE style)."""
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        if j - i >= 2:
            out.append(f"[{nums[i]}]–[{nums[j]}]")
        else:
            out.extend(f"[{n}]" for n in nums[i:j + 1])
        i = j + 1
    return ", ".join(out)


def renumber(blocks, cites):
    """Rewrite every citation in document order; returns the blocks with new numbers."""
    out = []
    for k, b in enumerate(blocks):
        b = dict(b)
        where = f"block {k + 1} ({b['t']})"
        for key in ("text", "title"):
            if key in b:
                b[key] = cites.rewrite(b[key], where)
        if "notes" in b:
            b["notes"] = [cites.rewrite(n, where) for n in b["notes"]]
        if "rows" in b:
            b["rows"] = [[cites.rewrite(c, f"{where} cell") for c in r] for r in b["rows"]]
        out.append(b)
    return out


# ----------------------------------------------------------------------------------------------- text -> runs
def smart_quotes(s):
    """Curly quotes outside code spans; the direction comes from the character before."""
    out, in_code, prev = [], False, ""
    for ch in s:
        if ch == "`":
            in_code = not in_code
            out.append(ch)
            continue
        if in_code or ch not in "\"'":
            out.append(ch)
            if ch != "*":
                prev = ch
            continue
        opening = prev == "" or prev.isspace() or prev in "([{–—/"
        if ch == '"':
            out.append("“" if opening else "”")
        else:
            out.append("‘" if opening else "’")
        prev = out[-1]
    return "".join(out)


INLINE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*|(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])|(\[TODO[^\]]*\])")


def rpr(fmt):
    p = []
    if fmt.get("code"):
        p.append('<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New"/>')
    if fmt.get("b"):
        p.append("<w:b/><w:bCs/>")
    if fmt.get("i"):
        p.append("<w:i/><w:iCs/>")
    if fmt.get("code"):
        size = fmt.get("base", 20) - (2 if fmt.get("base", 20) >= 20 else 1)
        p.append(f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
    if fmt.get("hl"):
        p.append(f'<w:highlight w:val="{fmt["hl"]}"/>')
    if fmt.get("sup"):
        p.append('<w:vertAlign w:val="superscript"/>')
    return f"<w:rPr>{''.join(p)}</w:rPr>" if p else ""


def run_raw(text, fmt):
    return f'<w:r>{rpr(fmt)}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def run(text, fmt):
    if not fmt.get("code"):
        text = re.sub(r"(?<![\w.])-(?=\d)", "−", text)       # a real minus sign before a number
    xml = ""
    for k, part in enumerate(re.split(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)", text)):
        if not part:
            continue
        if k % 2:
            xml += run_raw("".join(SUP[c] for c in part), {**fmt, "sup": True})
        else:
            xml += run_raw(part, fmt)
    return xml


def inline(text, fmt):
    out, pos = [], 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            out.append(run(text[pos:m.start()], fmt))
        if m.group(1) is not None:
            out.append(run(m.group(1), {**fmt, "code": True}))
        elif m.group(2) is not None:
            out.append(inline(m.group(2), {**fmt, "b": True}))
        elif m.group(3) is not None:
            out.append(inline(m.group(3), {**fmt, "i": True}))
        else:
            out.append(run(m.group(4), {**fmt, "hl": "yellow"}))
        pos = m.end()
    if pos < len(text):
        out.append(run(text[pos:], fmt))
    return "".join(out)


def text_runs(text, base=20, **extra):
    return inline(smart_quotes(text), {"base": base, **extra})


def plain(text):
    """The text as it will look: markdown markers removed, a lone literal asterisk kept."""
    return INLINE.sub(lambda m: m.group(1) or m.group(2) or m.group(3) or m.group(4) or "", text)


# ----------------------------------------------------------------------------------------------- paragraphs
def para(content, style=None, ppr=""):
    pstyle = f'<w:pStyle w:val="{style}"/>' if style else ""
    inner = f"{pstyle}{ppr}"
    return f"<w:p>{'<w:pPr>' + inner + '</w:pPr>' if inner else ''}{content}</w:p>"


def sectpr(cols, final=False):
    cols_xml = f'<w:cols w:num="2" w:space="{COL_GAP}"/>' if cols == 2 else '<w:cols w:space="720"/>'
    return ('<w:sectPr><w:footerReference w:type="default" r:id="rIdFooter"/><w:type w:val="continuous"/>'
            f'<w:pgSz w:w="{PAGE_W}" w:h="{PAGE_H}"/>'
            f'<w:pgMar w:top="{MAR_T}" w:right="{MAR_R}" w:bottom="{MAR_B}" w:left="{MAR_L}" '
            'w:header="567" w:footer="567" w:gutter="0"/>'
            f'{cols_xml}</w:sectPr>')


def section_break_paragraph(cols):
    """A one-point paragraph that carries the section properties of the section that ends here."""
    return ('<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/>'
            '<w:rPr><w:sz w:val="2"/><w:szCs w:val="2"/></w:rPr>' + sectpr(cols) + '</w:pPr></w:p>')


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"{path} is not a PNG file")
    return struct.unpack(">II", head[16:24])


def picture_paragraph(rid, doc_id, path, alt, width_twips):
    w_px, h_px = png_size(path)
    cx = width_twips * EMU_PER_TWIP
    cy = round(cx * h_px / w_px)
    name = escape(Path(path).name)
    drawing = (
        '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:docPr id="{doc_id}" name="Picture {doc_id}" descr="{escape(alt, {chr(34): "&quot;"})}"/>'
        '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic><pic:nvPicPr><pic:cNvPr id="{doc_id}" name="{name}"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
        '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')
    return para(drawing, "Figure")


# ----------------------------------------------------------------------------------------------- tables
NUMERIC = re.compile(r"^[\s\d.,%/()\[\]+\-−±×*↑↓a-zA-Z]{0,30}$")


def is_wide(rows):
    ncols = len(rows[0])
    total = sum(min(max(len(plain(r[j])) for r in rows), 40) for j in range(ncols))
    return ncols >= 3 and total > 50


_UP = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [.72, .67, .67, .72, .61, .56, .72, .72, .33, .39, .72, .61, .89, .72, .72, .56, .72,
                                              .67, .56, .61, .72, .72, .94, .72, .72, .61]))
_LO = dict(zip("abcdefghijklmnopqrstuvwxyz", [.44, .5, .44, .5, .44, .33, .5, .5, .28, .28, .5, .28, .78, .5, .5, .5, .5, .33, .39,
                                              .28, .5, .5, .72, .5, .5, .44]))


def text_twips(s, bold=False, size_pt=8):
    """Approximate width of a string in Times New Roman, in twips."""
    em = 0.0
    for ch in s:
        if ch in _UP:
            em += _UP[ch]
        elif ch in _LO:
            em += _LO[ch]
        elif ch.isdigit():
            em += .5
        elif ch in " .,":
            em += .25
        elif ch in ":;/":
            em += .28
        elif ch in "()[]-−–":
            em += .33
        elif ch == "%":
            em += .83
        elif ch in "+=<>":
            em += .56
        else:
            em += .5
    return em * size_pt * 20 * (1.07 if bold else 1.0)


def cell_widths(raw, bold):
    """(width of the whole text on one line, width of its longest word) in twips."""
    t = plain(raw)
    if "`" in raw:                                   # code font: Courier is 0.6 em wide, 7.5 pt here
        return len(t) * 90, max((len(w) for w in t.split()), default=0) * 90
    return text_twips(t, bold), max((text_twips(w, bold) for w in t.split()), default=0)


def column_widths(rows, width):
    ncols = len(rows[0])
    pad = 200                                        # cell margins (140) and a little safety
    want, least = [], []
    for j in range(ncols):
        need = low = 0
        for ri, r in enumerate(rows):
            a, b = cell_widths(r[j], bold=ri == 0)
            need, low = max(need, a), max(low, b)
        want.append(int(min(need, 3200)) + pad)
        least.append(int(low) + pad)
    if sum(want) <= width:
        scale = width / sum(want)
        widths = [int(w * scale) for w in want]
    else:
        if sum(least) >= width:
            widths = [int(l * width / sum(least)) for l in least]
        else:
            spare = width - sum(least)
            extra = [w - l for w, l in zip(want, least)]
            tot = sum(extra) or 1
            widths = [int(l + spare * e / tot) for l, e in zip(least, extra)]
    widths[-1] += width - sum(widths)
    return widths


def numeric_columns(rows):
    cols = set()
    for j in range(1, len(rows[0])):
        body = [plain(r[j]) for r in rows[1:]]
        digits = sum(1 for t in body if re.search(r"\d", t) and NUMERIC.match(t))
        short = all(len(t) <= 6 for t in body)
        if body and (digits >= 0.6 * len(body) or short):
            cols.add(j)
    return cols


def keep_flags(n, together):
    """Rows that stay on the same page as the row below. Small tables stay whole; long ones keep
    the header with two data rows and the last three rows together."""
    if together or n <= 6:
        return [r < n - 1 for r in range(n)]
    return [r < 2 or r in (n - 3, n - 2) for r in range(n)]


def table_xml(rows, width, together=False):
    widths = column_widths(rows, width)
    keep = keep_flags(len(rows), together)
    center = numeric_columns(rows)
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    out = ['<w:tbl><w:tblPr>'
           f'<w:tblW w:w="{width}" w:type="dxa"/><w:jc w:val="center"/>'
           '<w:tblBorders><w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
           '<w:left w:val="nil"/>'
           '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
           '<w:right w:val="nil"/>'
           '<w:insideH w:val="single" w:sz="2" w:space="0" w:color="BFBFBF"/>'
           '<w:insideV w:val="nil"/></w:tblBorders>'
           '<w:tblLayout w:type="fixed"/>'
           '<w:tblCellMar><w:top w:w="20" w:type="dxa"/><w:left w:w="70" w:type="dxa"/>'
           '<w:bottom w:w="20" w:type="dxa"/><w:right w:w="70" w:type="dxa"/></w:tblCellMar>'
           f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>']
    for ri, row in enumerate(rows):
        head = ri == 0
        out.append('<w:tr><w:trPr><w:cantSplit/>' + ('<w:tblHeader/>' if head else '') + '</w:trPr>')
        for j, cell in enumerate(row):
            tcpr = f'<w:tcW w:w="{widths[j]}" w:type="dxa"/>'
            if head:
                tcpr += ('<w:tcBorders><w:bottom w:val="single" w:sz="6" w:space="0" w:color="000000"/></w:tcBorders>'
                         '<w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/><w:vAlign w:val="center"/>')
            jc = "center" if j in center else "left"
            content = text_runs(cell, base=16, b=head)
            out.append(f'<w:tc><w:tcPr>{tcpr}</w:tcPr>'
                       + para(content, "TableCopy", ('<w:keepNext/>' if keep[ri] else '') + f'<w:jc w:val="{jc}"/>')
                       + '</w:tc>')
        out.append('</w:tr>')
    out.append('</w:tbl>')
    return "".join(out)


# ----------------------------------------------------------------------------------------------- body
def build_body(blocks, refs_new, first_section):
    body, media = [], []
    doc_id = 0
    for b in blocks:
        t = b["t"]
        if t == "h1":
            body.append(para(text_runs(b["text"]), "Heading1"))
        elif t == "h2":
            body.append(para(text_runs(b["text"]), "Heading2"))
        elif t == "p":
            body.append(para(text_runs(b["text"]), "BodyText"))
        elif t == "ul":
            body.append(para(text_runs(b["text"]), "ListBullet"))
        elif t == "ol":
            body.append(para(text_runs(b["text"]), "ListNumber"))
        elif t == "image":
            doc_id += 1
            rid = f"rIdImg{doc_id}"
            media.append((rid, b["path"]))
            body.append(picture_paragraph(rid, doc_id, b["path"], b["alt"], COL_W - 120))
        elif t == "fcap":
            body.append(para(text_runs(f"Fig. {b['n']}. {b['text']}", base=16), "FigureCaption"))
        elif t == "tgroup":
            wide = is_wide(b["rows"])
            head = [para(text_runs(f"TABLE {b['roman']}", base=16), "TableHead"),
                    para(text_runs(b["title"], base=16), "TableHead", '<w:spacing w:before="0" w:after="60"/>')]
            tbl = table_xml(b["rows"], TEXT_W if wide else COL_W, together=not wide)
            notes = [para(text_runs(n, base=16), "TableNote") for n in b["notes"]]
            if wide:
                body.append(section_break_paragraph(2))
                body.extend(head)
                body.append(tbl)
                body.extend(notes)
                body.append(section_break_paragraph(1))
            else:
                body.extend(head)
                body.append(tbl)
                body.extend(notes or [para("", "TableNote", '<w:spacing w:before="0" w:after="0"/>')])
        else:
            raise SystemExit(f"unknown block type {t}")
    body.append(para(text_runs("References"), "ReferenceHead"))
    for n in sorted(refs_new):
        content = f'<w:r><w:t xml:space="preserve">[{n}]</w:t></w:r><w:r><w:tab/></w:r>' + text_runs(refs_new[n], base=16)
        body.append(para(content, "References"))
    return "".join(body), media


# ----------------------------------------------------------------------------------------------- package parts
def styles_xml():
    def pstyle(sid, name, based="Normal", nxt=None, ppr="", rpr_="", q=True):
        return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/>'
                + (f'<w:basedOn w:val="{based}"/>' if based else '')
                + (f'<w:next w:val="{nxt}"/>' if nxt else '')
                + ('<w:qFormat/>' if q else '')
                + (f'<w:pPr>{ppr}</w:pPr>' if ppr else '') + (f'<w:rPr>{rpr_}</w:rPr>' if rpr_ else '') + '</w:style>')
    small = '<w:sz w:val="16"/><w:szCs w:val="16"/>'
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles {NS}><w:docDefaults><w:rPrDefault><w:rPr>'
        '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="Times New Roman" w:cs="Times New Roman"/>'
        '<w:sz w:val="20"/><w:szCs w:val="20"/><w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="ar-SA"/>'
        '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
        '</w:pPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
        '<w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont"><w:name w:val="Default Paragraph Font"/>'
        '<w:uiPriority w:val="1"/><w:semiHidden/><w:unhideWhenUsed/></w:style>'
        '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:uiPriority w:val="99"/>'
        '<w:semiHidden/><w:unhideWhenUsed/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar>'
        '<w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/>'
        '<w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
        '<w:style w:type="numbering" w:default="1" w:styleId="NoList"><w:name w:val="No List"/><w:uiPriority w:val="99"/>'
        '<w:semiHidden/><w:unhideWhenUsed/></w:style>'
        + pstyle("BodyText", "Body Text", ppr='<w:spacing w:after="80"/><w:ind w:firstLine="202"/><w:jc w:val="both"/>')
        + pstyle("Heading1", "heading 1", nxt="BodyText",
                 ppr='<w:keepNext/><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
                     '<w:spacing w:before="200" w:after="80"/><w:jc w:val="center"/><w:outlineLvl w:val="0"/>',
                 rpr_='<w:smallCaps/>')
        + pstyle("Heading2", "heading 2", nxt="BodyText",
                 ppr='<w:keepNext/><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr>'
                     '<w:spacing w:before="120" w:after="60"/><w:jc w:val="left"/><w:outlineLvl w:val="1"/>',
                 rpr_='<w:i/><w:iCs/>')
        + pstyle("ReferenceHead", "Reference Head", nxt="References",
                 ppr='<w:keepNext/><w:spacing w:before="200" w:after="80"/><w:jc w:val="center"/><w:outlineLvl w:val="0"/>',
                 rpr_='<w:smallCaps/>')
        + pstyle("References", "References",
                 ppr='<w:tabs><w:tab w:val="left" w:pos="400"/></w:tabs><w:spacing w:after="40"/>'
                     '<w:ind w:left="400" w:hanging="400"/><w:jc w:val="both"/>',
                 rpr_=small)
        + pstyle("Figure", "Figure", ppr='<w:keepNext/><w:spacing w:before="80" w:after="0"/><w:jc w:val="center"/>')
        + pstyle("FigureCaption", "Figure Caption", ppr='<w:spacing w:before="40" w:after="160"/><w:jc w:val="both"/>', rpr_=small)
        + pstyle("TableHead", "Table Head", nxt="BodyText", ppr='<w:keepNext/><w:spacing w:before="120" w:after="0"/><w:jc w:val="center"/>',
                 rpr_=small)
        + pstyle("TableCopy", "Table Copy", ppr='<w:spacing w:before="0" w:after="0"/>', rpr_=small)
        + pstyle("TableNote", "Table Note", ppr='<w:spacing w:before="60" w:after="120"/><w:jc w:val="both"/>', rpr_=small)
        + pstyle("ListBullet", "List Bullet", ppr='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="2"/></w:numPr>'
                                                  '<w:spacing w:after="40"/><w:ind w:left="288" w:hanging="216"/><w:jc w:val="both"/>')
        + pstyle("ListNumber", "List Number", ppr='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="3"/></w:numPr>'
                                                  '<w:spacing w:after="40"/><w:ind w:left="288" w:hanging="288"/><w:jc w:val="both"/>')
        + pstyle("Footer", "footer", ppr='<w:jc w:val="center"/>', rpr_=small)
        + '</w:styles>')


def numbering_xml():
    def lvl(i, fmt, text, left, hanging, style=None, start=1, suff=None):
        return (f'<w:lvl w:ilvl="{i}"><w:start w:val="{start}"/><w:numFmt w:val="{fmt}"/>'
                + (f'<w:pStyle w:val="{style}"/>' if style else '')
                + (f'<w:suff w:val="{suff}"/>' if suff else '')
                + f'<w:lvlText w:val="{text}"/><w:lvlJc w:val="left"/>'
                  f'<w:pPr><w:ind w:left="{left}" w:hanging="{hanging}"/></w:pPr></w:lvl>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:numbering {NS}>'
        '<w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="multilevel"/>'
        + lvl(0, "upperRoman", "%1.", 0, 0, "Heading1", start=ARGS_FIRST_SECTION, suff="space")
        + lvl(1, "upperLetter", "%2.", 0, 0, "Heading2", suff="space")
        + '</w:abstractNum>'
        '<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="singleLevel"/>'
        + lvl(0, "bullet", "•", 288, 216) + '</w:abstractNum>'
        '<w:abstractNum w:abstractNumId="2"><w:multiLevelType w:val="singleLevel"/>'
        + lvl(0, "decimal", "%1.", 288, 288) + '</w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        '<w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
        '<w:num w:numId="3"><w:abstractNumId w:val="2"/></w:num>'
        '</w:numbering>')


ARGS_FIRST_SECTION = 2


def footer_xml():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:ftr {NS}><w:p><w:pPr><w:pStyle w:val="Footer"/></w:pPr>'
            '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'
            '</w:p></w:ftr>')


def settings_xml():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:settings {NS}><w:zoom w:percent="100"/><w:defaultTabStop w:val="360"/>'
            '<w:characterSpacingControl w:val="doNotCompress"/>'
            '<w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/>'
            '</w:compat></w:settings>')


def package(document_xml, media, out_path, title):
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
        '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
        '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        '</Types>')
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
        '</Relationships>')
    base = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
            f'<Relationship Id="rIdStyles" Type="{base}/styles" Target="styles.xml"/>',
            f'<Relationship Id="rIdNumbering" Type="{base}/numbering" Target="numbering.xml"/>',
            f'<Relationship Id="rIdSettings" Type="{base}/settings" Target="settings.xml"/>',
            f'<Relationship Id="rIdFooter" Type="{base}/footer" Target="footer1.xml"/>']
    for k, (rid, _) in enumerate(media, 1):
        rels.append(f'<Relationship Id="{rid}" Type="{base}/image" Target="media/image{k}.png"/>')
    rels.append('</Relationships>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{escape(title)}</dc:title>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>')
    app = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
           '<Application>scripts/make_docx.py</Application></Properties>')
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("word/document.xml", document_xml)
        z.writestr("word/_rels/document.xml.rels", "".join(rels))
        z.writestr("word/styles.xml", styles_xml())
        z.writestr("word/numbering.xml", numbering_xml())
        z.writestr("word/settings.xml", settings_xml())
        z.writestr("word/footer1.xml", footer_xml())
        z.writestr("docProps/core.xml", core)
        z.writestr("docProps/app.xml", app)
        for k, (_, path) in enumerate(media, 1):
            z.write(path, f"word/media/image{k}.png")


# ----------------------------------------------------------------------------------------------- main
def main():
    global ARGS_FIRST_SECTION
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sections", nargs="+", help="markdown section files, in paper order")
    ap.add_argument("--out", required=True)
    ap.add_argument("--first-section", type=int, default=2, help="number of the first section heading (default 2 = II)")
    ap.add_argument("--title", default="Sections II-IV (draft)")
    ap.add_argument("--blocks", help="debug: keep only blocks START:END (after table grouping)")
    args = ap.parse_args()
    ARGS_FIRST_SECTION = args.first_section

    blocks, old_refs = [], {}
    for path in args.sections:
        b, r = parse_markdown(path)
        for n in r:
            if n in old_refs:
                raise SystemExit(f"reference [{n}] is defined in two files")
        old_refs.update(r)
        blocks.extend(b)
    blocks = group_tables(blocks)
    if args.blocks:
        a, z = (int(x) for x in args.blocks.split(":"))
        blocks = blocks[a:z]

    cites = Citations(old_refs)
    blocks = renumber(blocks, cites)
    refs_new = {new: old_refs[old] for old, new in cites.new_of.items()}
    uncited = sorted(set(old_refs) - set(cites.new_of))
    for old in uncited:                                   # never drop a reference silently
        refs_new[len(refs_new) + 1] = old_refs[old]

    body, media = build_body(blocks, refs_new, args.first_section)
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<w:document {NS}><w:body>{body}{sectpr(2)}</w:body></w:document>')
    package(document, media, args.out, args.title)

    n = {k: sum(1 for b in blocks if b["t"] == k) for k in ("h1", "h2", "p", "ul", "ol", "image", "tgroup")}
    print(f"wrote {args.out}: {n}")
    print("reference numbers (old -> new): " + ", ".join(f"{o}->{c}" for o, c in sorted(cites.new_of.items(), key=lambda x: x[1])))
    print(f"references: {len(refs_new)} listed, {len(cites.new_of)} cited in the text"
          + (f"; NOT CITED, appended at the end: {uncited}" if uncited else ""))
    wide = [b["roman"] for b in blocks if b["t"] == "tgroup" and is_wide(b["rows"])]
    print(f"tables across both columns: {wide}")
    todo = sum(len(re.findall(r"\[TODO[^\]]*\]", b.get("text", ""))) for b in blocks)
    if todo:
        print(f"placeholders left in the text (highlighted yellow): {todo}")


if __name__ == "__main__":
    sys.exit(main())
