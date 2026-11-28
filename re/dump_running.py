r"""Dump the memory image of a running DisneyUPC.exe (read-only access) to a file.

    python -I re\dump_running.py re\dumps\live.bin

The code section is encrypted on disk but decrypted in memory, so this is how to get analysable code.
Note: a game started under client/events.py is attached to our debugger; dumping still works (read-only).
"""
import ctypes, ctypes.wintypes as w, subprocess, sys, math, collections
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.OpenProcess.restype = w.HANDLE
k.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
out = subprocess.run(["tasklist", "/fi", "imagename eq DisneyUPC.exe", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
procs = [(int(l.split('","')[1]), int(l.split('","')[4].replace('"','').replace(' K','').replace(',','').replace('.','').replace('\xa0',''))) for l in out.strip().splitlines() if l]
print(procs)
pid = max(procs, key=lambda p: p[1])[0]
h = k.OpenProcess(0x0400 | 0x0010, False, pid)  # QUERY_INFORMATION | VM_READ
print("pid", pid, "handle", h, "err", ctypes.get_last_error())
base, size = 0x400000, 0xc8e000
buf = bytearray(); n = ctypes.c_size_t(); bad = 0
for off in range(0, size, 0x1000):
    b = ctypes.create_string_buffer(0x1000)
    if k.ReadProcessMemory(h, base+off, b, 0x1000, ctypes.byref(n)): buf += b.raw
    else: buf += b"\0"*0x1000; bad += 1
open(sys.argv[1], "wb").write(buf)
t = buf[0x1000:0x8a5000]; c = collections.Counter(t)
print("bad pages", bad, "text entropy", -sum(v/len(t)*math.log2(v/len(t)) for v in c.values()))
