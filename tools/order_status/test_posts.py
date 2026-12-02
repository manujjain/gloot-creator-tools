"""Tests for post_check's Gloot matcher. Run: python tools/order_status/test_posts.py"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from post_check import gloot_check, word_match

def P(caption="", usertags=(), coauthors=(), sponsors=()):
    return {"caption": caption, "usertags": list(usertags), "coauthors": list(coauthors), "sponsors": list(sponsors)}

cases = [
    ("exact @ in caption",        P("loving this @glootgirl"),            "yes", True),
    ("photo tag",                 P(usertags=["glootgirl"]),              "yes", True),
    ("collab",                    P(coauthors=["glootgirl"]),             "yes", True),
    ("paid partnership",          P(sponsors=["glootgirl"]),              "yes", True),
    ("glootnu handle",            P("@glootnu ftw"),                      "yes", True),
    ("underscore handle",         P("@gloot_girl"),                       "yes", True),
    ("typo 1 letter @",           P("thanks @glotgirl"),                  "yes", True),
    ("swapped letters @",         P("thanks @glootgril"),                 "yes", True),
    ("hashtag only",              P("#gloot #protein"),                   "yes", False),
    ("word in caption",           P("my Gloot protein water"),            "yes", False),
    ("two words gloot girl",      P("gloot girl era"),                    "yes", False),
    ("zero for o",                P("@gl00tgirl"),                        "yes", True),
    ("glowgirl = maybe only",     P("#glowgirl skincare"),                "maybe", False),
    ("groot = no",                P("I am groot"),                        None, False),
    ("glow = no",                 P("glow up"),                           None, False),
    ("unrelated",                 P("beach day @zara", ["hm"]),           None, False),
    ("empty",                     P(),                                    None, False),
]
fails = 0
for name, post, want, want_tag in cases:
    g = gloot_check(post)
    ok = g["gloot"] == want and (want != "yes" or g["tagged"] == want_tag)
    fails += not ok
    print(("PASS" if ok else "FAIL"), name, "->", g["gloot"], "tagged" if g["tagged"] else "", g["hits"])
print(f"\n{len(cases) - fails} passed, {fails} failed")
sys.exit(1 if fails else 0)
