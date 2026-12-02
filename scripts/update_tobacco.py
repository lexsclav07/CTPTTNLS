#!/usr/bin/env python3
"""Build data/tobacco/: places that sell cigarettes, for all of Australia, from
OpenStreetMap, in the same 1-degree squares as data/tiles/.

That's tobacconists, convenience stores and petrol stations (nearly all of
which sell cigarettes in Australia), plus anything else mapped as selling
tobacco. The app only downloads these when "Cigarettes" is ticked.

    python3 scripts/update_tobacco.py              # rebuild data/tobacco/
    python3 scripts/update_tobacco.py --out DIR    # write somewhere else (testing)

If the download fails or looks short, the existing files are left alone.
"""

import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_shops as u  # noqa: E402
import update_tiles as tiles_  # noqa: E402

QUERY = ('nwr["shop"~"^(tobacco|convenience)$"]{b};'
         'nwr["amenity"="fuel"]{b};'
         'nwr["tobacco"="yes"]{b};')

# What each kind of place is called when it has no name, and which to keep
# when two sit on the same spot (a petrol station and its shop, say).
UNNAMED = {"tobacco": "Tobacconist", "other": "Shop", "convenience": "Convenience store", "fuel": "Petrol station"}
PREFER = list(UNNAMED)

# Pumps with no counter to buy anything at: members-only warehouse fuel.
NO_COUNTER = re.compile(r"\bcostco\b", re.I)


def what(t):
    """'tobacco', 'other', 'convenience' or 'fuel'; None if it won't sell cigarettes."""
    if t.get("tobacco") == "no":
        return None
    if t.get("shop") == "tobacco":
        return "tobacco"
    if t.get("tobacco") == "yes" and t.get("shop") not in ("convenience",) and t.get("amenity") != "fuel":
        return "other"
    if t.get("shop") == "convenience":
        return "convenience"
    if t.get("amenity") == "fuel":
        unattended = t.get("automated") == "yes" or t.get("self_service") == "only"
        if (unattended or t.get("shop") == "no" or t.get("access") in ("private", "no")
                or NO_COUNTER.search(f"{t.get('brand', '')} {t.get('name', '')}")):
            return None
        return "fuel"
    return None


def tidy(name):
    """'CIGARETTES TOBACCO CIGARS' -> 'Cigarettes Tobacco Cigars', but 'BP' and 'EG' stay."""
    n = re.sub(r"\s+", " ", name.replace("’", "'")).strip()
    if n.isupper():
        n = " ".join(w if len(w) <= 3 else u.smart_title(w) for w in n.split())
    return n


def place(el):
    t = el.get("tags", {})
    lat = el.get("lat", el.get("center", {}).get("lat"))
    lon = el.get("lon", el.get("center", {}).get("lon"))
    kind = what(t)
    if lat is None or lon is None or not kind:
        return None
    name = (t.get("name") or t.get("brand") or "").strip()
    branch = (t.get("branch") or "").strip()
    if name and branch and branch.lower() not in name.lower():
        name = f"{name} {branch}"
    name = tidy(name) if name else UNNAMED[kind]
    return [round(lat, 5), round(lon, 5), name, "t"], kind


def main():
    out_dir = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else u.DATA / "tobacco"
    elements = tiles_.fetch(tiles_.AUSTRALIA, what=QUERY)  # any failure ends the run before anything is written
    seen, found = set(), []
    for el in elements:
        key = (el["type"], el["id"])
        if key in seen:
            continue  # split boxes share their edges
        seen.add(key)
        p = place(el)
        if p:
            found.append(p)
    print(f"downloaded {len(seen)} OpenStreetMap objects")

    # One place per spot: a servo is often mapped twice (the pumps and the shop),
    # and a shop as both a point and a building. Keep the most telling one.
    found.sort(key=lambda pk: (PREFER.index(pk[1]), pk[0][2] in UNNAMED.values(), pk[0][0], pk[0][1]))
    grid, kept, counts = {}, [], dict.fromkeys(PREFER, 0)
    cell = lambda lat, lon: (math.floor(lat * 1000), math.floor(lon * 1000))  # noqa: E731 - ~100 m squares
    for p, kind in found:
        cy, cx = cell(p[0], p[1])
        if any(u.metres(q, p) < 30 for dy in (-1, 0, 1) for dx in (-1, 0, 1) for q in grid.get((cy + dy, cx + dx), ())):
            continue
        grid.setdefault((cy, cx), []).append(p)
        kept.append(p)
        counts[kind] += 1

    squares = {}
    for p in sorted(kept, key=lambda p: (p[0], p[1])):
        squares.setdefault(tiles_.tile_key(p[0], p[1]), []).append(p)
    total, changed = tiles_.save_tiles(squares, out_dir, minimum=3000)
    print(f"tobacco: {total} places in {len(squares)} tiles ({changed} changed) - {counts['tobacco']} tobacconists, "
          f"{counts['convenience']} convenience stores, {counts['fuel']} petrol stations, {counts['other']} others")


if __name__ == "__main__":
    main()
