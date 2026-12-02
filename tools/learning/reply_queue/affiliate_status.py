"""Affiliate status guesser (the user 15 Nov 2026): after Onboarded, Saral stages are often wrong (an ambassador can still be
"Posted" in Saral). Read each later-stage creator's conversation, guess her affiliate status, and when the guess
differs from our records (creators.csv) or is unsure, put a question to the user in the local app (Affiliate tab ->
"To confirm"). Nothing changes in creators.csv until he answers there.

  python affiliate_status.py            # use saved conversations (output/threads) + last inbox check
  python affiliate_status.py --read     # first re-read stale conversations from Saral (read-only, read_one.py)

Signals:
  invite sent  = one of OUR emails has the ambassador login link (glootnu.mysathi.app/ambassador) or dashboard invite
  said yes     = HER message after the invite is warm/accepting ("excited to be part", "would love to", "join"...)
  said no      = HER message after the invite declines ("not interested", "no thank you", "can't commit"...)
  set up       = she mentions her code / link / dashboard / payment details (she logged in)
Writes queue/affiliate_questions.json (open questions) - answers live in queue/affiliate_confirmed.json.
"""
import csv
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
LEARN = HERE.parent
ROOT = LEARN.parents[1]
CSV = ROOT / "data" / "creators.csv"
THREADS = LEARN / "output" / "threads"
LIVE = HERE / "live_stamps.json"
QDIR = HERE / "local_app" / "queue"
OUTQ = QDIR / "affiliate_questions.json"
CONF = QDIR / "affiliate_confirmed.json"
LATE = {"onboarded", "posted", "active affiliate"}

INVITE = re.compile(r"mysathi\.app/ambassador|ambassador program+e?.{0,200}dashboard|dashboard link", re.I | re.S)
YES = re.compile(r"\b(excited|thrilled|honou?red|love to (be|join|get started)|would love to|can'?t wait to share|"
                 r"part of the gloot|officially join|happy to join|i('| a)m in\b|count me in|accept|so grateful to be|"
                 r"looking forward to (working|continuing|sharing)|dream come true)", re.I)
NO = re.compile(r"\b(not interested|no,? thank|decline|can'?t commit|not (be )?able to (join|take part)|not for me|pass on)", re.I)
SETUP = re.compile(r"\b(my (discount )?code|my link|dashboard|payment details|logged in|signed up|registered|set ?up my)\b", re.I)


def P(s):
    if not s:
        return None
    d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def candidates():
    rows = {r["email"].strip().lower(): r for r in csv.DictReader(CSV.open(encoding="utf-8")) if (r.get("email") or "").strip()}
    live = {}
    for tid, v in load(LIVE, {}).get("threads", {}).items():
        live.setdefault((v.get("email") or "").lower(), []).append({**v, "thread_id": tid})
    em = {e for e, vs in live.items() if any((v.get("stage") or "").lower() in LATE for v in vs)}
    em |= {e for e, r in rows.items() if r["status"] in ("posted", "delivered") or r["status"].startswith("affiliate")}
    return sorted(em), rows, live


def stale(e, live):
    newest = max((P(x) for v in live.get(e, []) for x in (v.get("her_last"), v.get("our_last")) if x), default=None)
    d = load(THREADS / f"{e}.json", None)
    if not d:
        return True
    last = max((P(m.get("date")) for t in d["threads"] for m in t["messages"] if m.get("date")), default=None)
    return bool(newest and (not last or newest > last + dt.timedelta(minutes=2)))


def guess(e):
    d = load(THREADS / f"{e}.json", None)
    if not d:
        return None
    msgs = sorted((m for t in d["threads"] for m in t["messages"]), key=lambda m: m.get("date") or "")
    inv = next((i for i, m in enumerate(msgs) if m.get("ours") and INVITE.search(m.get("text") or "")), None)
    if inv is None:
        return {"invite": False, "invite_at": None, "said": "n/a", "quote": "", "setup": False}
    hers = [m for m in msgs[inv + 1:] if not m.get("ours")]
    txt = " ".join(m.get("text") or "" for m in hers)
    said = "no" if NO.search(txt) else "yes" if YES.search(txt) else ("replied" if hers else "silent")
    q = ""
    if hers:
        q = re.sub(r"\s+", " ", hers[0].get("text") or "").strip()
        q = re.split(r"\bOn (Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? ", q)[0][:220]
    return {"invite": True, "invite_at": msgs[inv].get("date"), "said": said, "quote": q,
            "setup": bool(SETUP.search(txt)), "her_last": hers[-1].get("date") if hers else None}


def question(r, g, saral):
    """-> (guess_status, question) or None when records and conversation agree."""
    st = (r or {}).get("status", "")
    name = ((r or {}).get("name") or "").split(" ")[0] or "she"
    if g is None:
        return None
    if not g["invite"]:
        if st.startswith("affiliate"):
            return ("unclear", f"Our records say {st}, but I can't find the ambassador link in her emails. Was she invited?")
        if saral == "active affiliate":
            return ("unclear", "Saral has her as Active affiliate, but I can't find an ambassador invite in her emails. What is her status?")
        return None
    if g["said"] == "no":
        return None if st == "affiliate_declined" else ("affiliate_declined", f"{name} seems to decline the ambassador invite. Mark her as declined?")
    if st in ("affiliate_joined", "affiliate_active"):
        return None
    if g["said"] == "yes" or g["setup"]:
        why = "asked about her code/dashboard/payment" if g["setup"] else "replied warmly to the invite"
        return ("affiliate_joined", f"We sent {name} the ambassador link and she {why}. Has she accepted (joined)?")
    if not st.startswith("affiliate"):
        return ("affiliate_invited", f"We sent {name} the ambassador link, but our records say '{st or 'nothing'}'. Has she accepted?")
    if g["said"] == "replied":      # the user: link sent -> ask whether she accepted
        return ("affiliate_invited", f"We sent {name} the ambassador link and she replied (no clear yes). Has she accepted?")
    return None


def main():
    es, rows, live = candidates()
    if "--read" in sys.argv:
        todo = [e for e in es if stale(e, live)]
        print(f"re-reading {len(todo)} stale conversations (read-only)")
        for i, e in enumerate(todo, 1):
            r = subprocess.run(creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), args=[sys.executable, str(LEARN / "read_one.py"), e], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=300, env={**__import__("os").environ, "PYTHONUTF8": "1"})
            print(f"  {i}/{len(todo)} {e}: {'ok' if r.returncode == 0 else 'FAILED ' + (r.stdout + r.stderr).strip().splitlines()[-1][:120]}")
            if "VERIFIER" in (r.stdout + r.stderr):
                sys.exit("STOP: Saral flags changed during a read - check Saral")
    conf = load(CONF, {})
    out = []
    for e in es:
        r = rows.get(e)
        vs = live.get(e, [])
        top = max(vs, key=lambda v: max(x for x in (v.get("her_last"), v.get("our_last"), "") if x is not None), default={})
        saral = (top.get("stage") or "").lower()
        g = guess(e)
        qq = question(r, g, saral)
        if not qq:
            continue
        sig = f"{qq[0]}|{(g or {}).get('invite_at')}|{(g or {}).get('her_last')}"
        if conf.get(e, {}).get("sig") == sig:      # he already answered this exact situation
            continue
        out.append({"email": e, "name": (r or {}).get("name") or top.get("name") or e, "handle": (r or {}).get("handle", ""),
                    "creator_id": (r or {}).get("creator_id", ""), "csv_status": (r or {}).get("status", ""), "saral_stage": saral,
                    "guess": qq[0], "q": qq[1], "quote": (g or {}).get("quote", ""), "invite_at": (g or {}).get("invite_at"),
                    "stale": stale(e, live), "sig": sig, "thread_id": top.get("thread_id")})
    QDIR.mkdir(exist_ok=True)
    OUTQ.write_text(json.dumps({"built_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "items": out},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"AFFILIATE_CHECK {len(es)} later-stage creators | {len(out)} to confirm with the user")
    for x in out:
        print(f"  ? {x['name']} | ours {x['csv_status']} | Saral {x['saral_stage']} | guess {x['guess']} | {x['q']}")


if __name__ == "__main__":
    main()
