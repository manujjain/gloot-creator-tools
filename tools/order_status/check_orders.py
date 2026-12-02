"""
Saral order-status checker for Gloot.

Two phases per run:
  1. FIND PROFILES  - Relationships board -> ONBOARDED column -> for every creator
                      not yet in the sheet: click card -> 'View Full Profile' ->
                      capture profile link. Adds a new row. Never deletes rows.
  2. CHECK STATUS   - for every row: open profile -> read status badge in the
                      'Track your package' card -> open 'Previously Shipped
                      Products' popup -> read product titles + order numbers +
                      tracking IDs. The user 18 Nov: Saral's badge is NOT trusted for
                      the order status (it can lag after delivery). For EVERY
                      shipped creator (any badge) the courier tracking page of the
                      latest order is opened DIRECTLY by address (TRACK_URL, a new
                      tab, no click) and its status is written, verified by the
                      tracking ID. Saral's badge is only kept as a note when it
                      differs. The tracking link is saved every time it is found
                      (local Sheet1 column "Tracking link", the last column).
                      Nothing shipped (empty Track card) -> the Ship Free Product
                      card is read as before ('To Be Fulfilled').
     FAST PATH (the user 18 Nov, default; --no-fast turns it off): a row that is
                      not Delivered / To Be Fulfilled and has a saved Tracking link
                      (GN<order>) in the local Sheet1 is read straight from the JSON
                      the tracking page itself loads (BOBGO_API), with NO Saral
                      visit. A row with NO tracking link (and not To Be Fulfilled /
                      new) keeps the status it already has (the user 18 Nov). To Be
                      Fulfilled rows, new Onboarded creators and Delivered rows still
                      take the full Saral path (new shipment + its link). The
                      `channel` value is read once per run from a real tracking page
                      load (never hard-coded; not found -> fast path off this run).
                      Requests go ONE at a time with >= 1 s between them.
                      Kept as saved on the fast path: products, email, IG, name.
                      The board snapshot, new-creator search and end-of-run board
                      check still open Saral as before.

Safety rules (enforced in code, not by judgement):
  * Only these clicks exist in this file:
      - the profile icon (div.rv-card-user-profile-icon) of a card INSIDE the
        ONBOARDED column (shown on hover; opens the profile in a new tab)
      - 'Previously Shipped Products' INSIDE the 'Track your package' card (exactly 1)
      - ('Track Order' inside the popup is still an allowed target in click_guard.py,
        but since 18 Nov this file never clicks it: the tracking page is opened
        directly by address, which needs no click at all)
  * Every locator must match exactly the expected number of elements, or the
    creator is skipped and flagged. Nothing is ever guessed.
  * Clicks are single press+release (never drag). After each card click we
    verify the creator is still in ONBOARDED; if not, the run stops.
  * Saral requests that could change data are blocked (read-only allowlist).
  * click_guard.py hard-locks the browser and the script: any click/keypress/
    drag/typing outside the 3 allowed targets is cancelled and stops the run.
  * If anything doesn't verify, nothing is written for that creator: the
    tracking page's Shipment ID must equal Saral's tracking ID for that order,
    and a courier status not in TRACKING_STATUSES is flagged, never guessed.
    A shipped order with no tracking ID on Saral yet keeps Saral's badge, with
    a note (nothing to verify a tracking page against). Saral badge 'To Be
    Fulfilled' keeps 'To Be Fulfilled' (no tracking page yet, no flag).
  * Saral-vs-courier mismatch and a 2nd/Nth shipment are shown in the "Tracking
    link" cell's LABEL (tracking_label), never in the status cell.
  * Fast path: exactly 1 shipment in the JSON, its order_number must be
    #GN<order> of the saved link, status/status_friendly must agree and map via
    TRACKING_STATUSES (unknown -> Flag), the delivery time must agree between the
    delivered event, its time_string and last_checkpoint_time (SA time). Any Flag
    -> that row gets the full Saral + tracking page check in the same run
    (nothing guessed). The shipment-vs-Saral-tracking-ID check is done only on
    the full Saral path (Saral's ID read live). The label's 'Saral says X' part
    can't be recomputed without Saral: label kept unless the status changes.

Usage:
  python tools/order_status/check_orders.py              # dry run -> dry_run_sheet.csv
  python tools/order_status/check_orders.py --live       # write to Google Sheet
  options: --headed (show browser)  --limit N  --skip-find  --skip-status  --no-fast (old full path)

Data ownership (hard rule): knowledge/rules/data-ownership.md - write only this tool's own tab/columns, never
delete/sort/insert rows, never rename headers; creators are identified by Creator ID / email, never by handle.
Local Sheet1 columns this tool writes: A-G (HEADERS) and the LAST column "Tracking link" (=HYPERLINK(url,"track"),
added at the end on first save if missing; never moves/renames a column). Creator ID only for new rows (empty cell).
After a real run the local data/ files and the app page are refreshed (refresh_local.py).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import pathlib
import re
import sys
import time
import traceback
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright, Page, Locator, TimeoutError as PWTimeout

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import click_guard

HERE = pathlib.Path(__file__).parent
SESSION = HERE / "saral_session.json"
CONFIG = HERE / "config.json"
DRY_SHEET = HERE / "dry_run_sheet.csv"
LAST_RUN = HERE / "last_run.json"

BOARD_URL = "https://app.getsaral.com/dashboard/relationship?view=board"
TRACK_URL = "https://glootnu.com/a/track/GN{order}"
STAGE = "onboarded"

HEADERS = ["Profile link", "IG link", "Product name", "status", "last updated time", "delivery date", "Email"]
# The user 18 Nov: courier tracking link of the latest order, saved every time it is found. LAST column of the local
# Sheet1 (after "Creator ID"); added at the end if missing, never moved. Cell = =HYPERLINK(url,label).
# The LABEL makes two things visible without reading notes (the user 18 Nov). It is display text only: no tool parses it
# as data (readers take the URL with url_from_cell / url_of; status is always read from the status cell).
#   "track"                                   Saral's badge = courier status, first order
#   "track · Saral says Shipped"              Saral's badge differs from the courier status
#   "track · order 2 · In Transit"            a 2nd (Nth) shipment; status follows the newest order, the old
#                                             delivery date is kept (never deleted)
#   "track · order 2 · In Transit · Saral says Shipped"   both
TRACK_HEADER = "Tracking link"
TRACK_LABEL = "track"
TRACK_SEP = " · "


def tracking_label(status: str, badge: str, n_orders: int) -> str:
    parts = [TRACK_LABEL]
    if n_orders > 1:
        parts += [f"order {n_orders}", status]
    if badge and badge != status:
        parts.append(f"Saral says {badge}")
    return TRACK_SEP.join(parts)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
SARAL_STATUSES = {  # badge text (lowercase) -> sheet value
    "to be fulfilled": "To Be Fulfilled",
    "shipped": "Shipped",
    "in transit": "In Transit",
    "delivered": "Delivered",
}
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
PROFILE_RE = re.compile(r"https://app\.getsaral\.com/dashboard/profile/[0-9a-f]+/[0-9a-f]+/?")


class Flag(Exception):
    """Something didn't verify -> skip this creator, report it, write nothing."""


class StopRun(Exception):
    """Something unsafe happened -> stop the whole run immediately."""


# ----------------------------------------------------------------------------- helpers

def now_ist() -> str:
    return dt.datetime.now(IST).strftime("%d %b %Y, %H:%M IST")


def handle_from_ig(url: str) -> str:
    m = re.search(r"instagram\.com/([^/?#\"]+)", url or "")
    return m.group(1).lower() if m else ""


def handle_matches(card_handle: str, full_handle: str) -> bool:
    """Board cards truncate long handles ('@miyelani_the_teache...')."""
    h = card_handle.lstrip("@").lower()
    full = full_handle.lstrip("@").lower()
    if h.endswith("..."):
        return full.startswith(h[:-3])
    return full == h


def hyperlink(url: str, label: str) -> str:
    esc = lambda s: s.replace('"', '""')
    return f'=HYPERLINK("{esc(url)}","{esc(label)}")'


def url_from_cell(cell: str) -> str:
    """Accepts a raw URL or a =HYPERLINK("url","label") formula."""
    m = re.search(r'HYPERLINK\(\s*"([^"]+)"', cell or "", re.I)
    return (m.group(1) if m else (cell or "")).strip()


def label_from_cell(cell: str) -> str:
    m = re.search(r'HYPERLINK\(\s*"(?:[^"]|"")*"\s*[,;]\s*"((?:[^"]|"")*)"', cell or "", re.I)
    return m.group(1).replace('""', '"') if m else ""


def expect_count(loc: Locator, n: int, what: str) -> Locator:
    c = loc.count()
    if c != n:
        raise Flag(f"expected {n} {what}, found {c}")
    return loc


# ----------------------------------------------------------------------------- sheet backends

class SheetBase:
    """Rows are dicts: row (1-based sheet row), ig_url, products, status, updated, profile_url."""
    rows: list[dict]

    def handles(self) -> set[str]:
        return {handle_from_ig(r["ig_url"]) for r in self.rows if r["ig_url"]}

    def has_profile(self, url: str) -> bool:
        return any(r["profile_url"].rstrip("/") == url.rstrip("/") for r in self.rows)

    def add(self, ig_url: str, profile_url: str, name: str = ""):
        self.rows.append({"row": None, "ig_url": ig_url, "products": "", "status": "",
                          "updated": "", "profile_url": profile_url, "name": name,
                          "delivered_at": "", "track_url": "", "tracking_link": "", "tracking_label": "",
                          "email": "", "dirty": True})

    @staticmethod
    def _delivery(cell: str) -> dict:
        if "HYPERLINK" in (cell or "").upper():
            return {"delivered_at": label_from_cell(cell), "track_url": url_from_cell(cell)}
        return {"delivered_at": (cell or "").strip(), "track_url": ""}

    @staticmethod
    def _tracking(cell: str, delivery: dict) -> str:
        """Tracking link of a row: the "Tracking link" cell, else the link inside the delivery-date cell."""
        return url_from_cell(cell) or delivery.get("track_url", "")

    def cells(self, r: dict) -> dict:
        h = handle_from_ig(r["ig_url"])
        return {
            "Profile link": hyperlink(r["profile_url"], r.get("name") or "Open in Saral") if r["profile_url"] else "",
            "IG link": hyperlink(r["ig_url"], "@" + h) if r["ig_url"] else "",
            "Product name": r["products"],
            "status": r["status"],
            "last updated time": r["updated"],
            "delivery date": (hyperlink(r["track_url"], r["delivered_at"])
                              if r.get("delivered_at") and r.get("track_url") else r.get("delivered_at", "")),
            "Email": r.get("email", ""),
            TRACK_HEADER: (hyperlink(r["tracking_link"], r.get("tracking_label") or TRACK_LABEL)
                           if r.get("tracking_link") else ""),
        }

    def set(self, r: dict, **kw):
        r.update(kw)
        r["dirty"] = True


class CsvSheet(SheetBase):
    def __init__(self, path: pathlib.Path):
        self.path = path
        self.rows = []
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as f:
                for i, rec in enumerate(csv.DictReader(f), start=2):
                    dl = self._delivery(rec.get("delivery date", ""))
                    self.rows.append({"row": i, "ig_url": url_from_cell(rec["IG link"]),
                                      "products": rec["Product name"], "status": rec["status"],
                                      "updated": rec["last updated time"],
                                      "profile_url": url_from_cell(rec["Profile link"]),
                                      "name": label_from_cell(rec["Profile link"]),
                                      **dl, "tracking_link": self._tracking(rec.get(TRACK_HEADER, ""), dl),
                                      "tracking_label": label_from_cell(rec.get(TRACK_HEADER, "")),
                                      "email": rec.get("Email", ""), "dirty": False})

    def save(self):
        with self.path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(HEADERS + [TRACK_HEADER])
            for r in self.rows:
                c = self.cells(r)
                w.writerow([c[h] for h in HEADERS + [TRACK_HEADER]])


class GoogleSheet(SheetBase):
    """Sheet1 (orders), kept LOCALLY in data/sheet1_tab.csv (local_tab.py; file row N = sheet row N).
    The user 16 Nov: trackers write locally only; the online Sheet1 is written only by tools/registry/publish_sheet.py
    when the user tells it to (knowledge/rules/data-ownership.md). The class name is kept so every tool that reads
    Sheet1 through it (story/post trackers, Check posted copy) now reads the local file. No network, no gspread."""

    def __init__(self, cfg: dict = None):
        import local_tab
        self._lt = local_tab
        values, _ = local_tab.load("Sheet1", HEADERS + ["Creator ID"])
        if not values:
            raise StopRun("Local Sheet1 (data/sheet1_tab.csv) is empty - seed it first.")
        self.ws = None                      # no online worksheet here on purpose
        self.values = [[str(c) for c in r] for r in values]
        header = [h.strip().lower() for h in self.values[0]]
        self.col = {}
        for h in HEADERS:
            if h.lower() not in header:
                raise StopRun(f"Local Sheet1 header '{h}' not found. Found: {self.values[0]}")
            self.col[h] = header.index(h.lower())
        self.id_col = header.index("creator id") if "creator id" in header else None
        # "Tracking link" (the user 18 Nov): LAST column. Missing -> appended at the END of the header (after every
        # existing column, incl. Creator ID); written to the file on the next save. No column is moved or renamed.
        if TRACK_HEADER.lower() in header:
            self.col[TRACK_HEADER] = header.index(TRACK_HEADER.lower())
        else:
            self.col[TRACK_HEADER] = len(header)
            self.values[0] = self.values[0] + [""] * (len(header) - len(self.values[0])) + [TRACK_HEADER]
            header = header + [TRACK_HEADER.lower()]
        self.rows = []
        for i, v in enumerate(self.values[1:], start=2):
            v = v + [""] * (len(header) - len(v))
            get = lambda h: str(v[self.col[h]])
            if not any(get(h) for h in HEADERS):
                continue
            dl = self._delivery(get("delivery date"))
            self.rows.append({"row": i, "ig_url": url_from_cell(get("IG link")),
                              "products": get("Product name"), "status": get("status"),
                              "updated": get("last updated time"),
                              "profile_url": url_from_cell(get("Profile link")),
                              "name": label_from_cell(get("Profile link")),
                              **dl, "tracking_link": self._tracking(get(TRACK_HEADER), dl),
                              "tracking_label": label_from_cell(get(TRACK_HEADER)),
                              "email": get("Email").strip(),
                              "creator_id": str(v[self.id_col]).strip() if self.id_col is not None else "",
                              "dirty": False})
        self.next_row = len(self.values) + 1

    def save(self):
        """Write changed / new rows into the LOCAL file only. A new row gets her Creator ID from creators.csv
        (creators_lib.get_creator_id, by email; never by Instagram handle). Existing IDs are never changed."""
        width = len(self.values[0])
        changed = False
        for r in self.rows:
            if not r.get("dirty"):
                continue
            if r["row"] is None:
                r["row"] = self.next_row
                self.next_row += 1
            while len(self.values) < r["row"]:
                self.values.append([""] * width)
            line = self.values[r["row"] - 1] + [""] * (width - len(self.values[r["row"] - 1]))
            for h, val in self.cells(r).items():
                line[self.col[h]] = str(val)
            if self.id_col is not None and not str(line[self.id_col]).strip() and r.get("email"):
                try:
                    import sys as _s
                    _s.path.insert(0, str(HERE.parents[1] / "tools" / "registry"))
                    import creators_lib
                    line[self.id_col] = creators_lib.get_creator_id(r["email"], source="order tool") or ""
                except Exception:
                    pass
            if r.get("email") and r.get("ig_url"):
                # The user 18 Nov: her IG link was read from her Saral profile -> the ONE handle writer for creators.csv
                try:
                    import sys as _s
                    _s.path.insert(0, str(HERE.parents[1] / "tools" / "registry"))
                    import creators_lib
                    creators_lib.set_handle_from_saral(email=r["email"], creator_id=str(line[self.id_col]).strip()
                                                       if self.id_col is not None else "", instagram_url=r["ig_url"],
                                                       source="order-tool")
                except Exception:
                    pass
            self.values[r["row"] - 1] = line
            r["dirty"] = False
            changed = True
        if changed:
            self._lt.save("Sheet1", self.values)     # local file only: never the online sheet


# ----------------------------------------------------------------------------- browser: board

def onboarded_column(page: Page) -> Locator:
    col = page.locator(".relationship-board-column").filter(
        has=page.locator(".lane-heading-title", has_text=re.compile(rf"^\s*{STAGE}\s*$", re.I)))
    col.first.wait_for(timeout=30000)
    if col.count() != 1:
        raise StopRun(f"Expected exactly 1 '{STAGE}' column, found {col.count()}")
    return col


def load_all_cards(page: Page, col: Locator) -> list[dict]:
    expected = int(col.locator(".lane-heading-count").inner_text().strip() or 0)
    cards = col.locator(".custom-card")
    box = col.locator(".relationship-board-card-container")
    stalls = 0
    while cards.count() < expected and stalls < 3:
        before = cards.count()
        box.evaluate("el => { el.scrollTop = el.scrollHeight; }")   # scroll only, no click
        for _ in range(16):                                         # wait up to ~8s for more cards
            page.wait_for_timeout(500)
            if cards.count() > before:
                break
        stalls = 0 if cards.count() > before else stalls + 1
    out = []
    for i in range(cards.count()):
        c = cards.nth(i)
        out.append({
            "handle": c.locator(".user-username").inner_text().strip(),
            "card_status": (c.locator(".shipment-status p").all_inner_texts() or [""])[0].strip(),
        })
    if len(out) != expected:
        raise StopRun(f"ONBOARDED says {expected} creators but only {len(out)} cards loaded")
    return out


def assert_no_saral_popup(page: Page):
    """A Saral popup (welcome / announcement) covering the page means our clicks
    would be blocked. Never dismiss it automatically - stop and tell the user."""
    page.wait_for_timeout(1500)
    pops = page.locator(".modal-bg").filter(has_text=re.compile(r"\S"))
    for i in range(pops.count()):
        el = pops.nth(i)
        if el.is_visible() and "Previously Shipped Products" not in el.inner_text():
            text = re.sub(r"\s+", " ", el.inner_text()).strip()[:120]
            raise StopRun(f"A Saral popup is covering the page: '{text}'. "
                          "Close it once by hand (python tools/order_status/login.py), then rerun.")


def open_board(page: Page) -> Locator:
    page.goto(BOARD_URL)
    if "/dashboard" not in page.url:
        raise StopRun("Saral login expired - run the login step again.")
    col = onboarded_column(page)
    assert_no_saral_popup(page)
    return col


def card_in_column(page: Page, col: Locator, handle: str) -> Locator:
    return col.locator(".custom-card").filter(
        has=page.locator(".user-username").get_by_text(handle, exact=True))


def find_profile_link(page: Page, handle: str) -> tuple[str, str, str]:
    """Hover card -> click its profile icon (div.rv-card-user-profile-icon,
    aria-label 'View Full Profile') -> profile opens in a new tab.
    The board page is reused between creators; reloaded only if the card isn't found.
    Returns (profile_url, ig_url, name)."""
    col = onboarded_column(page) if "/relationship" in page.url else open_board(page)
    if card_in_column(page, col, handle).count() != 1:
        col = open_board(page)
        load_all_cards(page, col)
    card = expect_count(card_in_column(page, col, handle), 1, f"ONBOARDED card for {handle}")
    icon = expect_count(card.locator('.rv-card-user-profile-icon[aria-label="View Full Profile"]'),
                        1, "profile icons in card")
    name_el = card.locator(".user-name [aria-label]")
    name = (name_el.first.get_attribute("aria-label") or "").strip() if name_el.count() else ""

    card.locator(".custom-card-main").hover()          # mouse over only - no button pressed
    icon.wait_for(state="visible", timeout=5000)
    with page.expect_popup(timeout=15000) as pop:
        icon.click()                                    # single press+release, never a drag
    prof = pop.value

    # card must still be in ONBOARDED right after the click
    if card_in_column(page, onboarded_column(page), handle).count() != 1:
        prof.close()
        raise StopRun(f"{handle} is no longer in ONBOARDED right after clicking it - check Saral now!")
    try:
        prof.wait_for_load_state()
        url_m = PROFILE_RE.match(prof.url)
        if not url_m:
            raise Flag(f"View Full Profile opened an unexpected page: {prof.url}")
        prof.get_by_text("Track your package").first.wait_for(timeout=30000)
        ig = read_ig(prof)
        if not handle_matches(handle, handle_from_ig(ig)):
            raise Flag(f"profile IG ({ig}) does not match card handle {handle}")
        return url_m.group(0), ig, name or read_name(prof, handle_from_ig(ig))
    finally:
        prof.close()


# ----------------------------------------------------------------------------- browser: profile

def read_ig(page: Page) -> str:
    hrefs = page.locator('a[href*="instagram.com/"]').evaluate_all("els => els.map(e => e.href)")
    handles = {handle_from_ig(h) for h in hrefs if handle_from_ig(h)}
    if len(handles) != 1:
        raise Flag(f"expected 1 Instagram handle on profile, found {sorted(handles)}")
    return f"https://www.instagram.com/{handles.pop()}/"


def read_name(page: Page, handle: str) -> str:
    """Creator display name = the line just above '@handle' on the profile."""
    lines = [l.strip() for l in page.locator("body").inner_text().splitlines() if l.strip()]
    for i, l in enumerate(lines):
        if l.lower() == "@" + handle.lower() and i > 0:
            return lines[i - 1]
    return ""


def read_email(page: Page) -> str:
    """Primary email from the '📨 Emails' section ONLY (div.bio-div with an
    .emails-header heading 'Emails'). Read-only: the ➕ and ✏️ buttons there are
    never touched. Raises Flag if not exactly one Primary email."""
    section = page.locator(".bio-div").filter(
        has=page.locator(".emails-header h3", has_text=re.compile(r"^\W*Emails\s*$")))
    expect_count(section, 1, "'Emails' sections")
    primary = section.locator(".email-div").filter(
        has=page.locator(".email-pill", has_text=re.compile(r"^\s*Primary\s*$")))
    expect_count(primary, 1, "Primary emails in Emails section")
    lines = [l.strip() for l in primary.inner_text().splitlines() if l.strip() and l.strip() != "Primary"]
    if len(lines) != 1:
        raise Flag(f"Primary email row doesn't look like one email address: {lines}")
    shown = lines[0]
    if shown.endswith("..."):
        # Saral shortens long emails on screen; the full one is in the row's aria-label.
        full = primary.locator("[aria-label]").evaluate_all("els => els.map(e => e.getAttribute('aria-label'))")
        full = [f.strip() for f in full if f and "@" in f]
        if len(full) != 1 or not full[0].startswith(shown[:-3]):
            raise Flag(f"email shown shortened ('{shown}') and full address not found")
        shown = full[0]
    if not EMAIL_RE.match(shown):
        raise Flag(f"Primary email row doesn't look like one email address: {shown}")
    return shown


def track_card(page: Page) -> Locator:
    """Innermost box holding the 'Track your package' heading AND its own
    'Previously Shipped Products' link, and NOT the Ship Free Product card."""
    return (page.locator("div")
            .filter(has_text="Track your package")
            .filter(has_not_text="Ship Free Product")
            .filter(has=page.get_by_text("Previously Shipped Products")))


def ship_card(page: Page) -> Locator:
    """Innermost 'Ship Free Product' box (never clicked - only read)."""
    return (page.locator("div")
            .filter(has_text="Ship Free Product")
            .filter(has_not_text="Track your package")
            .filter(has=page.get_by_text("Previously Shipped Products")))


def read_unshipped(page: Page) -> dict:
    """Track card is empty (nothing shipped yet). Read status + product from the
    Ship Free Product card WITHOUT clicking. Only 'To Be Fulfilled' is accepted."""
    sc = ship_card(page)
    if sc.count() == 0:
        raise Flag("no 'Track your package' order and no 'Ship Free Product' card found")
    sc = sc.last
    status = read_badge(sc)
    if status != "To Be Fulfilled":
        raise Flag(f"Track card empty but Ship Free Product says '{status}' - please check")
    lines = [l.strip() for l in sc.inner_text().splitlines() if l.strip()]
    start = next(i for i, l in enumerate(lines) if "Ship Free Product" in l) + 1
    products = []
    for l in lines[start:]:
        if l.upper().startswith("ZAR"):
            break
        products.append(l)
    if not products:
        raise Flag("could not read product title from Ship Free Product card")
    return {"status": status, "products": ", ".join(products)}


def read_badge(card: Locator) -> str:
    lines = [l.strip().lower() for l in card.inner_text().splitlines() if l.strip()]
    found = [SARAL_STATUSES[l] for l in lines if l in SARAL_STATUSES]
    if len(found) != 1:
        raise Flag(f"could not read exactly one status in 'Track your package' card: {lines}")
    return found[0]


def parse_popup(text: str) -> list[dict]:
    orders = []
    for chunk in text.split("Order No. #")[1:]:
        lines = [l.strip() for l in chunk.splitlines() if l.strip()]
        num = re.match(r"(\d+)", lines[0])
        if not num:
            raise Flag(f"could not read order number from popup: {lines[:3]}")
        status = next((SARAL_STATUSES[l.lower()] for l in lines[1:4] if l.lower() in SARAL_STATUSES), "")
        products = []
        for i, l in enumerate(lines):
            q = re.search(r"Qty:\s*(\d+)", l)
            if q and i > 0:
                title = lines[i - 1]
                if title.startswith("ZAR") or title.startswith("Order"):
                    raise Flag(f"unexpected product layout near '{l}'")
                products += [title] * int(q.group(1))
        trk = re.search(r"Tracking ID:\s*(\S+)", chunk)
        created = re.search(r"Created on\s*(\d{1,2} \w{3}, \d{4})", chunk)
        orders.append({
            "order": num.group(1), "status": status, "products": products,
            "tracking_id": trk.group(1) if trk else "",
            "created": dt.datetime.strptime(created.group(1), "%d %b, %Y") if created else None,
        })
    if not orders:
        raise Flag("no orders found in Previously Shipped Products popup")
    return orders


def read_tracking_page(tp: Page, tracking_id: str) -> dict:
    """Returns {status, lines, url}. Shipment ID must equal Saral's tracking ID."""
    lines: list[str] = []
    for _ in range(30):                      # up to ~30s for the tracking widget to render
        try:
            lines = [l.strip() for l in tp.locator("body").inner_text().splitlines() if l.strip()]
        except Exception:
            lines = []
        if "Shipping details" in lines:
            break
        tp.wait_for_timeout(1000)
    if "Shipping details" not in lines:
        raise Flag(f"tracking page did not load ({tp.url})")
    i = lines.index("Shipping details")
    current = lines[i + 1]
    j = lines.index("Shipment") if "Shipment" in lines else -1
    shipment = lines[j + 1] if j >= 0 else ""
    if tracking_id and shipment != tracking_id:
        raise Flag(f"tracking page shipment '{shipment}' != Saral tracking ID '{tracking_id}'")
    return {"status": map_tracking_status(current), "lines": lines, "url": tp.url}


# Delivery country is assumed South Africa (the user, 2026-11-05). The browser runs
# in SA time so the tracking page's progress bar shows SA time for the cross-check.
BROWSER_TZ = "Africa/Johannesburg"


def fmt_delivery(d: dt.datetime) -> str:
    """5 Nov, 10:48AM"""
    h12 = d.hour % 12 or 12
    return f"{d.day} {d.strftime('%b')}, {h12}:{d.minute:02d}{'AM' if d.hour < 12 else 'PM'}"


def read_delivered_at(lines: list[str]) -> dt.datetime:
    """Delivery time from the 'Tracking events' list (courier local time),
    cross-checked against the 'DELIVERED' step of the progress bar (rendered in
    the browser timezone = delivery country). Both must agree."""
    if "Tracking events" not in lines:
        raise Flag("tracking page has no 'Tracking events' list")
    ev = lines[lines.index("Tracking events") + 1:]
    day = None
    found = None
    for i, l in enumerate(ev):
        m = re.match(r"^\w{3}, (\d{1,2} \w+ \d{4})$", l)          # 'Thu, 5 November 2026'
        if m:
            day = dt.datetime.strptime(m.group(1), "%d %B %Y")
            continue
        if l.lower() == "delivered" and i > 0 and re.match(r"^\d{1,2}:\d{2}$", ev[i - 1]) and day:
            hh, mm = map(int, ev[i - 1].split(":"))
            found = day.replace(hour=hh, minute=mm)
            break                                                   # newest event is listed first
    if not found:
        raise Flag("no 'Delivered' event in tracking events list")
    # cross-check with progress bar: 'DELIVERED', '5 Nov 2026', '10:48'
    if "DELIVERED" in lines:
        k = lines.index("DELIVERED")
        try:
            bar = dt.datetime.strptime(f"{lines[k + 1]} {lines[k + 2]}", "%d %b %Y %H:%M")
        except (ValueError, IndexError):
            bar = None
        if bar and bar != found:
            raise Flag(f"delivery time mismatch: events list {found:%d %b %H:%M} vs progress bar {bar:%d %b %H:%M}")
    return found


# Courier event wording -> sheet status. Exact (lowercased) matches only.
# Anything not listed is flagged, never guessed (e.g. 'Undelivered', 'Returned').
TRACKING_STATUSES = {
    "delivered": "Delivered",
    "out for delivery": "Out for Delivery",
    "failed delivery": "Failed Delivery",
    "in transit": "In Transit",
    "collected": "In Transit",
    "collection assigned": "In Transit",
    "delivery assigned": "In Transit",
    "at destination hub": "In Transit",
    "at origin hub": "In Transit",
    "at hub": "In Transit",
    "created": "In Transit",
    "pending collection": "Pending Collection",   # the user 18 Nov: courier hasn't collected yet (shipped, not delivered)
}


def map_tracking_status(current: str) -> str:
    key = current.strip().lower()
    if key not in TRACKING_STATUSES:
        raise Flag(f"unknown tracking status '{current}' - not written, please check")
    return TRACKING_STATUSES[key]


# ----------------------------------------------------------------------------- fast path (the user 18 Nov)
# The public tracking page (TRACK_URL) draws itself from ONE JSON request to Bob Go:
#   GET https://api.bobgo.co.za/tracking?tracking_reference=GN<order>&channel=<store id the page itself sends>
# The user 18 Nov (simplified): a row that is not Delivered and has a saved Tracking link (GN<order>) in the local
# Sheet1 is read from that JSON directly: no Saral visit. Checks: exactly 1 shipment, order_number == #GN<order>,
# status/status_friendly agree, status in TRACKING_STATUSES (unknown -> Flag), delivery time cross-checked.
# Anything that doesn't verify falls back to the full Saral + tracking page check for that row.
BOBGO_API = "https://api.bobgo.co.za/tracking"
BOBGO_PAUSE_S = 1.0          # the user: one request at a time, small pause between them
BOBGO_HEADERS = {"Accept": "application/json",
                 "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
                 "Referer": "https://glootnu.com/"}
SA_OFFSET = dt.timedelta(hours=2)            # South Africa, no daylight saving (delivery country, see BROWSER_TZ)
SA_TZ = dt.timezone(SA_OFFSET)
ORDER_URL_RE = re.compile(r"^https://glootnu\.com/a/track/GN(\d+)/?$")
SARAL_ALWAYS = ("", "To Be Fulfilled")   # new creators / not shipped yet: always Saral (to find a new shipment)


def order_from_track_url(url: str) -> str:
    m = ORDER_URL_RE.match((url or "").strip())
    return m.group(1) if m else ""


def fast_route(r: dict) -> str:
    """Fast mode routing of one row: 'bobgo' (read Bob Go), 'saral' (full check) or 'keep' (status left as is).
    The user 18 Nov: "only takes tracking links from the main sheet ... for the ones which we have no tracking link,
    it updates the same status that we already have" - except To Be Fulfilled / new rows, which always go to Saral
    (to pick up a newly shipped order and its tracking link). Delivered rows keep the old Saral path."""
    st = r.get("status", "")
    if st in SARAL_ALWAYS or st == "Delivered":
        return "saral"
    return "bobgo" if order_from_track_url(r.get("tracking_link", "")) else "keep"


def capture_bobgo_channel(ctx, order: str) -> str:
    """Load ONE tracking page by address (no click) and read the `channel` the page itself sends to Bob Go.
    Never guessed: anything other than exactly one value -> Flag (fast path off for this run)."""
    seen: list[str] = []
    page_shop = ""
    tp = ctx.new_page()
    tp.on("request", lambda req: seen.append(req.url) if req.url.split("?")[0] == BOBGO_API else None)
    try:
        tp.goto(TRACK_URL.format(order=order))
        for _ in range(40):
            if seen:
                break
            tp.wait_for_timeout(500)
        if not seen:
            # 23 Nov: the store can lock every page (e.g. Black Friday VIP password page), so the Bob Go widget
            # never runs. The widget's channel is the page's bobGoShopUrl = the store's own Shopify domain, which
            # the locked page still states (window.Shopify.shop). Read live here, then verified below.
            page_shop = tp.evaluate("() => (typeof bobGoShopUrl !== 'undefined' && bobGoShopUrl)"
                                    " || (window.Shopify && window.Shopify.shop) || ''") or ""
    finally:
        tp.close()
    chans = {urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("channel", [""])[0] for u in seen}
    chans.discard("")
    if not chans and re.fullmatch(r"[a-z0-9-]+\.myshopify\.com", page_shop.strip()):
        chans = {page_shop.strip()}
        read_bobgo(fetch_bobgo(order, page_shop.strip()), order)   # must return this exact order, else Flag
    if len(chans) != 1:
        raise Flag(f"could not read the Bob Go channel from the tracking page (found {sorted(chans)})")
    return chans.pop()


_last_bobgo = [0.0]


def fetch_bobgo(order: str, channel: str) -> dict:
    """One GET, never in parallel, at least BOBGO_PAUSE_S after the previous one. -> the single shipment object."""
    wait = BOBGO_PAUSE_S - (time.monotonic() - _last_bobgo[0])
    if wait > 0:
        time.sleep(wait)
    q = urllib.parse.urlencode({"tracking_reference": f"GN{order}", "channel": channel})
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{BOBGO_API}?{q}", headers=BOBGO_HEADERS),
                                    timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise Flag(f"Bob Go request failed for GN{order}: {str(e)[:120]}") from None
    finally:
        _last_bobgo[0] = time.monotonic()
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
        raise Flag(f"Bob Go returned {len(data) if isinstance(data, list) else type(data).__name__} "
                   f"shipments for GN{order}, expected exactly 1")
    return data[0]


def read_bobgo(obj: dict, order: str) -> str:
    """Verify the JSON belongs to this order, return the sheet status. Raises Flag otherwise.
    (The shipment-vs-Saral-tracking-ID check stays on the full Saral path, where Saral's ID is read live.)"""
    if (obj.get("order_number") or "").strip() != f"#GN{order}":
        raise Flag(f"Bob Go order '{obj.get('order_number')}' != GN{order}")
    friendly = (obj.get("status_friendly") or "").strip()
    slug = (obj.get("status") or "").strip().lower()
    if slug.replace("-", " ") != friendly.lower():
        raise Flag(f"Bob Go status '{slug}' and status_friendly '{friendly}' disagree")
    return map_tracking_status(friendly)          # unknown -> Flag, nothing written


def _parse_bobgo_time(s: str) -> dt.datetime:
    try:
        t = dt.datetime.fromisoformat((s or "").strip())
    except ValueError:
        raise Flag(f"Bob Go time '{s}' unreadable") from None
    if t.tzinfo is None:
        raise Flag(f"Bob Go time '{s}' has no timezone")
    return t


def delivered_at_from_bobgo(obj: dict) -> dt.datetime:
    """Same value read_delivered_at() gives from the page: the newest 'delivered' event in courier local time
    (= the events list), cross-checked against last_checkpoint_time shown in SA time (= the progress bar)
    and the event's own time_string. Courier time must be SA time (+02:00), else Flag."""
    evs = [c for c in (obj.get("checkpoints") or []) if (c.get("status") or "").lower() == "delivered"]
    if not evs:
        raise Flag("no 'Delivered' event in Bob Go checkpoints")
    ev = max(evs, key=lambda c: _parse_bobgo_time(c.get("time")))
    t = _parse_bobgo_time(ev.get("time"))
    if t.utcoffset() != SA_OFFSET:
        raise Flag(f"delivered event time '{ev.get('time')}' is not South African time")
    found = t.replace(tzinfo=None, second=0, microsecond=0)
    if (ev.get("time_string") or "").strip() != f"{found:%H:%M}":
        raise Flag(f"delivered event time_string '{ev.get('time_string')}' != {found:%H:%M}")
    last = obj.get("last_checkpoint_time") or ""
    if last:
        bar = _parse_bobgo_time(last).astimezone(SA_TZ).replace(tzinfo=None, second=0, microsecond=0)
        if bar != found:
            raise Flag(f"delivery time mismatch: event {found:%d %b %H:%M} vs last checkpoint {bar:%d %b %H:%M}")
    return found


def fast_label(old_label: str, old_status: str, status: str) -> str:
    """Saral is not opened on the fast path, so the 'Saral says X' part can't be recomputed: keep the label as it
    is unless the status changed; then rebuild it from the saved order count, keeping a saved 'Saral says X'
    only if X still differs from the new status (never inventing one)."""
    if status == old_status and old_label:
        return old_label
    parts = (old_label or TRACK_LABEL).split(TRACK_SEP)
    n = next((int(p.split()[1]) for p in parts if re.fullmatch(r"order \d+", p)), 1)
    badge = next((p[len("Saral says "):] for p in parts if p.startswith("Saral says ")), "")
    lbl = tracking_label(status, badge if badge != status else "", n)
    return lbl


def fast_check(r: dict, channel: str, need_date: bool = True) -> dict:
    """Bob Go JSON only. Keeps products / email / IG / name as saved. Raises Flag -> caller falls back to Saral."""
    order = order_from_track_url(r.get("tracking_link", ""))
    if not order:
        raise Flag("no saved GN tracking link")
    obj = fetch_bobgo(order, channel)
    status = read_bobgo(obj, order)
    url = TRACK_URL.format(order=order)
    delivered_at, track_url = "", ""
    if status == "Delivered" and need_date:
        delivered_at = fmt_delivery(delivered_at_from_bobgo(obj))    # Flag -> full check, never a guess
        track_url = url
    return {"status": status, "delivered_at": delivered_at, "track_url": track_url, "tracking_link": url,
            "tracking_label": fast_label(r.get("tracking_label", ""), r.get("status", ""), status),
            "shipment": obj.get("shipment_tracking_reference", ""), "order": order}


def wait_for_order_cards(page: Page, timeout_ms: int = 20000, settle_ms: int = 1500):
    """Saral draws the 'Track your package' heading first and fills in the order
    (badge, products, 'Previously Shipped Products') a moment later. Wait until an
    order card exists AND the card counts stay unchanged for settle_ms."""
    last, stable_since, waited = None, 0, 0
    while waited < timeout_ms:
        now = (track_card(page).count(), ship_card(page).count())
        if now != last:
            last, stable_since = now, waited
        elif any(now) and waited - stable_since >= settle_ms:
            return
        page.wait_for_timeout(250)
        waited += 250


def open_profile(page: Page, profile_url: str):
    page.goto(profile_url)
    if "/dashboard/profile/" not in page.url:
        raise StopRun("Saral login expired - run the login step again.")
    page.get_by_text("Track your package").first.wait_for(state="attached", timeout=30000)
    wait_for_order_cards(page)


def check_profile(page: Page, ctx, profile_url: str, need_date: bool = True) -> dict:
    open_profile(page, profile_url)
    assert_no_saral_popup(page)
    ig = read_ig(page)
    name = read_name(page, handle_from_ig(ig))
    try:
        email, email_note = read_email(page), ""
    except Flag as e:                           # email problem never blocks the status update
        email, email_note = "", f"email not written: {e}"
    cards = track_card(page)
    if cards.count() == 0:                      # nothing shipped yet -> read only, no clicks
        try:
            un = read_unshipped(page)
        except Flag:
            # could be a slow load: reload once, let it settle longer, read again
            open_profile(page, profile_url)
            page.wait_for_timeout(2000)
            wait_for_order_cards(page)
            assert_no_saral_popup(page)
            cards = track_card(page)
            un = None if cards.count() else read_unshipped(page)
    if cards.count() == 0:
        return {"ig_url": ig, "name": name, "status": un["status"], "products": un["products"],
                "saral_badge": un["status"], "note": email_note, "delivered_at": "", "track_url": "",
                "tracking_link": "", "tracking_label": "", "email": email}
    card = cards.last
    badge = read_badge(card)

    link = expect_count(card.get_by_text("Previously Shipped Products"), 1,
                        "'Previously Shipped Products' links in Track card")
    link.click()
    modal = page.locator("div").filter(has_text="Got it, thanks").filter(has_text="Order No.").last
    modal.wait_for(timeout=15000)
    orders = parse_popup(modal.inner_text())
    products = [p for o in orders for p in o["products"]]

    status, note, delivered_at, track_url, tracking_link, tracking_lbl = badge, email_note, "", "", "", ""
    # The user 18 Nov: the order status comes from the courier tracking page, for EVERY shipped creator (any badge).
    # Saral's badge can lag (e.g. still 'In Transit' after delivery): it is only kept as a note when it differs.
    latest_i = max(range(len(orders)), key=lambda k: (orders[k]["created"] or dt.datetime.min, -k))
    latest = orders[latest_i]
    if badge == "To Be Fulfilled":
        # The user 18 Nov: not handed to the courier yet (its tracking page usually doesn't exist) -> keep Saral's
        # 'To Be Fulfilled', no tracking page, no flag
        pass
    elif not latest["tracking_id"]:
        # nothing to verify a tracking page against -> keep Saral's badge, say so (never an unverified page)
        note = (note + "; " if note else "") + (f"no tracking ID on Saral for order #{latest['order']} yet: "
                                                f"status is Saral's badge '{badge}', not the courier's")
    else:
        # opened DIRECTLY by address in a new tab: no click. Verified: Shipment ID == Saral's tracking ID,
        # and an unknown courier status raises Flag (nothing written for this creator).
        tp = ctx.new_page()
        try:
            tp.goto(TRACK_URL.format(order=latest["order"]))
            trk = read_tracking_page(tp, latest["tracking_id"])
        except Flag as e:                       # still nothing written; the report shows what Saral said
            raise Flag(f"{e} (order #{latest['order']}, Saral badge '{badge}')") from None
        finally:
            tp.close()
        status = trk["status"]
        tracking_link = trk["url"]
        tracking_lbl = tracking_label(status, badge, len(orders))
        if badge != status:
            note = (note + "; " if note else "") + f"Saral badge says {badge}, courier says {status}"
        if status == "Delivered" and need_date:
            try:
                delivered_at = fmt_delivery(read_delivered_at(trk["lines"]))
                track_url = trk["url"]
            except Flag as e:
                note = (note + "; " if note else "") + f"delivery date not written: {e}"
    return {"ig_url": ig, "name": name, "status": status, "products": ", ".join(products),
            "saral_badge": badge, "note": note, "delivered_at": delivered_at, "track_url": track_url,
            "tracking_link": tracking_link, "tracking_label": tracking_lbl, "email": email}


# ----------------------------------------------------------------------------- main

# Saral's API uses POST for some READS. Only these read endpoints may be called
# with a non-GET method; every other non-GET request to Saral is BLOCKED.
SARAL_HOSTS = ("api.getsaral.com", "app.getsaral.com")
ALLOWED_SARAL_NON_GET = (
    "/dashboard/v2/column/get/influencers",
    "/dashboard/v2/column/load-more/influencers",
    "/dashboard/v2/inbound/applications",
    "/dashboard/v2/inbound-form/get-conversion-rates",
    "/dashboard/v2/connected-brands",
    "/dashboard/blacklist-influencers",
)
BLOCKED: list[str] = []


def is_saral(url: str) -> bool:
    host = re.sub(r"^https?://([^/:]+).*", r"\1", url)
    return host in SARAL_HOSTS


def guard_requests(ctx):
    def handler(route):
        req = route.request
        if req.method not in ("GET", "HEAD", "OPTIONS") and is_saral(req.url):
            path = re.sub(r"^https?://[^/]+", "", req.url).split("?")[0].rstrip("/")
            if path not in ALLOWED_SARAL_NON_GET:
                BLOCKED.append(f"{req.method} {path}")
                print(f"  [blocked] {req.method} {path}")
                return route.abort()
        return route.continue_()
    ctx.route("**/*", handler)


def _refresh_local(tool):
    """After a real run: rebuild the local data/ files + the app page (tools/learning/reply_queue/refresh_local.py).
    Never fails this tool's run."""
    try:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "learning" / "reply_queue"))
        import refresh_local
        refresh_local.after_run(tool)
    except Exception as e:
        print(f"LOCAL_REFRESH INCOMPLETE after {tool} | {str(e)[:160]}")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # names with emoji/accents
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="write to Google Sheet (default: dry run CSV)")
    ap.add_argument("--headed", action="store_true", help="show the browser")
    ap.add_argument("--limit", type=int, default=0, help="max creators per phase (testing)")
    ap.add_argument("--skip-find", action="store_true")
    ap.add_argument("--skip-status", action="store_true")
    ap.add_argument("--only-missing", action="store_true",
                    help="only check rows missing status or email, or Delivered without a delivery date")
    ap.add_argument("--handles", nargs="*", help="only check these IG handles (status phase)")
    ap.add_argument("--new-only", action="store_true",
                    help="status phase only checks creators added in this run (existing rows untouched)")
    ap.add_argument("--undelivered", action="store_true",
                    help="status phase only checks rows whose status is not Delivered")
    ap.add_argument("--fast", dest="fast", action="store_true", default=True,
                    help="(default) known undelivered orders are read straight from the Bob Go tracking JSON, "
                         "no Saral visit; anything that doesn't verify falls back to the full check")
    ap.add_argument("--no-fast", dest="fast", action="store_false",
                    help="old full path: every row through Saral + the tracking page")
    args = ap.parse_args()

    if not SESSION.exists():
        sys.exit("No saved Saral login. Run the login step first.")
    sheet = GoogleSheet(json.loads(CONFIG.read_text())) if args.live else CsvSheet(DRY_SHEET)

    report = {"started": now_ist(), "mode": "live" if args.live else "dry-run",
              "added": [], "added_profiles": [], "updated": [], "changed": [], "flags": [], "board": {},
              "fast": args.fast, "fast_path": [], "fast_fallback": [], "kept_no_link": []}
    t0 = time.monotonic()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        ctx = browser.new_context(storage_state=str(SESSION), viewport={"width": 1600, "height": 1000},
                                  timezone_id=BROWSER_TZ)
        guard_requests(ctx)
        click_guard.install(ctx)          # browser lock: only the allowed clicks (this file uses 2 of the 3)
        click_guard.lock_python_api()     # script lock: no typing/keys/drag/dblclick
        page = ctx.new_page()
        try:
            # ---- snapshot ONBOARDED
            start_cards = load_all_cards(page, open_board(page))
            start_handles = [c["handle"] for c in start_cards]
            report["board"]["onboarded_at_start"] = len(start_handles)

            # ---- phase 1: find profile links for creators not in the sheet
            if not args.skip_find:
                known = sheet.handles()
                new = [h for h in start_handles
                       if not any(handle_matches(h, k) for k in known)]
                if args.limit:
                    new = new[:args.limit]
                print(f"Find profiles: {len(new)} new creator(s) in ONBOARDED")
                for h in new:
                    try:
                        prof_url, ig, name = find_profile_link(page, h)
                        click_guard.check(StopRun)
                        # never add a repeat: same Saral profile OR same real Instagram handle
                        if sheet.has_profile(prof_url) or (handle_from_ig(ig) and handle_from_ig(ig) in sheet.handles()):
                            print(f"  = {h}: already in sheet, skipped")
                            continue
                        sheet.add(ig, prof_url, name)
                        report["added"].append(h)
                        report["added_profiles"].append(prof_url)
                        print(f"  + {h} ({name})  {prof_url}")
                    except (Flag, PWTimeout) as e:
                        click_guard.check(StopRun)
                        msg = str(e).splitlines()[0]
                        report["flags"].append(f"{h}: {msg}")
                        print(f"  ! {h}: {msg}")

            # ---- phase 2: check status for every row
            if not args.skip_status:
                missing = lambda r: (not r["status"] or not r.get("email")
                                     or (r["status"] == "Delivered" and not r.get("delivered_at")))
                rows = [r for r in sheet.rows if r["profile_url"]
                        and (not args.only_missing or missing(r))
                        and (not args.new_only or r["profile_url"] in report["added_profiles"])
                        and (not args.undelivered or r["status"] != "Delivered")
                        and (not args.handles or handle_from_ig(r["ig_url"]) in
                             {h.lstrip("@").lower() for h in args.handles})]
                if args.limit:
                    rows = rows[:args.limit]
                print(f"Check status: {len(rows)} creator(s)")
                # ---- fast path (the user 18 Nov): known undelivered orders straight from Bob Go, one at a time
                channel = ""
                route = {id(r): fast_route(r) for r in rows} if args.fast else {}
                fast_rows = [r for r in rows if route.get(id(r)) == "bobgo"]
                if fast_rows:
                    try:
                        channel = capture_bobgo_channel(ctx, order_from_track_url(fast_rows[0]["tracking_link"]))
                        report["fast_channel"] = channel
                    except (Flag, PWTimeout) as e:
                        # channel not found -> this run uses the old full path for every row
                        report["flags"].append(f"fast path off for this run: {str(e).splitlines()[0]}")
                        print(f"  ! fast path off: {str(e).splitlines()[0]}")
                        fast_rows, route = [], {}
                kept = [r for r in rows if route.get(id(r)) == "keep"]
                for r in kept:                  # no tracking link, not To Be Fulfilled: status left as it is
                    report["kept_no_link"].append(
                        f"{'@' + handle_from_ig(r['ig_url']) if r['ig_url'] else r['profile_url']}: {r['status']}")
                print(f"  fast path: {len(fast_rows)} row(s), kept (no tracking link): {len(kept)}, "
                      f"Saral path: {len(rows) - len(fast_rows) - len(kept)} row(s)")
                fast_done = {id(r) for r in kept}
                for r in fast_rows:
                    who = "@" + handle_from_ig(r["ig_url"]) if r["ig_url"] else r["profile_url"]
                    try:
                        res = fast_check(r, channel, need_date=not r.get("delivered_at"))
                    except Flag as ex:
                        msg = str(ex).splitlines()[0]
                        report["fast_fallback"].append(f"{who}: {msg}")
                        print(f"  ~ {who}: fast path flagged ({msg}) -> full Saral check")
                        continue
                    old = r["status"]
                    sheet.set(r, status=res["status"], updated=now_ist(),
                              tracking_link=res["tracking_link"], tracking_label=res["tracking_label"])
                    if res["delivered_at"]:
                        sheet.set(r, delivered_at=res["delivered_at"], track_url=res["track_url"])
                    fast_done.add(id(r))
                    report["updated"].append(who)
                    report["fast_path"].append(who)
                    if old and old != res["status"]:
                        report["changed"].append(f"{who}: {old} -> {res['status']} (fast path)")
                    print(f"  = {who}: {res['status']} (fast path, order GN{res['order']}, shipment {res['shipment']})"
                          f"{' | delivered ' + res['delivered_at'] if res['delivered_at'] else ''}"
                          f" | {res['tracking_label']} {res['tracking_link']}")
                rows = [r for r in rows if id(r) not in fast_done]
                for r in rows:
                    who = "@" + handle_from_ig(r["ig_url"]) if r["ig_url"] else r["profile_url"]
                    try:
                        res = check_profile(page, ctx, r["profile_url"],
                                            need_date=not r.get("delivered_at"))
                        click_guard.check(StopRun)
                        old = r["status"]
                        sheet.set(r, ig_url=res["ig_url"], status=res["status"],
                                  products=res["products"], updated=now_ist(),
                                  name=res["name"] or r.get("name", ""))
                        if res["delivered_at"]:
                            sheet.set(r, delivered_at=res["delivered_at"], track_url=res["track_url"])
                        if res["tracking_link"]:          # the user 18 Nov: save the tracking link whenever found
                            sheet.set(r, tracking_link=res["tracking_link"], tracking_label=res["tracking_label"])
                        if res["email"]:
                            sheet.set(r, email=res["email"])
                        report["updated"].append(who)
                        if old and old != res["status"]:
                            report["changed"].append(f"{who}: {old} -> {res['status']}")
                        if res["note"]:
                            report["flags"].append(f"{who}: {res['note']}")
                        print(f"  = {who}: {res['status']} (Saral: {res['saral_badge']})"
                              f"{' | delivered ' + res['delivered_at'] if res['delivered_at'] else ''}"
                              f"{' | ' + res['tracking_label'] + ' ' + res['tracking_link'] if res['tracking_link'] else ''}"
                              f" | {res['products']}")
                    except (Flag, PWTimeout) as e:
                        click_guard.check(StopRun)      # a blocked click must stop the run, not just skip
                        report["flags"].append(f"{who}: {str(e).splitlines()[0]}")
                        print(f"  ! {who}: {str(e).splitlines()[0]}")

            # ---- final check: nobody left ONBOARDED
            end_handles = [c["handle"] for c in load_all_cards(page, open_board(page))]
            missing = [h for h in start_handles if h not in end_handles]
            added_meanwhile = [h for h in end_handles if h not in start_handles]
            report["board"].update(onboarded_at_end=len(end_handles),
                                   left_onboarded=missing, new_during_run=added_meanwhile)
            for h in missing:
                report["flags"].append(f"{h} left ONBOARDED during the run (probably moved manually) - please check")
        except (StopRun, click_guard.ForbiddenAction) as e:
            report["stopped"] = str(e)
            print(f"\nSTOPPED: {e}")
        except Exception as e:
            report["stopped"] = f"unexpected error: {e}"
            traceback.print_exc()
        finally:
            sheet.save()
            if "login expired" not in report.get("stopped", ""):
                ctx.storage_state(path=str(SESSION))   # keep Saral's refreshed login
            browser.close()

    if BLOCKED:
        # Saral's own page-load requests (e.g. profile/update, refresh-log-posts).
        # Blocking them is expected; listed for transparency, not flagged.
        report["blocked_saral_requests"] = len(BLOCKED)
    report["finished"] = now_ist()
    report["seconds"] = round(time.monotonic() - t0)
    LAST_RUN.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n" + json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in report.items()
                             if k != "board"}, indent=1))
    print("Flags:", *report["flags"], sep="\n  ") if report["flags"] else print("No flags.")
    if report["fast_fallback"]:
        print("Fast path fell back to the full check:", *report["fast_fallback"], sep="\n  ")
    print(f"Run time: {report['seconds']} s ({len(report['fast_path'])} row(s) by fast path)")
    print(f"Saved to {'Google Sheet' if args.live else DRY_SHEET}")
    if args.live:                     # real run only: the dry run writes a local CSV, not the sheet
        _refresh_local("orders")


if __name__ == "__main__":
    main()
