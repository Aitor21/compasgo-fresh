"""What is happening in the world that a traveller should know, in one small file.

    python3 bot/alerts.py            # rewrites alerts.json when something changed

Every hour (.github/workflows/alerts.yml) this reads public feeds that need no
key and writes alerts.json, which the Compasgo app reads through the jsDelivr
CDN. The file is the same for everybody and covers the whole world, so asking
for it tells nobody where a traveller is going: which warnings touch a trip is
worked out on the phone.

  events   cyclones, floods, volcanoes, fires and tsunamis from GDACS (European
           Commission and UN); earthquakes from the US Geological Survey
  advice   whether the UK government advises against travel to a country
           (GOV.UK, Open Government Licence v3)
  health   outbreak notices by country (US CDC)

Only facts are kept - what, where, how strong, when, and the official page.
The words a traveller reads are the app's own, in their language.

An event has `areas`: a `ring` of [lat, lng] or a circle `at` + `km`. A
cyclone's circles carry the hours they hold for and their own level.

A source that does not answer keeps what it said last time, with the hour it
was last read under `read`, so the app can say how old it is or say nothing.
Standard library only.
"""
import datetime as dt
import html
import json
import math
import os
import re
import sys
import urllib.request

UA = "compasgo-alerts/1.0"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "alerts.json")
UTC = dt.timezone.utc

USGS = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_month.geojson"
GDACS = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?"
GOVUK = "https://www.gov.uk/api/content/foreign-travel-advice/"
CDC = "https://wwwnc.cdc.gov/travel/rss/notices.xml"

# The countries the app plans, and GOV.UK's name for each. No GOV.UK page: GB.
COUNTRIES = {
    "JP": "japan", "CN": "china", "KR": "south-korea", "TW": "taiwan", "TH": "thailand", "VN": "vietnam",
    "KH": "cambodia", "IT": "italy", "ES": "spain", "PT": "portugal", "FR": "france", "NL": "netherlands",
    "CH": "switzerland", "DK": "denmark", "AT": "austria", "DE": "germany", "BE": "belgium",
    "CZ": "czech-republic", "PL": "poland", "HU": "hungary", "SK": "slovakia", "SI": "slovenia",
    "HR": "croatia", "GB": None, "IE": "ireland", "GR": "greece", "TR": "turkey", "AL": "albania",
    "RO": "romania", "AU": "australia", "NZ": "new-zealand", "MX": "mexico", "CU": "cuba", "AR": "argentina",
}
# As the CDC writes them in a notice's title.
CDC_NAMES = {
    "JP": "Japan", "CN": "China", "KR": "South Korea", "TW": "Taiwan", "TH": "Thailand", "VN": "Vietnam",
    "KH": "Cambodia", "IT": "Italy", "ES": "Spain", "PT": "Portugal", "FR": "France", "NL": "Netherlands",
    "CH": "Switzerland", "DK": "Denmark", "AT": "Austria", "DE": "Germany", "BE": "Belgium",
    "CZ": "Czech Republic|Czechia", "PL": "Poland", "HU": "Hungary", "SK": "Slovakia", "SI": "Slovenia",
    "HR": "Croatia", "GB": "United Kingdom", "IE": "Ireland", "GR": "Greece", "TR": "Turkey|Türkiye",
    "AL": "Albania", "RO": "Romania", "AU": "Australia", "NZ": "New Zealand", "MX": "Mexico", "CU": "Cuba",
    "AR": "Argentina",
}

KINDS = {"TC": "cyclone", "FL": "flood", "VO": "volcano", "WF": "fire", "TS": "tsunami"}
# Days an event is still told after its source last had it going on.
LINGERS = {"cyclone": 1, "flood": 4, "volcano": 21, "fire": 3, "tsunami": 1}
LEVEL = {"green": 1, "yellow": 2, "orange": 2, "red": 3}
SLOW_HOURS = 6          # advice and health change by the week, not the hour
KEEP_HOURS = 24         # a source silent for longer than this has nothing to say
QUAKE_DAYS = {1: 5, 2: 14, 3: 30}
MAX_RINGS = 24
POINT_KM = 120          # a cyclone forecast that gives a position and no wind zone


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_json(url):
    raw = fetch(url)
    return json.loads(raw) if raw.strip() else {}   # GDACS answers "none" with an empty 204


def when(s):
    """A source's timestamp as UTC; GDACS writes no zone and means UTC."""
    d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def stamp(d):
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def distance(a, b):
    la, lb = math.radians(a[0]), math.radians(b[0])
    dlng = math.radians(a[1] - b[1])
    c = math.sin(la) * math.sin(lb) + math.cos(la) * math.cos(lb) * math.cos(dlng)
    return 6371 * math.acos(max(-1, min(1, c)))


# ---------------------------------------------------------------- shapes

def simplify(points, tol):
    """Douglas-Peucker on a list of [lat, lng], without recursion."""
    if len(points) < 4:
        return points
    keep = {0, len(points) - 1}
    # A closed ring starts where it ends; split it at the point furthest away.
    if points[0] == points[-1]:
        keep.add(max(range(len(points)), key=lambda i: math.dist(points[0], points[i])))
    ends = sorted(keep)
    todo = list(zip(ends, ends[1:]))
    while todo:
        a, b = todo.pop()
        (ay, ax), (by, bx) = points[a], points[b]
        length = math.hypot(by - ay, bx - ax) or 1e-12
        far, at = 0, None
        for i in range(a + 1, b):
            y, x = points[i]
            off = abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / length
            if off > far:
                far, at = off, i
        if at is not None and far > tol:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return [points[i] for i in sorted(keep)]


def area_of(ring):
    return abs(sum(a[1] * b[0] - b[1] * a[0] for a, b in zip(ring, ring[1:]))) / 2


def rings(geometry, tol):
    """The outer rings of a GeoJSON (Multi)Polygon as small [[lat, lng], ...] lists, largest first."""
    kind, coords = geometry.get("type"), geometry.get("coordinates") or []
    polys = [coords] if kind == "Polygon" else coords if kind == "MultiPolygon" else []
    out = []
    for poly in polys:
        if not poly or len(poly[0]) < 4:
            continue
        ring = simplify([[p[1], p[0]] for p in poly[0]], tol)
        if len(ring) >= 4:
            out.append([[round(y, 2), round(x, 2)] for y, x in ring])
    return sorted(out, key=area_of, reverse=True)


# ---------------------------------------------------------------- earthquakes

def shaking_km(mag, depth):
    """How far from the epicentre a quake is likely to have upset travel.

    A rule of thumb, not a shaking map: about 45 km for magnitude 5.5, 150 for
    6.5, 330 for 7.5, less for a deep one.
    """
    km = {5: 25, 5.5: 45, 6: 85, 6.5: 150, 7: 230, 7.5: 330, 8: 450}[max(5, min(8, math.floor(mag * 2) / 2))]
    return round(max(0, km ** 2 - (max(0, depth - 20)) ** 2) ** 0.5)


def quakes(doc, gdacs, now):
    """USGS quakes that matter to a trip. GDACS raises the level of one it calls orange or red."""
    raised = [(when(p["fromdate"]), LEVEL[p["alertlevel"].lower()], f["geometry"]["coordinates"])
              for f in gdacs for p in [f["properties"]] if p["eventtype"] == "EQ"]
    out = []
    for f in doc.get("features", []):
        p, (lng, lat, depth) = f["properties"], f["geometry"]["coordinates"][:3]
        mag, at = p.get("mag") or 0, dt.datetime.fromtimestamp(p["time"] / 1000, UTC)
        level = LEVEL.get(p.get("alert") or "green", 1)
        for t, lv, c in raised:
            if abs((t - at).total_seconds()) < 180 and distance((lat, lng), (c[1], c[0])) < 150:
                level = max(level, lv)
        km = shaking_km(mag, depth or 0)
        until = at + dt.timedelta(days=QUAKE_DAYS[level])
        if p.get("type") != "earthquake" or (mag < 5.5 and level < 2) or km < 20 or until < now:
            continue
        out.append({"id": f"usgs:{f['id']}", "kind": "quake", "level": level, "mag": round(mag, 1),
                    "from": stamp(at), "until": stamp(until), "source": "USGS",
                    "url": f"https://earthquake.usgs.gov/earthquakes/eventpage/{f['id']}",
                    "areas": [{"at": [round(lat, 2), round(lng, 2)], "km": km}]})
    return out


# ---------------------------------------------------------------- GDACS

def cyclone_areas(shape):
    """Where the strong wind is at each forecast hour, as circles.

    GDACS draws a zone per forecast hour (labelled "03/11 18:00") for each of
    60, 90 and 120 km/h. A forecast that gives no wind zone draws a dot, which
    is taken as POINT_KM of the weakest. The way between two hours has its own
    circles, or a fast storm would jump over a town.
    """
    steps = {}
    for f in shape.get("features", []):
        p = f["properties"]
        m = re.fullmatch(r"Poly_(Green|Orange|Red)", p.get("Class") or "")
        if not m or not p.get("polygondate") or not re.match(r"\d\d/\d\d ", p.get("polygonlabel") or ""):
            continue
        ring = f["geometry"]["coordinates"][0]
        lngs, lats = [c[0] for c in ring], [c[1] for c in ring]
        at = ((min(lats) + max(lats)) / 2, (min(lngs) + max(lngs)) / 2)
        km = max(distance(at, (c[1], c[0])) for c in ring)
        level = LEVEL[m[1].lower()]
        if km > 5 or level == 1:
            steps.setdefault(when(p["polygondate"]), {})[level] = (at, km if km > 5 else POINT_KM)
    out = []
    times = sorted(steps)

    def add(t, half, level, at, km):
        out.append({"from": stamp(t - half), "until": stamp(t + half), "level": level,
                    "at": [round(at[0], 2), round(at[1], 2)], "km": round(km)})
    for t, after in zip(times, times[1:] + [None]):
        for level, (at, km) in sorted(steps[t].items()):
            add(t, dt.timedelta(hours=6), level, at, km)
            there = steps[after].get(level) if after else None
            if there and abs(there[0][1] - at[1]) < 90:
                add(t + (after - t) / 2, (after - t) / 2, level,
                    [(x + y) / 2 for x, y in zip(at, there[0])], (km + there[1]) / 2)
    return out


def gdacs_events(listed, now, shape_of):
    out = []
    for f in listed:
        p = f["properties"]
        kind = KINDS.get(p["eventtype"])
        if not kind:
            continue
        last = when(p["todate"])
        if last + dt.timedelta(days=LINGERS[kind]) < now:
            continue
        level = LEVEL.get((p.get("episodealertlevel") or p["alertlevel"]).lower(), 1)
        if kind != "cyclone":
            level = max(level, LEVEL.get(p["alertlevel"].lower(), 1))
            if level < 2:
                continue
        lng, lat = f["geometry"]["coordinates"][:2]
        shape = shape_of(p["url"]["geometry"])
        if kind == "cyclone":
            areas = cyclone_areas(shape)
        else:
            areas = [{"ring": r} for g in shape.get("features", [])
                     if g["properties"].get("Class") in ("Poly_Affected", "Poly_area", "Poly_Circle")
                     for r in rings(g["geometry"], 0.03)]
            areas = areas[:MAX_RINGS]
        if not areas:
            areas = [{"at": [round(lat, 2), round(lng, 2)], "km": 200 if kind == "cyclone" else 50}]
        until = max([when(a["until"]) for a in areas if "until" in a] or [last]) + dt.timedelta(days=LINGERS[kind])
        name = re.sub(r"-\d\d$", "", p.get("eventname") or "").strip().title() if kind in ("cyclone", "volcano") else ""
        out.append({"id": f"gdacs:{p['eventtype']}{p['eventid']}", "kind": kind, "level": level,
                    **({"name": name} if name else {}), "from": stamp(when(p["fromdate"])), "until": stamp(until),
                    "source": "GDACS",
                    "url": f"https://www.gdacs.org/report.aspx?eventtype={p['eventtype']}&eventid={p['eventid']}",
                    "areas": areas})
    return out


# ---------------------------------------------------------------- advice and health

ADVISED = {"avoid_all_travel_to_whole_country": 4, "avoid_all_but_essential_travel_to_whole_country": 3,
           "avoid_all_travel_to_parts": 2, "avoid_all_but_essential_travel_to_parts": 1}


def advice_in(page):
    """{level, updated, url} from a GOV.UK page: 0 no warning, 1-2 parts of the country, 3-4 all of it."""
    said = page["details"].get("alert_status") or []
    unknown = [s for s in said if s not in ADVISED]
    if unknown:
        raise ValueError(f"GOV.UK says something new: {unknown}")
    return {"level": max([ADVISED[s] for s in said] or [0]), "updated": page["public_updated_at"][:10],
            "url": "https://www.gov.uk" + page["base_path"]}


def health_in(xml):
    """{iso: [{level, title, url, date}]} from the CDC's notices; worldwide ones are left out."""
    out = {}
    for item in re.findall(r"(?s)<item>(.*?)</item>", xml):
        get = lambda tag: html.unescape((re.search(rf"(?s)<{tag}>(.*?)</{tag}>", item) or [0, ""])[1]).strip()
        m = re.match(r"Level (\d) - (.+?) in (.+)", get("title"))
        if not m or not get("link").startswith("https://wwwnc.cdc.gov/"):
            continue
        for iso, names in CDC_NAMES.items():
            if re.search(rf"(?<!New )\b(?:{names})\b", m[3]):
                date = dt.datetime.strptime(get("pubDate")[5:16], "%d %b %Y").date().isoformat()
                out.setdefault(iso, []).append({"level": int(m[1]), "title": m[2], "url": get("link"), "date": date})
    for notices in out.values():
        notices.sort(key=lambda n: (-n["level"], n["title"]))
    return dict(sorted(out.items()))


# ---------------------------------------------------------------- the file

def build(old, now, get=fetch_json, text=lambda u: fetch(u).decode("utf-8")):
    read = dict(old.get("read") or {})
    failed = []

    def ask(name, fresh_enough_h, work, before):
        """What `work` finds, or what was there `before` when it is recent enough or cannot be asked."""
        age = (now - when(read[name])).total_seconds() / 3600 if name in read else 1e9
        if age < fresh_enough_h:
            return before
        try:
            found = work()
            read[name] = stamp(now)
            return found
        except Exception as e:                      # one source down must not cost the others their hour
            print(f"::warning::{name}: {type(e).__name__}: {e}")
            failed.append(name)
            return before if age < KEEP_HOURS or name in ("GOV.UK", "CDC") else type(before)()

    def ours(source):
        return [e for e in old.get("events") or [] if e["source"] == source and when(e["until"]) >= now]

    listed = []

    def from_gdacs():
        span = f"&fromdate={(now - dt.timedelta(days=21)).date()}&todate={(now + dt.timedelta(days=1)).date()}"
        listed.extend(get(GDACS + "eventlist=TC&alertlevel=green;orange;red" + span).get("features", []))
        seen = {f["properties"]["eventid"] for f in listed}
        for kind in ("EQ", "FL", "VO", "WF", "TS"):
            listed.extend(f for f in get(GDACS + f"eventlist={kind}&alertlevel=orange;red").get("features", [])
                          if f["properties"]["eventid"] not in seen)
        return gdacs_events(listed, now, get)

    gd = ask("GDACS", 0, from_gdacs, ours("GDACS"))
    us = ask("USGS", 0, lambda: quakes(get(USGS), listed, now), ours("USGS"))

    def from_govuk():
        said, silent = dict(old.get("advice") or {}), []
        for iso, slug in COUNTRIES.items():
            if not slug:
                continue
            try:
                said[iso] = advice_in(get(GOVUK + slug))
            except Exception as e:                  # one page moved: the others are still read
                silent.append(f"{iso} ({e})")
        if silent:
            print(f"::warning::GOV.UK said nothing for {', '.join(silent)}")
        if len(silent) > 5:
            raise OSError("too many pages missing")
        return said

    advice = ask("GOV.UK", SLOW_HOURS, from_govuk, old.get("advice") or {})
    health = ask("CDC", SLOW_HOURS, lambda: health_in(text(CDC)), old.get("health") or {})
    events = sorted(gd + us, key=lambda e: (-e["level"], e["from"], e["id"]))
    return {"version": 1, "checked": stamp(now), "read": dict(sorted(read.items())),
            "events": events, "advice": advice, "health": health}, failed


def worth_writing(old, new, now):
    """Something changed, or the hour it was checked is six hours old: the app reads that hour."""
    same = all(old.get(k) == new.get(k) for k in ("version", "events", "advice", "health"))
    return not same or now - when(old["checked"]) >= dt.timedelta(hours=6)


def main():
    now = dt.datetime.now(UTC)
    old = {}
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f)
    new, failed = build(old, now)
    kinds = {}
    for e in new["events"]:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    print(f"{len(new['events'])} events {kinds}; advice for {len(new['advice'])} countries, "
          f"health notices for {len(new['health'])}; failed: {', '.join(failed) or 'none'}")
    if worth_writing(old, new, now):
        with open(OUT, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(new, ensure_ascii=False, separators=(",", ":")) + "\n")
        print(f"wrote {os.path.getsize(OUT) / 1024:.0f} KB")
    else:
        print("nothing new")
    return 1 if len(failed) == 4 else 0


if __name__ == "__main__":
    sys.exit(main())
