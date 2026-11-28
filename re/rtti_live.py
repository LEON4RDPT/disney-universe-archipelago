"""Print the RTTI class name of objects in the running game: python -I rtti_live.py 0xADDR ..."""
import ctypes, ctypes.wintypes as w, struct, subprocess, sys
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.OpenProcess.restype = w.HANDLE
k.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
out = subprocess.run(["tasklist", "/fi", "imagename eq DisneyUPC.exe", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
pid = int(out.split('","')[1])
h = k.OpenProcess(0x0410, False, pid)
def rd(a, n):
    b = ctypes.create_string_buffer(n); r = ctypes.c_size_t()
    return b.raw if k.ReadProcessMemory(h, a, b, n, ctypes.byref(r)) else None
def u32(a):
    b = rd(a, 4); return struct.unpack("<I", b)[0] if b else None
def cls(obj):
    try:
        vt = u32(obj); col = u32(vt - 4); td = u32(col + 12)
        return rd(td + 8, 80).split(b"\0")[0].decode()
    except Exception as e:
        return f"? ({e})"
for a in sys.argv[1:]:
    print(a, cls(int(a, 16)))
