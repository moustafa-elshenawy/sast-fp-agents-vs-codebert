#!/usr/bin/env python3
"""Draw Fig. 1 (pipeline) and Fig. 2 (pooled operating points) for Sections III and IV.

The SVG is written by hand, so no plotting library is needed; a PNG is made with macOS QuickLook when it is available.
Fig. 2 reads every operating point from the text tables that make_tables.py wrote (T_main, T_posthoc, T_routing), and
Fig. 1 reads the case counts from T_cases, so neither figure can drift from the tables.
Style: planned arms have filled markers and solid boxes, post-hoc arms have hollow markers and dashed boxes.

Usage:
  python3 scripts/make_figures.py --tables ~/sifting-noise/work/tables_generated.md --out docs/paper/figures
"""
import argparse
import math
import os
import re
import shutil
import subprocess
import tempfile

FONT = "Helvetica, Arial, sans-serif"
COLOR = {"agent": "#000000", "codebert": "#0072B2", "baseline": "#D55E00", "hybrid": "#009E73", "routing": "#CC79A7"}
SHAPE = {"agent": "star", "codebert": "circle", "baseline": "square", "hybrid": "triangle", "routing": "diamond"}
FAMILY_NAME = {"agent": "Agent (released verdicts)", "codebert": "CodeBERT", "baseline": "Token baselines (LR, GB)",
               "hybrid": "Hybrid: agent + GB", "routing": "Pilot routing (k = 20)"}


# ---------------------------------------------------------------- reading the generated tables
def table_rows(text, name):
    """Rows (list of cells) of the markdown table that follows '### <name>:', without header and separator."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"### {name}:"))
    rows = []
    for line in lines[start + 1:]:
        if line.startswith("|"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
        elif rows:
            break
    return rows[2:]


def pct(cell):
    return float(re.search(r"(\d+(?:\.\d+)?)%", cell).group(1))


def count(cell):
    return int(cell.replace("*", "").replace(",", ""))


def read_points(text):
    """One dict per plotted arm: family, status, label, x = FPs passed (%), y = TPs kept (%)."""
    pts = []

    def add(family, status, label, tp, fp):
        pts.append(dict(family=family, status=status, label=label, x=fp, y=tp))

    for arm, thr, tp, fp, *_ in table_rows(text, "T_main"):
        if arm.startswith("Agent"):
            add("agent", "planned", "agent", pct(tp), pct(fp))
        elif arm.startswith("CodeBERT"):
            add("codebert", "planned", arm.replace("CodeBERT ", "") + " P1", pct(tp), pct(fp))
        elif arm.startswith("Logistic"):
            add("baseline", "planned", "LR P1", pct(tp), pct(fp))
        elif arm.startswith("Gradient"):
            add("baseline", "planned", "GB P1", pct(tp), pct(fp))
    for arm, thr, tp, fp, *_ in table_rows(text, "T_posthoc"):
        if arm.startswith("Agent") or thr == "pooled oracle":
            continue
        rule = thr.replace("nested ", "")
        if arm.startswith("CodeBERT"):
            add("codebert", "post-hoc", arm.replace("CodeBERT ", "") + " " + rule, pct(tp), pct(fp))
        elif arm.startswith("Gradient"):
            add("baseline", "post-hoc", "GB " + rule, pct(tp), pct(fp))
        elif arm.startswith("Hybrid"):
            add("hybrid", "post-hoc", "hybrid " + rule, pct(tp), pct(fp))
    for row in table_rows(text, "T_routing"):
        if row[0].startswith("with all tokens") and row[1] == "20":
            m = re.match(r"([\d.]+) \[[^\]]*\] / ([\d.]+) \[", row[3])
            add("routing", "post-hoc", "pilot routing, k = 20", float(m.group(1)), float(m.group(2)))
    return pts


def read_counts(text):
    for row in table_rows(text, "T_cases"):
        if row[0].replace("*", "") == "Total":
            return count(row[3]), count(row[2]), count(row[4])  # TP, FP, all
    raise ValueError("no Total row in T_cases")


# ---------------------------------------------------------------- drawing helpers
def marker(kind, cx, cy, color, filled, r):
    fill = color if filled else "#ffffff"
    st = f'fill="{fill}" stroke="{color}" stroke-width="0.9"'
    if kind == "circle":
        return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" {st}/>'
    if kind == "square":
        return f'<rect x="{cx - r:.1f}" y="{cy - r:.1f}" width="{2 * r}" height="{2 * r}" {st}/>'
    if kind == "triangle":
        pts = [(cx, cy - r * 1.25), (cx - r * 1.2, cy + r * 0.95), (cx + r * 1.2, cy + r * 0.95)]
    elif kind == "diamond":
        pts = [(cx, cy - r * 1.35), (cx + r * 1.35, cy), (cx, cy + r * 1.35), (cx - r * 1.35, cy)]
    else:  # star
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rad = r * 1.6 if i % 2 == 0 else r * 0.68
            pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    return f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" {st}/>'


def text(x, y, s, size=6.5, anchor="start", weight="normal", color="#222222", rotate=None):
    rot = f' transform="rotate({rotate} {x:.1f} {y:.1f})"' if rotate is not None else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" text-anchor="{anchor}" '
            f'font-weight="{weight}" fill="{color}"{rot}>{s}</text>')


class Panel:
    def __init__(self, x0, y0, w, h, xr, yr):
        self.x0, self.y0, self.w, self.h, self.xr, self.yr = x0, y0, w, h, xr, yr

    def X(self, v):
        return self.x0 + (v - self.xr[0]) / (self.xr[1] - self.xr[0]) * self.w

    def Y(self, v):
        return self.y0 + self.h - (v - self.yr[0]) / (self.yr[1] - self.yr[0]) * self.h


def axes(p, xticks, yticks, xlabel, ylabel):
    out = []
    for t in xticks:
        x = p.X(t)
        out.append(f'<line x1="{x:.1f}" y1="{p.y0}" x2="{x:.1f}" y2="{p.y0 + p.h}" stroke="#e4e4e4" stroke-width="0.5"/>')
        out.append(text(x, p.y0 + p.h + 8.5, f"{t:g}", anchor="middle"))
    for t in yticks:
        y = p.Y(t)
        out.append(f'<line x1="{p.x0}" y1="{y:.1f}" x2="{p.x0 + p.w}" y2="{y:.1f}" stroke="#e4e4e4" stroke-width="0.5"/>')
        out.append(text(p.x0 - 3, y + 2.2, f"{t:g}", anchor="end"))
    out.append(f'<rect x="{p.x0}" y="{p.y0}" width="{p.w}" height="{p.h}" fill="none" stroke="#555" stroke-width="0.7"/>')
    out.append(text(p.x0 + p.w / 2, p.y0 + p.h + 18, xlabel, size=7, anchor="middle"))
    out.append(text(p.x0 - 24, p.y0 + p.h / 2, ylabel, size=7, anchor="middle", rotate=-90))
    return out


def draw_points(p, pts, r, labels, label_size, clip_id):
    out = [f'<g clip-path="url(#{clip_id})">']
    for q in pts:
        out.append(marker(SHAPE[q["family"]], p.X(q["x"]), p.Y(q["y"]), COLOR[q["family"]],
                          q["status"] == "planned", r * (1.15 if q["family"] == "agent" else 1)))
    out.append("</g>")
    for q in pts:
        spec = labels.get(q["label"])
        if spec:
            dx, dy, anchor, shown = spec
            for i, line in enumerate(shown.split("\n")):
                out.append(text(p.X(q["x"]) + dx, p.Y(q["y"]) + dy + i * label_size * 1.15, line, size=label_size,
                                anchor=anchor, color=COLOR[q["family"]] if q["family"] != "agent" else "#000000",
                                weight="bold" if q["family"] == "agent" else "normal"))
    return out


# ---------------------------------------------------------------- Fig. 2
def fig2(pts):
    W, H = 252, 326
    agent = next(q for q in pts if q["family"] == "agent")
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}pt" height="{H}pt" viewBox="0 0 {W} {H}">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>']

    # panel (a): all arms
    a = Panel(34, 14, 210, 145, (0, 70), (30, 100))
    s.append(text(34, 9, "(a) All arms, pooled over the 11 held-out categories", size=7.2, weight="bold"))
    s.append(f'<clipPath id="ca"><rect x="{a.x0}" y="{a.y0}" width="{a.w}" height="{a.h}"/></clipPath>')
    s.append(f'<rect x="{a.X(0)}" y="{a.Y(100)}" width="{a.X(agent["x"]) - a.X(0):.1f}" '
             f'height="{a.Y(agent["y"]) - a.Y(100):.1f}" fill="#e3f3ea"/>')
    s += axes(a, range(0, 71, 10), range(30, 101, 10), "FPs passed (%), lower is better", "TPs kept (%), higher is better")
    s.append(f'<line x1="{a.X(agent["x"]):.1f}" y1="{a.y0}" x2="{a.X(agent["x"]):.1f}" y2="{a.y0 + a.h}" '
             f'stroke="#666" stroke-width="0.6" stroke-dasharray="3 2"/>')
    s.append(f'<line x1="{a.x0}" y1="{a.Y(agent["y"]):.1f}" x2="{a.x0 + a.w}" y2="{a.Y(agent["y"]):.1f}" '
             f'stroke="#666" stroke-width="0.6" stroke-dasharray="3 2"/>')
    s.append(f'<rect x="{a.X(0):.1f}" y="{a.Y(96):.1f}" width="{a.X(12) - a.X(0):.1f}" height="{a.Y(68) - a.Y(96):.1f}" '
             f'fill="none" stroke="#333" stroke-width="0.7" stroke-dasharray="2 1.5"/>')
    labels_a = {
        "alert + code P1": (5, 2.3, "start", "alert + code"), "alert only P1": (0, 9, "middle", "alert only"),
        "code only P1": (5, 2.3, "start", "code only"), "alert + code P2": (5, 2.3, "start", "alert + code"),
        "code only P2": (0, -5, "middle", "code only"), "alert only P2": (0, 9, "middle", "alert only"),
        "LR P1": (-5, 2.3, "end", "LR"), "GB P1": (0, -5, "middle", "GB"),
    }
    s += draw_points(a, pts, 2.4, labels_a, 6, "ca")
    # legend, lower right of panel (a), below the CodeBERT code-only P1 point
    lx = a.X(33)
    ly = a.y0 + a.h - 38.5
    s.append(f'<rect x="{lx - 4:.1f}" y="{ly - 7:.1f}" width="{a.x0 + a.w - lx + 2:.1f}" height="45" fill="#ffffff" '
             f'stroke="#bbbbbb" stroke-width="0.5"/>')
    for i, fam in enumerate(["agent", "codebert", "baseline", "hybrid", "routing"]):
        y = ly + i * 7
        s.append(marker(SHAPE[fam], lx + 3, y - 2, COLOR[fam], True, 2.1))
        s.append(text(lx + 10, y, FAMILY_NAME[fam], size=6))
    y = ly + 5 * 7
    s.append(marker("circle", lx + 3, y - 2, "#666666", True, 2.1))
    s.append(text(lx + 8.5, y, "planned", size=6))
    s.append(marker("circle", lx + 40, y - 2, "#666666", False, 2.1))
    s.append(text(lx + 45.5, y, "post-hoc", size=6))

    # panel (b): zoom
    b = Panel(34, 195, 210, 105, (0, 12), (68, 96))
    s.append(text(34, 189, "(b) Enlarged: the dashed box in (a)", size=7.2, weight="bold"))
    s.append(f'<clipPath id="cb"><rect x="{b.x0}" y="{b.y0}" width="{b.w}" height="{b.h}"/></clipPath>')
    s.append(f'<rect x="{b.X(0)}" y="{b.Y(96)}" width="{b.X(agent["x"]) - b.X(0):.1f}" '
             f'height="{b.Y(agent["y"]) - b.Y(96):.1f}" fill="#e3f3ea"/>')
    s += axes(b, range(0, 13, 2), range(68, 97, 4), "FPs passed (%), lower is better", "TPs kept (%), higher is better")
    s.append(f'<line x1="{b.X(agent["x"]):.1f}" y1="{b.y0}" x2="{b.X(agent["x"]):.1f}" y2="{b.y0 + b.h}" '
             f'stroke="#666" stroke-width="0.6" stroke-dasharray="3 2"/>')
    s.append(f'<line x1="{b.x0}" y1="{b.Y(agent["y"]):.1f}" x2="{b.x0 + b.w}" y2="{b.Y(agent["y"]):.1f}" '
             f'stroke="#666" stroke-width="0.6" stroke-dasharray="3 2"/>')
    labels_b = {
        "agent": (-6, -5, "end", "agent"),
        "GB T77": (6, 2.3, "start", "GB, T77"), "GB TAG": (6, 2.3, "start", "GB, TAG"),
        "hybrid T77": (0, 11, "middle", "hybrid, T77"), "hybrid TAG": (0, 11, "middle", "hybrid, TAG"),
        "pilot routing, k = 20": (-7, -0.5, "end", "pilot routing,\nk = 20"),
    }
    s += draw_points(b, pts, 3.2, labels_b, 6.5, "cb")
    s.append("</svg>")
    return "\n".join(s), W, H


# ---------------------------------------------------------------- Fig. 1
def fig1(n_tp, n_fp, n_all):
    W = 252
    bx, bw, bh, gap, top = 6, 220, 35, 9, 6
    boxes = [
        ("Released artifact of the base study",
         [f"{n_all:,} cases ({n_tp:,} TP, {n_fp:,} FP), findings of four SAST", "tools, labels and agent verdicts (agent not re-run)"],
         "#ececec", False),
        ("Case table with masking",
         ["one row per OWASP test file; test name, servlet path and", "category folders masked; alert text, code, 70-line window"],
         "#e8f1fa", False),
        ("Arms (planned)",
         ["CodeBERT x3: alert 120 + code 370 tokens, or 500 for one input", "logistic regression, gradient boosting: word tokens"],
         "#e8f1fa", False),
        ("Leave-one-category-out, 11 folds",
         ["train on 10 categories, score the held-out one;", "thresholds: P1 planned, P2 and nested T77/TAG post-hoc"],
         "#e8f1fa", False),
        ("Comparison with the released agent verdicts",
         ["TPs kept and FPs passed at matched TP retention,", "AUC, paired bootstrap, per-category view"],
         "#e8f1fa", False),
        ("Post-hoc extensions",
         ["hybrid (agent + gradient boosting), pilot routing,", "marker stress test, failure audit"],
         "#ffffff", True),
    ]
    H = top + len(boxes) * bh + (len(boxes) - 1) * gap + 22
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}pt" height="{H}pt" viewBox="0 0 {W} {H}">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
         '<defs><marker id="ah" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">'
         '<path d="M0,0 L6,3 L0,6 z" fill="#333"/></marker></defs>']
    ys = []
    for i, (title, lines, fill, dashed) in enumerate(boxes):
        y = top + i * (bh + gap)
        ys.append(y)
        dash = ' stroke-dasharray="3 2"' if dashed else ""
        s.append(f'<rect x="{bx}" y="{y}" width="{bw}" height="{bh}" rx="3" fill="{fill}" stroke="#333" stroke-width="0.8"{dash}/>')
        s.append(text(bx + 6, y + 10.5, title, size=7.2, weight="bold", color="#000000"))
        for j, line in enumerate(lines):
            s.append(text(bx + 6, y + 20 + j * 8.2, line, size=6.4))
        if i:
            cx = bx + bw / 2
            s.append(f'<line x1="{cx}" y1="{y - gap}" x2="{cx}" y2="{y - 0.5}" stroke="#333" stroke-width="0.8" marker-end="url(#ah)"/>')
    # agent bypass: artifact -> comparison
    y1, y5 = ys[0] + bh / 2, ys[4] + bh / 2
    xr = bx + bw
    s.append(f'<polyline points="{xr},{y1} {xr + 14},{y1} {xr + 14},{y5} {xr + 0.5},{y5}" fill="none" stroke="#333" '
             f'stroke-width="0.8" marker-end="url(#ah)"/>')
    s.append(text(xr + 10.5, (y1 + y5) / 2, "agent verdicts", size=6, anchor="middle", color="#333333", rotate=-90))
    # key
    ky = H - 8
    s.append(f'<rect x="{bx}" y="{ky - 6}" width="12" height="7" rx="1.5" fill="#e8f1fa" stroke="#333" stroke-width="0.7"/>')
    s.append(text(bx + 16, ky, "planned", size=6.4))
    s.append(f'<rect x="{bx + 52}" y="{ky - 6}" width="12" height="7" rx="1.5" fill="#fff" stroke="#333" stroke-width="0.7" stroke-dasharray="2 1.5"/>')
    s.append(text(bx + 68, ky, "post-hoc (designed after seeing results)", size=6.4))
    s.append("</svg>")
    return "\n".join(s), W, H


def to_png(svg_path, png_path, w, h, scale):
    """PNG of an SVG that is w x h units, at `scale` pixels per unit (macOS QuickLook plus sips; nothing to install).

    QuickLook only makes square thumbnails and cuts off the bottom of a tall SVG, so the figure is first centred on a
    square canvas of side max(w, h); sips then crops the PNG back to w x h, and its default crop is the centred one.
    """
    ql, sips = shutil.which("qlmanage"), shutil.which("sips")
    if not (ql and sips):
        print("qlmanage or sips not found: PNG skipped for", os.path.basename(svg_path))
        return False
    side = max(w, h)
    svg = open(svg_path, encoding="utf-8").read()
    head = re.search(r"<svg [^>]*>", svg).group(0)
    inner = svg[svg.index(head) + len(head):svg.rindex("</svg>")]
    square = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{side}pt" height="{side}pt" viewBox="0 0 {side} {side}">'
              f'<rect width="{side}" height="{side}" fill="#ffffff"/>'
              f'<g transform="translate({(side - w) / 2:.2f} {(side - h) / 2:.2f})">{inner}</g></svg>')
    with tempfile.TemporaryDirectory() as d:
        sq = os.path.join(d, "square.svg")
        open(sq, "w", encoding="utf-8").write(square)
        subprocess.run([ql, "-t", "-s", str(round(side * scale)), "-o", d, sq], check=True, capture_output=True)
        subprocess.run([sips, "-c", str(round(h * scale)), str(round(w * scale)),
                        os.path.join(d, "square.svg.png"), "--out", png_path], check=True, capture_output=True)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tables", required=True, help="work/tables_generated.md written by make_tables.py")
    ap.add_argument("--out", required=True, help="folder for the figures")
    ap.add_argument("--png-scale", type=float, default=8.5,
                    help="PNG pixels per SVG unit (the figures are 252 units = 3.5 in wide, so 8.5 gives about 600 dpi)")
    a = ap.parse_args()
    text_in = open(os.path.expanduser(a.tables), encoding="utf-8").read()
    os.makedirs(a.out, exist_ok=True)

    n_tp, n_fp, n_all = read_counts(text_in)
    pts = read_points(text_in)
    for name, (svg, w, h) in (("fig1_pipeline", fig1(n_tp, n_fp, n_all)), ("fig2_operating_points", fig2(pts))):
        path = os.path.join(a.out, name + ".svg")
        open(path, "w", encoding="utf-8").write(svg)
        ok = to_png(path, os.path.join(a.out, name + ".png"), w, h, a.png_scale)
        print(f"wrote {path}" + (" and .png" if ok else ""))
    print(f"Fig. 2 plots {len(pts)} points:")
    for q in pts:
        print(f"  {q['family']:9s} {q['status']:9s} {q['label']:24s} TPs kept {q['y']:5.1f}%  FPs passed {q['x']:5.1f}%")


if __name__ == "__main__":
    main()
