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
With --auto-labels (the file was built with --template, so Word numbers "TABLE I.", "Fig. 1." and "[1]" itself,
and textutil does not print those automatic numbers) the labels are taken out of the markdown side, the
references are numbered by their position, and step 4 checks word/document.xml directly:
4. The k-th table caption paragraph is the markdown's k-th table (so Word's automatic "TABLE <k>." equals the
   markdown label), the same for figures; the k-th reference paragraph is reference k; heading counts and the
   start number of the heading list are as expected.
"""
import difflib
import re
import subprocess
import sys

AUTO = "--auto-labels" in sys.argv
_args = [a for a in sys.argv[1:] if a != "--auto-labels"]
docx = _args[0]
mds = _args[1:]
ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV"]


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
md_tables, md_figs, md_h1, md_h2 = [], [], [], []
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
                md_h1.append(s[3:])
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
            md_h2.append(s)
        elif s.startswith("|"):
            s = " ".join(c.strip() for c in s.strip("|").split("|"))
        s = re.sub(r"^([-*]|\d+\.) ", "", s) if not s.startswith("**") and not re.match(r"\*[^*]", s) else s
        m = re.match(r"TABLE ([IVX]+)\.\s+(.*)", s)
        if m:
            md_tables.append((m.group(1), m.group(2)))
        m = re.match(r"Fig\. (\d+)\.\s+(.*)", s)
        if m:
            md_figs.append((int(m.group(1)), m.group(2)))
        if AUTO:
            s = re.sub(r"^(TABLE [IVX]+\.|Fig\. \d+\.)\s+", "", s)
        md_body.append(s)

# ---- Word side
txt = subprocess.run(["textutil", "-convert", "txt", "-stdout", docx], capture_output=True, text=True, check=True).stdout
i = txt.rfind("\nReferences\n")
body_txt, ref_txt = (txt[:i], txt[i + len("\nReferences\n"):]) if i >= 0 else (txt, "")
if i < 0:
    print("!! no 'References' heading found in the Word text")
if AUTO:                                      # title paragraph and author block are not in the markdown
    _lines = body_txt.split("\n")
    print("front matter (not in the markdown):", " | ".join(x[:70] for x in _lines[:2]))
    body_txt = "\n".join(_lines[2:])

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
if AUTO and not wd_refs:                      # automatic "[n]": the k-th non-empty line is reference k
    wd_refs = {k + 1: line.strip() for k, line in enumerate(l for l in ref_txt.split("\n") if l.strip())}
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

# 4. automatic numbering (only with --auto-labels): read word/document.xml directly
if AUTO:
    import zipfile
    import xml.etree.ElementTree as ET
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    zf = zipfile.ZipFile(docx)
    root = ET.fromstring(zf.read("word/document.xml"))

    def styled(style):
        out = []
        for p in root.iter(W + "p"):
            ps = p.find(W + "pPr/" + W + "pStyle")
            if ps is not None and ps.get(W + "val") == style:
                out.append("".join(t.text or "" for t in p.iter(W + "t")))
        return out

    def same_words(a, b):
        return words(CIT.sub(" ", strip_md(a))) == words(CIT.sub(" ", strip_md(b)))

    wd_tab, wd_fig, wd_ref = styled("tablehead"), styled("figurecaption"), styled("references")
    ok_tab = (len(wd_tab) == len(md_tables) and [ROMAN[k + 1] for k in range(len(wd_tab))] == [r for r, _ in md_tables]
              and all(same_words(a, t) for a, (_, t) in zip(wd_tab, md_tables)))
    ok_fig = (len(wd_fig) == len(md_figs) and list(range(1, len(wd_fig) + 1)) == [n for n, _ in md_figs]
              and all(same_words(a, t) for a, (_, t) in zip(wd_fig, md_figs)))
    ok_ref = len(wd_ref) == len(md_refs) and sorted(wd_refs) == list(range(1, len(wd_ref) + 1))
    h1, h2 = styled("Heading1"), styled("Heading2")
    ok_h = (len(h1) == len(md_h1) and len(h2) == len(md_h2) and all(same_words(a, b) for a, b in zip(h1, md_h1))
            and all(same_words(a, b) for a, b in zip(h2, md_h2)))
    # first number of the heading list: the template's own list definition plus the start override
    sty = zf.read("word/styles.xml").decode("utf-8")
    num = zf.read("word/numbering.xml").decode("utf-8")
    h1_num = re.search(r'w:styleId="Heading1".*?<w:numId w:val="(\d+)"', sty, re.S).group(1)
    ov = re.search(rf'<w:num w:numId="{h1_num}"[^>]*>.*?<w:startOverride w:val="(\d+)"', num, re.S)
    first = int(ov.group(1)) if ov else 1
    heads = [ROMAN[first + k] for k in range(len(h1))]
    print(f"automatic labels: tables {'I..' + ROMAN[len(wd_tab)] if ok_tab else 'MISMATCH'} (k-th caption = markdown k-th table), "
          f"figures {'1..' + str(len(wd_fig)) if ok_fig else 'MISMATCH'}, references {'1..' + str(len(wd_ref)) if ok_ref else 'MISMATCH'}, "
          f"headings {len(h1)} + {len(h2)} {'in order' if ok_h else 'MISMATCH'}; Word will number the main headings {', '.join(heads)}")
    if not (ok_tab and ok_fig and ok_ref and ok_h):
        sys.exit(1)
