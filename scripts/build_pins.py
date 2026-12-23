"""Build pins.bin: one dot per mapped mountain bike trail spot worldwide (rounded to 0.01 degree, about 1 km).
Data comes from OpenStreetMap through the public Overpass API. Standard library only.
Format: little-endian int16 pairs, latitude*100 then longitude*100."""
import json, os, sys, time, struct, subprocess, urllib.parse, urllib.request

# the main server first and most often; the other public copies were returning broken answers
ENDPOINTS = ["https://overpass-api.de/api/interpreter",
             "https://overpass-api.de/api/interpreter",
             "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
             "https://overpass-api.de/api/interpreter",
             "https://overpass-api.de/api/interpreter"]
spots = set()
found = 0
done_tiles = []
failed = []            # map boxes the server would not answer for; tried again at the end
retried = False
START = time.time()
BUDGET = 5 * 3600          # stop after 5 hours and let the next run pick up where this one left off
if os.path.exists("pins.bin") and os.path.exists("pins-info.json"):
    info = json.load(open("pins-info.json"))
    if not info.get("done"):
        raw = open("pins.bin", "rb").read()
        spots = set(struct.iter_unpack("<hh", raw[:len(raw) // 4 * 4]))
        found = info.get("trails", 0)
        done_tiles = [tuple(t) for t in info.get("tiles_done", [])]
        failed = info.get("failed", [])
        retried = info.get("retried", False)
        print(f"resuming: {len(spots)} spots, {len(done_tiles)} tiles already done", flush=True)

def query(s, w, n, e):
    box = f"({s},{w},{n},{e})"
    q = ('[out:json][timeout:240][maxsize:1073741824];('
         f'way["mtb:scale"]{box};way["mtb:scale:imba"]{box};'
         f'way["highway"="path"]["mtb"~"^(yes|designated)$"]{box};'
         f'relation["route"="mtb"]{box};);out ids center qt;')
    body = urllib.parse.urlencode({"data": q}).encode()
    for attempt in range(5):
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
            time.sleep(20 + 25 * attempt)
    return None

def tile(s, w, n, e, depth=0):
    global found
    els = query(s, w, n, e)
    if els is None:
        if depth >= 4:
            print(f"GAVE UP on {s},{w},{n},{e}", flush=True)
            failed.append([s, w, n, e])
            return
        ms, mw = (s + n) / 2, (w + e) / 2
        for box in ((s, w, ms, mw), (s, mw, ms, e), (ms, w, n, mw), (ms, mw, n, e)):
            tile(*box, depth + 1)
            if depth == 0:
                save()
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
    json.dump({"spots": len(spots), "trails": found, "done": final, "built": time.strftime("%Y-%m-%d"),
               "minutes": round((time.time() - START) / 60), "tiles_done": done_tiles,
               "failed": failed, "retried": retried}, open("pins-info.json", "w"))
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
def rank(t):                       # the United States first (Alaska and Hawaii included), then Europe, then everywhere else
    la, lo = t
    if 15 <= la < 60 and -135 <= lo < -60: return 0
    if (45 <= la < 75 and -180 <= lo < -135) or (15 <= la < 30 and -165 <= lo < -150): return 0.5
    if 30 <= la < 75 and -15 <= lo < 45: return 1
    return 2
tiles.sort(key=rank)
todo = [t for t in tiles if t not in done_tiles]
finished = True
last_save = time.time()
for i, (la, lo) in enumerate(todo, 1):
    if time.time() - START > BUDGET:
        finished = False
        break
    tile(la, lo, la + STEP, lo + STEP)
    done_tiles.append((la, lo))
    if time.time() - last_save > 300:
        save()
        last_save = time.time()
if finished and not retried:
    # second pass over the boxes that failed earlier (including ones from before this list was kept)
    seed = json.load(open("scripts/retry_boxes.json")) if os.path.exists("scripts/retry_boxes.json") else []
    todo2, failed = failed + seed, []
    for j, box in enumerate(todo2):
        if time.time() - START > BUDGET:
            failed += todo2[j:]
            finished = False
            break
        tile(*box, depth=3)
        if time.time() - last_save > 300:
            save()
            last_save = time.time()
    if finished:
        retried = True
save(final=finished)
print(f"{'done' if finished else 'paused'}: {len(spots)} spots from {found} trails")
open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a").write(f"more={'false' if finished else 'true'}\n")
