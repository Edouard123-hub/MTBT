"""Build pins.json: how many mapped mountain bike trails sit in each 0.2 degree map square, worldwide.
Data comes from OpenStreetMap through the public Overpass API. Standard library only."""
import json, sys, time, urllib.parse, urllib.request, datetime, collections

ENDPOINTS = ["https://overpass-api.de/api/interpreter",
             "https://overpass.kumi.systems/api/interpreter",
             "https://overpass.private.coffee/api/interpreter"]
CELL = 0.2
counts = collections.Counter()
seen = set()

def query(s, w, n, e):
    q = (f'[out:json][timeout:240][maxsize:1073741824];'
         f'(way["mtb:scale"]({s},{w},{n},{e});relation["route"="mtb"]({s},{w},{n},{e}););out ids center qt;')
    body = urllib.parse.urlencode({"data": q}).encode()
    for attempt in range(6):
        url = ENDPOINTS[attempt % len(ENDPOINTS)]
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": "mtb-trail-app-pin-builder/1.0"})
            with urllib.request.urlopen(req, timeout=300) as r:
                data = json.loads(r.read().decode("utf8"))
            if any("error" in str(x).lower() for x in [data.get("remark", "")]):
                raise RuntimeError(data.get("remark"))
            return data.get("elements", [])
        except Exception as ex:
            print(f"  retry {attempt+1} for {s},{w},{n},{e}: {ex}", flush=True)
            time.sleep(20 + 20 * attempt)
    return None

def tile(s, w, n, e, depth=0):
    els = query(s, w, n, e)
    if els is None:
        if depth >= 2:
            print(f"GAVE UP on {s},{w},{n},{e}", flush=True)
            return
        ms, mw = (s + n) / 2, (w + e) / 2
        for box in ((s, w, ms, mw), (s, mw, ms, e), (ms, w, n, mw), (ms, mw, n, e)):
            tile(*box, depth + 1)
        return
    for el in els:
        key = (el["type"][0], el["id"])
        c = el.get("center")
        if key in seen or not c:
            continue
        seen.add(key)
        counts[(round(c["lat"] / CELL), round(c["lon"] / CELL))] += 1
    print(f"{s},{w},{n},{e}: {len(els)} found, {len(seen)} total", flush=True)
    time.sleep(4)

STEP = 15
for lat in range(-60, 75, STEP):
    for lon in range(-180, 180, STEP):
        tile(lat, lon, lat + STEP, lon + STEP)

if len(seen) < 1000:
    sys.exit("Too few trails found, not writing pins.json")
pins = [[round(a * CELL, 1), round(o * CELL, 1), n] for (a, o), n in sorted(counts.items())]
json.dump({"cell": CELL, "built": datetime.date.today().isoformat(), "trails": len(seen), "pins": pins},
          open("pins.json", "w"), separators=(",", ":"))
print(f"wrote pins.json: {len(pins)} squares, {len(seen)} trails")
