r"""Find the per-build addresses for client/builds.py in any DisneyUPC.exe build.

    python -I re\find_build_addrs.py <DisneyUPC.exe> [memory_dump.bin]

If the exe's code is encrypted on disk (entropy ~8.0, like the 2011 build), pass a memory dump taken with
re\dump_running.py or re\crash_debugger.py; otherwise the exe is mapped directly.

Anchors used (they survive recompilation, unlike byte signatures):
- event post/send: the calls right after the code that writes a GameEvent_* vtable (found through RTTI);
- stat add: the call right after `push 0x61a00001` (kill stat) / `push 0x61a00060` (coin stat);
- focus patch: the `sete` after `call [GetForegroundWindow]`.
"""
import collections, os, re, struct, sys, tempfile
import pefile

exe = sys.argv[1]
pe = pefile.PE(exe)
stamp = pe.FILE_HEADER.TimeDateStamp
if len(sys.argv) > 2:
    os.environ["DU_DUMP"] = sys.argv[2]
else:
    tmp = os.path.join(tempfile.gettempdir(), f"du_image_{stamp:x}.bin")
    open(tmp, "wb").write(pe.get_memory_mapped_image(ImageBase=0x400000))
    os.environ["DU_DUMP"] = tmp
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import img
from img import BASE

def first_call_after(addr, window=0x80):
    for i in img.md.disasm(img.img[addr - BASE:addr - BASE + window], addr):
        if i.mnemonic == "call" and i.op_str.startswith("0x"):
            return int(i.op_str, 16)
        if i.mnemonic in ("ret", "jmp") and not i.op_str.startswith("0x"):
            return None

# --- event post / send ---------------------------------------------------------------------------
# For every place that writes a GameEvent_* vtable, find the first call made with the finished event:
# - optimised builds construct events inline, so it is the first call after the vtable write;
# - unoptimised builds write the vtable inside a small constructor, so it is the first call after each
#   call to that constructor.
# The senders are the targets used by the most *different* event types (helpers are used by few).
def callers(fn):
    out = []
    for m in re.finditer(rb"\xe8", img.img[img.TEXT[0] - BASE:img.TEXT[1] - BASE]):   # call rel32
        a = m.start() + img.TEXT[0]
        if a + 5 + struct.unpack_from("<i", img.img, a - BASE + 1)[0] == fn:
            out.append(a)
    return out

names = sorted({m.group(1).decode() for m in re.finditer(rb"\.\?AV(GameEvent_\w+)@@\0", img.img)})
types_per_target = collections.defaultdict(set)
for name in names:
    for vt, _off, _m in img.vtables(name):
        for ref in img.code_refs(vt):
            if 0xC7 not in (img.img[ref - BASE - 2], img.img[ref - BASE - 3]):   # mov dword ptr [reg(+disp)], vtable
                continue
            fs = img.func_start(ref)
            if fs and ref - fs < 0x30:                     # vtable written at the top of a constructor
                sites = [c + 5 for c in callers(fs)]
            else:
                sites = [ref]
            for site in sites:
                t = first_call_after(site)
                if t:
                    types_per_target[t].add(name)
ranked = sorted(types_per_target, key=lambda t: -len(types_per_target[t]))
senders = [t for t in ranked if len(types_per_target[t]) >= 2][:2]

# --- stat add ------------------------------------------------------------------------------------
stat_targets = collections.Counter()
for sid in (0x61A00001, 0x61A00060):
    for a in img.find_all(b"\x68" + struct.pack("<I", sid), *img.TEXT):
        t = first_call_after(a, 0x20)
        if t:
            stat_targets[t] += 1
stat_add = stat_targets.most_common(1)[0][0] if stat_targets else None

# --- focus patch ---------------------------------------------------------------------------------
iat = None
for e in pe.DIRECTORY_ENTRY_IMPORT:
    for i in e.imports:
        if i.name == b"GetForegroundWindow":
            iat = i.address
focus = None
for a in img.find_all(b"\xff\x15" + struct.pack("<I", iat), *img.TEXT):
    for i in img.md.disasm(img.img[a - BASE:a - BASE + 0x20], a):
        if i.mnemonic == "sete":
            if i.bytes == b"\x0f\x94\xc0":                                   # sete al
                focus = (i.address, i.bytes, b"\xb0\x01\x90")                # mov al,1; nop
            elif i.bytes[:3] == b"\x0f\x94\x05":                              # sete byte ptr [abs]
                focus = (i.address, i.bytes, b"\xc6\x05" + i.bytes[3:7] + b"\x01")  # mov byte ptr [abs],1
            break

print(f"    {stamp:#X}: {{")
print(f'        "name": "{os.path.basename(os.path.dirname(os.path.abspath(exe)))}",')
print(f"        \"text\": ({img.TEXT[0]:#X}, {img.TEXT[1]:#X}),")
for label, fn in zip(("event_post", "event_send"), senders):
    print(f'        "{label}": {fn:#X},')
print(f'        "stat_add": {stat_add:#X},' if stat_add else '        "stat_add": None,  # NOT FOUND')
if focus:
    print(f'        "focus_patch": ({focus[0]:#X}, bytes.fromhex("{focus[1].hex()}"), bytes.fromhex("{focus[2].hex()}")),')
else:
    print('        "focus_patch": None,  # NOT FOUND')
print("    },")
for t in ranked[:4]:
    print(f"# candidate {t:#x}: used by {len(types_per_target[t])} event types")
