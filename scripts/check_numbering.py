#!/usr/bin/env python3
"""Check table and figure numbering across the paper's section files, read in the order given.

IEEE numbers tables and figures in the order of their first citation in the text. This script reports:
  - tables or figures whose first citation is out of order (the sequence must be 1, 2, 3, ...),
  - captions that appear out of order in the document,
  - captions that are never cited, and citations that have no caption.
Captions are lines that start with "TABLE <roman>." or "Fig. <n>."; text inside <!-- ... --> and image lines are ignored.

Usage:
  python3 scripts/check_numbering.py docs/paper/section2_related_work_v3.md docs/paper/section3_design_draft2.md \
      docs/paper/section4_results_draft1.md
"""
import re
import sys

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12}
NUM = r"(?:VIII|VII|VI|V|IV|IX|XII|XI|X|III|II|I)"


def lines_of(path):
    text = open(path, encoding="utf-8").read()
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return text.splitlines()


def main(paths):
    cites, caps, fcites, fcaps = [], [], [], []
    pos = 0
    for path in paths:
        for i, line in enumerate(lines_of(path), 1):
            pos += 1
            where = f"{path.split('/')[-1]}:{i}"
            if line.startswith("!["):
                continue
            m = re.match(rf"TABLE ({NUM})\.", line)
            if m:
                caps.append((ROMAN[m.group(1)], where, pos))
                continue
            m = re.match(r"Fig\. (\d+)\.", line)
            if m:
                fcaps.append((int(m.group(1)), where, pos))
                continue
            for m in re.finditer(rf"\bTables? ({NUM})\b((?:(?:, | and | to ){NUM}\b)*)", line):
                for r in [m.group(1)] + re.findall(rf"\b({NUM})\b", m.group(2)):
                    cites.append((ROMAN[r], where, pos))
            for m in re.finditer(r"\bFigs?\. (\d+)\b", line):
                fcites.append((int(m.group(1)), where, pos))

    problems = 0
    for kind, cs, cp in (("Table", cites, caps), ("Fig.", fcites, fcaps)):
        first = {}
        for n, where, p in cs:
            first.setdefault(n, (where, p))
        order = sorted(first, key=lambda n: first[n][1])
        expected = list(range(1, len(order) + 1))
        if order != expected:
            problems += 1
            print(f"{kind}: first citations come in the order {order}, expected {expected}")
            for n in order:
                print(f"    {kind} {n} first cited at {first[n][0]}")
        cap_order = [n for n, _, _ in cp]
        if cap_order != sorted(cap_order):
            problems += 1
            print(f"{kind}: captions appear in the order {cap_order}")
        for n, where, _ in cp:
            if n not in first:
                problems += 1
                print(f"{kind} {n} has a caption ({where}) but is never cited")
        for n in first:
            if n not in cap_order:
                problems += 1
                print(f"{kind} {n} is cited ({first[n][0]}) but has no caption in these files")
        print(f"{kind}: {len(cap_order)} captions {cap_order}; first citations in order {order}")
    print("numbering OK" if not problems else f"{problems} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
