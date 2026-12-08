"""
SNAP-TAP  -  by 7rbai
Windows keyboard tool: Snap Tap (SOCD) for A/D and W/S + Turbo rapid-tap.
Pure Python standard library (ctypes + tkinter). No pip packages needed.
"""
import ctypes
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk

IS_WIN = sys.platform == "win32"
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
CONFIG_PATH = os.path.join(APP_DIR, "snaptap_config.json")

# ---------------------------------------------------------------- theme
BG = "#07050c"
PANEL = "#100b19"
BORDER = "#3b1f66"
BORDER_HI = "#7c3aed"
ACCENT = "#a855f7"
ACCENT_DK = "#6d28d9"
TEXT = "#ede9fe"
MUTED = "#8a7aa6"
KEY_IDLE = "#171021"
KEY_ON = "#9333ea"
FONT = "Segoe UI" if IS_WIN else "DejaVu Sans"

# ---------------------------------------------------------------- key names
VK_NAMES = {
    0x08: "BKSP", 0x09: "TAB", 0x0D: "ENTER", 0x10: "SHIFT", 0x11: "CTRL", 0x12: "ALT",
    0x14: "CAPS", 0x1B: "ESC", 0x20: "SPACE", 0x21: "PGUP", 0x22: "PGDN", 0x23: "END",
    0x24: "HOME", 0x25: "LEFT", 0x26: "UP", 0x27: "RIGHT", 0x28: "DOWN", 0x2D: "INS",
    0x2E: "DEL", 0xA0: "SHIFT", 0xA1: "R-SHIFT", 0xA2: "CTRL", 0xA3: "R-CTRL",
    0xA4: "ALT", 0xA5: "R-ALT", 0xC0: "`", 0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-",
    0xBE: ".", 0xBF: "/", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
}


def vk_name(vk):
    if vk in VK_NAMES:
        return VK_NAMES[vk]
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return "F%d" % (vk - 0x6F)
    if 0x60 <= vk <= 0x69:
        return "NUM%d" % (vk - 0x60)
    return "0x%02X" % vk


VK_W, VK_A, VK_S, VK_D, VK_LSHIFT, VK_SPACE = 0x57, 0x41, 0x53, 0x44, 0xA0, 0x20
TURBO_CHOICES = [VK_W, VK_A, VK_S, VK_D, VK_LSHIFT, VK_SPACE]

DEFAULT_CONFIG = {
    "strafe": {"enabled": True, "a": VK_A, "b": VK_D, "mode": "snap"},
    "walk": {"enabled": True, "a": VK_W, "b": VK_S, "mode": "snap"},
    "turbo": {"enabled": True, "hotkey": 0x14, "mode": "hold",
              "keys": [VK_W, VK_LSHIFT], "rate": 20},
    "app_scope": "locked",   # "any" = every app, "locked" = only the app you play in
    "locked_exe": "",        # the exe it auto-locks to on first key press (e.g. "fivem.exe")
    "hide_key": 0x77,  # F8
    "topmost": True,
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            elif k in cfg:
                cfg[k] = v
    except Exception:
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


# ---------------------------------------------------------------- Win32
if IS_WIN:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        winmm = ctypes.WinDLL("winmm")
        winmm.timeBeginPeriod(1)  # 1 ms sleep precision for turbo
    except Exception:
        winmm = None

    ULONG_PTR = ctypes.c_size_t
    WH_KEYBOARD_LL = 13
    WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP, WM_QUIT = 0x100, 0x101, 0x104, 0x105, 0x12
    LLKHF_INJECTED = 0x10
    KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x1, 0x2, 0x8
    INPUT_KEYBOARD = 1
    MAGIC = 0x7B4A1

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                    ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    LowLevelKeyboardProc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int,
                                              wintypes.WPARAM, wintypes.LPARAM)
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, LowLevelKeyboardProc,
                                         wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int,
                                      wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    user32.MapVirtualKeyW.restype = wintypes.UINT
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                    wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                   wintypes.UINT, wintypes.UINT]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                          wintypes.WPARAM, wintypes.LPARAM]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E,
                    0x5B, 0x5C, 0x6F, 0x90, 0xA3, 0xA5}

    def send_key(vk, up):
        scan = user32.MapVirtualKeyW(vk, 0)
        flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if up else 0)
        if vk in EXTENDED_VKS:
            flags |= KEYEVENTF_EXTENDEDKEY
        inp = INPUT(type=INPUT_KEYBOARD)
        inp.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=MAGIC)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    _exe_buf = ctypes.create_unicode_buffer(512)
    PROCESS_QUERY_LIMITED = 0x1000

    def foreground_exe():
        """Basename (lowercased) of the executable owning the foreground window, or ''."""
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED, False, pid.value)
        if not h:
            return ""
        try:
            size = wintypes.DWORD(512)
            if kernel32.QueryFullProcessImageNameW(h, 0, _exe_buf, ctypes.byref(size)):
                return os.path.basename(_exe_buf.value).lower()
        finally:
            kernel32.CloseHandle(h)
        return ""
else:  # preview mode on non-Windows
    def send_key(vk, up):
        pass

    def foreground_exe():
        return "preview.exe"


# ---------------------------------------------------------------- engine
class Engine:
    """Keyboard logic. handle() runs inside the low-level hook (keep it fast)."""

    def __init__(self, cfg, events):
        self.cfg = cfg
        self.events = events          # queue -> UI thread
        self.lock = threading.RLock()
        self.phys = set()             # keys physically held
        self.virt = set()             # pair keys the game currently sees as down
        self.order = {}
        self.counter = 0
        self.bind_pending = False
        self.turbo_held = False
        self.turbo_toggled = False
        self.focused = True
        self.running = True

    # -- helpers
    def pairs(self):
        out = []
        for name in ("strafe", "walk"):
            p = self.cfg[name]
            if p["enabled"] and p["mode"] != "off":
                out.append((p["a"], p["b"], p["mode"]))
        return out

    def in_pair(self, vk):
        return any(vk in (a, b) for a, b, _ in self.pairs())

    def turbo_on(self):
        t = self.cfg["turbo"]
        if not t["enabled"]:
            return False
        return self.turbo_held if t["mode"] == "hold" else self.turbo_toggled

    def in_scope(self, auto_lock=False):
        """Should SnapTap act in the currently-focused app?"""
        if self.cfg.get("app_scope", "locked") == "any":
            return True
        exe = foreground_exe()
        if not exe:
            return False
        locked = self.cfg.get("locked_exe", "")
        if not locked:
            if not auto_lock:
                return False
            # first key press: lock onto the app you're playing in right now
            self.cfg["locked_exe"] = exe
            self.events.put(("locked", exe))
            return True
        return exe == locked

    def _check_focus(self):
        f = self.in_scope(auto_lock=True)
        if f != self.focused:
            self.focused = f
            # keys held while switching window are natively down in the new window
            self.virt = {k for k in self.phys if self.in_pair(k)} if f else set()
        return f

    def _resolve(self, a, b, mode):
        pa, pb = a in self.phys, b in self.phys
        if pa and pb:
            if mode == "snap":
                want = {a} if self.order.get(a, 0) > self.order.get(b, 0) else {b}
            else:  # neutral
                want = set()
        else:
            want = {k for k in (a, b) if k in self.phys}
        for k in (a, b):
            if k in self.virt and k not in want:
                self.virt.discard(k)
                send_key(k, True)
        for k in (a, b):
            if k in want and k not in self.virt:
                self.virt.add(k)
                send_key(k, False)

    def release_pair(self, a, b):
        with self.lock:
            for k in (a, b):
                if k in self.virt:
                    self.virt.discard(k)
                    send_key(k, True)

    # -- hook entry; returns True to block the original event
    def handle(self, vk, down, injected):
        if injected:
            return False
        with self.lock:
            repeat = down and vk in self.phys
            if down:
                self.phys.add(vk)
            else:
                self.phys.discard(vk)

            if self.bind_pending and down:
                self.bind_pending = False
                self.events.put(("bound", vk))
                return True

            if vk == self.cfg["hide_key"]:
                if down and not repeat:
                    self.events.put(("toggle_window", None))
                return True

            t = self.cfg["turbo"]
            if t["enabled"] and vk == t["hotkey"]:
                if t["mode"] == "hold":
                    self.turbo_held = down
                elif down and not repeat:
                    self.turbo_toggled = not self.turbo_toggled
                return True

            if not self._check_focus():
                return False

            for a, b, mode in self.pairs():
                if vk in (a, b):
                    if repeat:
                        if vk in self.virt:
                            send_key(vk, False)
                        return True
                    if down:
                        self.counter += 1
                        self.order[vk] = self.counter
                    self._resolve(a, b, mode)
                    return True
            return False

    def output_state(self):
        """Keys the game currently sees as pressed (for the live panel)."""
        with self.lock:
            return set(self.virt) | {k for k in self.phys if not self.in_pair(k)}

    # -- turbo loop (own thread)
    def turbo_loop(self):
        was_active = False
        while self.running:
            t = self.cfg["turbo"]
            keys = list(t["keys"])
            active = self.turbo_on() and keys and self.in_scope(auto_lock=True)
            if active:
                was_active = True
                half = 0.5 / max(1, int(t["rate"]))
                for k in keys:
                    send_key(k, False)
                time.sleep(half)
                for k in keys:
                    send_key(k, True)
                time.sleep(half)
            else:
                if was_active:
                    was_active = False
                    # give back keys the player is still physically holding
                    with self.lock:
                        for k in keys:
                            if k in self.virt or (k in self.phys and not self.in_pair(k)):
                                send_key(k, False)
                time.sleep(0.005)


class Hook(threading.Thread):
    def __init__(self, engine):
        super().__init__(daemon=True)
        self.engine = engine
        self.thread_id = None
        self.ok = False

    def run(self):
        if not IS_WIN:
            return
        self.thread_id = kernel32.GetCurrentThreadId()

        def proc(n_code, w_param, l_param):
            if n_code == 0:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                try:
                    if self.engine.handle(kb.vkCode, down, bool(kb.flags & LLKHF_INJECTED)):
                        return 1
                except Exception:
                    pass
            return user32.CallNextHookEx(None, n_code, w_param, l_param)

        self._cb = LowLevelKeyboardProc(proc)
        hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._cb, kernel32.GetModuleHandleW(None), 0)
        self.ok = bool(hook)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if hook:
            user32.UnhookWindowsHookEx(hook)

    def stop(self):
        if IS_WIN and self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)


# ---------------------------------------------------------------- widgets
def card(parent, **kw):
    return tk.Frame(parent, bg=PANEL, highlightbackground=BORDER,
                    highlightcolor=BORDER, highlightthickness=1, **kw)


def small(parent, text, bg=PANEL, fg=MUTED):
    return tk.Label(parent, text=text, bg=bg, fg=fg, font=(FONT, 8, "bold"))


class Toggle(tk.Canvas):
    def __init__(self, master, value, command, bg=PANEL):
        super().__init__(master, width=46, height=24, bg=bg, highlightthickness=0, cursor="hand2")
        self.value, self.command = value, command
        self.bind("<Button-1>", self._click)
        self.draw()

    def _click(self, _):
        self.value = not self.value
        self.draw()
        self.command(self.value)

    def draw(self):
        self.delete("all")
        fill = ACCENT_DK if self.value else "#251c33"
        self.create_oval(1, 1, 23, 23, fill=fill, outline=fill)
        self.create_oval(23, 1, 45, 23, fill=fill, outline=fill)
        self.create_rectangle(12, 1, 34, 23, fill=fill, outline=fill)
        x = 34 if self.value else 12
        self.create_oval(x - 8, 4, x + 8, 20, fill="#f5f3ff" if self.value else MUTED, outline="")


class Segmented(tk.Frame):
    def __init__(self, master, options, value, command):
        super().__init__(master, bg=PANEL)
        self.command, self.labels = command, {}
        for i, (key, label) in enumerate(options):
            lb = tk.Label(self, text=label, font=(FONT, 9, "bold"), cursor="hand2",
                          padx=6, pady=6, highlightthickness=1)
            lb.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
            self.columnconfigure(i, weight=1, uniform="seg")
            lb.bind("<Button-1>", lambda _e, k=key: self.set(k, True))
            self.labels[key] = lb
        self.set(value)

    def set(self, value, notify=False):
        self.value = value
        for key, lb in self.labels.items():
            on = key == value
            lb.configure(bg=ACCENT_DK if on else KEY_IDLE, fg="#ffffff" if on else MUTED,
                         highlightbackground=ACCENT if on else BORDER)
        if notify:
            self.command(value)


class KeyButton(tk.Label):
    def __init__(self, master, app, get, set_):
        super().__init__(master, font=(FONT, 12, "bold"), bg=KEY_IDLE, fg=ACCENT,
                         pady=8, cursor="hand2", highlightthickness=1,
                         highlightbackground=BORDER)
        self.app, self.get, self.set_ = app, get, set_
        self.bind("<Button-1>", lambda _e: app.start_bind(self))
        self.bind("<Enter>", lambda _e: self.configure(highlightbackground=ACCENT))
        self.bind("<Leave>", lambda _e: self.refresh())
        self.refresh()

    def refresh(self):
        self.configure(text=vk_name(self.get()), fg=ACCENT, highlightbackground=BORDER)

    def waiting(self):
        self.configure(text="PRESS A KEY…", fg=TEXT, highlightbackground=ACCENT)


class Chip(tk.Label):
    def __init__(self, master, text, value, command, bg=PANEL):
        super().__init__(master, text=text, font=(FONT, 9, "bold"), padx=9, pady=5,
                         cursor="hand2", highlightthickness=1)
        self.value, self.command = value, command
        self.bind("<Button-1>", self._click)
        self.draw()

    def _click(self, _):
        self.value = not self.value
        self.draw()
        self.command(self.value)

    def draw(self):
        self.configure(bg=ACCENT_DK if self.value else KEY_IDLE,
                       fg="#ffffff" if self.value else MUTED,
                       highlightbackground=ACCENT if self.value else BORDER)


# ---------------------------------------------------------------- app
class App:
    def __init__(self):
        self.cfg = load_config()
        self.events = queue.Queue()
        self.engine = Engine(self.cfg, self.events)
        self.hook = Hook(self.engine)
        self.hook.start()
        threading.Thread(target=self.engine.turbo_loop, daemon=True).start()
        self.binding = None

        self.root = tk.Tk()
        self.root.title("SNAP-TAP by 7rbai")
        self.root.configure(bg=BG)
        try:  # window / alt-tab icon (bundled into the exe by PyInstaller)
            base = getattr(sys, "_MEIPASS", APP_DIR)
            if IS_WIN:
                self.root.iconbitmap(default=os.path.join(base, "icon.ico"))
            else:
                self.root.iconphoto(True, tk.PhotoImage(file=os.path.join(base, "icon.png")))
        except Exception:
            pass
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", self.cfg["topmost"])
        w, h = 800, 690
        sx, sy = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry("%dx%d+%d+%d" % (w, h, (sx - w) // 2, (sy - h) // 2))

        outer = tk.Frame(self.root, bg=BG, highlightbackground=BORDER_HI, highlightthickness=1)
        outer.pack(fill="both", expand=True)
        self._titlebar(outer)
        body = tk.Frame(outer, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=(4, 0))
        body.columnconfigure(0, weight=1, uniform="col")
        body.columnconfigure(1, weight=1, uniform="col")

        left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        body.rowconfigure(0, weight=1)

        self._pair_card(left, "strafe", "Strafe Pair", "KEY LEFT", "KEY RIGHT").pack(fill="x", pady=(0, 10))
        self._pair_card(left, "walk", "Walk Pair", "KEY FORWARD", "KEY BACKWARD").pack(fill="x", pady=(0, 10))
        self._turbo_card(left).pack(fill="x")

        self._state_card(right).pack(fill="both", expand=True, pady=(0, 10))
        bottom = tk.Frame(right, bg=BG)
        bottom.pack(fill="x")
        bottom.columnconfigure(0, weight=1, uniform="b")
        bottom.columnconfigure(1, weight=1, uniform="b")
        self._options_card(bottom).grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self._hide_card(bottom).grid(row=0, column=1, sticky="nsew", padx=(5, 0))

        self._footer(outer)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(30, self.tick)

    # ---------- sections
    def _titlebar(self, parent):
        bar = tk.Frame(parent, bg=BG, height=54)
        bar.pack(fill="x", padx=14, pady=(10, 6))
        title = tk.Frame(bar, bg=BG)
        title.pack(side="left")
        tk.Label(title, text="7RBAI", font=(FONT, 16, "bold"), bg=BG, fg=ACCENT).pack(side="left")
        tk.Label(title, text=" SNAP-TAP", font=(FONT, 16, "bold"), bg=BG, fg=TEXT).pack(side="left")

        btns = tk.Frame(bar, bg=BG)
        btns.pack(side="right")
        for sym, cmd in (("✕", self.quit), ("—", self.hide)):
            b = tk.Label(btns, text=sym, font=(FONT, 11, "bold"), bg=KEY_IDLE, fg=TEXT,
                         width=3, pady=3, cursor="hand2", highlightthickness=1,
                         highlightbackground=BORDER)
            b.pack(side="right", padx=(6, 0))
            b.bind("<Button-1>", lambda _e, c=cmd: c())
        self.pin_btn = tk.Label(btns, text="📌", font=(FONT, 10), bg=KEY_IDLE, width=3, pady=4,
                                cursor="hand2", highlightthickness=1)
        self.pin_btn.pack(side="right", padx=(6, 0))
        self.pin_btn.bind("<Button-1>", lambda _e: self.toggle_topmost())
        self._draw_pin()

        status_text = "●  HOOK ACTIVE" if IS_WIN else "●  PREVIEW MODE"
        self.status = tk.Label(btns, text=status_text, font=(FONT, 9, "bold"), bg="#1b0f2e",
                               fg=ACCENT, padx=12, pady=5, highlightthickness=1,
                               highlightbackground=ACCENT_DK)
        self.status.pack(side="right", padx=(0, 8))

        for w in (bar, title) + tuple(title.winfo_children()):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)

    def _pair_card(self, parent, name, title, la, lb):
        p = self.cfg[name]
        c = card(parent)
        head = tk.Frame(c, bg=PANEL)
        head.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(head, text="%s (%s / %s)" % (title, vk_name(p["a"]), vk_name(p["b"])),
                 font=(FONT, 11, "bold"), bg=PANEL, fg=TEXT).pack(side="left")
        head_label = head.winfo_children()[0]

        def on_toggle(v):
            p["enabled"] = v
            if not v:
                self.engine.release_pair(p["a"], p["b"])
            self.save()
        Toggle(head, p["enabled"], on_toggle).pack(side="right")

        keys = tk.Frame(c, bg=PANEL)
        keys.pack(fill="x", padx=12)
        keys.columnconfigure(0, weight=1, uniform="k")
        keys.columnconfigure(1, weight=1, uniform="k")
        small(keys, la).grid(row=0, column=0, sticky="w")
        small(keys, lb).grid(row=0, column=1, sticky="w", padx=(8, 0))

        def setter(slot):
            def _set(vk):
                self.engine.release_pair(p["a"], p["b"])
                p[slot] = vk
                head_label.configure(text="%s (%s / %s)" % (title, vk_name(p["a"]), vk_name(p["b"])))
            return _set
        KeyButton(keys, self, lambda: p["a"], setter("a")).grid(row=1, column=0, sticky="ew", pady=(3, 0))
        KeyButton(keys, self, lambda: p["b"], setter("b")).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(3, 0))

        small(c, "RESOLUTION MODE").pack(anchor="w", padx=12, pady=(10, 3))

        def on_mode(m):
            self.engine.release_pair(p["a"], p["b"])
            p["mode"] = m
            self.save()
        Segmented(c, [("snap", "Snap Tap"), ("neutral", "Neutral"), ("off", "Disabled")],
                  p["mode"], on_mode).pack(fill="x", padx=12, pady=(0, 12))
        return c

    def _turbo_card(self, parent):
        t = self.cfg["turbo"]
        c = card(parent)
        head = tk.Frame(c, bg=PANEL)
        head.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(head, text="Turbo Tap (Rapid Press)", font=(FONT, 11, "bold"),
                 bg=PANEL, fg=TEXT).pack(side="left")
        Toggle(head, t["enabled"], lambda v: self._set_turbo("enabled", v)).pack(side="right")

        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x", padx=12)
        row.columnconfigure(0, weight=1, uniform="t")
        row.columnconfigure(1, weight=1, uniform="t")
        small(row, "HOTKEY").grid(row=0, column=0, sticky="w")
        small(row, "ACTIVATION").grid(row=0, column=1, sticky="w", padx=(8, 0))
        KeyButton(row, self, lambda: t["hotkey"],
                  lambda vk: t.__setitem__("hotkey", vk)).grid(row=1, column=0, sticky="ew", pady=(3, 0))
        seg_holder = tk.Frame(row, bg=PANEL)
        seg_holder.grid(row=1, column=1, sticky="nsew", padx=(8, 0), pady=(3, 0))
        Segmented(seg_holder, [("hold", "Hold"), ("toggle", "Toggle")], t["mode"],
                  lambda m: self._set_turbo("mode", m)).pack(fill="both", expand=True)

        small(c, "KEYS TO SPAM").pack(anchor="w", padx=12, pady=(10, 3))
        chips = tk.Frame(c, bg=PANEL)
        chips.pack(fill="x", padx=12)
        for vk in TURBO_CHOICES:
            Chip(chips, vk_name(vk), vk in t["keys"],
                 lambda on, k=vk: self._turbo_key(k, on)).pack(side="left", padx=(0, 5))

        rate_row = tk.Frame(c, bg=PANEL)
        rate_row.pack(fill="x", padx=12, pady=(8, 10))
        small(rate_row, "SPEED").pack(side="left")
        self.rate_lbl = tk.Label(rate_row, text="%d / sec" % t["rate"], font=(FONT, 9, "bold"),
                                 bg=PANEL, fg=ACCENT, width=8, anchor="e")
        self.rate_lbl.pack(side="right")
        scale = tk.Scale(rate_row, from_=5, to=50, orient="horizontal", showvalue=False,
                         bg=ACCENT_DK, troughcolor=KEY_IDLE, activebackground=ACCENT,
                         highlightthickness=0, bd=0, sliderrelief="flat", sliderlength=18,
                         width=10, command=self._set_rate)
        scale.set(t["rate"])
        scale.configure(fg=ACCENT)
        scale.pack(side="left", fill="x", expand=True, padx=8)
        return c

    def _state_card(self, parent):
        c = card(parent)
        tk.Label(c, text="REAL-TIME INPUT STATE", font=(FONT, 10, "bold"),
                 bg=PANEL, fg=TEXT).pack(anchor="w", padx=14, pady=(12, 0))
        self.canvas = tk.Canvas(c, bg=PANEL, highlightthickness=0, height=260)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=10)
        self.canvas.bind("<Configure>", lambda _e: self.draw_state(force=True))
        self.turbo_lbl = tk.Label(c, text="", font=(FONT, 9, "bold"), bg=PANEL, fg=ACCENT)
        self.turbo_lbl.pack(pady=(0, 10))
        self._last_state = None
        return c

    def _options_card(self, parent):
        c = card(parent)
        inner = tk.Frame(c, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=10, pady=10)
        small(inner, "WHERE IT WORKS").pack(anchor="w")
        seg = Segmented(inner, [("locked", "This game"), ("any", "Any app")],
                        self.cfg.get("app_scope", "locked"), self._set_scope)
        seg.pack(fill="x", pady=(4, 6))
        self.lock_lbl = tk.Label(inner, text="", font=(FONT, 8, "bold"), bg=PANEL, fg=ACCENT,
                                 anchor="w", justify="left", wraplength=150)
        self.lock_lbl.pack(anchor="w")
        clr = tk.Label(inner, text="↻ غيّر اللعبة", font=(FONT, 8, "bold"), bg=KEY_IDLE, fg=MUTED,
                       cursor="hand2", padx=6, pady=2, highlightthickness=1, highlightbackground=BORDER)
        clr.pack(anchor="w", pady=(4, 0))
        clr.bind("<Button-1>", lambda _e: self._clear_lock())
        self._refresh_lock_label()
        return c

    def _hide_card(self, parent):
        c = card(parent)
        inner = tk.Frame(c, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=10, pady=10)
        KeyButton(inner, self, lambda: self.cfg["hide_key"],
                  lambda vk: self.cfg.__setitem__("hide_key", vk)).pack(fill="x")
        tk.Label(inner, text="HOTKEY TO HIDE / SHOW", font=(FONT, 8, "bold"),
                 bg=PANEL, fg=ACCENT).pack(pady=(6, 0))
        return c

    def _footer(self, parent):
        f = tk.Frame(parent, bg=BG)
        f.pack(fill="x", padx=14, pady=10)
        tk.Label(f, text="by 7rbai", font=(FONT, 10, "bold italic"), bg=BG, fg=ACCENT).pack(side="left")
        tk.Label(f, text="click any key box to rebind", font=(FONT, 8),
                 bg=BG, fg=MUTED).pack(side="right")

    # ---------- live state drawing
    def draw_state(self, force=False):
        out = self.engine.output_state()
        turbo = self.engine.turbo_on()
        state = (frozenset(out), turbo, self.canvas.winfo_width(), self.canvas.winfo_height())
        if state == self._last_state and not force:
            return
        self._last_state = state
        cv = self.canvas
        cv.delete("all")
        W, H = max(cv.winfo_width(), 10), max(cv.winfo_height(), 10)
        s = min(66, (W - 40) // 3 - 10)
        gap = 10
        cx = W // 2
        top = max(6, (H - (s * 2 + gap * 2 + s * 0.6)) // 2)
        up, left = self.cfg["walk"]["a"], self.cfg["strafe"]["a"]
        down, right = self.cfg["walk"]["b"], self.cfg["strafe"]["b"]
        layout = [
            (up, cx - s / 2, top, s),
            (left, cx - s / 2 - s - gap, top + s + gap, s),
            (down, cx - s / 2, top + s + gap, s),
            (right, cx + s / 2 + gap, top + s + gap, s),
        ]
        for vk, x, y, w in layout:
            self._key(cv, vk_name(vk), x, y, w, s, vk in out)
        y2 = top + 2 * s + 2 * gap
        bw = 3 * s + 2 * gap
        half = (bw - gap) / 2
        x0 = cx - bw / 2
        self._key(cv, "SHIFT", x0, y2, half, s * 0.6, VK_LSHIFT in out or 0x10 in out)
        self._key(cv, "SPACE", x0 + half + gap, y2, half, s * 0.6, VK_SPACE in out)
        self.turbo_lbl.configure(text="⚡ TURBO ON" if turbo else " ")

    def _key(self, cv, text, x, y, w, h, on):
        fill = KEY_ON if on else KEY_IDLE
        outline = "#d8b4fe" if on else BORDER
        r = 8
        pts = [x + r, y, x + w - r, y, x + w, y, x + w, y + r, x + w, y + h - r, x + w, y + h,
               x + w - r, y + h, x + r, y + h, x, y + h, x, y + h - r, x, y + r, x, y]
        cv.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=2 if on else 1)
        cv.create_text(x + w / 2, y + h / 2, text=text, fill="#ffffff" if on else ACCENT,
                       font=(FONT, 14 if h > 50 else 10, "bold"))

    # ---------- actions
    def start_bind(self, button):
        if self.binding:
            self.binding.refresh()
        self.binding = button
        button.waiting()
        self.engine.bind_pending = True

    def tick(self):
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == "bound" and self.binding:
                    if val != 0x1B:  # ESC cancels
                        self.binding.set_(val)
                        self.save()
                    self.binding.refresh()
                    self.binding = None
                    self.draw_state(force=True)
                elif kind == "toggle_window":
                    if self.root.state() == "withdrawn":
                        self.show()
                    else:
                        self.hide()
                elif kind == "locked":
                    self.save()
                    self._refresh_lock_label()
        except queue.Empty:
            pass
        self.draw_state()
        self.root.after(30, self.tick)

    def _set_turbo(self, key, val):
        self.cfg["turbo"][key] = val
        self.engine.turbo_toggled = False
        self.save()

    def _turbo_key(self, vk, on):
        keys = self.cfg["turbo"]["keys"]
        if on and vk not in keys:
            keys.append(vk)
        elif not on and vk in keys:
            keys.remove(vk)
        self.save()

    def _set_rate(self, v):
        self.cfg["turbo"]["rate"] = int(float(v))
        self.rate_lbl.configure(text="%d / sec" % self.cfg["turbo"]["rate"])
        self.save()

    def _set_cfg(self, key, val):
        self.cfg[key] = val
        self.save()

    def _set_scope(self, scope):
        self.cfg["app_scope"] = scope
        self.engine.focused = (scope == "any")
        self.save()
        self._refresh_lock_label()

    def _clear_lock(self):
        self.cfg["locked_exe"] = ""
        self.save()
        self._refresh_lock_label()

    def _refresh_lock_label(self):
        if self.cfg.get("app_scope", "locked") == "any":
            self.lock_lbl.configure(text="يشتغل في أي تطبيق مفتوح")
        else:
            exe = self.cfg.get("locked_exe", "")
            if exe:
                self.lock_lbl.configure(text="مقفول على:  %s" % exe)
            else:
                self.lock_lbl.configure(text="بيقفل على أول لعبة تضغط فيها")

    def toggle_topmost(self):
        self.cfg["topmost"] = not self.cfg["topmost"]
        self.root.attributes("-topmost", self.cfg["topmost"])
        self._draw_pin()
        self.save()

    def _draw_pin(self):
        on = self.cfg["topmost"]
        self.pin_btn.configure(bg=ACCENT_DK if on else KEY_IDLE,
                               highlightbackground=ACCENT if on else BORDER)

    def hide(self):
        self.root.withdraw()

    def show(self):
        self.root.deiconify()
        self.root.attributes("-topmost", self.cfg["topmost"])
        self.root.lift()

    def save(self):
        save_config(self.cfg)

    def _drag_start(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        self.root.geometry("+%d+%d" % (e.x_root - self._dx, e.y_root - self._dy))

    def quit(self):
        self.engine.running = False
        for name in ("strafe", "walk"):
            self.engine.release_pair(self.cfg[name]["a"], self.cfg[name]["b"])
        self.save()
        self.hook.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()
