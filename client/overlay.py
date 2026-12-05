"""Overlay de avisos — caixa pequena num canto da janela do jogo (lista de mensagens que expiram).

O jogo não tem notificações de texto livre (UIControllerNotifications é comandado pela timeline dos
níveis — ver NOTES.md), por isso isto é uma janela à parte, sem bordas, transparente e que deixa os
cliques passarem, colada ao canto da área cliente do jogo. Não toca no processo do jogo.

Uso:  overlay.notify(hwnd_do_jogo, "texto")   — seguro de qualquer thread; arranca na 1.ª chamada.
"""
import ctypes, ctypes.wintypes as w, queue, threading, time

LIFETIME = 15.0          # segundos que cada mensagem fica visível
MAX_LINES = 6            # mais antigas saem primeiro se passar disto
MARGIN = 12              # px do canto da área cliente
WIDTH = 340
CORNER = "bottom-left"   # bottom-left | bottom-right | top-left | top-right
KEY = "#ff00ff"          # cor-chave: o fundo da janela fica 100% transparente
COLORS = {"info": "#ffffff", "check": "#ffd34d", "item": "#7fe08a", "warn": "#ff6b6b",
          "other": "#7ab8ff",     # checks entre outros jogadores (mensagens do AP)
          "player": "#d29bff"}    # alguém entrou/saiu da sala, meta/release/collect dos outros

u32 = ctypes.WinDLL("user32", use_last_error=True)
_set_ptr = getattr(u32, "SetWindowLongPtrW", u32.SetWindowLongW)   # Python 64-bit: versão Ptr
_set_ptr.argtypes, _set_ptr.restype = [w.HWND, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t
u32.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
u32.GetForegroundWindow.restype = w.HWND
GWL_EXSTYLE, GWLP_HWNDPARENT = -20, -8
HWND_TOPMOST, HWND_NOTOPMOST = w.HWND(-1), w.HWND(-2)
SWP_ZONLY = 0x0001 | 0x0002 | 0x0010      # NOSIZE | NOMOVE | NOACTIVATE
WS_EX_LAYERED, WS_EX_TRANSPARENT = 0x80000, 0x20
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80, 0x8000000

_q = queue.Queue()
_finder = [None]         # callable -> hwnd do jogo (quando a 1.ª mensagem chega antes da janela)

def set_window_finder(fn):
    _finder[0] = fn
_started = threading.Lock()
_thread = [None]

def notify(game_hwnd, text, kind="info"):
    with _started:
        if _thread[0] is None:
            _thread[0] = threading.Thread(target=_run, daemon=True, name="overlay")
            _thread[0].start()
    _q.put((game_hwnd, str(text), kind))

def find_game_window(pid):
    """Maior janela visível de topo do processo `pid` (fallback quando o mod não forçou janela e
    por isso não registou o hwnd — modo fullscreen)."""
    found = []
    proc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def cb(h, _):
        owner = w.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(owner))
        if owner.value == pid and u32.IsWindowVisible(h) and not u32.GetWindow(h, 4):  # GW_OWNER
            r = w.RECT()
            u32.GetClientRect(h, ctypes.byref(r))
            found.append((r.right * r.bottom, h))
        return True
    u32.EnumWindows(proc(cb), 0)
    return max(found)[1] if found else None

def _client_rect(hwnd):
    r, p = w.RECT(), w.POINT(0, 0)
    if not u32.GetClientRect(hwnd, ctypes.byref(r)) or not u32.ClientToScreen(hwnd, ctypes.byref(p)):
        return None
    return p.x, p.y, r.right, r.bottom

def _run():
    import tkinter as tk
    root = tk.Tk()
    root.overrideredirect(True)
    root.configure(bg=KEY)
    root.attributes("-transparentcolor", KEY)
    root.attributes("-alpha", 0.92)
    root.withdraw()
    frame = tk.Frame(root, bg=KEY)
    frame.pack(fill="both", expand=True)
    msgs = []                                   # [(t_expira, kind, texto)]
    state = {"hwnd": None, "styled": False, "owner": None, "last": time.monotonic(), "top": False}

    def style():
        h = u32.GetParent(root.winfo_id()) or root.winfo_id()
        ex = u32.GetWindowLongW(h, GWL_EXSTYLE)
        u32.SetWindowLongW(h, GWL_EXSTYLE,
                           ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        state["styled"], state["frame"] = True, h

    def rebuild():
        for c in frame.winfo_children():
            c.destroy()
        for _, kind, text in msgs:
            tk.Label(frame, text=text, fg=COLORS.get(kind, COLORS["info"]), bg="#15151f",
                     font=("Segoe UI", 10, "bold"), anchor="w", justify="left",
                     wraplength=WIDTH - 16, padx=8, pady=3).pack(fill="x", pady=1)

    def tick():
        changed = False
        while True:
            try:
                hwnd, text, kind = _q.get_nowait()
            except queue.Empty:
                break
            state["hwnd"] = hwnd or state["hwnd"]
            msgs.append((time.monotonic() + LIFETIME, kind, text))
            del msgs[:-MAX_LINES]
            changed = True
        now = time.monotonic()
        dt, state["last"] = now - state["last"], now
        hwnd = state["hwnd"]
        if not hwnd and _finder[0] and now >= state.get("next_find", 0):
            state["next_find"] = now + 1.0             # procura no máx. 1x/s
            try:
                hwnd = state["hwnd"] = _finder[0]() or None
            except Exception:
                hwnd = None
        rect = hwnd and u32.IsWindow(hwnd) and not u32.IsIconic(hwnd) and _client_rect(hwnd)
        if msgs and not rect:
            # jogo minimizado/sem janela: o relógio das mensagens PARA — não expiram sem serem vistas
            msgs[:] = [(t + dt, k, x) for t, k, x in msgs]
        alive = [m for m in msgs if m[0] > now]
        if len(alive) != len(msgs):
            msgs[:] = alive
            changed = True
        if changed:
            rebuild()
        if msgs and rect:
            if not state["styled"]:
                root.deiconify(); root.update_idletasks(); style()
            if state["owner"] != hwnd:              # dono = janela do jogo: fica por cima dela,
                _set_ptr(state["frame"], GWLP_HWNDPARENT, hwnd)   # não de outras apps
                state["owner"] = hwnd
            root.update_idletasks()
            hh = frame.winfo_reqheight()
            x0, y0, cw, ch = rect
            x = x0 + MARGIN if "left" in CORNER else x0 + cw - WIDTH - MARGIN
            y = y0 + MARGIN if "top" in CORNER else y0 + ch - hh - MARGIN
            root.geometry(f"{WIDTH}x{hh}+{x}+{y}")
            if root.state() == "withdrawn":
                root.deiconify()
            if u32.GetForegroundWindow() == state["frame"]:
                # o deiconify do Tk ACTIVA a janela (apesar de NOACTIVATE): o foco volta ao jogo —
                # sem isto o jogo perde o teclado e, em fullscreen exclusivo, minimiza
                u32.SetForegroundWindow(hwnd)
            # fullscreen (borderless/exclusivo): o jogo fica "sempre no topo" e tapa a janela dona →
            # overlay TOPMOST enquanto o jogo está em 1.º plano; sai do topo ao mudar de app
            fg = u32.GetForegroundWindow()
            want = bool(fg) and fg in (hwnd, state["frame"])
            # posição + ordem aplicadas DIRECTAMENTE (o geometry do Tk às vezes não chega à janela
            # exterior e ela ficava em 0,0); sem SWP_NOZORDER só quando muda o "topmost"
            flags = 0x0010 | (0 if want or state["top"] else 0x0004)   # NOACTIVATE [| NOZORDER]
            u32.SetWindowPos(state["frame"], HWND_TOPMOST if want else HWND_NOTOPMOST,
                             x, y, WIDTH, hh, flags)
            state["top"] = want
        elif root.state() != "withdrawn":
            root.withdraw()
        root.after(100, tick)

    root.after(100, tick)
    root.mainloop()

if __name__ == "__main__":       # teste isolado: python -I client\overlay.py <hwnd decimal>
    import sys
    h = int(sys.argv[1]) if len(sys.argv) > 1 else u32.GetForegroundWindow()
    for i, k in enumerate(("info", "check", "item", "warn")):
        notify(h, f"Mensagem de teste {i + 1} ({k})", k)
    time.sleep(LIFETIME + 2)
