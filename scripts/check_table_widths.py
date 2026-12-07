#!/usr/bin/env python3
"""Independent check of table column widths in the Word file, using the real font files.

For every table cell: width of its longest unbreakable word (real glyph advances from the
Times New Roman / Courier New files) + the cell margins, compared with the column width.
If the word is wider than the cell, Word has to break it in the middle ("Agen t*").
Reads only word/document.xml; does not trust the builder's own width estimate.
usage: python3 -I scripts/check_table_widths.py docs/paper/sections_II-IV.docx [--fonts word|system]
"""
import re
import struct
import sys
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SYS = "/System/Library/Fonts/Supplemental/"
WORD = "/Applications/Microsoft Word.app/Contents/Resources/DFonts/"
CELL_MARGIN = 140                   # tblCellMar left 70 + right 70 (twips)


class Font:
    def __init__(self, path):
        d = open(path, "rb").read()
        if d[:4] == b"ttcf":
            off = struct.unpack(">I", d[12:16])[0]
        else:
            off = 0
        n = struct.unpack(">H", d[off + 4:off + 6])[0]
        tabs = {}
        for i in range(n):
            tag, _, o, l = struct.unpack(">4sIII", d[off + 12 + 16 * i:off + 28 + 16 * i])
            tabs[tag.decode()] = (o, l)
        self.upem = struct.unpack(">H", d[tabs["head"][0] + 18:tabs["head"][0] + 20])[0]
        nh = struct.unpack(">H", d[tabs["hhea"][0] + 34:tabs["hhea"][0] + 36])[0]
        ho = tabs["hmtx"][0]
        self.adv = [struct.unpack(">H", d[ho + 4 * i:ho + 4 * i + 2])[0] for i in range(nh)]
        # cmap: Unicode BMP, format 4
        co = tabs["cmap"][0]
        nt = struct.unpack(">H", d[co + 2:co + 4])[0]
        sub = None
        for i in range(nt):
            pid, eid, so = struct.unpack(">HHI", d[co + 4 + 8 * i:co + 12 + 8 * i])
            if (pid, eid) in ((3, 1), (0, 3), (0, 4)):
                if struct.unpack(">H", d[co + so:co + so + 2])[0] == 4:
                    sub = co + so
        assert sub, "no format 4 cmap in " + path
        segx2 = struct.unpack(">H", d[sub + 6:sub + 8])[0]
        seg = segx2 // 2
        ends = struct.unpack(f">{seg}H", d[sub + 14:sub + 14 + segx2])
        starts = struct.unpack(f">{seg}H", d[sub + 16 + segx2:sub + 16 + 2 * segx2])
        deltas = struct.unpack(f">{seg}h", d[sub + 16 + 2 * segx2:sub + 16 + 3 * segx2])
        ro_pos = sub + 16 + 3 * segx2
        ranges = struct.unpack(f">{seg}H", d[ro_pos:ro_pos + segx2])
        self.cmap = {}
        for k in range(seg):
            for c in range(starts[k], ends[k] + 1):
                if c == 0xFFFF:
                    continue
                if ranges[k] == 0:
                    g = (c + deltas[k]) & 0xFFFF
                else:
                    p = ro_pos + 2 * k + ranges[k] + 2 * (c - starts[k])
                    g = struct.unpack(">H", d[p:p + 2])[0]
                    if g:
                        g = (g + deltas[k]) & 0xFFFF
                self.cmap[c] = g

    def width(self, ch, size_pt):
        g = self.cmap.get(ord(ch), 0)
        a = self.adv[min(g, len(self.adv) - 1)]
        return a / self.upem * size_pt * 20          # twips


def load_fonts(base):
    names = {("tnr", False): "Times New Roman.ttf", ("tnr", True): "Times New Roman Bold.ttf",
             ("cour", False): "Courier New.ttf", ("cour", True): "Courier New Bold.ttf"}
    if base == WORD:                                 # Word's own Times New Roman; Courier from the system
        return {("tnr", False): Font(WORD + "times.ttf"), ("tnr", True): Font(WORD + "timesbd.ttf"),
                ("cour", False): Font(SYS + "Courier New.ttf"), ("cour", True): Font(SYS + "Courier New Bold.ttf")}
    return {k: Font(base + v) for k, v in names.items()}


def cell_chars(tc):
    """[(char, bold, mono, size_pt)] for the text of a cell."""
    out = []
    for r in tc.iter(W + "r"):
        rp = r.find(W + "rPr")
        bold = mono = False
        size = 8.0
        if rp is not None:
            b = rp.find(W + "b")
            bold = b is not None and b.get(W + "val") not in ("0", "false")
            f = rp.find(W + "rFonts")
            mono = f is not None and "Courier" in (f.get(W + "ascii") or "")
            sz = rp.find(W + "sz")
            if sz is not None:
                size = int(sz.get(W + "val")) / 2
        for t in r.iter(W + "t"):
            for ch in (t.text or ""):
                out.append((ch, bold, mono, size))
    return out


def words_of(chars):
    cur, words = [], []
    for c in chars:
        if c[0] in "  \t":
            if cur:
                words.append(cur)
            cur = []
        else:
            cur.append(c)
    if cur:
        words.append(cur)
    return words


def main():
    path = sys.argv[1]
    base = WORD if "--fonts" in sys.argv and sys.argv[sys.argv.index("--fonts") + 1] == "word" else SYS
    fonts = load_fonts(base)
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    tables = list(root.iter(W + "tbl"))
    problems = tight = 0
    print(f"fonts from {base}")
    for ti, tbl in enumerate(tables, 1):
        grid = [int(g.get(W + "w")) for g in tbl.find(W + "tblGrid")]
        rows = tbl.findall(W + "tr")
        worst = None
        for ri, tr in enumerate(rows):
            for ci, tc in enumerate(tr.findall(W + "tc")):
                chars = cell_chars(tc)
                for wd in words_of(chars):
                    wpx = sum(fonts[("cour" if m else "tnr", b)].width(ch, s) for ch, b, m, s in wd)
                    slack = grid[ci] - CELL_MARGIN - wpx
                    word = "".join(c[0] for c in wd)
                    if worst is None or slack < worst[0]:
                        worst = (slack, ri, ci, word, wpx)
                    if slack < 0:
                        problems += 1
                        print(f"  !! table {ti} row {ri} col {ci}: '{word}' needs {wpx:.0f} twips, cell has {grid[ci] - CELL_MARGIN}")
                    elif slack < 40:
                        tight += 1
        head = " | ".join("".join(c[0] for c in cell_chars(tc)) for tc in rows[0].findall(W + "tc"))
        s, ri, ci, word, wpx = worst
        print(f"table {ti:2d}: {len(rows):2d} rows x {len(grid)} cols, width {sum(grid)}; tightest word '{word}' "
              f"(row {ri}, col {ci}) has {s:.0f} twips to spare  [{head[:70]}]")
    print(f"\ncells with a word wider than the cell: {problems}; words with under 40 twips (2 pt) to spare: {tight}")


main()
