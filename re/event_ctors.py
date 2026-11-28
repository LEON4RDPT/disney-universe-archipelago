r"""List every GameEvent_* class with its constructor and number of stack arguments.

The constructors are what client/events.py hooks: one breakpoint per event type.

    python -I re\event_ctors.py
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from img import img, BASE, code_refs, func_start, md, vtables

for name in sorted({m.group(1).decode() for m in re.finditer(rb"\.\?AV(GameEvent_\w+)@@\0", img)}):
    for vt, _off, _m in vtables(name):
        for ref in code_refs(vt):
            if img[ref - BASE - 2] != 0xC7:          # mov dword ptr [reg], vtable  -> constructor
                continue
            ctor = func_start(ref)
            ret = next(i for i in md.disasm(img[ctor - BASE:ctor - BASE + 0x400], ctor) if i.mnemonic == "ret")
            nargs = int(ret.op_str, 16) // 4 if ret.op_str else 0   # thiscall: callee pops 4 bytes per arg
            print(f"{name:<34} ctor {ctor:#x}  args {nargs}")
