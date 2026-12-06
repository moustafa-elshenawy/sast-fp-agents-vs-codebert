"""Fill the @@T_name@@ placeholders of a Section template with the tables written by make_tables.py.

Only the markdown table itself is inserted (header, separator, rows). Titles and notes of the generated file are not,
so the template keeps its own captions and wording. Every table in the filled draft is therefore a verbatim copy.

Usage:
  python3 scripts/fill_tables.py --tables ~/sifting-noise/work/tables_generated.md \
      --template docs/paper/section4_results_template.md --out docs/paper/section4_results_draft1.md
"""
import argparse, re

ap = argparse.ArgumentParser()
ap.add_argument("--tables", required=True)
ap.add_argument("--template", required=True)
ap.add_argument("--out", required=True)
a = ap.parse_args()

tabs, name, block = {}, None, []
for line in open(a.tables).read().splitlines():
    m = re.match(r"^### (T_\w+)", line)
    if m:
        name, block = m.group(1), []
        tabs[name] = block
        continue
    if name and line.startswith("|"):
        tabs[name].append(line)
text = open(a.template).read()
missing = [k for k in re.findall(r"@@(T_\w+)@@", text) if k not in tabs or not tabs[k]]
if missing:
    raise SystemExit(f"no table generated for: {missing}")
out = re.sub(r"@@(T_\w+)@@", lambda m: "\n".join(tabs[m.group(1)]), text)
open(a.out, "w").write(out)
print(f"filled {len(re.findall(r'@@T_', text))} tables -> {a.out}")
