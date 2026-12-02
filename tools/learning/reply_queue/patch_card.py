"""Update the A/B draft text of ONE original Reply queue card (#c<N>) in an already-built reply-queue.html
from its revised draft JSON (tools/learning/output/drafts/<N>.json), without a full build_queue.py rebuild.

Usage: python patch_card.py <in.html> <out.html> <N>
- Replaces each box's <pre> text and Copy data-src.
- Removes that card's SPLITS entry, so the "Change products" picker can't revert the box to the old text
  (the picker then does nothing for this card; product changes go through "Changes for Claude").
"""
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def mark(s):
    return re.sub(r'\[CHECK[^\]]*\]', lambda m: f'<mark>{m.group(0)}</mark>', html.escape(s))


def main(src, dst, n):
    d = json.loads((ROOT / "output" / "drafts" / f"{n}.json").read_text(encoding="utf-8"))
    texts = {"A": d.get("draft_a") or d.get("draft"), "B": d.get("draft_b"), "C": d.get("draft_c")}
    s = pathlib.Path(src).read_text(encoding="utf-8")
    m = re.search(rf'<article class="card[^"]*" id="c{n}".*?</article>', s, flags=re.S)
    if not m:
        sys.exit(f"card c{n} not found")
    card = m.group(0)
    changed = 0
    for letter, txt in texts.items():
        if not txt:
            continue
        pat = re.compile(rf'(<div class="draftwrap" data-box="{letter}"[^>]*>.*?<pre class="draft">)(.*?)(</pre>\s*<button class="copy" type="button" data-src=")(.*?)(">)', re.S)
        card, k = pat.subn(lambda mm: mm.group(1) + mark(txt) + mm.group(3) + html.escape(txt, quote=True) + mm.group(5), card, count=1)
        changed += k
    s = s[:m.start()] + card + s[m.end():]
    # drop the stale SPLITS entry for this card ("c124": {...}) - matched by balanced braces
    key = f'"c{n}": {{'
    i = s.find(key)
    if i >= 0:
        j, depth = i + len(key) - 1, 0
        while j < len(s):
            if s[j] == "{": depth += 1
            elif s[j] == "}":
                depth -= 1
                if depth == 0: break
            j += 1
        end = j + 1
        if s[end:end + 2] == ", ": end += 2
        elif s[i - 2:i] == ", ": i -= 2
        s = s[:i] + s[end:]
    pathlib.Path(dst).write_text(s, encoding="utf-8")
    print(f"c{n}: {changed} box(es) updated")


if __name__ == "__main__":
    main(*sys.argv[1:4])
