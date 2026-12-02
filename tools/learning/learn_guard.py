"""Hard safety lock for the LEARNING agent (reads Saral inbox conversations). Separate from tools/order_status/click_guard.py.

Three independent layers:
1. Browser lock (GUARD_JS): mouse/touch/keyboard events are cancelled in the capture phase unless the target is one of the
   ALLOWED TARGETS below. A DENY list always wins: Delete, Archive, Mark as Unread/Read, any thread-header action button,
   any list row, any reply/compose editor.
2. Script lock (lock_python_api): Playwright methods that type/press/drag/hover-click are disabled; Locator.fill only works on
   the inbox search box; clicks must go through safe_click(), which first asks the page whether the element is allowed.
3. Network lock (install_network_lock): every non-GET request to Saral is aborted. Known page-load extras are tolerated;
   ANY other blocked request (e.g. inbox/read, archive, delete, star) is recorded as unexpected and stops the run.

ALLOWED TARGETS (only on app.getsaral.com/dashboard/inbox):
  filter_icon      : inside .inbox-filter-preview-container
  stage_section    : [role=button] whose .inbox-all-filter-accordion-title text is exactly "Filter by Stage"
  stage_onboarded  : .inbox-filter-by-status-item whose text is exactly "Onboarded"
  close_menu       : the invisible MUI popover backdrop (div.MuiBackdrop-root.MuiBackdrop-invisible)
  next_page        : the LAST .box inside .arrow-pagination-component (the "Older" arrow)
  search_box       : input[placeholder="Search by Name or Email"] (focus/typing only; Enter is blocked)
Never widen this list without the user's explicit yes, then rerun test_learn_guard.py.
"""

GUARD_JS = r"""
(() => {
  if (window.__learnGuardInstalled) return;
  window.__learnGuardInstalled = true;
  const onInbox = () => location.hostname === 'app.getsaral.com' && location.pathname.startsWith('/dashboard/inbox');
  const txt = (el) => (el && (el.innerText || el.textContent) || '').trim();
  const DENY_LABELS = ['delete', 'archive', 'mark as unread', 'mark as read', 'reply', 'reply all', 'forward', 'send', 'star', 'unstar'];

  const denied = (el) => {
    if (!el || !el.closest) return 'no-element';
    const lab = el.closest('[aria-label]');
    if (lab && DENY_LABELS.includes((lab.getAttribute('aria-label') || '').trim().toLowerCase())) return 'deny-label:' + lab.getAttribute('aria-label');
    if (el.closest('.inbox-action-button-container')) return 'thread-action-button';
    if (el.closest('.inbox-email-detail-header-buttons')) return 'thread-header-buttons';
    if (el.closest('.inbox-list-item')) return 'list-row';
    if (el.closest('[contenteditable="true"], textarea, .ql-editor, .ProseMirror')) return 'editor';
    return null;
  };

  const which = (el) => {
    if (!onInbox() || !el || !el.closest || denied(el)) return null;
    if (el.closest('.inbox-filter-preview-container')) return 'filter_icon';
    const acc = el.closest('[role="button"]');
    if (acc) { const t = acc.querySelector('.inbox-all-filter-accordion-title'); if (t && txt(t) === 'Filter by Stage') return 'stage_section'; }
    const st = el.closest('.inbox-filter-by-status-item');
    if (st && txt(st) === 'Onboarded') return 'stage_onboarded';
    if (el.classList && el.classList.contains('MuiBackdrop-root') && el.classList.contains('MuiBackdrop-invisible')) return 'close_menu';
    const box = el.closest('.arrow-pagination-component .box');
    if (box) { const all = box.parentElement.querySelectorAll(':scope > .box'); if (all.length >= 2 && all[all.length - 1] === box) return 'next_page'; }
    if (el.tagName === 'INPUT' && el.getAttribute('placeholder') === 'Search by Name or Email') return 'search_box';
    return null;
  };
  window.__learnWhich = which;
  window.__learnDenied = denied;

  const report = (type, el, why) => {
    const info = type + ' | ' + why + ' | ' + (el && el.tagName) + ' | ' + txt(el).slice(0, 60) + ' | ' + location.pathname;
    (window.__learnBlockedLog = window.__learnBlockedLog || []).push(info);
    try { window.__learnBlocked && window.__learnBlocked(info); } catch (e) {}
  };
  const stop = (e, why) => { e.preventDefault(); e.stopImmediatePropagation(); e.stopPropagation(); report(e.type, e.target, why); };

  const POINTER = ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click', 'touchstart', 'touchend'];
  const ALWAYS = ['dblclick', 'auxclick', 'contextmenu', 'submit', 'reset', 'paste', 'cut', 'drop', 'dragstart', 'dragover', 'select'];
  const KEYS = ['keydown', 'keypress', 'keyup', 'beforeinput', 'input', 'change'];

  POINTER.forEach(t => document.addEventListener(t, e => {
    if (e.button !== undefined && e.button !== 0) return stop(e, 'non-left-button');
    const d = denied(e.target); if (d) return stop(e, d);
    if (!which(e.target)) return stop(e, 'not-allowed-target');
  }, true));
  ALWAYS.forEach(t => document.addEventListener(t, e => stop(e, 'always-blocked'), true));
  KEYS.forEach(t => document.addEventListener(t, e => {
    if (which(e.target) === 'search_box' && !(t.startsWith('key') && e.key === 'Enter')) return;
    stop(e, 'typing-outside-search');
  }, true));
  ['pointermove', 'mousemove'].forEach(t => document.addEventListener(t, e => { if (e.buttons) stop(e, 'drag'); }, true));
})();
"""

BLOCKED_EVENTS: list[str] = []
BLOCKED_REQUESTS: list[str] = []
UNEXPECTED_REQUESTS: list[str] = []

# Saral's own page-load requests that are blocked but harmless (seen on every inbox load).
EXPECTED_BLOCKED = ("/dashboard/blacklist-influencers", "/dashboard/v2/inbound/applications",
                    "/dashboard/v2/inbound-form/get-conversion-rates", "/dashboard/v2/connected-brands")
SARAL = ("app.getsaral.com", "api.getsaral.com")


class Stop(Exception):
    """Raised whenever the lock had to block something it did not expect."""


def install(ctx):
    ctx.expose_binding("__learnBlocked", lambda source, info: BLOCKED_EVENTS.append(info))
    ctx.add_init_script(GUARD_JS)


def install_network_lock(ctx):
    def handler(route):
        r = route.request
        host = r.url.split("/")[2] if "//" in r.url else ""
        if r.method not in ("GET", "HEAD", "OPTIONS") and (host in SARAL or host.endswith(".getsaral.com")):
            path = "/" + r.url.split("/", 3)[3].split("?")[0] if r.url.count("/") >= 3 else r.url
            BLOCKED_REQUESTS.append(f"{r.method} {path}")
            # analytics beacons sent to app.getsaral.com carry the page path url-encoded (start with %2F); harmless
            if not (path in EXPECTED_BLOCKED or path.startswith("/%2F") or "%2Fdashboard%2F" in path):
                UNEXPECTED_REQUESTS.append(f"{r.method} {path} | {(r.post_data or '')[:200]}")
            return route.abort()
        return route.continue_()
    ctx.route("**/*", handler)


def check():
    """Stop the run if anything was blocked that we did not expect."""
    if BLOCKED_EVENTS:
        raise Stop("browser lock blocked: " + " || ".join(BLOCKED_EVENTS[:5]))
    if UNEXPECTED_REQUESTS:
        raise Stop("network lock blocked an unexpected change request: " + " || ".join(UNEXPECTED_REQUESTS[:5]))


def safe_click(locator, expected: str, timeout: int = 30000):
    """Click only if the page itself confirms this element is the expected allowed target."""
    locator.wait_for(state="visible", timeout=timeout)
    if locator.count() != 1:
        raise Stop(f"expected exactly 1 element for {expected}, found {locator.count()}")
    got = locator.evaluate("el => [window.__learnWhich(el), window.__learnDenied(el)]")
    if got[1] or got[0] != expected:
        raise Stop(f"refused to click: wanted {expected}, element is {got[0]} (denied: {got[1]})")
    _ORIG["Locator.click"](locator)
    check()


_ORIG = {}
_locked = False


def lock_python_api():
    """Disable Playwright actions the learning agent never needs; restrict fill to the search box."""
    global _locked
    from playwright.sync_api import Locator, Page, Keyboard, Mouse

    def forbid(name):
        def _f(*a, **k):
            raise Stop(f"script lock: {name} is not allowed for the learning agent")
        return _f

    for cls, names in ((Locator, ["dblclick", "type", "press", "press_sequentially", "check", "uncheck", "set_checked",
                                  "select_option", "drag_to", "tap", "set_input_files", "dispatch_event", "clear",
                                  "select_text", "hover"]),
                       (Page, ["click", "dblclick", "fill", "type", "press", "check", "uncheck", "set_checked",
                               "select_option", "tap", "set_input_files", "dispatch_event", "drag_and_drop", "hover"]),
                       (Keyboard, ["down", "up", "press", "type", "insert_text"]),
                       (Mouse, ["click", "dblclick", "down", "up", "wheel"])):
        for n in names:
            setattr(cls, n, forbid(f"{cls.__name__}.{n}"))

    _ORIG["Locator.click"] = Locator.click
    _ORIG["Locator.fill"] = Locator.fill
    Locator.click = forbid("Locator.click (use safe_click)")

    def fill(self, value, **k):
        if self.evaluate("el => window.__learnWhich(el)") != "search_box":
            raise Stop("script lock: fill is only allowed in the inbox search box")
        return _ORIG["Locator.fill"](self, value, **k)
    Locator.fill = fill
    _locked = True
