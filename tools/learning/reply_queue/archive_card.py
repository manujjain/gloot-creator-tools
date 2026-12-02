"""Archive a card of the ORIGINAL Reply queue tab (cards #c<N>) in an already-built reply-queue.html,
without a full build_queue.py rebuild (which needs the 10 Nov drafts set-up).

Usage: python archive_card.py <in.html> <out.html> <card id e.g. c125>
- Moves <article id="c125"> into the archive list (#archlist), marks it sent, removes its nav link,
  bumps the archive counter, and adds the id to sent.json so a later build_queue.py run keeps it archived.
"""
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent


def main(src, dst, cid):
    s = pathlib.Path(src).read_text(encoding="utf-8")
    m = re.search(rf'<article class="card" id="{cid}"[^>]*>.*?</article>', s, flags=re.S)
    if not m:
        sys.exit(f"card {cid} not found (already archived?)")
    card = m.group(0)
    s = s[:m.start()] + s[m.end():]
    card = card.replace('data-sent="0"', 'data-sent="1"').replace('class="card"', 'class="card is-sent"', 1)
    s = s.replace('<div id="archlist">', '<div id="archlist">' + card, 1) if '<div id="archlist">' in s else \
        re.sub(r'(<div[^>]*id="archlist"[^>]*>)', lambda mm: mm.group(1) + card, s, count=1)
    s = re.sub(rf'<a href="#{cid}">[^<]*</a>', "", s, count=1)
    s = re.sub(r'(<span id="archn">)(\d+)(</span>)', lambda mm: f"{mm.group(1)}{int(mm.group(2)) + 1}{mm.group(3)}", s, count=1)
    pathlib.Path(dst).write_text(s, encoding="utf-8")
    sp = HERE / "sent.json"
    ids = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else []
    if cid not in ids:
        ids.append(cid)
        sp.write_text(json.dumps(ids, indent=1), encoding="utf-8")
    print("archived", cid)


if __name__ == "__main__":
    main(*sys.argv[1:4])
