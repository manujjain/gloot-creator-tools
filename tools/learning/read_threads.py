"""LEARNING agent - step 1: read Saral inbox conversations of ONBOARDED creators. Read-only, guarded by learn_guard.

Flow (as the user showed it):
  1. open the inbox page (no click on the Inbox tab)
  2. filter: filter icon -> "Filter by Stage" -> "Onboarded" -> close menu   (safe_click only)
  3. press the -> ("Older") arrow until all Onboarded conversations are listed; record each thread's
     unread/star/archived/binned flags = the BEFORE snapshot (nothing opened yet)
  4. match conversations to our sheet by email (profile id as second check)
  5. open each thread by URL (inbox?threadId=...), wait for Saral's full thread data, check completeness, save
  6. verifier: rebuild the Onboarded list and compare flags with BEFORE -> any change = STOP

Usage:
  python tools/learning/read_threads.py --limit 3            # pilot
  python tools/learning/read_threads.py --only a@x.com b@y.com
  python tools/learning/read_threads.py                      # all
"""
import argparse, base64, html, json, pathlib, re, sys, time
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "order_status"))
import learn_guard as lg
import check_orders as co                      # sheet reader + saral session path only (no browser code used)
from playwright.sync_api import sync_playwright

OUT = HERE / "output"
INBOX = "https://app.getsaral.com/dashboard/inbox"
VERIFY_EVERY = 10


def html_to_text(h: str) -> str:
    h = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(div|p|li|tr|h\d)>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", "", h))
    t = re.sub(r"[ \t ﻿]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def new_part(text: str) -> str:
    """The part of an email the sender actually wrote (cut quoted history)."""
    cut = re.split(r"\n\s*On .{0,200}?wrote:|\n\s*-{2,}\s*Original Message|\n\s*From: .+\n\s*Sent: ", text, maxsplit=1, flags=re.S)[0]
    return "\n".join(l for l in cut.splitlines() if not l.lstrip().startswith(">")).strip()


def decode(body: str) -> str:
    try:
        return html_to_text(base64.b64decode(body).decode("utf-8", "replace"))
    except Exception:
        return html_to_text(body or "")


class Reader:
    def __init__(self, page):
        self.page = page
        self.lists = []          # (url, json) of every inbox list response
        self.threads = {}        # thread_id -> json
        page.context.on("response", self._on)

    def _on(self, r):
        try:
            if r.request.method != "GET" or "api.getsaral.com/dashboard/inbox/" not in r.url:
                return
            if "/inbox/all-email" in r.url:
                self.lists.append((r.url, r.json()))
            elif "/inbox/email/" in r.url:
                self.threads[r.url.rstrip("/").split("/")[-1].split("?")[0]] = r.json()
        except Exception:
            pass

    def open_inbox(self):
        p = self.page
        with p.expect_response(lambda r: "/inbox/all-email" in r.url and r.request.method == "GET", timeout=60000):
            p.goto(INBOX, wait_until="domcontentloaded", timeout=60000)
        if "/dashboard/inbox" not in p.url:
            raise lg.Stop("Saral login expired - run the Saral login step again.")
        lg.check()

    def filter_onboarded(self):
        p = self.page
        lg.safe_click(p.locator(".inbox-filter-preview-container svg").first, "filter_icon")
        stage = p.locator('[role="button"]').filter(has=p.locator(".inbox-all-filter-accordion-title", has_text=re.compile(r"^\s*Filter by Stage\s*$")))
        stage.wait_for(state="visible", timeout=30000)
        if (stage.get_attribute("aria-expanded") or "false") != "true":
            lg.safe_click(stage, "stage_section")
        onb = p.locator(".inbox-filter-by-status-item").filter(has_text=re.compile(r"^\s*Onboarded\s*$"))
        onb.wait_for(state="visible", timeout=30000)
        with p.expect_response(lambda r: "relationshipStageIds=" in r.url and "after=" not in r.url and "search=" not in r.url,
                               timeout=60000) as resp:
            lg.safe_click(onb, "stage_onboarded")
        bds = p.locator(".MuiBackdrop-root.MuiBackdrop-invisible")
        if bds.count():
            lg.safe_click(bds.nth(bds.count() - 1), "close_menu")
        p.wait_for_timeout(800)
        return resp.value.url, resp.value.json()

    def collect_all(self):
        """Filter to Onboarded and page through with the -> arrow. Returns {thread_id: node}."""
        url, data = self.filter_onboarded()
        stage_id = re.search(r"relationshipStageIds=([^&]+)", url).group(1)
        total = data["data"]["emails"]["totalCount"]
        nodes = {}
        def add(d):
            new = 0
            for e in d["data"]["emails"]["edges"]:
                n = e["node"]
                if n["thread_id"] not in nodes:
                    nodes[n["thread_id"]] = n; new += 1
            return new
        add(data)
        pages = 1
        while len(nodes) < total:
            arrow = self.page.locator(".arrow-pagination-component > .box").last
            with self.page.expect_response(lambda r: "after=" in r.url and f"relationshipStageIds={stage_id}" in r.url,
                                           timeout=60000) as resp:
                lg.safe_click(arrow, "next_page")
            pages += 1
            if add(resp.value.json()) == 0:
                raise lg.Stop(f"next page added no conversations ({len(nodes)}/{total}) - stopping")
            if pages > 50:
                raise lg.Stop("too many pages - stopping")
        bad = [n["display_name"] for n in nodes.values() if (n.get("relationshipStage") or {}).get("title", "").lower() != "onboarded"]
        if bad:
            raise lg.Stop(f"non-Onboarded conversations in the filtered list: {bad[:5]}")
        print(f"Collected {len(nodes)}/{total} Onboarded conversations in {pages} page(s)")
        return nodes

    def search(self, email):
        """Type the email into the inbox search box (the only typing allowed) and return the matching list nodes."""
        p = self.page
        box = p.get_by_placeholder("Search by Name or Email")
        box.wait_for(state="visible", timeout=30000)
        with p.expect_response(lambda r: "all-email?search=" in r.url and r.request.method == "GET", timeout=60000) as resp:
            box.fill(email)
        lg.check()
        return [e["node"] for e in resp.value.json()["data"]["emails"]["edges"]]

    def read_thread(self, tid, node):
        p = self.page
        for attempt in (1, 2):
            self.threads.pop(tid, None)
            try:
                with p.expect_response(lambda r: f"/inbox/email/{tid}" in r.url and r.request.method == "GET", timeout=60000) as resp:
                    p.goto(f"{INBOX}?threadId={tid}", wait_until="domcontentloaded", timeout=60000)
            except Exception as e:                      # Saral was slow: try once more
                print(f"    thread {tid} slow to load (attempt {attempt}): {str(e).splitlines()[0][:80]}")
                lg.check()
                continue
            lg.check()
            if resp.value.status != 200:
                continue
            emails = (resp.value.json().get("data") or {}).get("emails") or []
            ids = {e.get("email_id") for e in emails}
            if emails and (not node.get("latest_received_email_id") or node["latest_received_email_id"] in ids):
                return emails
            print(f"    thread {tid} looked incomplete (attempt {attempt}), reloading")
        raise lg.Stop(f"thread {tid} did not load completely")


def email_of(display_name):
    """Saral shows the creator as 'a@b.com' or as '"Name" <a@b.com>'."""
    m = re.search(r"[\w.+'-]+@[\w-]+(\.[\w-]+)+", display_name or "")
    return m.group(0).lower() if m else (display_name or "").lower().strip()


def flags(n):
    return {k: n.get(k) for k in ("unread", "star", "archived", "binned")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--match-only", action="store_true", help="list + match only, open no thread")
    a = ap.parse_args()

    sheet = co.GoogleSheet(json.loads(co.CONFIG.read_text()))
    rows = [r for r in sheet.rows if r.get("email")]
    if a.only:
        want = {x.lower() for x in a.only}
        rows = [r for r in rows if r["email"].lower() in want]
    OUT.mkdir(exist_ok=True); (OUT / "threads").mkdir(exist_ok=True)
    report = {"started": time.strftime("%Y-%m-%d %H:%M"), "read": [], "not_found": [], "extra_threads": [], "stopped": None}

    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=not a.headed)
        ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1600, "height": 1000})
        lg.install_network_lock(ctx)
        lg.install(ctx)
        lg.lock_python_api()
        page = ctx.new_page()
        rd = Reader(page)
        try:
            rd.open_inbox()
            before = rd.collect_all()
            snap = {t: flags(n) for t, n in before.items()}
            (OUT / "before_flags.json").write_text(json.dumps(snap, indent=1), encoding="utf-8")
            by_email, by_prof = {}, {}
            for t, n in sorted(before.items(), key=lambda kv: kv[1].get("latest_received_on") or "", reverse=True):
                by_email.setdefault(email_of(n.get("display_name")), []).append(t)
                if n.get("profile_id"):
                    by_prof.setdefault(n["profile_id"], []).append(t)
            todo, matched = [], set()
            for r in rows:
                prof = (r.get("profile_url") or "").rstrip("/").split("/")[-1]
                ts = by_email.get(r["email"].lower().strip(), []) or by_prof.get(prof, [])
                if not ts:
                    report["not_found"].append(r["email"]); continue
                matched.update(ts)
                via_e = bool(by_email.get(r["email"].lower().strip())); via_p = bool(by_prof.get(prof))
                if via_e != via_p:
                    report.setdefault("matched_one_way", []).append(f"{r['email']} (by {'email' if via_e else 'profile id'} only)")
                if len(ts) > 1:
                    report["extra_threads"].append({"email": r["email"], "threads": ts[1:]})
                todo.append((r, ts[0]))
            report["onboarded_not_in_sheet"] = [before[t].get("display_name") for t in before if t not in matched
                                                and not any(t in x["threads"] for x in report["extra_threads"])]
            if a.match_only:
                print(json.dumps({k: report.get(k) for k in ("not_found", "matched_one_way", "extra_threads", "onboarded_not_in_sheet")}, indent=1, ensure_ascii=False))
                print(f"sheet rows with email: {len(rows)} | matched: {len(todo)} | conversations listed: {len(before)}")
                raise SystemExit
            searched = {}
            if report["not_found"]:
                rd.open_inbox()                  # fresh inbox, no stage filter, so creators moved to other stages are found
                for em in list(report["not_found"]):
                    r = next(x for x in rows if x["email"] == em)
                    prof = (r.get("profile_url") or "").rstrip("/").split("/")[-1]
                    hits = [n for n in rd.search(em) if email_of(n.get("display_name")) == em.lower().strip() or n.get("profile_id") == prof]
                    if not hits:
                        continue
                    n = sorted(hits, key=lambda x: x.get("latest_received_on") or "", reverse=True)[0]
                    before[n["thread_id"]] = n; snap[n["thread_id"]] = flags(n); searched[n["thread_id"]] = em
                    todo.append((r, n["thread_id"])); report["not_found"].remove(em)
                    report.setdefault("found_by_search", []).append(f"{em} (stage: {(n.get('relationshipStage') or {}).get('title')})")
                    print(f"  found by search: {em} -> stage {(n.get('relationshipStage') or {}).get('title')}")
                (OUT / "before_flags.json").write_text(json.dumps(snap, indent=1), encoding="utf-8")
            if a.limit:
                todo = todo[:a.limit]
            print(f"Reading {len(todo)} thread(s); not in Onboarded list: {len(report['not_found'])}")
            for i, (r, tid) in enumerate(todo, 1):
                node = before[tid]
                emails = rd.read_thread(tid, node)
                msgs = []
                for e in sorted(emails, key=lambda x: x.get("received_on") or ""):
                    full = decode(e.get("body", ""))
                    msgs.append({"id": e.get("email_id"), "date": e.get("received_on"), "from": e.get("email_from"), "to": e.get("email_to"),
                                 "ours": any(x in (e.get("email_from") or "").lower() for x in ("glootinfluencers.com", "trysaral.com")),
                                 "text": new_part(full), "full_text": full})
                rec = {"email": r["email"], "name": r.get("name"), "ig": r.get("ig_url"), "status": r.get("status"),
                       "profile": r.get("profile_url"), "thread_id": tid, "thread_url": f"{INBOX}?threadId={tid}",
                       "subject": node.get("subject"), "tags": node.get("tags"), "flags_before": snap[tid], "messages": msgs}
                (OUT / "threads" / f"{r['email'].lower()}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
                report["read"].append({"email": r["email"], "thread": tid, "messages": len(msgs)})
                print(f"  [{i}/{len(todo)}] {r['email']}: {len(msgs)} messages")
                if i % VERIFY_EVERY == 0 or i == len(todo):
                    rd.open_inbox()
                    after = rd.collect_all()
                    changed = [t for t in snap if t in after and flags(after[t]) != snap[t]]
                    if changed:
                        raise lg.Stop("VERIFIER: inbox flags changed for " + ", ".join(
                            f"{before[t]['display_name']} {snap[t]} -> {flags(after[t])}" for t in changed))
                    print(f"  verifier OK after {i}: no unread/star/archive/bin changes")
            for t, em in searched.items():
                if not any(x["thread"] == t for x in report["read"]):
                    continue
                rd.open_inbox()
                n = next((x for x in rd.search(em) if x["thread_id"] == t), None)
                if not n or flags(n) != snap[t]:
                    raise lg.Stop(f"VERIFIER: flags changed for {em}: {snap[t]} -> {flags(n) if n else 'thread not found'}")
                print(f"  verifier OK for {em} (found by search): no changes")
            lg.check()
        except SystemExit:
            report["stopped"] = "match-only run (no thread opened)"
        except Exception as e:
            report["stopped"] = f"{type(e).__name__}: {e}"
            print("\nSTOPPED:", report["stopped"])
        finally:
            report["blocked_requests"] = sorted(set(lg.BLOCKED_REQUESTS))
            report["unexpected_requests"] = lg.UNEXPECTED_REQUESTS
            report["blocked_events"] = lg.BLOCKED_EVENTS
            report["finished"] = time.strftime("%Y-%m-%d %H:%M")
            (OUT / "last_run.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
            b.close()
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in report.items() if k != "blocked_requests"}, indent=1))


if __name__ == "__main__":
    main()
