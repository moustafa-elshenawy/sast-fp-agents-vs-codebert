#!/usr/bin/env python3
"""Independent check of the Word file against the markdown sources.
usage: python3 scripts/check_docx.py docs/paper/sections_II-IV.docx docs/paper/section2_related_work_v3.md \
           docs/paper/section3_design_draft2.md docs/paper/section4_results_draft1.md
Text is read back with macOS textutil (a different parser from the builder).
1. Word sequence: every word of the markdown body (comments, image lines, reference lists removed; tables kept)
   appears in the same order in the Word text, apart from citation numbers.
2. Citations: each group in the Word text equals the markdown group mapped through the reference lists
   (the mapping is found by matching the reference TEXT, not by trusting the builder), and the first-citation
   order in the Word text is 1, 2, 3, ...
3. Reference list: every markdown reference appears once, with the same text.
"""
import difflib
import re
import subprocess
import sys

docx = sys.argv[1]
mds = sys.argv[2:]


def norm_chars(s):
    return (s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'").replace("−", "-")
             .replace(" ", " "))


SUPMAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")


def words(s):
    s = norm_chars(s).translate(SUPMAP)
    return re.findall(r"[A-Za-z0-9]+", s.lower())


def strip_md(s):
    return re.sub(r"[`*]", "", s)


# ---- markdown side
md_body, md_refs = [], {}
for path in mds:
    raw = open(path, encoding="utf-8").read()
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    in_refs = False
    for line in raw.split("\n"):
        s = line.strip()
        if not s:
            continue
        if s.startswith("## "):
            in_refs = s[3:].lower().startswith("references")
            if not in_refs:
                md_body.append(s[3:])
            continue
        if in_refs:
            m = re.match(r"\[(\d+)\] (.*)", s)
            md_refs[int(m.group(1))] = m.group(2)
            continue
        if s.startswith("!["):
            continue
        if re.fullmatch(r"\|[\s:|-]+\|", s):
            continue
        if s.startswith("### "):
            s = s[4:]
        elif s.startswith("|"):
            s = " ".join(c.strip() for c in s.strip("|").split("|"))
        s = re.sub(r"^([-*]|\d+\.) ", "", s) if not s.startswith("**") and not re.match(r"\*[^*]", s) else s
        md_body.append(s)

# ---- Word side
txt = subprocess.run(["textutil", "-convert", "txt", "-stdout", docx], capture_output=True, text=True, check=True).stdout
i = txt.rfind("\nReferences\n")
body_txt, ref_txt = (txt[:i], txt[i + len("\nReferences\n"):]) if i >= 0 else (txt, "")
if i < 0:
    print("!! no 'References' heading found in the Word text")

CIT = re.compile(r"\[(\d+)\](?:(?:, | and |–)\[(\d+)\])*")


def groups(text):
    out = []
    for m in CIT.finditer(text):
        g = m.group(0)
        nums = [int(x) for x in re.findall(r"\[(\d+)\]", g)]
        if "–" in g:
            exp = []
            for k, n in enumerate(nums):
                pass
            # a range is written [a]–[b] (only the two ends are in the text)
            parts = re.split(r"(–)", g)
            nums = []
            k = 0
            toks = re.findall(r"\[(\d+)\]|(–)", g)
            prev = None
            seq = []
            for num, dash in toks:
                if dash:
                    seq.append("-")
                else:
                    seq.append(int(num))
            res = []
            for k, x in enumerate(seq):
                if x == "-":
                    continue
                if k > 0 and seq[k - 1] == "-":
                    res.extend(range(res[-1] + 1, x + 1))
                else:
                    res.append(x)
            nums = res
        out.append(nums)
    return out


md_text = "\n".join(md_body)
md_groups = groups(md_text)
wd_groups = groups(body_txt)

# 1. word sequence (citations removed on both sides)
a = words(CIT.sub(" ", strip_md(md_text)))
b = words(CIT.sub(" ", body_txt))
sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
bad = [op for op in sm.get_opcodes() if op[0] != "equal"]
print(f"word sequence: markdown {len(a)} words, Word {len(b)} words, differences: {len(bad)}")
for tag, i1, i2, j1, j2 in bad[:12]:
    print("   ", tag, "md:", a[i1:i2][:12], "| word:", b[j1:j2][:12])

# 3. reference list text -> mapping by text
wd_refs = {}
for line in ref_txt.split("\n"):
    m = re.match(r"\[(\d+)\]\s+(.*)", line)
    if m:
        wd_refs[int(m.group(1))] = m.group(2)
key = lambda s: " ".join(words(strip_md(s)))
wd_by_text = {key(t): n for n, t in wd_refs.items()}
mapping, missing = {}, []
for old, t in md_refs.items():
    new = wd_by_text.get(key(t))
    if new is None:
        missing.append(old)
    else:
        mapping[old] = new
print(f"references: markdown {len(md_refs)}, Word {len(wd_refs)}; matched by text {len(mapping)}; missing {missing}; "
      f"Word numbers {sorted(wd_refs) == list(range(1, len(wd_refs) + 1)) and '1..N without gaps' or 'GAPS'}")

# 2. citation groups
print(f"citation groups: markdown {len(md_groups)}, Word {len(wd_groups)}")
wrong = 0
for k, (g_md, g_wd) in enumerate(zip(md_groups, wd_groups)):
    exp = sorted({mapping.get(o, -1) for o in g_md})
    if exp != sorted(set(g_wd)):
        wrong += 1
        if wrong <= 8:
            print(f"   group {k}: markdown {g_md} -> expected {exp}, Word has {g_wd}")
print("groups that do not match:", wrong)
seen, order = set(), []
for g in wd_groups:
    for n in g:
        if n not in seen:
            seen.add(n)
            order.append(n)
print("first-citation order in Word text:", order == list(range(1, len(order) + 1)) and "1, 2, 3, ... in order" or order, f"({len(order)} distinct)")
