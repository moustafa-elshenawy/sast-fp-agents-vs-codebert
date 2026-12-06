"""Cross-check the numbers in a paper draft against the saved results.

1. Every table row of the draft (lines starting with '|') must appear verbatim in the generated tables file, unless it is
   a table that is typed by hand (the script lists those rows so you can check them yourself).
2. Every "result-like" number in the prose (anything with a decimal point or a percent sign, and integers >= 100)
   must occur in at least one saved output file. Percent and proportion forms are treated as the same number
   (77.7% = 0.777). Numbers that do not occur are listed with their line, for manual review. Small integers
   (counts below 100, table and reference numbers) are not checked.
HTML comments are skipped. A pass is not proof that a sentence is right; it only shows that each number exists somewhere.

Usage:
  python3 scripts/check_draft_numbers.py --draft docs/paper/section4_results_draft1.md \
      --tables ~/sifting-noise/work/tables_generated.md --pool ~/sifting-noise/work/baselines
"""
import argparse, glob, os, re

ap = argparse.ArgumentParser()
ap.add_argument("--draft", required=True)
ap.add_argument("--tables", required=True)
ap.add_argument("--pool", required=True, help="folder with the saved text outputs (every *.txt is read)")
ap.add_argument("--extra", nargs="*", default=[], help="more files to count as sources")
a = ap.parse_args()

NUM = re.compile(r"(?<![\w.])[+\-−]?\d[\d,]*(?:\.\d+)?%?")


def norm(tok):
    t = tok.replace("−", "-").lstrip("+-").replace(",", "").rstrip("%").rstrip(".")
    return t


def variants(tok):
    t = norm(tok)
    out = {t}
    try:
        v = float(t)
    except ValueError:
        return out
    if "." in t:
        d = len(t.split(".")[1])
        out.add(f"{v:.{d}f}")
        if v <= 1.5 and d == 3:                      # a proportion: also as a percent with one decimal
            out.add(f"{v * 100:.1f}")
        if d == 1 and v <= 100:                      # a percent with one decimal: also as a proportion
            out.add(f"{v / 100:.3f}")
        if d == 2 and v <= 100:                      # a share such as 0.47 is also 47 per cent
            out.add(f"{v * 100:.0f}")
    if t.isdigit() and int(t) <= 100:
        out.add(f"{int(t) / 100:.2f}")
    return out


pool_text = open(a.tables).read()
for f in glob.glob(os.path.join(a.pool, "*.txt")) + list(a.extra):
    pool_text += "\n" + open(f, errors="ignore").read()
pool = set()
for m in NUM.finditer(pool_text):
    pool |= variants(m.group(0))

table_lines = {l.strip() for l in open(a.tables).read().splitlines() if l.startswith("|")}
draft = open(a.draft).read()
draft_nc = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), draft, flags=re.S)

bad_rows, bad_nums, n_rows, n_nums = [], [], 0, 0
for i, line in enumerate(draft_nc.splitlines(), 1):
    s = line.strip()
    if s.startswith("|"):
        n_rows += 1
        if s not in table_lines and not re.match(r"^\|[-| ]+\|$", s):
            bad_rows.append((i, s[:110]))
        continue
    if not s or s.startswith("#") or s.startswith("[") and s[1:3].isdigit() or s.startswith("TABLE") or s.startswith("Fig."):
        continue
    for m in NUM.finditer(line):
        tok = m.group(0)
        t = norm(tok)
        n_nums += 1
        important = ("." in t) or tok.endswith("%") or (t.isdigit() and int(t) >= 100 and not (1990 <= int(t) <= 2035))
        if not important:
            continue
        if not (variants(tok) & pool):
            ctx = line[max(0, m.start() - 45): m.end() + 30].replace("\n", " ")
            bad_nums.append((i, tok, ctx))

print(f"table rows checked: {n_rows}; rows not found verbatim in the generated tables: {len(bad_rows)}")
for i, s in bad_rows:
    print(f"  line {i}: {s}")
print(f"numbers seen in prose: {n_nums}; result-like numbers not found in any saved output: {len(bad_nums)}")
for i, tok, ctx in bad_nums:
    print(f"  line {i}: {tok!r}  ...{ctx}...")
