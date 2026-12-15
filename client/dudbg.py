"""Tiny WOW64 debugger for DisneyUPC.exe (32-bit) driven from 64-bit Python.

- Launches the game as a debuggee.
- Fakes GetProcessAffinityMask for calls coming from the game's own code so the engine
  sees CORES cores (its thread table only has 24 slots; 16+ cores crash it at startup).
- Lets callers register extra breakpoints on game addresses (on_hit(dbg, ctx) callbacks).
"""
import ctypes, ctypes.wintypes as w, os, struct, sys, threading, time
import pefile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from builds import BUILDS

GAME_DIR = os.environ.get("DU_GAME_DIR", r"C:\Program Files (x86)\Steam\steamapps\common\Disney Universe")

k = ctypes.WinDLL("kernel32", use_last_error=True)

class STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("r", ctypes.c_void_p * 3), ("d", w.DWORD * 8), ("f", w.WORD * 2),
                ("lpReserved2", ctypes.c_void_p), ("h", w.HANDLE * 3)]

class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE), ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]

class CTX(ctypes.Structure):  # WOW64_CONTEXT
    _fields_ = [("ContextFlags", w.DWORD), ("Dr", w.DWORD * 6), ("FloatSave", ctypes.c_byte * 112),
                ("SegGs", w.DWORD), ("SegFs", w.DWORD), ("SegEs", w.DWORD), ("SegDs", w.DWORD),
                ("Edi", w.DWORD), ("Esi", w.DWORD), ("Ebx", w.DWORD), ("Edx", w.DWORD), ("Ecx", w.DWORD), ("Eax", w.DWORD),
                ("Ebp", w.DWORD), ("Eip", w.DWORD), ("SegCs", w.DWORD), ("EFlags", w.DWORD), ("Esp", w.DWORD), ("SegSs", w.DWORD),
                ("Ext", ctypes.c_byte * 512)]

k.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD, ctypes.c_void_p,
                             w.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p]
k.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.WriteProcessMemory.argtypes = k.ReadProcessMemory.argtypes
k.FlushInstructionCache.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t]
k.OpenThread.restype = w.HANDLE
k.WaitForDebugEvent.argtypes = [ctypes.c_void_p, w.DWORD]
k.ContinueDebugEvent.argtypes = [w.DWORD, w.DWORD, w.DWORD]
k.Wow64GetThreadContext.argtypes = [w.HANDLE, ctypes.POINTER(CTX)]
k.Wow64SetThreadContext.argtypes = [w.HANDLE, ctypes.POINTER(CTX)]
k.GetFinalPathNameByHandleW.argtypes = [w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD]
k.CloseHandle.argtypes = [w.HANDLE]
k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
k.DebugActiveProcess.argtypes = [w.DWORD]
k.SuspendThread.argtypes = k.ResumeThread.argtypes = [w.HANDLE]
k.TerminateProcess.argtypes = [w.HANDLE, w.UINT]

DBG_CONTINUE, DBG_NOT_HANDLED = 0x00010002, 0x80010001
WX86_BREAKPOINT, WX86_SINGLE_STEP = 0x4000001F, 0x4000001E

def _export_rva(dll_path, name):
    pe = pefile.PE(dll_path, fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
    return next((e.address for e in pe.DIRECTORY_ENTRY_EXPORT.symbols if e.name == name.encode() and not e.forwarder), None)

class Debugger:
    def __init__(self, cores=4, windowed=True, win_size=(1280, 720), background=True, log=print,
                 borderless=False):
        self.cores, self.windowed, self.win_size, self.background, self.log = cores, windowed, win_size, background, log
        # borderless = "fullscreen" falso: D3D em modo janela (como o windowed) mas a janela é um
        # popup sem bordas do tamanho do monitor — o overlay de avisos não tira o jogo do ecrã
        # (no fullscreen EXCLUSIVO uma janela por cima faz o jogo perder o modo e minimizar)
        self.borderless = borderless
        self.hwnd, self._win_thread = None, None
        self.game_ready, self.on_game_ready = False, lambda dbg: None
        self.bps = {}          # addr -> (orig_byte, callback)
        self.pending = {}      # tid -> addr to re-arm after single-step
        self.threads = {}
        self.gpam = None       # address of 32-bit KernelBase!GetProcessAffinityMask

    # --- memory helpers ---
    def read(self, addr, size):
        b = ctypes.create_string_buffer(size); n = ctypes.c_size_t()
        return b.raw[:n.value] if k.ReadProcessMemory(self.hp, addr, b, size, ctypes.byref(n)) else None
    def write(self, addr, data):
        n = ctypes.c_size_t()
        ok = k.WriteProcessMemory(self.hp, addr, data, len(data), ctypes.byref(n))
        k.FlushInstructionCache(self.hp, addr, len(data)); return ok
    def u32(self, addr):
        b = self.read(addr, 4); return struct.unpack("<I", b)[0] if b else None

    def alloc_cave(self, size=0x1000):
        # cave de código 32-bit (RWX) para calls remotas: pushad / <setup> / call func / popad / int3
        k.VirtualAllocEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, w.DWORD]
        k.VirtualAllocEx.restype = ctypes.c_void_p
        for hint in range(0x10000000, 0x70000000, 0x01000000):  # abaixo de 4 GB para código 32-bit
            a = k.VirtualAllocEx(self.hp, hint, size, 0x3000, 0x40)  # MEM_COMMIT|RESERVE, PAGE_EXECUTE_READWRITE
            if a:
                return a
        return None

    def patch(self, addr, expected, new, what):
        cur = self.read(addr, len(expected))
        if cur != expected:
            self.log(f"[patch] {what}: unexpected bytes at {addr:#x} ({cur.hex() if cur else None}), skipped")
            return False
        self.write(addr, new)
        self.log(f"[patch] {what}")
        return True

    def add_bp(self, addr, callback):
        if addr in self.bps:  # already armed (e.g. module seen by both the attach scan and LOAD_DLL): keep orig byte
            self.bps[addr] = (self.bps[addr][0], callback)
            return
        orig = self.read(addr, 1)
        if orig is None or not self.write(addr, b"\xCC"):
            raise RuntimeError(f"cannot set breakpoint at {addr:#x}")
        self.bps[addr] = (orig, callback)

    def _ctx(self, tid):
        th = self.threads.get(tid) or k.OpenThread(0x1FFFFF, False, tid)
        self.threads[tid] = th
        c = CTX(); c.ContextFlags = 0x10007
        k.Wow64GetThreadContext(th, ctypes.byref(c)); return th, c

    def _hide_peb(self):
        # SteamStub (2024 Steam build) checks PEB.BeingDebugged / NtGlobalFlag and exits with 0x54 when debugged.
        # Clear them in both the 64-bit PEB and the WOW64 32-bit PEB.
        nt = ctypes.WinDLL("ntdll")
        nt.NtQueryInformationProcess.argtypes = [w.HANDLE, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
        pbi = (ctypes.c_void_p * 6)()
        nt.NtQueryInformationProcess(self.hp, 0, pbi, ctypes.sizeof(pbi), None)   # ProcessBasicInformation
        peb32 = ctypes.c_void_p()
        nt.NtQueryInformationProcess(self.hp, 26, ctypes.byref(peb32), 8, None)  # ProcessWow64Information
        for peb, gflag_off in ((peb32.value, 0x68),):
            if not peb:
                continue
            self.write(peb + 2, b"\x00")                      # BeingDebugged
            g = self.u32(peb + gflag_off)
            if g is not None:
                self.write(peb + gflag_off, struct.pack("<I", g & ~0x70))  # NtGlobalFlag heap-debug bits

    def _trace_exit(self, dbg, ctx):
        self.log(f"[debug] exit API code={self.u32(ctx.Esp + 4):#x} caller={self.u32(ctx.Esp):#x}")
        return False

    def _fake_debug_query(self, dbg, ctx):
        info_class = self.u32(ctx.Esp + 8)
        if info_class not in (7, 30, 31):
            return False
        ret = self.u32(ctx.Esp)
        if info_class != 30:
            self.write(self.u32(ctx.Esp + 12), struct.pack("<I", 1 if info_class == 31 else 0))
            ctx.Eax = 0
        else:
            ctx.Eax = 0xC0000353
        ctx.Eip, ctx.Esp = ret, ctx.Esp + 24
        self.log(f"[debug] hid debugger from NtQueryInformationProcess({info_class})")
        return True

    def _fake_affinity(self, dbg, ctx):
        ret = self.u32(ctx.Esp)
        if not (self.build["text"][0] <= ret < self.build["text"][1]):
            return False  # not the game: run the real function
        p_proc, p_sys = self.u32(ctx.Esp + 8), self.u32(ctx.Esp + 12)
        mask = struct.pack("<I", (1 << self.cores) - 1)
        self.write(p_proc, mask); self.write(p_sys, mask)
        ctx.Eax, ctx.Eip, ctx.Esp = 1, ret, ctx.Esp + 16   # emulate stdcall return (3 args)
        self.log(f"[affinity] game asked from {ret:#x} -> reporting {self.cores} cores")
        self._game_ready()  # first call from game code: .text is decrypted now, safe to patch it
        return True  # handled, context changed

    def _game_ready(self):
        if self.game_ready:
            return
        self.game_ready = True
        if self.background:
            # focus check: hasFocus = (GetForegroundWindow() == gameHwnd) -> always true, so the game keeps
            # running when another window is selected (minimising still pauses it via IsIconic)
            self.patch(*self.build["focus_patch"], "keep running when unfocused")
        self.on_game_ready(self)

    # --- forced windowed mode: patch D3DPRESENT_PARAMETERS in CreateDevice / Reset ---
    def _windowed(self, pp, what):
        w_, h_ = struct.unpack("<II", self.read(pp, 8))
        self.write(pp + 0x20, struct.pack("<I", 1))   # Windowed = TRUE
        self.write(pp + 0x30, struct.pack("<I", 0))   # FullScreen_RefreshRateInHz must be 0 when windowed
        self.hwnd = self.u32(pp + 0x1C) or self.hwnd
        self.log(f"[window] {what}: {w_}x{h_} -> {'borderless fullscreen' if self.borderless else 'windowed'}")
        if self.hwnd and not self._win_thread:
            self._win_thread = threading.Thread(
                target=self._keep_borderless if self.borderless else self._keep_window, daemon=True)
            self._win_thread.start()

    def _keep_window(self):
        # The game sizes its window as a borderless popup at the render size; keep it a normal
        # movable window of WIN_SIZE client area (D3D scales the back buffer into it on Present).
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]; u.SetWindowLongW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_long]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        u.GetClientRect.argtypes = u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.AdjustWindowRect.argtypes = [ctypes.POINTER(w.RECT), w.DWORD, w.BOOL]
        STYLE = 0x00CF0000 | 0x10000000  # WS_OVERLAPPEDWINDOW | WS_VISIBLE
        cw, ch = self.win_size
        while True:
            time.sleep(1)
            hwnd = self.hwnd
            if not u.IsWindow(hwnd):
                continue
            cr = w.RECT(); u.GetClientRect(hwnd, ctypes.byref(cr))
            style = u.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
            if style & 0x00C00000 == 0x00C00000:
                continue  # already a normal window: leave size/position to the user
            u.SetWindowLongW(hwnd, -16, STYLE)
            r = w.RECT(0, 0, cw, ch); u.AdjustWindowRect(ctypes.byref(r), STYLE, False)
            wr = w.RECT(); u.GetWindowRect(hwnd, ctypes.byref(wr))
            x, y = (max(wr.left, 0), max(wr.top, 0)) if style & 0x00C00000 == 0x00C00000 else (100, 100)
            u.SetWindowPos(hwnd, None, x, y, r.right - r.left, r.bottom - r.top, 0x0020 | 0x0004 | 0x0040)  # FRAMECHANGED|NOZORDER|SHOWWINDOW
            self.log(f"[window] resized to {cw}x{ch} with border")

    def _keep_borderless(self):
        # popup sem bordas a cobrir o monitor onde está a janela; o back buffer fica na resolução
        # que o jogo escolheu e o D3D estica-o no Present. Só mexe quando estilo/rect divergem.
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]; u.SetWindowLongW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_long]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [w.HWND, w.DWORD], w.HMONITOR

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]
        u.GetMonitorInfoW.argtypes = [w.HMONITOR, ctypes.POINTER(MONITORINFO)]
        STYLE = 0x80000000 | 0x10000000  # WS_POPUP | WS_VISIBLE
        logged = False
        while True:
            time.sleep(1)
            hwnd = self.hwnd
            if not u.IsWindow(hwnd) or u.IsIconic(hwnd):
                continue
            mi = MONITORINFO(); mi.cbSize = ctypes.sizeof(MONITORINFO)
            if not u.GetMonitorInfoW(u.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):  # NEAREST
                continue
            m = mi.rcMonitor
            wr = w.RECT(); u.GetWindowRect(hwnd, ctypes.byref(wr))
            style = u.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
            if (style & 0x00C40000) == 0 and (wr.left, wr.top, wr.right, wr.bottom) ==                     (m.left, m.top, m.right, m.bottom):
                continue
            u.SetWindowLongW(hwnd, -16, STYLE)
            u.SetWindowPos(hwnd, None, m.left, m.top, m.right - m.left, m.bottom - m.top,
                           0x0020 | 0x0004 | 0x0040)  # FRAMECHANGED|NOZORDER|SHOWWINDOW
            if not logged:
                logged = True
                self.log(f"[window] borderless fullscreen {m.right - m.left}x{m.bottom - m.top}")

    def _on_return(self, ret, cb):
        if ret not in self.bps:
            self.add_bp(ret, cb)

    def _d3dcreate9(self, dbg, ctx):
        def got_d3d(dbg, c):
            vt = c.Eax and self.u32(c.Eax)
            if vt and self.u32(vt + 16 * 4) not in self.bps:
                self.add_bp(self.u32(vt + 16 * 4), self._create_device)
            return "once"
        self._on_return(self.u32(ctx.Esp), got_d3d)
        return False

    def _create_device(self, dbg, ctx):
        self._windowed(self.u32(ctx.Esp + 0x18), "CreateDevice")
        pp_dev = self.u32(ctx.Esp + 0x1C)
        def got_dev(dbg, c):
            dev = self.u32(pp_dev)
            reset = dev and self.u32(self.u32(dev) + 16 * 4)
            if reset and reset not in self.bps:
                self.add_bp(reset, lambda dbg, c2: self._windowed(self.u32(c2.Esp + 8), "Reset") or False)
            return "once"
        self._on_return(self.u32(ctx.Esp), got_dev)
        return False

    def launch(self):
        exe = os.path.join(GAME_DIR, "DisneyUPC.exe")
        if not os.path.exists(exe):
            raise SystemExit(f"DisneyUPC.exe not found in {GAME_DIR} (set DU_GAME_DIR to the game folder)")
        stamp = pefile.PE(exe, fast_load=True).FILE_HEADER.TimeDateStamp
        if stamp not in BUILDS:
            known = ", ".join(f"{b:#x}" for b in BUILDS)
            raise SystemExit(f"Unsupported DisneyUPC.exe build {stamp:#x} (supported: {known}); addresses would be wrong")
        self.build = BUILDS[stamp]
        self.log(f"DisneyUPC.exe build {stamp:#x}: {self.build['name']}")
        # Steam build: SteamStub restarts the game through Steam (losing the debugger) unless it looks
        # launched by Steam; normal heap instead of the debug heap so heap flags don't reveal the debugger.
        if "app_id" in self.build:
            os.environ.setdefault("SteamAppId", str(self.build["app_id"]))
            os.environ.setdefault("SteamGameId", str(self.build["app_id"]))
        os.environ.setdefault("_NO_DEBUG_HEAP", "1")
        si = STARTUPINFO(); si.cb = ctypes.sizeof(si); pi = PROCESS_INFORMATION()
        attach = "app_id" in self.build
        # SteamStub kills the game when started under a debugger, so for the Steam build start it normally
        # and attach once the stub has decrypted .text (before the game's own code gets going).
        if not k.CreateProcessW(exe, None, None, None, False,
                                4 if attach else 2,  # CREATE_SUSPENDED / DEBUG_ONLY_THIS_PROCESS
                                None, GAME_DIR, ctypes.byref(si), ctypes.byref(pi)):
            raise OSError(f"CreateProcess failed: {ctypes.get_last_error()}")
        self.hp, self.pid = pi.hProcess, pi.dwProcessId
        self.log(f"game started, pid {self.pid}")
        self.attaching = False
        if attach:
            self._attach_at_oep(exe, pi.hThread)

    def _attach_at_oep(self, exe, hthread, timeout=60):
        # SteamStub (flags 0x6: no encryption, no module verification) checks for a debugger and exits (0x54)
        # if it finds one. So: park the game at its original entry point with `jmp $`, let the stub run
        # undebugged, attach when the main thread reaches the OEP, then restore the bytes (see run()).
        oep = self.build["oep"]
        self.oep_orig = self.read(oep, 2)
        self.write(oep, b"\xEB\xFE")
        self._block_thread_hiding()
        k.ResumeThread(hthread)
        end = time.time() + timeout
        while True:
            if k.WaitForSingleObject(self.hp, 0) == 0:
                raise SystemExit("game closed before starting (is Steam running and logged in?)")
            if time.time() > end:
                k.TerminateProcess(self.hp, 1)
                raise SystemExit("game did not reach its entry point in time")
            k.SuspendThread(hthread)
            c = CTX(); c.ContextFlags = 0x10001
            k.Wow64GetThreadContext(hthread, ctypes.byref(c))
            k.ResumeThread(hthread)
            if c.Eip == oep:
                break
            time.sleep(0.005)
        if not k.DebugActiveProcess(self.pid):
            raise OSError(f"DebugActiveProcess failed: {ctypes.get_last_error()}")
        self.attaching = True
        self.log("[steam] SteamStub done, debugger attached at entry point")

    def _on_module(self, path, base):
        name = path.lower()
        if self.gpam is None and (name.endswith(r"syswow64\kernel32.dll") or name.endswith(r"syswow64\kernelbase.dll")):
            rva = _export_rva(path, "GetProcessAffinityMask")
            if rva:
                self.gpam = base + rva
                self.add_bp(self.gpam, self._fake_affinity)
        exit_export = None
        if name.endswith(r"syswow64\kernelbase.dll"):
            exit_export = "ExitProcess"
        elif name.endswith(r"syswow64\ntdll.dll"):
            exit_export = "RtlExitUserProcess"
        if exit_export:
            rva = _export_rva(path, exit_export)
            if rva:
                self.add_bp(base + rva, self._trace_exit)
        if name.endswith(r"syswow64\ntdll.dll"):
            rva = _export_rva(path, "NtQueryInformationProcess")
            if rva:
                self.add_bp(base + rva, self._fake_debug_query)
        if self.windowed and name.endswith(r"syswow64\d3d9.dll"):
            self.add_bp(base + _export_rva(path, "Direct3DCreate9"), self._d3dcreate9)

    def _scan_modules32(self):
        # After DebugActiveProcess on a WOW64 process only 64-bit modules get LOAD_DLL events,
        # so hook the 32-bit DLLs that are already loaded ourselves.
        psapi = ctypes.WinDLL("psapi")
        psapi.EnumProcessModulesEx.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), w.DWORD]
        psapi.GetModuleFileNameExW.argtypes = [w.HANDLE, ctypes.c_void_p, w.LPWSTR, w.DWORD]
        mods = (ctypes.c_void_p * 1024)(); need = w.DWORD()
        psapi.EnumProcessModulesEx(self.hp, mods, ctypes.sizeof(mods), ctypes.byref(need), 1)  # LIST_MODULES_32BIT
        windir = os.environ.get("SystemRoot", r"C:\Windows").lower()
        for base in mods[:need.value // ctypes.sizeof(ctypes.c_void_p)]:
            buf = ctypes.create_unicode_buffer(520)
            psapi.GetModuleFileNameExW(self.hp, base, buf, 520)
            path = buf.value
            if path.lower().startswith(windir + "\\system32\\"):  # 32-bit system DLLs live in SysWOW64
                path = path[:len(windir)] + "\\SysWOW64\\" + path[len(windir) + 10:]
            self._on_module(path, base)

    def _block_thread_hiding(self):
        # The SteamStub DRM calls NtSetInformationThread(main thread, ThreadHideFromDebugger). A hidden thread's
        # breakpoints never reach the debugger, so every hook on the main thread would crash the game. Patch the
        # 32-bit ntdll (already mapped in the suspended process) so that class 0x11 is ignored.
        k.VirtualQueryEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
        k.VirtualAllocEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, w.DWORD, w.DWORD]
        k.VirtualAllocEx.restype = ctypes.c_void_p
        psapi = ctypes.WinDLL("psapi")
        psapi.GetMappedFileNameW.argtypes = [w.HANDLE, ctypes.c_void_p, w.LPWSTR, w.DWORD]
        mbi = (ctypes.c_ulonglong * 6)()  # MEMORY_BASIC_INFORMATION64: base, allocbase, prot+pad, size, state/prot, type
        addr, ntdll32 = 0x10000, None
        while addr < 0x100000000 and k.VirtualQueryEx(self.hp, addr, mbi, ctypes.sizeof(mbi)):
            base, size = mbi[0], mbi[3]
            if (mbi[5] & 0xFFFFFFFF) == 0x1000000 and base == mbi[1]:  # MEM_IMAGE allocation start
                buf = ctypes.create_unicode_buffer(520)
                psapi.GetMappedFileNameW(self.hp, base, buf, 520)
                if buf.value.lower().endswith(r"\syswow64\ntdll.dll"):
                    ntdll32 = base; break
            addr = base + size
        if not ntdll32:
            self.log("[steam] 32-bit ntdll not found; thread hiding not blocked"); return
        windir = os.environ.get("SystemRoot", r"C:\Windows")
        func = ntdll32 + _export_rva(os.path.join(windir, "SysWOW64", "ntdll.dll"), "NtSetInformationThread")
        orig = self.read(func, 5)
        if orig[0] != 0xB8:  # mov eax, syscall-number
            self.log(f"[steam] unexpected NtSetInformationThread prologue {orig.hex()}; not hooked"); return
        cave = None
        for hint in range(0x10000000, 0x70000000, 0x01000000):  # must be below 4 GB for 32-bit code
            cave = k.VirtualAllocEx(self.hp, hint, 0x1000, 0x3000, 0x40)
            if cave: break
        # cmp dword [esp+8],11h / jne +5 / xor eax,eax / ret 10h / <orig 5 bytes> / jmp func+5
        code = bytes.fromhex("837c24081175 05 31c0 c21000".replace(" ", "")) + orig
        code += b"\xE9" + struct.pack("<i", (func + 5) - (cave + len(code) + 5))
        self.write(cave, code)
        self.write(func, b"\xE9" + struct.pack("<i", cave - (func + 5)))
        self.log(f"[steam] blocked ThreadHideFromDebugger (ntdll32 {ntdll32:#x})")

    def run(self, until=None):
        ev = ctypes.create_string_buffer(256)
        while until is None or time.time() < until:
            if not k.WaitForDebugEvent(ev, 500):
                continue
            code, pid, tid = struct.unpack_from("<III", ev.raw, 0)
            cont = DBG_CONTINUE
            if code == 6:  # LOAD_DLL
                hfile, base = struct.unpack_from("<QQ", ev.raw, 16)
                buf = ctypes.create_unicode_buffer(520)
                k.GetFinalPathNameByHandleW(hfile, buf, 520, 0)
                if hfile: k.CloseHandle(hfile)
                self._on_module(buf.value[4:], base)  # strip \\?\
            elif code == 1:  # EXCEPTION
                exc, _f, _r, addr = struct.unpack_from("<IIQQ", ev.raw, 16)
                first = struct.unpack_from("<I", ev.raw, 16 + 152)[0]
                if os.environ.get("DU_TRACE"):
                    self.log(f"[trace] exc {exc:#x} at {addr:#x} tid={tid} first={first} ours={addr in self.bps}")
                if exc == WX86_BREAKPOINT and addr in self.bps:
                    orig, cb = self.bps[addr]
                    th, ctx = self._ctx(tid)
                    ctx.Eip = addr
                    r = cb(self, ctx)
                    if r == "once":  # one-shot: restore the original byte and forget the breakpoint
                        self.write(addr, orig); del self.bps[addr]
                    elif not r:
                        # run the original instruction once, then re-arm the breakpoint
                        self.write(addr, orig); ctx.EFlags |= 0x100; self.pending[tid] = addr
                    k.Wow64SetThreadContext(th, ctypes.byref(ctx))
                elif exc == WX86_SINGLE_STEP and tid in self.pending:
                    self.write(self.pending.pop(tid), b"\xCC")
                elif exc in (0x80000003, WX86_BREAKPOINT) and self.attaching:
                    # attach break-in: all LOAD_DLL events (and our API breakpoints) are in, .text is decrypted
                    self.attaching = False
                    self._hide_peb()  # attaching set PEB.BeingDebugged; the stub's DRM thread checks it
                    self._scan_modules32()
                    self.log(f"[steam] hooked 32-bit DLLs ({len(self.bps)} breakpoints)")
                    self._game_ready()
                    self.write(self.build["oep"], self.oep_orig)  # remove `jmp $`: the game starts now
                    self.log("[steam] game resumed")
                elif exc in (0x80000003, WX86_BREAKPOINT):
                    self.log(f"[debug] external breakpoint at {addr:#x} (first={first})")
                    if exc == WX86_BREAKPOINT:  # 32-bit loader breakpoint: PEB32 is set up now
                        self._hide_peb()
                        self.log("[debug] cleared PEB debug flags")
                else:
                    if not first:
                        self.log(f"[crash] exception {exc:#010x} at {addr:#x}")
                    cont = DBG_NOT_HANDLED
            elif code == 5:  # EXIT_PROCESS
                self.log(f"game exited (code {struct.unpack_from('<I', ev.raw, 16)[0]:#x})")
                return
            k.ContinueDebugEvent(pid, tid, cont)

if __name__ == "__main__":
    d = Debugger(cores=int(sys.argv[1]) if len(sys.argv) > 1 else 4)
    d.launch()
    d.run(until=time.time() + float(sys.argv[2]) if len(sys.argv) > 2 else None)
