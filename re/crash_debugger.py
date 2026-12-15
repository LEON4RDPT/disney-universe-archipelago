r"""Minimal debugger used to diagnose the startup crash: launches DisneyUPC.exe, logs exceptions and,
on the fatal crash, prints registers + stack and dumps the (now decrypted) image to a file.

    python -I re\crash_debugger.py re\dumps\crash.bin [timeout_seconds]

If the game does not crash within the timeout, the image is dumped anyway (useful to get the code).
The stack printed at the crash contained the engine's own message
"EXThreadManager2 : Create(Eurosound Main) failed - too many threads" (ASCII in the dwords).
"""
import ctypes, ctypes.wintypes as w, struct, sys, os, time

GAME_DIR = os.environ.get("DU_GAME_DIR", r"C:\Program Files (x86)\Steam\steamapps\common\Disney Universe")
EXE = os.path.join(GAME_DIR, "DisneyUPC.exe")
OUT = sys.argv[1]
TIMEOUT = float(sys.argv[2]) if len(sys.argv) > 2 else 90

k = ctypes.WinDLL("kernel32", use_last_error=True)

class STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR), ("lpTitle", w.LPWSTR),
                ("dwX", w.DWORD), ("dwY", w.DWORD), ("dwXSize", w.DWORD), ("dwYSize", w.DWORD),
                ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD), ("dwFillAttribute", w.DWORD),
                ("dwFlags", w.DWORD), ("wShowWindow", w.WORD), ("cbReserved2", w.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", w.HANDLE), ("hStdOutput", w.HANDLE), ("hStdError", w.HANDLE)]

class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE), ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]

class WOW64_CONTEXT(ctypes.Structure):
    _fields_ = [("ContextFlags", w.DWORD), ("Dr", w.DWORD * 6), ("FloatSave", ctypes.c_byte * 112),
                ("SegGs", w.DWORD), ("SegFs", w.DWORD), ("SegEs", w.DWORD), ("SegDs", w.DWORD),
                ("Edi", w.DWORD), ("Esi", w.DWORD), ("Ebx", w.DWORD), ("Edx", w.DWORD), ("Ecx", w.DWORD), ("Eax", w.DWORD),
                ("Ebp", w.DWORD), ("Eip", w.DWORD), ("SegCs", w.DWORD), ("EFlags", w.DWORD), ("Esp", w.DWORD), ("SegSs", w.DWORD),
                ("Ext", ctypes.c_byte * 512)]

k.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD, ctypes.c_void_p,
                             w.LPCWSTR, ctypes.POINTER(STARTUPINFO), ctypes.POINTER(PROCESS_INFORMATION)]
k.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.OpenThread.restype = w.HANDLE
k.WaitForDebugEvent.argtypes = [ctypes.c_void_p, w.DWORD]
k.ContinueDebugEvent.argtypes = [w.DWORD, w.DWORD, w.DWORD]
k.SetProcessAffinityMask.argtypes = [w.HANDLE, ctypes.c_size_t]
k.ResumeThread.argtypes = [w.HANDLE]
k.Wow64GetThreadContext.argtypes = [w.HANDLE, ctypes.POINTER(WOW64_CONTEXT)]

def rpm(h, addr, size):
    b = ctypes.create_string_buffer(size); n = ctypes.c_size_t()
    return b.raw[:n.value] if k.ReadProcessMemory(h, addr, b, size, ctypes.byref(n)) else None

si = STARTUPINFO(); si.cb = ctypes.sizeof(si); pi = PROCESS_INFORMATION()
DEBUG_ONLY_THIS_PROCESS = 2
if not k.CreateProcessW(EXE, None, None, None, False, DEBUG_ONLY_THIS_PROCESS | 4, None, GAME_DIR, ctypes.byref(si), ctypes.byref(pi)):
    sys.exit(f"CreateProcess failed {ctypes.get_last_error()}")
AFF = int(os.environ.get("AFF", "0"), 16)
if AFF: print("affinity", k.SetProcessAffinityMask(pi.hProcess, AFF))
k.ResumeThread(pi.hThread)
print("started pid", pi.dwProcessId, flush=True)

ev = ctypes.create_string_buffer(256)
NAMES = {1: "EXCEPTION", 2: "CREATE_THREAD", 3: "CREATE_PROCESS", 4: "EXIT_THREAD", 5: "EXIT_PROCESS", 6: "LOAD_DLL", 7: "UNLOAD_DLL", 8: "OUTPUT_STRING", 9: "RIP"}
seen = {}
deadline = time.time() + TIMEOUT
while time.time() < deadline:
    if not k.WaitForDebugEvent(ev, 1000):
        continue
    code, pid, tid = struct.unpack_from("<III", ev.raw, 0)
    cont = 0x00010002  # DBG_CONTINUE
    if code == 1:
        exc_code, flags, _rec, addr, nparams = struct.unpack_from("<IIQQI", ev.raw, 16)
        params = struct.unpack_from("<2Q", ev.raw, 16 + 32)
        first = struct.unpack_from("<I", ev.raw, 16 + 152)[0]
        key = (exc_code, addr)
        seen[key] = seen.get(key, 0) + 1
        if seen[key] <= 3:
            print(f"exc {exc_code:08x} at {addr:08x} first={first} params={[hex(p) for p in params[:nparams]]} tid={tid}", flush=True)
        if exc_code in (0x80000003, 0x4000001F):  # breakpoints (native / wow64): swallow
            cont = 0x00010002
        else:
            cont = 0x80010001  # DBG_EXCEPTION_NOT_HANDLED
        if not first or (exc_code == 0xC0000005 and (addr & 0xFFFFFF) == 0x7257a6):
            th = k.OpenThread(0x1FFFFF, False, tid)
            ctx = WOW64_CONTEXT(); ctx.ContextFlags = 0x10007
            k.Wow64GetThreadContext(th, ctypes.byref(ctx))
            regs = {r: getattr(ctx, r) for r in ("Eax", "Ebx", "Ecx", "Edx", "Esi", "Edi", "Ebp", "Esp", "Eip")}
            print("CRASH regs", {r: hex(v) for r, v in regs.items()}, flush=True)
            stack = rpm(pi.hProcess, ctx.Esp, 0x100) or b""
            print("stack", [hex(x) for x in struct.unpack_from(f"<{len(stack)//4}I", stack)], flush=True)
            img = bytearray()
            for off in range(0, 0xC8E000, 0x1000):
                img += rpm(pi.hProcess, 0x400000 + off, 0x1000) or b"\0" * 0x1000
            open(OUT, "wb").write(img)
            print("dumped image to", OUT, flush=True)
            if not first:
                k.TerminateProcess(pi.hProcess, 1); break
    elif code == 5:
        print("process exited", struct.unpack_from("<I", ev.raw, 16)[0], flush=True); break
    elif code == 8:
        pass
    k.ContinueDebugEvent(pid, tid, cont)
else:
    print("timeout; game still running", flush=True)
    img = bytearray()
    for off in range(0, 0xC8E000, 0x1000):
        img += rpm(pi.hProcess, 0x400000 + off, 0x1000) or b"\0" * 0x1000
    open(OUT, "wb").write(img); print("dumped image to", OUT)
    k.DebugActiveProcessStop(pi.dwProcessId)
