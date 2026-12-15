"""Which of the APWorld's locations have been seen working in the game?

Scans everything the mod and the bridge have written — data/**/checks.json, data/**/collectables.json
(entries with a date), archived sessions and every log in logs/ — and lists the locations that never
showed up. Run from the mod folder:

    python -I tools\\check_coverage.py
"""
import collections
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORLD_KEYS = {"pirates": "Pirates", "alice": "Alice", "lionking": "LionKing",
              "monsters": "Monsters", "aladdin": "Aladdin", "wall-e": "Walle"}
JAR_KEY = re.compile(r"([a-z\-]+)\.scenary(\d)\.level(\d)\.colectable(\d)$")
AP_NAME = re.compile(r"Check_[A-Za-z]+_[A-Za-z0-9_\-]+")


def _json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def main():
    os.chdir(ROOT)
    locs = _json("apworld/disneyuniverse/data/locations.json")["locations"]
    by_name = {e["name"]: e for e in locs}
    seen = set()
    for p in glob.glob("data/**/checks.json*", recursive=True):
        seen |= {k for k in _json(p).get("checks", {}) if k in by_name}
    for p in glob.glob("data/**/collectables.json*", recursive=True):
        for k, v in _json(p).items():
            m = JAR_KEY.match(k)
            if m and isinstance(v, dict) and v.get("obtido_em") and m[1] in WORLD_KEYS:
                seen.add(f"Check_{WORLD_KEYS[m[1]]}_Scenary{m[2]}_Level{m[3]}_Colectable{m[4]}")
    for p in glob.glob("logs/**/*.txt", recursive=True) + glob.glob("data/*.log"):
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                seen |= {n for n in AP_NAME.findall(f.read()) if n in by_name}
        except OSError:
            pass
    seen &= set(by_name)
    missing = [n for n in by_name if n not in seen]
    print(f"Seen in game: {len(seen)}/{len(by_name)}")
    groups = collections.defaultdict(list)
    for n in missing:
        e = by_name[n]
        groups[e["kind"]].append(n)
    for kind in ("scenario", "level", "jar", "costume"):
        if groups[kind]:
            print(f"\nNever seen - {kind} ({len(groups[kind])}):")
            for n in groups[kind]:
                print("  " + n)


if __name__ == "__main__":
    main()
