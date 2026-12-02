"""Read-only: list every In Conversation / Reached Out thread (no thread opened, only the allowed -> arrow).
Writes stage_list.json with thread_id, email, stage, latest_received_on, tags, and every node key once for inspection."""
import json, sys, pathlib
ROOT = pathlib.Path(r"C:/projects/Glootnu agent/gloot-influence-os/tools/learning")
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT.parent / "order_status"))
import learn_guard as lg
import check_orders as co
from read_threads import Reader, email_of, flags
from playwright.sync_api import sync_playwright

OUT = pathlib.Path(sys.argv[1])
STAGES = {"in conversation", "reached out"}
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(storage_state=str(co.SESSION), viewport={"width": 1600, "height": 1000})
    lg.install_network_lock(ctx); lg.install(ctx); lg.lock_python_api()
    page = ctx.new_page(); rd = Reader(page); rd.open_inbox()
    first = rd.lists[-1][1]; total = first["data"]["emails"]["totalCount"]
    nodes, order = {}, []
    def add(d):
        n0 = 0
        for e in d["data"]["emails"]["edges"]:
            n = e["node"]
            if n["thread_id"] not in nodes:
                nodes[n["thread_id"]] = n; order.append(n["thread_id"]); n0 += 1
        return n0
    add(first)
    while len(nodes) < total:
        with page.expect_response(lambda r: "/inbox/all-email?after=" in r.url and "relationshipStageIds" not in r.url, timeout=60000) as resp:
            lg.safe_click(page.locator(".arrow-pagination-component > .box").last, "next_page")
        if add(resp.value.json()) == 0:
            raise lg.Stop("next page added nothing")
    lg.check(); b.close()
keys = sorted(nodes[order[0]].keys())
rows = []
for t in order:
    n = nodes[t]; st = ((n.get("relationshipStage") or {}).get("title") or "").lower()
    if st not in STAGES: continue
    rows.append({"thread_id": t, "email": email_of(n.get("display_name")), "display_name": n.get("display_name"),
                 "stage": st, "latest": n.get("latest_received_on"), "tags": n.get("tags"), "flags": flags(n),
                 "node": {k: n.get(k) for k in keys if k not in ("body",)}})
OUT.write_text(json.dumps({"keys": keys, "total": total, "rows": rows}, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
print("total", total, "stage rows", len(rows)); print("node keys:", keys)
