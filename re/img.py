"""Shared helpers for analysing a raw memory dump of DisneyUPC.exe (image base 0x400000).

The dump is produced by dump_running.py or crash_debugger.py (default: re/dumps/crash.bin).
"""
import os, re, struct
import capstone, pefile

HERE = os.path.dirname(os.path.abspath(__file__))
DUMP = os.environ.get("DU_DUMP", os.path.join(HERE, "dumps", "crash.bin"))
BASE = 0x400000

img = open(DUMP, "rb").read()
_pe = pefile.PE(data=img[:0x1000], fast_load=True)   # the image starts with the PE header
_text = next(s for s in _pe.sections if s.Name.rstrip(b"\0") == b".text")
TEXT = (BASE + _text.VirtualAddress, BASE + _text.VirtualAddress + _text.Misc_VirtualSize)   # code range
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)

def u32(va):
    return struct.unpack_from("<I", img, va - BASE)[0]

def cstr(va, limit=200):
    o = va - BASE
    return img[o:img.index(b"\0", o, o + limit)].decode(errors="replace")

def find_all(data, lo=None, hi=None):
    """All addresses where `data` occurs (optionally limited to [lo, hi))."""
    s = (lo or BASE) - BASE
    e = (hi - BASE) if hi else len(img)
    return [m.start() + s + BASE for m in re.finditer(re.escape(data), img[s:e])]

def code_refs(va):
    """Instructions in .text that contain `va` as a 32-bit immediate/displacement (address of the dword)."""
    return find_all(struct.pack("<I", va), *TEXT)

def func_start(va):
    """Walk back to the `push ebp; mov ebp, esp` prologue (the build keeps frame pointers)."""
    o = va - BASE
    while o > 0x1000:
        if img[o:o + 3] == b"\x55\x8b\xec" and img[o - 1] in (0xCC, 0x90, 0xC3, 0xC2, 0x00):
            return o + BASE
        o -= 1
    return None

def disasm(va, count=40, stop_at_ret=False):
    out = []
    for i in md.disasm(img[va - BASE:va - BASE + count * 15], va):
        out.append(f"{i.address:08x}  {i.mnemonic} {i.op_str}")
        count -= 1
        if count == 0 or (stop_at_ret and i.mnemonic.startswith("ret")):
            break
    return out

def vtables(class_name):
    """Resolve MSVC RTTI: '.?AVName@@' -> [(vtable, offset, [methods])]."""
    out = []
    for s in find_all(f".?AV{class_name}@@\0".encode()):
        td = s - 8                                   # TypeDescriptor: name is at +8
        for col in find_all(struct.pack("<I", td)):
            col -= 0xC                               # CompleteObjectLocator.pTypeDescriptor at +0xC
            if u32(col) != 0:
                continue
            for ref in find_all(struct.pack("<I", col)):
                vt = ref + 4                         # vtable[-1] points at the locator
                n = 0
                while TEXT[0] <= u32(vt + 4 * n) < TEXT[1]:
                    n += 1
                out.append((vt, u32(col + 4), [u32(vt + 4 * i) for i in range(n)]))
    return out
