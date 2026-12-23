"""The Windows half of AutoTyper: keystrokes, clicks, clipboard, windows and screenshots.

autotyper_mac.py has the same functions for macOS. autotyper.py uses whichever fits.
"""

import ctypes
import struct
import threading
import time
import tkinter as tk
import zlib
from ctypes import wintypes

from autotyper_keys import *

HOTKEY_LABEL = "F9"
SHORTCUT = "Ctrl"  # the key held for copy, paste and undo
MODIFIER_NAMES = "Shift/Ctrl/Alt"
UI_FONT = ("Segoe UI", 10)
UI_FONT_BOLD = ("Segoe UI Semibold", 10)
MONO_FONT = ("Consolas", 10)
HINT_COLOR = "#5f6368"
CLEAR_COLOR = "#ff00fe"  # painted pixels in this color are see-through in overlays
JOIN_SPACES = False

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

ULONG_PTR = ctypes.c_size_t
LRESULT = wintypes.LPARAM

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MONITOR_DEFAULTTONEAREST = 2
SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
HALFTONE = 4
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
MAPVK_VK_TO_VSC = 0

WH_KEYBOARD_LL = 13
HC_ACTION = 0
LLKHF_INJECTED = 0x10
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_QUIT = 0x0012
SM_SWAPBUTTON = 23
SW_RESTORE = 9
MB_ICONWARNING = 0x30
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

# Navigation keys must be flagged "extended", otherwise Windows can treat
# them as numpad keys (and Shift+Home turns into plain Home with NumLock on).
EXTENDED_KEYS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.VkKeyScanW.argtypes = (wintypes.WCHAR,)
user32.VkKeyScanW.restype = ctypes.c_short
user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.argtypes = (ctypes.c_int,)
user32.GetKeyState.restype = ctypes.c_short
user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
user32.GetCursorPos.restype = wintypes.BOOL
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.IsWindow.argtypes = (wintypes.HWND,)
user32.IsWindow.restype = wintypes.BOOL
user32.IsIconic.argtypes = (wintypes.HWND,)
user32.IsIconic.restype = wintypes.BOOL
user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
user32.ShowWindow.restype = wintypes.BOOL
user32.MessageBeep.argtypes = (wintypes.UINT,)
user32.MessageBeep.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
user32.GetSystemMetrics.restype = ctypes.c_int
user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
user32.GetMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = (ctypes.POINTER(wintypes.MSG),)
user32.DispatchMessageW.argtypes = (ctypes.POINTER(wintypes.MSG),)
user32.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
user32.SetCursorPos.restype = wintypes.BOOL
user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.GetDC.argtypes = (wintypes.HWND,)
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
user32.ReleaseDC.restype = ctypes.c_int
gdi32.CreateCompatibleDC.argtypes = (wintypes.HDC,)
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int)
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = (wintypes.HDC, wintypes.HGDIOBJ)
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SetStretchBltMode.argtypes = (wintypes.HDC, ctypes.c_int)
gdi32.SetBrushOrgEx.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
gdi32.StretchBlt.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.DWORD)
gdi32.StretchBlt.restype = wintypes.BOOL
gdi32.GetDIBits.argtypes = (wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                            ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT)
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
gdi32.DeleteDC.argtypes = (wintypes.HDC,)
kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalFree.argtypes = (wintypes.HGLOBAL,)
user32.OpenClipboard.argtypes = (wintypes.HWND,)
user32.OpenClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = (wintypes.UINT,)
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
user32.SetClipboardData.restype = wintypes.HANDLE
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD


def _key_event(vk=0, scan=0, flags=0):
    event = INPUT(type=INPUT_KEYBOARD)
    event.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return event


def _vk_event(vk, up=False):
    flags = KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_KEYS else 0
    if up:
        flags |= KEYEVENTF_KEYUP
    return _key_event(vk, user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC), flags)


def _unicode_events(ch):
    # Characters outside the BMP (emoji etc.) go out as a UTF-16 surrogate pair.
    data = ch.encode("utf-16-le")
    events = []
    for i in range(0, len(data), 2):
        unit = int.from_bytes(data[i:i + 2], "little")
        events.append(_key_event(0, unit, KEYEVENTF_UNICODE))
        events.append(_key_event(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    return events


def _real_key_events(ch):
    """Physical-style key presses for ch on the current keyboard layout, or None."""
    if len(ch.encode("utf-16-le")) != 2:
        return None
    scan = user32.VkKeyScanW(ch)
    if scan == -1:
        return None
    vk, state = scan & 0xFF, (scan >> 8) & 0xFF
    if state & ~0x07:
        return None
    shift = bool(state & 1)
    if 0x41 <= vk <= 0x5A and user32.GetKeyState(VK_CAPITAL) & 1:
        shift = not shift
    mods = [m for m, on in ((VK_SHIFT, shift), (VK_CONTROL, state & 2), (VK_MENU, state & 4)) if on]
    return ([_vk_event(m) for m in mods] + [_vk_event(vk), _vk_event(vk, up=True)]
            + [_vk_event(m, up=True) for m in reversed(mods)])


def _mouse_event(flags):
    event = INPUT(type=INPUT_MOUSE)
    event.u.mi = MOUSEINPUT(0, 0, 0, flags, 0, 0)
    return event


def _send(events):
    array = (INPUT * len(events))(*events)
    if user32.SendInput(len(events), array, ctypes.sizeof(INPUT)) != len(events):
        raise OSError("Windows blocked the keystrokes. If the target app runs as administrator, "
                      "run AutoTyper as administrator too.")


def press(vk, *mods):
    """Press a key once with the given modifiers held."""
    _send([_vk_event(m) for m in mods] + [_vk_event(vk), _vk_event(vk, up=True)]
          + [_vk_event(m, up=True) for m in reversed(mods)])


def split_text(text):
    """The parts of a text to type one after the other: every character by itself."""
    return text


def type_char(ch, real_keys=False):
    events = _real_key_events(ch) if real_keys else None
    _send(events or _unicode_events(ch))


def is_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def window_pid(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def window_title(hwnd):
    buf = ctypes.create_unicode_buffer(200)
    user32.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value or "another window"


def _open_clipboard(hwnd=None):
    for _ in range(50):  # another app may be holding it for a moment
        if user32.OpenClipboard(hwnd):
            return True
        time.sleep(0.01)
    return False


def clipboard_text():
    """The text on the clipboard, or None if it holds something else."""
    if not _open_clipboard():
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        address = kernel32.GlobalLock(handle) if handle else None
        if not address:
            return None
        try:
            return ctypes.wstring_at(address)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def set_clipboard_text(text, hwnd=None):
    data = text.encode("utf-16-le") + b"\0\0"
    if not _open_clipboard(hwnd):
        return
    try:
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        address = kernel32.GlobalLock(handle) if handle else None
        if not address:
            return
        ctypes.memmove(address, data, len(data))
        kernel32.GlobalUnlock(handle)
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
    finally:
        user32.CloseClipboard()


def clipboard_sequence():
    """A number that changes whenever anyone puts something on the clipboard."""
    return user32.GetClipboardSequenceNumber()


def copy_for_paste(root, text):
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update_idletasks()


# ---- windows and the mouse ----

def foreground_window():
    return user32.GetForegroundWindow()


def window_exists(hwnd):
    return bool(user32.IsWindow(hwnd))


def bring_to_front(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)


def beep():
    user32.MessageBeep(MB_ICONWARNING)


def cursor_pos():
    pt = wintypes.POINT()
    return (pt.x, pt.y) if user32.GetCursorPos(ctypes.byref(pt)) else None


def click_button_down():
    """Whether the button used for normal clicks is held."""
    return is_down(VK_RBUTTON if user32.GetSystemMetrics(SM_SWAPBUTTON) else VK_LBUTTON)


def finish_click(front, spot):
    """Nothing to do: on Windows a click reaches the window even if it was not in front."""


def click_at(x, y):
    user32.SetCursorPos(x, y)
    time.sleep(0.05)
    # SendInput presses physical buttons; with buttons swapped, a normal click is the physical right one.
    if user32.GetSystemMetrics(SM_SWAPBUTTON):
        _send([_mouse_event(MOUSEEVENTF_RIGHTDOWN), _mouse_event(MOUSEEVENTF_RIGHTUP)])
    else:
        _send([_mouse_event(MOUSEEVENTF_LEFTDOWN), _mouse_event(MOUSEEVENTF_LEFTUP)])


# ---- F9 and Esc ----

class KeyboardWatcher(threading.Thread):
    """Low-level keyboard hook. F9 starts, pauses and resumes typing; a real Esc press stops it.

    Keys we inject ourselves are flagged by Windows and ignored here, which is
    what lets the typer press Esc in editors without stopping itself.
    """

    def __init__(self, on_hotkey):
        super().__init__(daemon=True, name="keyboard-watcher")
        self.on_hotkey = on_hotkey
        self.armed = threading.Event()   # set while waiting for a click or typing, not while paused
        self.escape = threading.Event()  # set when the user presses Esc while armed
        self.ready = threading.Event()
        self.ok = False
        self._hotkey_held = False  # so holding F9 down does not start and then pause
        self._thread_id = None
        self._proc = HOOKPROC(self._callback)

    def run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
        self.ok = bool(hook)
        self.ready.set()
        if not hook:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnhookWindowsHookEx(hook)

    def _callback(self, n_code, w_param, l_param):
        try:
            if n_code == HC_ACTION:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not kb.flags & LLKHF_INJECTED:
                    down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    if kb.vkCode == VK_F9:
                        if down and not self._hotkey_held:
                            self.on_hotkey()
                        self._hotkey_held = down
                        return 1  # swallow it so the target app never sees F9
                    if kb.vkCode == VK_ESCAPE and self.armed.is_set():
                        if down:
                            self.escape.set()
                        return 1
        except Exception:
            pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def stop(self):
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)


# ---- screenshots ----

_QUANTIZE = bytes(v & 0xF8 for v in range(256))


def _encode_png(width, height, rgb):
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def capture_screen(hwnd=None, max_side=1600):
    """Screenshot the monitor showing hwnd (or the mouse), scaled down to max_side.

    Returns (png_bytes, (left, top, width, height)) where the rectangle is the
    monitor's area in screen pixels.
    """
    if hwnd:
        monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    else:
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        monitor = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        raise OSError("Could not read the screen size.")
    r = info.rcMonitor
    left, top, width, height = r.left, r.top, r.right - r.left, r.bottom - r.top
    scale = min(1.0, max_side / max(width, height))
    w, h = max(1, round(width * scale)), max(1, round(height * scale))

    screen_dc = user32.GetDC(None)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bitmap = gdi32.CreateCompatibleBitmap(screen_dc, w, h)
    try:
        old = gdi32.SelectObject(mem_dc, bitmap)
        gdi32.SetStretchBltMode(mem_dc, HALFTONE)
        gdi32.SetBrushOrgEx(mem_dc, 0, 0, None)
        copied = gdi32.StretchBlt(mem_dc, 0, 0, w, h, screen_dc, left, top, width, height, SRCCOPY | CAPTUREBLT)
        gdi32.SelectObject(mem_dc, old)  # GetDIBits wants the bitmap deselected
        if not copied:
            raise OSError("Could not capture the screen.")
        header = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=w, biHeight=-h,
                                  biPlanes=1, biBitCount=32, biCompression=0)
        pixels = ctypes.create_string_buffer(w * h * 4)
        if gdi32.GetDIBits(mem_dc, bitmap, 0, h, pixels, ctypes.byref(header), 0) != h:
            raise OSError("Could not read the screenshot pixels.")
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)

    bgra = pixels.raw
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    # Dropping the 3 lowest bits of each color looks the same but compresses about 2.5x smaller.
    return _encode_png(w, h, bytes(rgb.translate(_QUANTIZE))), (left, top, width, height)


# ---- AutoTyper's own window ----

def setup():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on high-DPI screens
    except (AttributeError, OSError):
        pass


def integrate(root, on_quit):
    """Nothing to do: closing the window is the only way to quit on Windows."""


def permission_problem(capture=False):
    """What the user has to allow first. Windows needs nothing."""
    return None


def read_keyboard_layout():
    """Nothing to do: Windows looks keys up as they are typed."""


def own_window(root):
    try:
        return int(root.wm_frame(), 16)
    except (tk.TclError, ValueError):
        return None


def minimize(root):
    root.iconify()


def restore(root):
    root.deiconify()


def show_overlays():
    """Nothing to do: overlays show even while the main window is minimized."""


def close_overlay(win):
    win.destroy()


def make_see_through(win):
    win.configure(bg=CLEAR_COLOR)
    win.attributes("-transparentcolor", CLEAR_COLOR)
