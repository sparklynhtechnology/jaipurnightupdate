#!/usr/bin/env python3
"""Jaipur Night Update – site builder.

data/stories.json + data/events.json (+ Google Sheet) se index.html mein
static HTML bana deta hai, taaki Google ko content bina JavaScript ke dikhe.
Saath mein Event schema (JSON-LD) aur sitemap ki date bhi update karta hai.

Chalao:  python3 tools/build.py          (sheet ke saath)
         python3 tools/build.py --offline (sheet ke bina)
"""
import csv, html, io, json, re, sys, urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHEET_ID = "14CfuJcLMTHuxS1LROnQIdE2ZkBEomhnSFfiy4bC9DT8"
SITE = "https://jaipurnightupdate.in/"
IG = "https://www.instagram.com/jaipurnightupdate/"
MON = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
TODAY = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()
esc = lambda s: html.escape(str(s or ""), quote=True)


def parse_date(s):
    s = str(s or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s)
    if m:
        return date(int(m[3]), int(m[2]), int(m[1]))
    return None


def sheet_events():
    if "--offline" in sys.argv:
        return []
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv"
    try:
        txt = urllib.request.urlopen(url, timeout=20).read().decode("utf-8")
    except Exception as e:  # sheet na mile to json se kaam chalao
        print("sheet skip:", e)
        return []
    rows = list(csv.reader(io.StringIO(txt)))[1:]
    out = []
    for r in rows:
        r = (r + [""] * 6)[:6]
        if any(c.strip() for c in r):
            out.append(dict(zip(["start", "end", "title", "venue", "note", "url"], [c.strip() for c in r])))
    return out


def key(e):
    t = re.sub(r"[^a-z0-9]", "", e["title"].lower())[:14]
    return (e["start"], t)


def load_events():
    data = json.loads((ROOT / "data/events.json").read_text("utf-8"))
    status = data.get("status", [])
    merged = {}
    for e in data["events"] + sheet_events():  # sheet ki row json ko override karti hai
        if e.get("title") and parse_date(e.get("start")):
            merged[key(e)] = {**merged.get(key(e), {}), **{k: v for k, v in e.items() if v}}
    evs = []
    for e in merged.values():
        s, en = parse_date(e["start"]), parse_date(e.get("end"))
        st = next((x for x in status if re.search(x["match"], e["title"], re.I)), None)
        if (en or s) >= TODAY or st:
            evs.append({**e, "_s": s, "_e": en, "_st": st})
    return sorted(evs, key=lambda x: x["_s"])


def render_events(evs):
    if not evs:
        return '<p class="lead">Naye events jaldi aa rahe hain. Updates ke liye Instagram follow karo.</p>'
    out = []
    for x in evs:
        s, e, st = x["_s"], x["_e"], x["_st"]
        if e and e > s:
            d = f"{s.day}–{e.day}" if e.month == s.month else f"{s.day}+"
        else:
            d = f"{s.day:02d}"
        yr = f" {s.year}" if s.year != TODAY.year else ""
        title = esc(x["title"])
        if x.get("url"):
            title = f'<a href="{esc(x["url"])}" rel="noopener" style="color:inherit">{title}</a>'
        if st:
            title += f' <span class="badge">{esc(st["label"])}</span>'
        meta = " · ".join(esc(v) for v in [x.get("venue"), st["note"] if st else x.get("note")] if v)
        out.append(f'<div class="ev{" off" if st else ""}"><time>{esc(d)}<small>{MON[s.month-1]}{yr}</small></time>'
                   f'<div><h3>{title}</h3><p>{meta}</p></div></div>')
    return "\n".join(out)


def events_ld(evs):
    items = []
    for x in evs:
        st = x["_st"]
        venue = x.get("venue") or "Jaipur"
        ev = {"@type": "Event", "name": x["title"], "startDate": x["_s"].isoformat(),
              "eventStatus": "https://schema.org/" + (st["schema"] if st else "EventScheduled"),
              "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
              "location": {"@type": "Place", "name": venue.split(",")[0],
                           "address": {"@type": "PostalAddress", "streetAddress": venue,
                                       "addressLocality": "Jaipur", "addressRegion": "Rajasthan", "addressCountry": "IN"}},
              "url": x.get("url") or SITE + "#events"}
        if x["_e"]:
            ev["endDate"] = x["_e"].isoformat()
        if x.get("note") and not st:
            ev["description"] = x["note"]
        items.append(ev)
    return json.dumps({"@context": "https://schema.org", "@graph": items}, ensure_ascii=False)


def render_stories(stories):
    return "\n".join(
        f'<a class="card story" href="{esc(s.get("url") or IG)}" rel="noopener"><span class="tag">{esc(s["tag"])}</span>'
        f'<h3>{esc(s["title"])}</h3><p>{esc(s["text"])}</p></a>' for s in stories)


def between(text, name, inner):
    pat = re.compile(rf"(<!--{name}:START-->)(.*?)(<!--{name}:END-->)", re.S)
    assert pat.search(text), name + " marker missing"
    return pat.sub(lambda m: m[1] + "\n" + inner + "\n" + m[3], text)


def main():
    idx = ROOT / "index.html"
    old = idx.read_text("utf-8")
    stories = json.loads((ROOT / "data/stories.json").read_text("utf-8"))
    evs = load_events()
    new = between(old, "STORIES", render_stories(stories))
    new = between(new, "EVENTS", render_events(evs))
    new = re.sub(r'(<script type="application/ld\+json" id="events-ld">)(.*?)(</script>)',
                 lambda m: m[1] + events_ld(evs) + m[3], new, flags=re.S)
    changed = new != old
    if changed:
        idx.write_text(new, "utf-8")
    sm = ROOT / "sitemap.xml"
    smt = sm.read_text("utf-8")
    if changed or "--touch" in sys.argv:
        smt = re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{TODAY.isoformat()}</lastmod>", smt)
        sm.write_text(smt, "utf-8")
    print(f"stories={len(stories)} events={len(evs)} changed={changed}")


if __name__ == "__main__":
    main()
