r"""Resolve vtables of C++ classes by name using the game's MSVC RTTI.

    python -I re\rtti.py GameEvent_CharacterDeath GameStatsManager
    python -I re\rtti.py --list "GameEvent_"      # list class names matching a regex
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from img import img, vtables

if sys.argv[1] == "--list":
    names = sorted({m.group(1).decode() for m in re.finditer(rb"\.\?AV(\w+)@@\0", img)})
    print("\n".join(n for n in names if re.search(sys.argv[2], n)))
else:
    for c in sys.argv[1:]:
        for vt, off, meths in vtables(c):
            print(f"{c}: vtable {vt:#x} (offset {off}) methods {[hex(m) for m in meths]}")
