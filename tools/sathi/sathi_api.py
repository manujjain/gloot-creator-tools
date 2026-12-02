"""Sathi READ-ONLY access (18 Nov: never changes anything on Sathi; only the listed reads).

No browser, no clicks, no typing. The ONLY thing this module can do is an HTTP GET to one of the addresses in ALLOWED.
- get() refuses any address not on the allow-list, and there is no other function that talks to Sathi.
- There is no POST / PUT / PATCH / DELETE anywhere in this file (the test at the bottom checks that).
- The login token is read from tools/sathi/sathi_session.json (saved when the user logged in) and is never printed,
  logged or written anywhere.
Widen ALLOWED only with the user's explicit yes in chat.
"""
import json
import pathlib
import re
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
SESSION = HERE / "sathi_session.json"
API = "https://api.mysathi.io"
CAMPAIGN_ID = "24058030-a3e6-4340-bf01-034d04928372"          # SARAL affiliates (the user 18 Nov)
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
ALLOWED = [
    re.compile(r"^/affiliates(\?[A-Za-z0-9_=&%.\-]*)?$"),          # the ambassador list (what the campaign page loads)
    re.compile(rf"^/affiliates/{UUID}$"),                           # one ambassador's profile (Overview: Email)
    re.compile(rf"^/campaigns/{CAMPAIGN_ID}/info$"),                # campaign name check
]


class Blocked(Exception):
    pass


def _token():
    s = json.loads(SESSION.read_text(encoding="utf-8"))
    for o in s.get("origins", []):
        if o.get("origin") == "https://app.mysathi.io":
            for kv in o.get("localStorage", []):
                if kv.get("name") == "token":
                    t = kv.get("value") or ""
                    try:
                        t = json.loads(t) if t.startswith('"') else t
                    except Exception:
                        pass
                    return t
    raise Blocked("no Sathi login saved: The user must log in again (python tools/sathi/sathi_login.py)")


def get(path):
    """HTTP GET of an allow-listed Sathi API path. Returns parsed JSON. Anything else raises Blocked."""
    if not any(p.match(path) for p in ALLOWED):
        raise Blocked(f"address not allowed (read-only allow-list): {path}")
    req = urllib.request.Request(API + path, method="GET",
                                 headers={"Authorization": f"Bearer {_token()}", "Accept": "application/json",
                                          "Origin": "https://app.mysathi.io", "Referer": "https://app.mysathi.io/"})
    assert req.get_method() == "GET"
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise Blocked("Sathi login expired: The user must log in again (python tools/sathi/sathi_login.py)")
        raise


if __name__ == "__main__":
    src = pathlib.Path(__file__).read_text(encoding="utf-8")
    bad = [m for m in ("POST", "PUT", "PATCH", "DELETE") if f'method="{m}"' in src or f"method='{m}'" in src]
    print("self-check:", "OK, GET only" if not bad else f"FAIL {bad}")
    for p in ["/affiliates/x/transactions", "/orders", f"/affiliates/{'0'*8}-0000-0000-0000-{'0'*12}/links"]:
        try:
            get(p); print("FAIL: allowed", p)
        except Blocked:
            print("blocked as expected:", p)
