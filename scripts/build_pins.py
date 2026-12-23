"""Build pins.bin: one dot per mapped mountain bike trail spot worldwide (rounded to 0.01 degree, about 1 km).
Data comes from OpenStreetMap through the public Overpass API. Standard library only.
Format: little-endian int16 pairs, latitude*100 then longitude*100."""
import json, sys, time, struct, subprocess, urllib.parse, urllib.request

ENDPOINTS = ["https://overpass-api.de/api/interpreter",
             "https://overpass.kumi.systems/api/interpreter",
             "https://overpass.private.coffee/api/interpreter"]
spots = set()
found = 0

def query(s, w, n, e):
    box = f"({s},{w},{n},{e})"
    q = ('[out:json][timeout:240][maxsize:1073741824];('
         f'way["mtb:scale"]{box};way["mtb:scale:imba"]{box};'
         f'way["highway"="path"]["mtb"~"^(yes|designated)$"]{box};'
         f'relation["route"="mtb"]{box};);out ids center qt;')
    body = urllib.parse.urlencode({"data": q}).encode()
    for attempt in range(6):
        url = ENDPOINTS[attempt % len(ENDPOINTS)]
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": "mtb-trail-app-pin-builder/2.0"})
            with urllib.request.urlopen(req, timeout=300) as r:
                data = json.loads(r.read().decode("utf8"))
            if "error" in str(data.get("remark", "")).lower():
                raise RuntimeError(data.get("remark"))
            return data.get("elements", [])
        except Exception as ex:
            print(f"  retry {attempt+1} for {box}: {ex}", flush=True)
            time.sleep(20 + 20 * attempt)
    return None

def tile(s, w, n, e, depth=0):
    global found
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
        c = el.get("center")
        if c:
            found += 1
            spots.add((round(c["lat"] * 100), round(c["lon"] * 100)))
    print(f"{s},{w},{n},{e}: {len(els)} found, {len(spots)} spots total", flush=True)
    time.sleep(4)

def save(final=False):
    if not spots:
        return
    with open("pins.bin", "wb") as f:
        for la, lo in sorted(spots):
            f.write(struct.pack("<hh", la, lo))
    json.dump({"spots": len(spots), "trails": found, "done": final, "built": time.strftime("%Y-%m-%d")}, open("pins-info.json", "w"))
    cmds = [["git", "add", "pins.bin", "pins-info.json"],
            ["git", "commit", "-q", "-m", "Update world trail pins" + ("" if final else " (partial)")],
            ["git", "pull", "-q", "--rebase", "origin", "main"],
            ["git", "push", "-q", "origin", "HEAD:main"],
            ["git", "push", "-q", "origin", "HEAD:gh-pages"]]
    for c in cmds:
        r = subprocess.run(c, capture_output=True, text=True)
        if r.returncode:
            print("  git:", " ".join(c), r.stderr.strip()[:200], flush=True)
            break

STEP = 15
tiles = [(la, lo) for la in range(-60, 75, STEP) for lo in range(-180, 180, STEP)]
def rank(t):                       # North America first, then Europe, then everywhere else
    la, lo = t
    if 15 <= la < 60 and -135 <= lo < -60: return 0
    if 30 <= la < 75 and -15 <= lo < 45: return 1
    return 2
tiles.sort(key=rank)
for i, (la, lo) in enumerate(tiles, 1):
    tile(la, lo, la + STEP, lo + STEP)
    if i % 8 == 0:
        save()
save(final=True)
print(f"done: {len(spots)} spots from {found} trails")
