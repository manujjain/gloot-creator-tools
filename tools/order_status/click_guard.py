"""
Hard click guard for the Saral order checker.

Two locks, independent of how the rest of the code is written:

1. BROWSER LOCK (init script in every page of the context)
   Mouse presses, clicks, double/right/middle clicks, drags, key presses, typing,
   pasting and form submits are cancelled in the capture phase (before the page's
   own code sees them) UNLESS the event lands on one of the ALLOWED TARGETS:
     A. app.getsaral.com/dashboard/relationship:
        the profile icon  .rv-card-user-profile-icon[aria-label="View Full Profile"]
        of a card that sits in the board column titled exactly "onboarded"
     B. app.getsaral.com/dashboard/profile/...:
        "Previously Shipped Products" inside the "Track your package" card
        (NOT the one in the "Ship Free Product" card)
     C. app.getsaral.com/dashboard/profile/...:
        "Track Order" inside the order popup ("Order No." + "Got it, thanks")
   Every other page (glootnu.com tracking page, anything else): no clicks at all.
   Keyboard, typing, drag and submit are blocked everywhere.
   Clicks fired from JavaScript (el.click()) are judged the same way.
   Hovering (mouse move with no button held) is allowed.

2. SCRIPT LOCK (Python)
   Playwright actions that type, press keys, double-click, drag, pick options,
   tick boxes or upload files are replaced with a function that raises
   ForbiddenAction. Only click() and hover() remain - and their clicks still
   have to pass the browser lock.

Any blocked event is recorded; check() raises StopRun so the run ends.
Changing ALLOWED TARGETS means editing this file on purpose and re-running
test_guard.py + audit_run.py.
"""
from playwright.sync_api import Locator, Page, Keyboard, Mouse

GUARD_JS = r"""
(() => {
  if (window.__glootGuard) return;
  window.__glootGuard = true;
  window.__guardBlocked = [];

  const txt = el => ((el && el.innerText) || '').trim();
  const within = (el, max, test) => { for (let i = 0; el && i <= max; i++, el = el.parentElement) if (test(el)) return el; return null; };

  function allowed(t) {
    if (!(t instanceof Element)) return null;
    const host = location.hostname, path = location.pathname;
    if (host !== 'app.getsaral.com') return null;

    // A. profile icon of a card in the ONBOARDED column
    if (path.startsWith('/dashboard/relationship')) {
      const icon = t.closest('.rv-card-user-profile-icon[aria-label="View Full Profile"]');
      if (!icon) return null;
      const col = icon.closest('.relationship-board-column');
      const title = col && col.querySelector('.lane-heading-title');
      return title && txt(title).toLowerCase() === 'onboarded' ? 'profile icon (ONBOARDED)' : null;
    }
    if (!path.startsWith('/dashboard/profile/')) return null;

    // B. 'Previously Shipped Products' in the Track your package card
    const psp = within(t, 4, el => /^\W*Previously Shipped Products\s*$/.test(txt(el)));
    if (psp) {
      const card = within(psp.parentElement, 25, el => /Track your package|Ship Free Product/.test(txt(el)));
      if (card && txt(card).includes('Track your package') && !txt(card).includes('Ship Free Product'))
        return 'Previously Shipped Products (Track card)';
      return null;
    }
    // C. 'Track Order' inside the order popup
    const tr = within(t, 3, el => txt(el) === 'Track Order');
    if (tr) {
      const modal = within(tr.parentElement, 30, el => txt(el).includes('Order No.') && txt(el).includes('Got it, thanks'));
      return modal ? 'Track Order (popup)' : null;
    }
    return null;
  }

  function describe(t) {
    const el = t instanceof Element ? t : null;
    return el ? (el.tagName + ' "' + txt(el).slice(0, 40).replace(/\s+/g, ' ') + '" ' +
                 (el.getAttribute('aria-label') || '') + ' .' + String(el.className || '').slice(0, 50)) : String(t);
  }

  function block(e, why) {
    e.preventDefault();
    e.stopImmediatePropagation();
    e.stopPropagation();
    const rec = {type: e.type, why, target: describe(e.target), url: location.href, trusted: e.isTrusted};
    window.__guardBlocked.push(rec);
    console.log('[GUARD-BLOCKED] ' + JSON.stringify(rec));
    return false;
  }

  const POINTER = ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click', 'touchstart', 'touchend'];
  const ALWAYS_BLOCK = ['dblclick', 'auxclick', 'contextmenu', 'keydown', 'keypress', 'keyup', 'beforeinput',
                        'input', 'change', 'submit', 'reset', 'paste', 'cut', 'drop', 'dragstart', 'dragover', 'select'];

  for (const type of POINTER)
    window.addEventListener(type, e => {
      if (e.button !== undefined && e.button !== 0 && type !== 'touchstart' && type !== 'touchend')
        return block(e, 'non-left button');
      if (!allowed(e.target)) return block(e, 'not an allowed target');
    }, true);
  for (const type of ALWAYS_BLOCK)
    window.addEventListener(type, e => block(e, 'event type never allowed'), true);
  // a mouse move with a button held is a drag
  window.addEventListener('pointermove', e => { if (e.buttons) block(e, 'drag'); }, true);
  window.addEventListener('mousemove', e => { if (e.buttons) block(e, 'drag'); }, true);
})();
"""


class ForbiddenAction(Exception):
    pass


FORBIDDEN = {
    Locator: ["dblclick", "fill", "type", "press", "press_sequentially", "check", "uncheck", "set_checked",
              "select_option", "drag_to", "tap", "set_input_files", "dispatch_event", "clear", "select_text"],
    Page: ["dblclick", "fill", "type", "press", "check", "uncheck", "set_checked", "select_option", "tap",
           "set_input_files", "dispatch_event", "drag_and_drop", "click", "hover"],
    Keyboard: ["down", "up", "press", "type", "insert_text"],
    Mouse: ["click", "dblclick", "down", "up", "wheel"],
}
_locked = False


def lock_python_api():
    """Remove every Playwright action except Locator.click / Locator.hover."""
    global _locked
    if _locked:
        return
    for cls, names in FORBIDDEN.items():
        for name in names:
            def forbidden(*a, _n=f"{cls.__name__}.{name}", **k):
                raise ForbiddenAction(f"{_n}() is not allowed in the Saral checker")
            setattr(cls, name, forbidden)
    _locked = True


BLOCKED_EVENTS: list[str] = []


def install(ctx):
    """Browser lock on every page of this context + collect blocked events."""
    ctx.add_init_script(GUARD_JS)

    def watch(page):
        page.on("console", lambda m: BLOCKED_EVENTS.append(m.text[len("[GUARD-BLOCKED] "):])
                if m.text.startswith("[GUARD-BLOCKED] ") else None)
    for pg in ctx.pages:
        watch(pg)
    ctx.on("page", watch)


def check(exc_cls=RuntimeError):
    """Raise exc_cls if the browser lock had to block anything (something tried to click/type)."""
    if BLOCKED_EVENTS:
        raise exc_cls("Click guard blocked an action - run stopped. " + "; ".join(BLOCKED_EVENTS[:5]))
