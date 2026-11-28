r"""Turn a raw memory dump back into a PE file that IDA/Ghidra can load (sections at their virtual offsets).

    python -I re\rebuild_pe.py "C:\Games\...\DisneyUPC.exe" re\dumps\crash.bin re\dumps\DisneyUPC_dump.exe

Headers are taken from the original exe; the entry point is a placeholder (the real one is in the packer).
"""
import sys
import pefile

exe, dump, out = sys.argv[1:4]
img = bytearray(open(dump, "rb").read())
pe = pefile.PE(exe)
pe.OPTIONAL_HEADER.FileAlignment = pe.OPTIONAL_HEADER.SectionAlignment
for s in pe.sections:
    s.PointerToRawData = s.VirtualAddress
    s.SizeOfRawData = (s.Misc_VirtualSize + 0xFFF) & ~0xFFF
pe.OPTIONAL_HEADER.AddressOfEntryPoint = 0x1000
head = pe.write()[:0x1000]
img[:len(head)] = head
open(out, "wb").write(img)
print(f"wrote {out} ({len(img)} bytes)")
