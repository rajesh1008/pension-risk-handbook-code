#!/usr/bin/env python3
"""Reproducible narrative word counter for the manuscript.

Counts substantive main-body narrative prose only, in chapter files manuscript/chNN_*.md.
Two independent methods are implemented:

  A. structural: a line-oriented state machine that walks the file once.
  B. spot-check: whole-text regular-expression removal followed by blank-line block tokenising.

Excluded from both: YAML frontmatter; fenced code (backtick or tilde fences, including math);
HTML comments; <!-- exclude:start --> ... <!-- exclude:end --> regions; Markdown tables; headings
(unless --include-headings); figure/table captions (paragraphs starting 'Caption:', '**Figure',
'**Table', '*Figure', '*Table'); image lines; navigation lines ('Next:', 'Previous:', 'Back to',
lines starting with an arrow); inline code spans; raw URLs; link targets (link text is kept);
and repeated paragraphs of 12+ words (counted once). Front and back matter live outside chNN files
and are therefore never counted.

A word is a whitespace-delimited token that contains at least one letter or digit.

Usage:
  python3 tools/word_count.py                 # table
  python3 tools/word_count.py --json          # machine-readable
  python3 tools/word_count.py --update-manifest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANUSCRIPT = ROOT / "manuscript"
MANIFEST = ROOT / "manifest.json"
TARGET = 750_000
PART_BUDGETS = {1: 100_000, 2: 120_000, 3: 145_000, 4: 145_000, 5: 125_000, 6: 115_000}
CHAPTER_FILE = re.compile(r"^ch(\d{2})_.*\.md$")
CAPTION = re.compile(r"^\s*(Caption:|\*\*Figure|\*\*Table|\*Figure|\*Table)")
NAV = re.compile(r"^\s*(Next:|Previous:|Back to|←|→|\[Back to)")
HEADING_ID = re.compile(r"\{#([A-Za-z0-9_.:-]+)\}\s*$")
MIN_DUP_WORDS = 12


def part_of(ch: int) -> int:
    return (ch - 1) // 5 + 1


# ------------------------------------------------------------------ shared helpers
def _clean_inline_a(line: str) -> str:
    out, i, n = [], 0, len(line)
    while i < n:  # manual scan: drop inline code, keep link text, drop link targets
        c = line[i]
        if c == "\x60":
            j = line.find("\x60", i + 1)
            if j == -1:
                out.append(line[i:]); break
            i = j + 1; out.append(" "); continue
        if c == "]" and i + 1 < n and line[i + 1] == "(":
            j = line.find(")", i + 2)
            if j != -1:
                i = j + 1; continue
        out.append(c); i += 1
    s = "".join(out)
    return " ".join(t for t in s.split() if not t.lower().startswith(("http://", "https://", "(http", "<http", "www.")))


def _words_a(s: str) -> list[str]:
    return [t for t in s.split() if any(ch.isalnum() for ch in t)]


# ------------------------------------------------------------------ method A
def method_a(text: str, include_headings: bool = False, seen: set | None = None):
    seen = set() if seen is None else seen
    lines = text.splitlines()
    i, total, dups = 0, 0, 0
    sections: dict[str, int] = {}
    current = "_preamble"
    if lines and lines[0].strip() == "---":
        i = 1
        while i < len(lines) and lines[i].strip() != "---":
            i += 1
        i += 1
    fence = None
    in_comment = in_exclude = False
    para: list[str] = []
    para_is_caption = False

    def flush():
        nonlocal para, total, dups, para_is_caption
        if para and not para_is_caption:
            words = _words_a(" ".join(para))
            key = hashlib.sha1(" ".join(w.lower().strip(".,;:!?") for w in words).encode()).hexdigest()
            if len(words) >= MIN_DUP_WORDS and key in seen:
                dups += len(words)
            else:
                if len(words) >= MIN_DUP_WORDS:
                    seen.add(key)
                total += len(words)
                sections[current] = sections.get(current, 0) + len(words)
        para, para_is_caption = [], False

    while i < len(lines):
        raw = lines[i]; s = raw.strip(); i += 1
        if fence:
            if s.startswith(fence):
                fence = None
            continue
        if in_exclude:
            if "<!-- exclude:end" in s:
                in_exclude = False
            continue
        if in_comment:
            if "-->" in s:
                in_comment = False
            continue
        if s.startswith("\x60\x60\x60") or s.startswith("~~~"):
            flush(); fence = s[:3]; continue
        if s.startswith("<!-- exclude:start"):
            flush(); in_exclude = True; continue
        if s.startswith("<!--"):
            if "-->" not in s:
                in_comment = True
            flush(); continue
        if not s:
            flush(); continue
        if s.startswith("#"):
            flush()
            m = HEADING_ID.search(s)
            if s.startswith("## ") or s.startswith("### ") and m:
                if m:
                    current = m.group(1)
            if include_headings:
                total += len(_words_a(HEADING_ID.sub("", s.lstrip("#"))))
            continue
        if s.startswith("|"):
            flush(); continue
        if s.startswith("!["):
            flush(); continue
        if NAV.match(s):
            flush(); continue
        if not para and CAPTION.match(s):
            para_is_caption = True
        while s.startswith(">"):
            s = s[1:].strip()
        para.append(_clean_inline_a(s))
    flush()
    return total, dups, sections


# ------------------------------------------------------------------ method B
RE_FRONT = re.compile(r"\A---\n.*?\n---\n", re.S)
RE_FENCE = re.compile(r"^[ \t]*(\x60{3}|~{3}).*?^[ \t]*\1[^\n]*$", re.S | re.M)
RE_EXCL = re.compile(r"<!--\s*exclude:start.*?exclude:end[^>]*-->", re.S)
RE_COMMENT = re.compile(r"<!--.*?-->", re.S)
RE_INLINE_CODE = re.compile(r"\x60[^\x60\n]*\x60")
RE_LINK = re.compile(r"\]\([^)\s]*\)")
RE_URL = re.compile(r"(?:https?://|www\.)\S+")
RE_WORD = re.compile(r"\S*[^\W_]\S*|\S*\d\S*")


def method_b(text: str, include_headings: bool = False, seen: set | None = None):
    seen = set() if seen is None else seen
    t = text.replace("\r\n", "\n")
    t = RE_FRONT.sub("", t)
    t = RE_FENCE.sub("\n\n", t)
    t = RE_EXCL.sub("\n\n", t)
    t = RE_COMMENT.sub("\n\n", t)
    total = dups = 0
    for block in re.split(r"\n\s*\n", t):
        kept = []
        for ln in block.split("\n"):
            st = ln.strip()
            if not st:
                continue
            if st.startswith("#"):
                if include_headings:
                    kept.append(HEADING_ID.sub("", st.lstrip("#")))
                continue
            if st.startswith("|") or st.startswith("![") or NAV.match(st):
                continue
            kept.append(re.sub(r"^(>\s*)+", "", st))
        if not kept or CAPTION.match(kept[0]):
            continue
        body = RE_URL.sub(" ", RE_LINK.sub("]", RE_INLINE_CODE.sub(" ", " ".join(kept))))
        words = RE_WORD.findall(body)
        norm = re.sub(r"[^a-z0-9 ]", "", " ".join(w.lower() for w in words))
        key = hashlib.md5(norm.encode()).hexdigest()
        if len(words) >= MIN_DUP_WORDS and key in seen:
            dups += len(words); continue
        if len(words) >= MIN_DUP_WORDS:
            seen.add(key)
        total += len(words)
    return total, dups


# ------------------------------------------------------------------ driver
def measure(include_headings: bool = False) -> dict:
    files = sorted(p for p in MANUSCRIPT.glob("*.md") if CHAPTER_FILE.match(p.name)) if MANUSCRIPT.exists() else []
    seen_a, seen_b = set(), set()
    chapters = {}
    for f in files:
        ch = int(CHAPTER_FILE.match(f.name).group(1))
        text = f.read_text(encoding="utf-8")
        a, da, sections = method_a(text, include_headings, seen_a)
        b, db = method_b(text, include_headings, seen_b)
        c = chapters.setdefault(ch, {"chapter": ch, "part": part_of(ch), "files": [], "method_a": 0, "method_b": 0,
                                     "duplicates_excluded_a": 0, "duplicates_excluded_b": 0, "sections": {}})
        c["files"].append(str(f.relative_to(ROOT)))
        c["method_a"] += a; c["method_b"] += b
        c["duplicates_excluded_a"] += da; c["duplicates_excluded_b"] += db
        for k, v in sections.items():
            c["sections"][k] = c["sections"].get(k, 0) + v
    parts = {p: {"part": p, "budget": PART_BUDGETS[p], "method_a": 0, "method_b": 0} for p in PART_BUDGETS}
    for c in chapters.values():
        parts[c["part"]]["method_a"] += c["method_a"]; parts[c["part"]]["method_b"] += c["method_b"]
    ta = sum(c["method_a"] for c in chapters.values())
    tb = sum(c["method_b"] for c in chapters.values())
    return {"measured_at": datetime.now().isoformat(timespec="seconds"), "target": TARGET,
            "include_headings": include_headings,
            "chapters": [chapters[k] for k in sorted(chapters)], "parts": list(parts.values()),
            "total_method_a": ta, "total_method_b": tb, "delta_a_minus_b": ta - tb,
            "delta_pct": round(100 * (ta - tb) / ta, 3) if ta else 0.0,
            "remaining_to_target": max(0, TARGET - ta), "progress_pct": round(100 * ta / TARGET, 3)}


def update_manifest(m: dict) -> None:
    data = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    wc = data.setdefault("word_count", {})
    wc.update({k: m[k] for k in ("measured_at", "target", "total_method_a", "total_method_b",
                                 "delta_a_minus_b", "delta_pct", "remaining_to_target", "progress_pct")})
    wc["tool"] = "tools/word_count.py"
    wc["parts"] = m["parts"]
    by_ch = {c["chapter"]: c for c in m["chapters"]}
    for row in data.get("chapters", []):
        c = by_ch.get(row.get("number"))
        row["measured_words_method_a"] = c["method_a"] if c else 0
        row["measured_words_method_b"] = c["method_b"] if c else 0
        if c:
            row["measured_sections"] = c["sections"]
            row["manuscript_files"] = c["files"]
    MANIFEST.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Narrative word counter (two independent methods)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--include-headings", action="store_true")
    ap.add_argument("--update-manifest", action="store_true")
    ap.add_argument("--max-delta-pct", type=float, default=1.0, help="fail if methods disagree by more")
    args = ap.parse_args(argv)
    m = measure(args.include_headings)
    if args.json:
        print(json.dumps(m, indent=2))
    else:
        print(f"{'Ch':>3} {'Part':>4} {'Method A':>10} {'Method B':>10} {'Delta':>7}  dups(A/B)")
        for c in m["chapters"]:
            print(f"{c['chapter']:>3} {c['part']:>4} {c['method_a']:>10,} {c['method_b']:>10,} "
                  f"{c['method_a'] - c['method_b']:>7}  {c['duplicates_excluded_a']}/{c['duplicates_excluded_b']}")
            for sid, n in c["sections"].items():
                print(f"{'':>9}{sid:<28}{n:>8,}")
        print("Parts:")
        for p in m["parts"]:
            print(f"  Part {p['part']}: A {p['method_a']:,} / B {p['method_b']:,} of budget {p['budget']:,}")
        print(f"TOTAL method A (structural): {m['total_method_a']:,}")
        print(f"TOTAL method B (spot-check): {m['total_method_b']:,}")
        print(f"Delta A-B: {m['delta_a_minus_b']} words ({m['delta_pct']}%)")
        print(f"Target {TARGET:,}: {m['progress_pct']}% complete; {m['remaining_to_target']:,} remaining")
    if args.update_manifest:
        update_manifest(m)
        print("manifest.json updated", file=sys.stderr)
    return 0 if abs(m["delta_pct"]) <= args.max_delta_pct else 2


if __name__ == "__main__":
    raise SystemExit(main())
