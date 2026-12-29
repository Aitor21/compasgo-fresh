# Compasgo freshness data

What has changed on the ground since each country's places were published in
[Compasgo](https://compasgo.com), the offline trip planner: places that closed
for good, places shut for now, places that may have closed, and places whose
opening hours changed.

Written every night by a bot that reads the OpenStreetMap change files
[Geofabrik](https://download.geofabrik.de) publishes for each country. Nobody
edits these files by hand.

## Layout

    places/<CC>/fresh.json

    {
      "version": 1,
      "country": "SI",
      "through": "2026-11-13T21:22:20Z",          last change file read
      "closed": { "<place id>": { "since": "2026-10-18", "why": ["osm:lifecycle"] } },
      "paused": { "<place id>": { "since": "...", "why": ["osm:paused"],
                                  "from": "2027-01-10", "until": "2027-03-01" } },
      "unsure": { "<place id>": { "since": "...", "why": ["osm:deleted"] } },
      "hours":  { "<place id>": { "openFromMin": 630, "lastEntryMin": 1080,
                                  "closedDays": ["Sa", "Su"], "since": "..." } }
    }

`closed` places are no longer offered for new plans. `paused` places are shut
for now, or only between `from` and `until`, either of which may be missing. One
that is shut today is listed under `unsure` as well, for apps that do not read
`paused`. `unsure` places are kept, with a "check before you go". `hours` replace the published opening window, in
minutes after midnight.

## Warnings

    alerts.json

What is happening that a traveller should know, for the whole world in one
file, rewritten through the day by `bot/alerts.py` (`.github/workflows/alerts.yml`),
when GitHub starts it:

    {
      "version": 1,
      "checked": "2026-12-29T04:39Z",             last run
      "read":   { "USGS": "...", ... },           last time each source answered
      "events": [ { "id": "usgs:us7000u727", "kind": "quake", "level": 2, "mag": 7.1,
                    "from": "...", "until": "...", "source": "USGS", "url": "...",
                    "areas": [ { "at": [44.03, 147.61], "km": 222 } ] } ],
      "advice": { "KH": { "level": 1, "updated": "2026-11-18", "url": "..." } },
      "health": { "CU": [ { "level": 2, "title": "Chikungunya", "url": "...", "date": "..." } ] }
    }

`kind` is `quake`, `cyclone`, `flood`, `volcano`, `fire` or `tsunami`; `level`
1 to 3. An area is a circle or a `ring` of points; a cyclone's circles carry
the hours they hold for. `advice.level` is 0 for no warning, 1 and 2 for parts
of a country (all but essential travel, all travel), 3 and 4 for all of it.

These are automatic readings of public feeds. They can be late, wrong or
missing, and they replace no local authority's warning.

## Licence

The warnings come from [GDACS](https://www.gdacs.org) (European Commission and
United Nations), the [US Geological Survey](https://earthquake.usgs.gov) and
the [US CDC](https://wwwnc.cdc.gov/travel/notices) (public domain), and
[GOV.UK](https://www.gov.uk/foreign-travel-advice) (contains public sector
information licensed under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)).
None of them endorses this project. Everything under `places/` is:


Derived from OpenStreetMap data, © OpenStreetMap contributors, available under
the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).
This derived database is available under the same licence.
