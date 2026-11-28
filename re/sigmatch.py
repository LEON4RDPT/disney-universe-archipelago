r"""Check whether functions of one build exist in another, by searching their first bytes.

    python -I re\sigmatch.py <image_a> <image_b> 0xADDR [0xADDR ...]

Relocated absolute addresses differ between builds, so 4-byte operands that look like
addresses inside the image are wildcarded before searching.
"""
import re, struct, sys
import capstone

BASE = 0x400000
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
md.detail = True

def pattern(addr, length=48):
    """Regex for `length` bytes at addr, wildcarding absolute addresses and rel32 call/jmp targets."""
    out, size = b"", 0
    for i in md.disasm(a[addr - BASE:addr - BASE + 200], addr):
        raw = bytearray(i.bytes)
        mask = [False] * len(raw)
        for off in range(len(raw) - 3):
            v = struct.unpack_from("<I", raw, off)[0]
            if BASE <= v < BASE + len(a):
                mask[off:off + 4] = [True] * 4
        if i.mnemonic in ("call", "jmp") and raw[0] in (0xE8, 0xE9):
            mask[1:5] = [True] * 4
        out += b"".join(b"." if m else re.escape(bytes([x])) for x, m in zip(raw, mask))
        size += len(raw)
        if size >= length:
            break
    return out

for s in sys.argv[3:]:
    addr = int(s, 16)
    p = pattern(addr)
    hits = [m.start() + BASE for m in re.finditer(p, b, re.S)]
    print(f"{addr:#x}: {len(hits)} match(es) {[hex(h) for h in hits[:5]]}")
