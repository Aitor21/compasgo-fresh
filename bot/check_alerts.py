"""Checks bot/alerts.py on small made-up answers from each source. No network.

    python3 bot/check_alerts.py
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import alerts as a

bad, done = [], 0
NOW = dt.datetime(2026, 11, 3, 8, tzinfo=a.UTC)


def same(got, want, what):
    global done
    done += 1
    if got != want:
        bad.append(f"{what}: {got!r}, not {want!r}")


def square(lat, lng, half):
    return [[lng - half, lat - half], [lng + half, lat - half], [lng + half, lat + half],
            [lng - half, lat + half], [lng - half, lat - half]]


def gdacs(kind, level, to, name="", at=(15.8, 80.2), n=1):
    return {"geometry": {"type": "Point", "coordinates": [at[1], at[0]]},
            "properties": {"eventtype": kind, "eventid": n, "eventname": name, "alertlevel": level,
                           "episodealertlevel": level, "fromdate": "2026-11-01T00:00:00", "todate": to,
                           "url": {"geometry": f"shape:{kind}"}}}


def zone(colour, label, day, lat, lng, half):
    return {"geometry": {"type": "Polygon", "coordinates": [square(lat, lng, half)]},
            "properties": {"Class": f"Poly_{colour}", "polygonlabel": label, "polygondate": day}}


SHAPES = {
    "shape:TC": {"features": [
        zone("Green", "60 km/h", "2026-11-03T06:00:00", 16, 80, 3),
        zone("Green", "03/11 06:00", "2026-11-03T06:00:00", 16, 80, 1),
        zone("Red", "03/11 06:00", "2026-11-03T06:00:00", 16, 80, 0.3),
        zone("Green", "03/11 18:00", "2026-11-03T18:00:00", 18, 80, 0),
        zone("Red", "03/11 18:00", "2026-11-03T18:00:00", 18, 80, 0)]},
    "shape:FL": {"features": [
        {"geometry": {"type": "MultiPolygon", "coordinates": [[square(20, 80, 0.2)], [square(21, 80, 1)]]},
         "properties": {"Class": "Poly_Affected"}},
        {"geometry": {"type": "Polygon", "coordinates": [square(0, 0, 9)]}, "properties": {"Class": "Poly_Global"}}]},
    "shape:VO": {"features": []},
}

# A cyclone: circles at each hour and between, a dot taken as a small storm.
storm = a.gdacs_events([gdacs("TC", "Red", "2026-11-03T06:00:00", "MURASU-26")], NOW, SHAPES.get)[0]
same((storm["name"], storm["kind"], storm["level"]), ("Murasu", "cyclone", 3), "a cyclone")
same([(z["at"][0], z["level"], z["from"][8:13]) for z in storm["areas"]],
     [(16, 1, "03T00"), (17, 1, "03T06"), (16, 3, "03T00"), (18, 1, "03T12")], "its hours")
same(storm["areas"][3]["km"], a.POINT_KM, "a position with no wind zone")
same(storm["until"], "2026-11-05T00:00Z", "a day after the last forecast hour")
same(a.gdacs_events([gdacs("TC", "Red", "2026-11-01T00:00:00")], NOW, SHAPES.get), [], "a cyclone gone")

flood = a.gdacs_events([gdacs("FL", "Orange", "2026-11-02T00:00:00")], NOW, SHAPES.get)[0]
same([r["ring"][0] for r in flood["areas"]], [[20, 79], [19.8, 79.8]], "a flood: its own areas, largest first")
same(a.gdacs_events([gdacs("FL", "Green", "2026-11-02T00:00:00")], NOW, SHAPES.get), [], "a small flood")
same(a.gdacs_events([gdacs("DR", "Red", "2026-11-02T00:00:00")], NOW, SHAPES.get), [], "a drought stops no trip")
volcano = a.gdacs_events([gdacs("VO", "Orange", "2026-10-20T00:00:00", "Kanlaon")], NOW, SHAPES.get)[0]
same(volcano["areas"], [{"at": [15.8, 80.2], "km": 50}], "no shape: a circle")


def quake(mag, days_ago, depth=10, alert=None, n="x", lat=40.0):
    return {"id": n, "geometry": {"coordinates": [20.0, lat, depth]}, "properties": {
        "mag": mag, "time": (NOW - dt.timedelta(days=days_ago)).timestamp() * 1000, "alert": alert, "type": "earthquake"}}


def told(*features, raised=()):
    return [(e["id"][5:], e["level"], e["areas"][0]["km"]) for e in a.quakes({"features": features}, raised, NOW)]


same(told(quake(5.4, 1)), [], "a quake that upsets nobody")
same(told(quake(6.5, 1)), [("x", 1, 150)], "a strong one")
same(told(quake(6.5, 9)), [], "a strong one, last week")
same(told(quake(6.5, 9, alert="orange")), [("x", 2, 150)], "one that did damage is told for longer")
same(told(quake(6.4, 1, depth=570)), [], "one 570 km down")
near = gdacs("EQ", "Orange", "2026-11-02T08:00:00", at=(40.1, 20.0))
near["properties"]["fromdate"] = "2026-11-02T08:00:30"
same(told(quake(5.1, 1), raised=[near]), [("x", 2, 25)], "a small one GDACS calls orange")

page = {"base_path": "/foreign-travel-advice/x", "public_updated_at": "2026-12-28T22:15:09Z",
        "details": {"alert_status": ["avoid_all_but_essential_travel_to_parts", "avoid_all_travel_to_parts"]}}
same(a.advice_in(page), {"level": 2, "updated": "2026-12-28", "url": "https://www.gov.uk/foreign-travel-advice/x"}, "advice")
same(a.advice_in({**page, "details": {"alert_status": []}})["level"], 0, "no advice against going")
try:
    a.advice_in({**page, "details": {"alert_status": ["something_new"]}})
    bad.append("a status we do not know was read as no warning")
except ValueError:
    done += 1

ITEM = ("<item><title>{}</title><link>https://wwwnc.cdc.gov/travel/notices/x</link>"
        "<pubDate>Wed, 16 Dec 2026 05:00:00 GMT</pubDate></item>")
notices = a.health_in("".join(ITEM.format(t) for t in (
    "Level 2 - Chikungunya in Cuba", "Level 1 - Global Dengue", "Level 1 - Rocky Mountain Spotted Fever in Mexico",
    "Level 1 - Something in New Mexico and Niger", "Level 2 - Zika in Indonesia")))
same(notices.get("CU"), [{"level": 2, "title": "Chikungunya", "url": "https://wwwnc.cdc.gov/travel/notices/x",
                          "date": "2026-12-16"}], "a notice")
same([n["title"] for n in notices.get("MX", [])], ["Rocky Mountain Spotted Fever"], "New Mexico is not Mexico")
same(a.health_in(ITEM.format("Level 1 - Global Dengue")), {}, "a worldwide notice is nobody's")


# One source down: what it said an hour ago stays, what it said two days ago goes.
def world(down=()):
    def get(url):
        for name, start in (("USGS", a.USGS), ("GDACS", a.GDACS), ("GOV.UK", a.GOVUK)):
            if url.startswith(start) and name in down:
                raise OSError("down")
        if url in SHAPES:
            return SHAPES[url]
        if url == a.USGS:
            return {"features": [quake(6.5, 1)]}
        if "eventlist=TC" in url:
            return {"features": [gdacs("TC", "Red", "2026-11-03T06:00:00", "MURASU-26")]}
        return page if url.startswith(a.GOVUK) else {}
    return get


cdc = lambda _: ITEM.format("Level 2 - Chikungunya in Cuba")
first, failed = a.build({}, NOW, world(), cdc)
same((failed, [e["id"] for e in first["events"]], len(first["advice"])), ([], ["gdacs:TC1", "usgs:x"], 33), "a full read")
hour = NOW + dt.timedelta(hours=1)
again, failed = a.build(first, hour, world(["GDACS"]), cdc)
same((failed, [e["id"] for e in again["events"]]), (["GDACS"], ["gdacs:TC1", "usgs:x"]), "GDACS down for an hour")
same(again["read"]["GDACS"], first["read"]["GDACS"], "and it says when it was last read")
later, _ = a.build(first, NOW + dt.timedelta(hours=26), world(["GDACS"]), cdc)
same([e["id"] for e in later["events"]], ["usgs:x"], "GDACS down for a day")
later, _ = a.build(first, NOW + dt.timedelta(days=3), world(["GOV.UK"]), cdc)
same(len(later["advice"]), 33, "advice stays until it can be read again")
same(a.worth_writing(first, a.build(first, hour, world(), cdc)[0], hour), False, "nothing new, nothing written")
same(a.worth_writing(first, first, NOW + dt.timedelta(hours=6)), True, "the hour it was checked is kept fresh")

print("\n".join(f"FAIL  {b}" for b in bad))
print(f"{done - len(bad)}/{done} checks of the alerts bot pass")
sys.exit(1 if bad else 0)
