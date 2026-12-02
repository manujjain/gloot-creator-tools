"""Offline tests for story_check helpers. Run: python tools/order_status/test_story.py"""
import sys, pathlib, datetime as dt
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import story_check as sc
import check_orders as co

passed = failed = 0


def check(name, got, expect):
    global passed, failed
    ok = got == expect
    passed += ok
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> got {got!r}, expected {expect!r}"))


UTC = dt.timezone.utc
# Instagram gives UTC; sheet shows IST
check("UTC -> IST label", sc.fmt_ist(dt.datetime(2026, 11, 5, 8, 45, tzinfo=UTC)), "05 Nov 2026, 2:15PM IST")
check("IST midnight", sc.fmt_ist(dt.datetime(2026, 11, 5, 18, 30, tzinfo=UTC)), "06 Nov 2026, 12:00AM IST")
check("label round trip", sc.parse_ist("05 Nov 2026, 2:15PM"), dt.datetime(2026, 11, 5, 14, 15, tzinfo=sc.IST))

# Friday-Thursday weeks, by IST date
fri = dt.date(2026, 10, 30)
for d, exp in [((2026, 10, 30, 0, 5), fri), ((2026, 11, 5, 23, 59), fri), ((2026, 11, 6, 0, 0), dt.date(2026, 11, 6)),
               ((2026, 11, 2, 12, 0), fri)]:
    check(f"week of {d}", sc.week_start(dt.datetime(*d, tzinfo=sc.IST)), exp)
check("Thu 11:30PM IST stays in its week (UTC is still Thu 6PM)",
      sc.week_start(dt.datetime(2026, 11, 5, 18, 0, tzinfo=UTC)), fri)
check("Fri 12:30AM IST is next week (UTC still Thursday)",
      sc.week_start(dt.datetime(2026, 11, 5, 19, 0, tzinfo=UTC)), dt.date(2026, 11, 6))
check("week label", sc.week_label(fri), "30 Oct - 5 Nov 2026")

# delivery date from the main tab (SA time, no year)
now = dt.datetime(2026, 11, 5, 18, 0, tzinfo=sc.SAST)
check("delivery parse", sc.parse_delivery("5 Nov, 10:48AM", now), dt.datetime(2026, 11, 5, 10, 48, tzinfo=sc.SAST))
check("delivery last year (Dec seen in Jan)",
      sc.parse_delivery("30 Dec, 9:00AM", dt.datetime(2027, 1, 2, tzinfo=sc.SAST)).year, 2026)
check("delivery blank", sc.parse_delivery("", now), None)
check("watch window end", sc.fmt_sa(sc.parse_delivery("5 Nov, 10:48AM", now) + dt.timedelta(days=4)), "9 Nov, 10:48AM")

# story cells: written, read back, de-duplicated
posted = dt.datetime(2026, 11, 5, 8, 45, tzinfo=UTC)
cell = co.hyperlink("https://drive.google.com/file/d/x/view", sc.cell_label(posted, "4023678697093217797", True))
got = sc.parse_cells([cell, co.hyperlink("u", sc.cell_label(posted, "4023655581646662667", False))])
check("cells parsed", [(g["id"], g["tag"]) for g in got],
      [("4023678697093217797", "tagged"), ("4023655581646662667", "not tagged")])
check("cell time back to IST", got[0]["posted"], dt.datetime(2026, 11, 5, 14, 15, tzinfo=sc.IST))
check("repost cell (no tag part)", sc.parse_cells([sc.cell_label(posted, "4023587579127001675")])[0]["id"],
      "4023587579127001675")
check("junk cell ignored", sc.parse_cells(["hello", ""]), [])


class FakeTabs(sc.Tabs):
    def __init__(self):
        self.dry = True
        self.values = {sc.STORY_TAB: [sc.STORY_HEAD, ["a", "b"]], sc.REPOST_TAB: [sc.REPOST_HEAD, ["a", "b"]],
                       sc.WEEK_TAB: [sc.WEEK_HEAD]}
        self.updates = {k: [] for k in self.values}


t = FakeTabs()
rec = {"row": 2, "id": "4023678697093217797", "posted": posted.isoformat(), "tagged": True,
       "shot": "x.png", "handle": "t.ha.nd.o"}
store = lambda p, sub: "https://drive/x"
sc.add_story(t, rec, store)
sc.add_story(t, rec, store)                       # same id again (second run)
sc.add_story(t, {**rec, "id": "4023678752348980741"}, store)
check("same story id never added twice", len(t.cells_from(sc.STORY_TAB, 2, sc.STORY_FIRST)), 2)
check("first story lands in column L", t.row(sc.STORY_TAB, 2)[11].startswith("=HYPERLINK"), True)
sc.recount(t)
check("story count", t.row(sc.STORY_TAB, 2)[5], "2")
check("weekly row", t.values[sc.WEEK_TAB][1][:7], ["30 Oct - 5 Nov 2026", 2, 2, 0, 1, 0, 0])

# --- reshares: shown in the row, never counted
sc.add_story(t, {**rec, "id": "4023872636559584100", "reshare": "story of @glootgirl"}, store)
check("reshare cell is labelled reshare",
      sc.parse_cells(t.cells_from(sc.STORY_TAB, 2, sc.STORY_FIRST))[-1]["tag"], "reshare")
sc.recount(t)
check("reshare not in story count", t.row(sc.STORY_TAB, 2)[sc.C_COUNT - 1], "2")
check("reshare in Reshares column", t.row(sc.STORY_TAB, 2)[sc.C_RESHARES - 1], "1")
check("weekly: stories 2, reshares 1 (not counted)", t.values[sc.WEEK_TAB][1][:7],
      ["30 Oct - 5 Nov 2026", 2, 2, 0, 1, 0, 1])
sc.relink(t, sc.STORY_TAB, 2, sc.STORY_FIRST, "4023678697093217797", "https://drive/video.mp4")
check("relink keeps label, changes file", co.url_from_cell(t.row(sc.STORY_TAB, 2)[11]), "https://drive/video.mp4")

# --- reshare detection from Instagram's data (real sticker data from Zunaidra's stories)
own = {"story_bloks_stickers": [{"x": 0.787, "y": 0.941, "width": 0.394, "height": 0.060,
       "bloks_sticker": {"sticker_data": {"ig_mention": {"username": "glootgirl"}}}}]}
reshared = {"story_bloks_stickers": [
    {"x": 0.5, "y": 0.5, "width": 0.5, "height": 0.5, "bloks_sticker": {"sticker_data": {"ig_mention": {"username": "glootgirl"}}}},
    {"x": 0.5, "y": 0.50020832, "width": 0.5, "height": 0.5, "bloks_sticker": {"sticker_data": {"ig_mention": {"username": "zunaidra_b"}}}}]}
check("own story with @glootgirl tag is NOT a reshare", sc.reshare_kind(own), None)
check("resharing glootgirl's repost IS a reshare", sc.reshare_kind(reshared), "story of @glootgirl")
check("reshared someone's story (Instagram label)", sc.reshare_kind({"reshared_story_media_author": {"username": "LivOnBree"}}),
      "story of @livonbree")
check("shared a feed post", sc.reshare_kind({"story_feed_media": [{"x": 1}]}), "shared post")
check("centred sticker of ANOTHER account is not a glootgirl reshare",
      sc.reshare_kind({"story_bloks_stickers": [{"x": 0.5, "y": 0.5, "width": 0.5, "height": 0.5,
       "bloks_sticker": {"sticker_data": {"ig_mention": {"username": "someone"}}}}]}), None)

# --- original file choice
check("video story -> .mp4 (largest)", sc.media_url({"media_type": 2, "video_versions": [
    {"url": "small", "width": 480, "height": 854}, {"url": "big", "width": 720, "height": 1280}]}), ("big", ".mp4"))
check("video without sizes -> first listed", sc.media_url({"media_type": 2, "video_versions": [{"url": "a"}, {"url": "b"}]}), ("a", ".mp4"))
check("photo story -> largest .jpg", sc.media_url({"media_type": 1, "image_versions2": {"candidates": [
    {"url": "s", "width": 320, "height": 568}, {"url": "L", "width": 1179, "height": 2096}]}}), ("L", ".jpg"))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
