r"""Search the dump for ASCII (and UTF-16) strings matching a regex, with the functions that use them.

    python -I re\find_strings.py "death|respawn"
    python -I re\find_strings.py "GameEvent_" --no-refs
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from img import img, BASE, code_refs, func_start

pattern = re.compile(sys.argv[1], re.I)
refs = "--no-refs" not in sys.argv
seen = set()
for m in re.finditer(rb"[\x20-\x7e\t\n]{4,200}\0", img):
    t = m.group()[:-1].decode().strip()
    if pattern.search(t) and t not in seen:
        seen.add(t)
        va = m.start() + BASE
        line = f"{va:#x}  {t}"
        if refs:
            fs = sorted({func_start(x) or 0 for x in code_refs(va)})
            if fs:
                line += "   used by " + ", ".join(hex(f) for f in fs)
        print(line)
for m in re.finditer(rb"(?:[\x20-\x7e]\x00){4,100}\x00\x00", img):
    if m.start() % 2 == 0:
        t = m.group().decode("utf-16le").rstrip("\0")
        if pattern.search(t) and t not in seen:
            seen.add(t); print(f"{m.start() + BASE:#x}  (utf16) {t}")
