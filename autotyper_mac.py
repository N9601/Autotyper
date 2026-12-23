"""The macOS half of AutoTyper: keystrokes, clicks, clipboard, windows and screenshots.

It has the same functions as autotyper_windows.py. Only what comes with macOS and Python
is used, called through ctypes. Two differences from Windows run through this file:

- Key names are the Windows ones from autotyper_keys.py. _shortcut() turns them into what
  Mac apps expect, such as Cmd+Left for Home and Cmd+C for Ctrl+C.
- A "window" here is the process id of an app. macOS moves focus between apps, and
  AutoTyper only ever needs to know whether another app took it.
"""

import ctypes
import os
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from ctypes import (CFUNCTYPE, POINTER, byref, c_bool, c_char_p, c_double, c_int, c_int32, c_int64, c_long,
                    c_size_t, c_uint8, c_uint16, c_uint32, c_uint64, c_ulong, c_void_p)

from autotyper_keys import *

HOTKEY_LABEL = "Fn+F9"  # plain F9 is a media key on most Macs
SHORTCUT = "Cmd"  # the key held for copy, paste and undo
MODIFIER_NAMES = "Shift/Ctrl/Option/Cmd"
UI_FONT = ("Helvetica Neue", 13)
UI_FONT_BOLD = ("Helvetica Neue", 13, "bold")
MONO_FONT = ("Menlo", 12)
HINT_COLOR = "#808080"  # readable in both light and dark mode
CLEAR_COLOR = "systemTransparent"  # see-through in overlays
JOIN_SPACES = True  # macOS turns two spaces typed one by one into a period; see split_text()


# --------------------------------------------------------------------------
# System libraries
# --------------------------------------------------------------------------

class CGPoint(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


class CGRect(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("width", c_double), ("height", c_double)]


def _framework(name):
    return ctypes.CDLL(f"/System/Library/Frameworks/{name}.framework/{name}")


def _declare(lib, name, restype, *argtypes):
    function = getattr(lib, name)
    function.restype, function.argtypes = restype, argtypes


def _constant(lib, name):
    return c_void_p.in_dll(lib, name).value


def _address(lib, name):
    return ctypes.addressof(c_void_p.in_dll(lib, name))


cf = _framework("CoreFoundation")
cg = _framework("CoreGraphics")
ax = _framework("ApplicationServices")
carbon = _framework("Carbon")
appkit = _framework("AppKit")
objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")

# (proxy, event type, event, user info) -> the event to pass on, or None to swallow it
TAP_CALLBACK = CFUNCTYPE(c_void_p, c_void_p, c_uint32, c_void_p, c_void_p)

_declare(cf, "CFRelease", None, c_void_p)
_declare(cf, "CFArrayGetCount", c_long, c_void_p)
_declare(cf, "CFArrayGetValueAtIndex", c_void_p, c_void_p, c_long)
_declare(cf, "CFDictionaryGetValue", c_void_p, c_void_p, c_void_p)
_declare(cf, "CFDictionaryCreate", c_void_p, c_void_p, POINTER(c_void_p), POINTER(c_void_p), c_long,
         c_void_p, c_void_p)
_declare(cf, "CFNumberGetValue", c_bool, c_void_p, c_long, c_void_p)
_declare(cf, "CFStringCreateWithBytes", c_void_p, c_void_p, c_char_p, c_long, c_uint32, c_bool)
_declare(cf, "CFDataGetBytePtr", c_void_p, c_void_p)
_declare(cf, "CFMachPortCreateRunLoopSource", c_void_p, c_void_p, c_void_p, c_long)
_declare(cf, "CFRunLoopGetCurrent", c_void_p)
_declare(cf, "CFRunLoopAddSource", None, c_void_p, c_void_p, c_void_p)
_declare(cf, "CFRunLoopRun", None)
_declare(cf, "CFRunLoopStop", None, c_void_p)

_declare(cg, "CGEventSourceCreate", c_void_p, c_int32)
_declare(cg, "CGEventSourceSetLocalEventsSuppressionInterval", None, c_void_p, c_double)
_declare(cg, "CGEventSourceKeyState", c_bool, c_int32, c_uint16)
_declare(cg, "CGEventSourceButtonState", c_bool, c_int32, c_uint32)
_declare(cg, "CGEventSourceFlagsState", c_uint64, c_int32)
_declare(cg, "CGEventCreate", c_void_p, c_void_p)
_declare(cg, "CGEventGetLocation", CGPoint, c_void_p)
_declare(cg, "CGEventCreateKeyboardEvent", c_void_p, c_void_p, c_uint16, c_bool)
_declare(cg, "CGEventCreateMouseEvent", c_void_p, c_void_p, c_uint32, CGPoint, c_uint32)
_declare(cg, "CGEventKeyboardSetUnicodeString", None, c_void_p, c_ulong, POINTER(c_uint16))
_declare(cg, "CGEventSetFlags", None, c_void_p, c_uint64)
_declare(cg, "CGEventSetIntegerValueField", None, c_void_p, c_uint32, c_int64)
_declare(cg, "CGEventGetIntegerValueField", c_int64, c_void_p, c_uint32)
_declare(cg, "CGEventPost", None, c_uint32, c_void_p)
_declare(cg, "CGEventTapCreate", c_void_p, c_uint32, c_uint32, c_uint32, c_uint64, TAP_CALLBACK, c_void_p)
_declare(cg, "CGEventTapEnable", None, c_void_p, c_bool)
_declare(cg, "CGWindowListCopyWindowInfo", c_void_p, c_uint32, c_uint32)
_declare(cg, "CGRectMakeWithDictionaryRepresentation", c_bool, c_void_p, POINTER(CGRect))
_declare(cg, "CGGetActiveDisplayList", c_int32, c_uint32, POINTER(c_uint32), POINTER(c_uint32))
_declare(cg, "CGDisplayBounds", CGRect, c_uint32)
_declare(cg, "CGPreflightScreenCaptureAccess", c_bool)
_declare(cg, "CGRequestScreenCaptureAccess", c_bool)

_declare(ax, "AXIsProcessTrusted", c_bool)
_declare(ax, "AXIsProcessTrustedWithOptions", c_bool, c_void_p)

_declare(carbon, "TISCopyCurrentKeyboardLayoutInputSource", c_void_p)
_declare(carbon, "TISCopyCurrentASCIICapableKeyboardLayoutInputSource", c_void_p)
_declare(carbon, "TISGetInputSourceProperty", c_void_p, c_void_p, c_void_p)
_declare(carbon, "LMGetKbdType", c_uint8)
_declare(carbon, "UCKeyTranslate", c_int32, c_void_p, c_uint16, c_uint16, c_uint32, c_uint32, c_uint32,
         POINTER(c_uint32), c_ulong, POINTER(c_ulong), POINTER(c_uint16))

_declare(appkit, "NSBeep", None)

_declare(objc, "objc_getClass", c_void_p, c_char_p)
_declare(objc, "sel_registerName", c_void_p, c_char_p)
_declare(objc, "objc_autoreleasePoolPush", c_void_p)
_declare(objc, "objc_autoreleasePoolPop", None, c_void_p)


def _msg(receiver, selector, *args, restype=c_void_p, argtypes=()):
    """Send an Objective-C message: [receiver selector:args...]."""
    if isinstance(receiver, str):
        receiver = objc.objc_getClass(receiver.encode())
    # objc_msgSend has to be called with the exact signature of the method behind it.
    send = CFUNCTYPE(restype, c_void_p, c_void_p, *argtypes)(("objc_msgSend", objc))
    return send(receiver, objc.sel_registerName(selector.encode()), *args)


@contextmanager
def _pool():
    """Frees temporary Objective-C objects; needed on threads that Cocoa did not start."""
    pool = objc.objc_autoreleasePoolPush()
    try:
        yield
    finally:
        objc.objc_autoreleasePoolPop(pool)


def _cf_string(text):
    data = text.encode("utf-8", "replace")
    return cf.CFStringCreateWithBytes(None, data, len(data), 0x08000100, False)  # UTF-8


def _python_string(ns_string):
    data = _msg(ns_string, "UTF8String", restype=c_char_p) if ns_string else None
    return None if data is None else data.decode("utf-8", "replace")


# --------------------------------------------------------------------------
# Keystrokes
# --------------------------------------------------------------------------

KEY_DOWN, KEY_UP = 10, 11
LEFT_DOWN, LEFT_UP, MOUSE_MOVED = 1, 2, 5
HID_TAP, SESSION_TAP = 0, 1
PRIVATE_STATE, HARDWARE_STATE = -1, 1

FIELD_CLICK_STATE = 1
FIELD_KEY_CODE = 9
FIELD_USER_DATA = 42
OUR_MARK = 0x4155544F  # "AUTO", put on every event we send so the keyboard watcher can skip it

FLAG_SHIFT = 0x20000
FLAG_CONTROL = 0x40000
FLAG_OPTION = 0x80000
FLAG_COMMAND = 0x100000
FLAG_KEYPAD = 0x200000  # real arrow keys carry these two
FLAG_FN = 0x800000

CODE_LEFT, CODE_RIGHT, CODE_DOWN, CODE_UP = 123, 124, 125, 126
CODE_DELETE_FORWARD = 117
CODE_SHIFT, CODE_OPTION = 56, 58
ENTER_CODES = (36, 76)  # the main one and the one on the number pad
KEY_CODES = {
    VK_BACK: 51, VK_TAB: 48, VK_RETURN: 36, VK_ESCAPE: 53, VK_DELETE: CODE_DELETE_FORWARD, VK_F9: 101,
    VK_LEFT: CODE_LEFT, VK_RIGHT: CODE_RIGHT, VK_DOWN: CODE_DOWN, VK_UP: CODE_UP,
}
# Where these letters are on a US keyboard. read_keyboard_layout() finds the real places:
# on a French keyboard, for example, the key at 0 with Cmd held is Cmd+Q, not Cmd+A.
US_LETTER_CODES = {"a": 0, "c": 8, "v": 9}
MODIFIER_FLAGS = {VK_SHIFT: FLAG_SHIFT, VK_CONTROL: FLAG_CONTROL, VK_MENU: FLAG_OPTION,
                  VK_LWIN: FLAG_COMMAND, VK_RWIN: FLAG_COMMAND}

_letter_codes = dict(US_LETTER_CODES)
_characters = {}  # character: (key code, flags) on the current keyboard layout

_source = cg.CGEventSourceCreate(PRIVATE_STATE)
# By default macOS ignores the real keyboard for a moment after each event we send,
# which would make Esc and F9 unreliable.
cg.CGEventSourceSetLocalEventsSuppressionInterval(_source, 0.0)


def _post(event):
    if not event:
        raise OSError("macOS would not create the keystroke.")
    cg.CGEventSetIntegerValueField(event, FIELD_USER_DATA, OUR_MARK)
    cg.CGEventPost(HID_TAP, event)
    cf.CFRelease(event)


def _post_key(code, down, flags=0, text=None):
    event = cg.CGEventCreateKeyboardEvent(_source, code, down)
    if event:
        cg.CGEventSetFlags(event, flags)
        if text is not None:
            data = text.encode("utf-16-le")
            units = (c_uint16 * (len(data) // 2)).from_buffer_copy(data)
            cg.CGEventKeyboardSetUnicodeString(event, len(units), units)
    _post(event)


def _shortcut(vk, mods):
    """The Mac key code and flags that do what this Windows key press does.

    Home and End scroll the page in most Mac apps instead of moving the text cursor, so
    they become Cmd+arrow: Left and Right for the line, Up and Down for the whole text.
    """
    flags = 0
    if VK_CONTROL in mods:
        flags |= FLAG_COMMAND
    if VK_SHIFT in mods:
        flags |= FLAG_SHIFT
    if vk in (VK_HOME, VK_END):
        flags |= FLAG_COMMAND
        if VK_CONTROL in mods:
            code = CODE_UP if vk == VK_HOME else CODE_DOWN
        else:
            code = CODE_LEFT if vk == VK_HOME else CODE_RIGHT
    elif vk in KEY_CODES:
        code = KEY_CODES[vk]
    else:
        code = _letter_codes[chr(vk).lower()]
    if code in (CODE_LEFT, CODE_RIGHT, CODE_DOWN, CODE_UP):
        flags |= FLAG_KEYPAD | FLAG_FN
    elif code == CODE_DELETE_FORWARD:
        flags |= FLAG_FN
    return code, flags


def press(vk, *mods):
    """Press a key once with the given modifiers held."""
    code, flags = _shortcut(vk, mods)
    _post_key(code, True, flags)
    _post_key(code, False, flags)


def split_text(text):
    """The parts of a text to type one after the other: single characters, but runs of spaces whole.

    By default macOS replaces two spaces typed in a row with a period and a space. Spaces
    that arrive together are left alone.
    """
    parts, i = [], 0
    while i < len(text):
        spaces = len(text) - i - len(text[i:].lstrip(" "))
        # One event holds about 20 characters. Never leave a single space for the next one.
        size = max(1, spaces if spaces <= 17 else 16)
        parts.append(text[i:i + size])
        i += size
    return parts


def type_char(ch, real_keys=False):
    """Type a character, or a run of spaces."""
    if real_keys and len(ch) > 1:
        for one in ch:
            type_char(one, True)
        return
    if real_keys and ch in _characters:
        code, flags = _characters[ch]
        held = [(c, f) for c, f in ((CODE_SHIFT, FLAG_SHIFT), (CODE_OPTION, FLAG_OPTION)) if flags & f]
        now = 0
        for modifier, flag in held:
            now |= flag
            _post_key(modifier, True, now)
        _post_key(code, True, flags)
        _post_key(code, False, flags)
        for modifier, flag in reversed(held):
            now &= ~flag
            _post_key(modifier, False, now)
        return
    _post_key(0, True, text=ch)
    _post_key(0, False, text=ch)


def _translate(copy_layout, state):
    """{character: key code} for a keyboard layout with the given modifiers held.

    Dead keys (accents waiting for the next letter) are left out.
    """
    found = {}
    layout = copy_layout()
    if not layout:
        return found
    try:
        data = carbon.TISGetInputSourceProperty(layout, _constant(carbon, "kTISPropertyUnicodeKeyLayoutData"))
        if not data:
            return found
        table, keyboard = cf.CFDataGetBytePtr(data), carbon.LMGetKbdType()
        for code in range(51):
            dead, length, chars = c_uint32(0), c_ulong(0), (c_uint16 * 4)()
            status = carbon.UCKeyTranslate(table, code, 0, state, keyboard, 0, byref(dead), 4, byref(length), chars)
            if status == 0 and length.value == 1 and chr(chars[0]).isprintable():
                found.setdefault(chr(chars[0]), code)
    finally:
        cf.CFRelease(layout)
    return found


def read_keyboard_layout():
    """Look up where the keys are. macOS only allows this on the main thread."""
    current = carbon.TISCopyCurrentKeyboardLayoutInputSource
    _characters.clear()
    for state, flags in ((0, 0), (2, FLAG_SHIFT), (8, FLAG_OPTION), (10, FLAG_SHIFT | FLAG_OPTION)):
        for ch, code in _translate(current, state).items():
            _characters.setdefault(ch, (code, flags))
    # State 1 is Cmd: some layouts switch to other letters while it is held.
    with_command = _translate(current, 1)
    latin = _translate(carbon.TISCopyCurrentASCIICapableKeyboardLayoutInputSource, 1)
    for letter, us_code in US_LETTER_CODES.items():
        _letter_codes[letter] = with_command.get(letter, latin.get(letter, us_code))


def is_down(vk):
    """Whether the user is really holding a key (keys we send do not count)."""
    if vk in MODIFIER_FLAGS:
        return bool(cg.CGEventSourceFlagsState(HARDWARE_STATE) & MODIFIER_FLAGS[vk])
    return bool(cg.CGEventSourceKeyState(HARDWARE_STATE, KEY_CODES[vk]))


# --------------------------------------------------------------------------
# Clipboard
# --------------------------------------------------------------------------

TEXT_TYPE = "public.utf8-plain-text"


def _pasteboard():
    return _msg("NSPasteboard", "generalPasteboard")


def clipboard_text():
    """The text on the clipboard, or None if it holds something else."""
    kind = _cf_string(TEXT_TYPE)
    try:
        with _pool():
            return _python_string(_msg(_pasteboard(), "stringForType:", kind, argtypes=(c_void_p,)))
    finally:
        cf.CFRelease(kind)


def set_clipboard_text(text, hwnd=None):
    kind, value = _cf_string(TEXT_TYPE), _cf_string(text)
    try:
        with _pool():
            board = _pasteboard()
            _msg(board, "clearContents", restype=c_long)
            _msg(board, "setString:forType:", value, kind, restype=c_bool, argtypes=(c_void_p, c_void_p))
    finally:
        cf.CFRelease(kind)
        cf.CFRelease(value)


def clipboard_sequence():
    """A number that changes whenever anyone puts something on the clipboard."""
    with _pool():
        return _msg(_pasteboard(), "changeCount", restype=c_long)


def copy_for_paste(root, text):
    # Not through Tk, which only hands the text over later, when an app asks for it.
    set_clipboard_text(text)


# --------------------------------------------------------------------------
# Apps and the mouse
# --------------------------------------------------------------------------

def _running_app(pid):
    return _msg("NSRunningApplication", "runningApplicationWithProcessIdentifier:", pid, argtypes=(c_int,))


def foreground_window():
    with _pool():
        app = _msg(_msg("NSWorkspace", "sharedWorkspace"), "frontmostApplication")
        return _msg(app, "processIdentifier", restype=c_int) if app else None


def window_pid(pid):
    return pid


def window_title(pid):
    with _pool():
        app = _running_app(pid) if pid else None
        return (_python_string(_msg(app, "localizedName")) if app else None) or "another app"


def window_exists(pid):
    with _pool():
        return bool(_running_app(pid))


def bring_to_front(pid):
    with _pool():
        app = _running_app(pid)
        if app:
            _msg(app, "activateWithOptions:", 2, restype=c_bool, argtypes=(c_ulong,))  # even if we are in front


def beep():
    appkit.NSBeep()


def cursor_pos():
    event = cg.CGEventCreate(None)
    if not event:
        return None
    point = cg.CGEventGetLocation(event)
    cf.CFRelease(event)
    return point.x, point.y


def click_button_down():
    """Whether the button used for normal clicks is held."""
    return bool(cg.CGEventSourceButtonState(HARDWARE_STATE, 0))


def _click(x, y):
    for kind in (MOUSE_MOVED, LEFT_DOWN, LEFT_UP):
        event = cg.CGEventCreateMouseEvent(_source, kind, CGPoint(x, y), 0)
        if event and kind != MOUSE_MOVED:
            cg.CGEventSetIntegerValueField(event, FIELD_CLICK_STATE, 1)
        _post(event)
        time.sleep(0.03)


def finish_click(front, spot):
    """Click again if the last click only brought an app to the front.

    The first click on an app in the background is usually not passed on to what is under
    the mouse, so the text cursor would still be wherever it was before.
    front is the app that was in front before that click, spot is where it was.
    """
    if spot and foreground_window() != front:
        _click(*spot)
        time.sleep(0.3)


def click_at(x, y):
    front = foreground_window()
    _click(x, y)
    time.sleep(0.3)
    finish_click(front, (x, y))


# --------------------------------------------------------------------------
# F9 and Esc
# --------------------------------------------------------------------------

class KeyboardWatcher(threading.Thread):
    """Event tap. F9 starts, pauses and resumes typing; a real Esc press stops it.

    Keys we send ourselves carry OUR_MARK and are ignored here, which is what lets the
    typer press Esc in editors without stopping itself.
    """

    TAP_SWITCHED_OFF = (0xFFFFFFFE, 0xFFFFFFFF)  # event types macOS sends when it turns a tap off

    def __init__(self, on_hotkey):
        super().__init__(daemon=True, name="keyboard-watcher")
        self.on_hotkey = on_hotkey
        self.armed = threading.Event()   # set while waiting for a click or typing, not while paused
        self.escape = threading.Event()  # set when the user presses Esc while armed
        self.ready = threading.Event()
        self.ok = False
        self._hotkey_held = False  # so holding F9 down does not start and then pause
        self.on_enter = None       # called instead of passing Enter on, while it is set
        self._enter_held = False
        self._stopping = threading.Event()
        self._tap = None
        self._loop = None
        self._proc = TAP_CALLBACK(self._callback)

    def run(self):
        while not self._start_tap():
            self.ready.set()  # do not hold up the window while the user has yet to allow us
            if self._stopping.wait(1):
                return
        self.ok = True
        self.ready.set()
        if not self._stopping.is_set():
            cf.CFRunLoopRun()
        self.ok = False

    def _start_tap(self):
        if not ax.AXIsProcessTrusted():
            return False
        # Active, not listen-only, so it can keep F9 and Esc from reaching the target.
        self._tap = cg.CGEventTapCreate(SESSION_TAP, 0, 0, 1 << KEY_DOWN | 1 << KEY_UP, self._proc, None)
        if not self._tap:
            return False
        source = cf.CFMachPortCreateRunLoopSource(None, self._tap, 0)
        self._loop = cf.CFRunLoopGetCurrent()
        cf.CFRunLoopAddSource(self._loop, source, _constant(cf, "kCFRunLoopCommonModes"))
        cg.CGEventTapEnable(self._tap, True)
        return True

    def _callback(self, _proxy, kind, event, _info):
        try:
            if kind in self.TAP_SWITCHED_OFF:
                cg.CGEventTapEnable(self._tap, True)
            elif cg.CGEventGetIntegerValueField(event, FIELD_USER_DATA) != OUR_MARK:
                code = cg.CGEventGetIntegerValueField(event, FIELD_KEY_CODE)
                down = kind == KEY_DOWN
                if code == KEY_CODES[VK_F9]:
                    if down and not self._hotkey_held:
                        self.on_hotkey()
                    self._hotkey_held = down
                    return None  # swallow it so the target app never sees F9
                if code in ENTER_CODES and (self.on_enter or self._enter_held):
                    if down and not self._enter_held:
                        self.on_enter()
                    self._enter_held = down
                    return None
                if code == KEY_CODES[VK_ESCAPE] and self.armed.is_set():
                    if down:
                        self.escape.set()
                    return None
        except Exception:
            pass
        return event

    def stop(self):
        self._stopping.set()
        if self._loop:
            cf.CFRunLoopStop(self._loop)


# --------------------------------------------------------------------------
# Windows on the screen, and screenshots
# --------------------------------------------------------------------------

def _windows():
    """(process id, layer, CGRect) of everything on screen, front to back. Normal windows are on layer 0."""
    windows, found = cg.CGWindowListCopyWindowInfo(1 | 16, 0), []  # on screen, without the desktop
    if not windows:
        return found

    def number(info, key):
        value, out = cf.CFDictionaryGetValue(info, _constant(cg, key)), c_int64(0)
        if value:
            cf.CFNumberGetValue(value, 4, byref(out))  # 4: 64-bit integer
        return out.value

    try:
        for i in range(cf.CFArrayGetCount(windows)):
            info = cf.CFArrayGetValueAtIndex(windows, i)
            bounds, r = cf.CFDictionaryGetValue(info, _constant(cg, "kCGWindowBounds")), CGRect()
            if bounds and cg.CGRectMakeWithDictionaryRepresentation(bounds, byref(r)):
                found.append((number(info, "kCGWindowOwnerPID"), number(info, "kCGWindowLayer"), r))
    finally:
        cf.CFRelease(windows)
    return found


def _front_window_center(pid):
    """The middle of an app's front window, or None if it has none on screen."""
    return next(((r.x + r.width / 2, r.y + r.height / 2) for owner, layer, r in _windows()
                 if owner == pid and layer == 0), None)


def _app_behind():
    """The app whose window is right behind AutoTyper's, or None."""
    return next((owner for owner, layer, _r in _windows() if layer == 0 and owner != os.getpid()), None)


def _display_at(point):
    """(left, top, width, height) of the display showing a point, or of the main one."""
    displays, count = (c_uint32 * 16)(), c_uint32(0)
    if cg.CGGetActiveDisplayList(16, displays, byref(count)) != 0 or not count.value:
        raise OSError("Could not read the screen size.")
    rects = [cg.CGDisplayBounds(displays[i]) for i in range(count.value)]
    x, y = point or (0, 0)
    r = next((r for r in rects if r.x <= x < r.x + r.width and r.y <= y < r.y + r.height), rects[0])
    return round(r.x), round(r.y), round(r.width), round(r.height)


def capture_screen(pid=None, max_side=1600):
    """Screenshot the monitor showing an app (or the mouse), scaled down to max_side.

    Returns (png_bytes, (left, top, width, height)) where the rectangle is the monitor's
    area in the same units that the mouse and window positions use.
    """
    rect = _display_at((_front_window_center(pid) if pid else None) or cursor_pos())
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "screen.png")
        try:
            subprocess.run(["/usr/sbin/screencapture", "-x", "-t", "png", "-R" + ",".join(map(str, rect)), path],
                           check=True, capture_output=True, timeout=20)
            subprocess.run(["/usr/bin/sips", "-Z", str(max_side), path], check=True, capture_output=True, timeout=20)
            with open(path, "rb") as f:
                return f.read(), rect
        except (OSError, subprocess.SubprocessError):
            raise OSError("Could not capture the screen.") from None


# --------------------------------------------------------------------------
# Permissions and AutoTyper's own window (main thread only)
# --------------------------------------------------------------------------

def _app():
    return _msg("NSApplication", "sharedApplication")


def setup():
    """Nothing to do: Tk is already sharp on Retina screens."""


def integrate(root, on_quit):
    root.createcommand("::tk::mac::Quit", on_quit)  # Cmd+Q saves the settings too
    root.createcommand("::tk::mac::ReopenApplication", lambda: restore(root))  # a click on the Dock icon


def _ask_to_be_trusted():
    """Whether we may send keys. If not, macOS shows its own dialog about it."""
    keys = (c_void_p * 1)(_constant(ax, "kAXTrustedCheckOptionPrompt"))
    values = (c_void_p * 1)(_constant(cf, "kCFBooleanTrue"))
    options = cf.CFDictionaryCreate(None, keys, values, 1, _address(cf, "kCFTypeDictionaryKeyCallBacks"),
                                      _address(cf, "kCFTypeDictionaryValueCallBacks"))
    try:
        return ax.AXIsProcessTrustedWithOptions(options)
    finally:
        cf.CFRelease(options)


def permission_problem(capture=False):
    """What the user has to allow first, or None. Without it macOS drops our keys silently."""
    where = "turn on the app you started AutoTyper from (usually Terminal)"
    if not ax.AXIsProcessTrusted() and not _ask_to_be_trusted():
        return ("macOS has not allowed AutoTyper to type yet. Open System Settings > Privacy & Security > "
                f"Accessibility and {where}. If it is already on, quit that app and AutoTyper and open them again.")
    if capture and not cg.CGPreflightScreenCaptureAccess() and not cg.CGRequestScreenCaptureAccess():
        return ("macOS has not allowed AutoTyper to see the screen yet. Open System Settings > Privacy & Security > "
                f"Screen Recording and {where}, then quit that app and AutoTyper and open them again.")
    return None


def own_window(root):
    return os.getpid()


def minimize(root):
    # Put the app behind in front, so the user's click lands in the editor instead of only
    # bringing its app forward. Hiding alone can hand the focus to Finder instead.
    behind = _app_behind()

    def focus_behind():
        if behind and foreground_window() != behind:
            bring_to_front(behind)
    root.withdraw()
    root.update_idletasks()
    focus_behind()
    _msg(_app(), "hide:", None, restype=None, argtypes=(c_void_p,))
    root.after(150, focus_behind)


def restore(root):
    _msg(_app(), "unhide:", None, restype=None, argtypes=(c_void_p,))
    root.deiconify()
    root.lift()


def show_overlays():
    """Overlays cannot show while the app is hidden. The main window stays withdrawn."""
    _msg(_app(), "unhideWithoutActivation", restype=None)


def close_overlay(win):
    # Destroyed right away, a window can stay on screen as an empty box.
    win.withdraw()
    win.update_idletasks()
    win.destroy()


def make_see_through(win):
    win.configure(bg=CLEAR_COLOR)
    win.attributes("-transparent", True)
