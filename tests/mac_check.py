"""Runs AutoTyper on a real Mac and types into Chrome with it.

    python3 tests/mac_check.py

Needs Google Chrome, and Accessibility and Screen Recording turned on for the app this is
started from. It uses the real keyboard and mouse, so hands off until it is done (about two
minutes). Your settings file is not touched. GitHub runs this on every push.
"""

import faulthandler
import http.server
import json
import os
import queue
import shutil
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback

faulthandler.dump_traceback_later(600, exit=True)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import autotyper  # noqa: E402
import autotyper_mac as mac  # noqa: E402

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OUT = os.environ.get("CHECK_OUTPUT") or tempfile.mkdtemp(prefix="autotyper-check-")
os.makedirs(OUT, exist_ok=True)
autotyper.SETTINGS_PATH = os.path.join(OUT, "settings.json")

CODE = '''def total(prices, tax=0.2):
    result = {"items": [], 'sum': 0}
    for name, price in prices.items():
        if price > 0:
            result["items"].append((name, price))
        elif price == 0:
            continue  # nothing to add
        else:
            raise ValueError(f"bad price: {price}")

    try:
        result["sum"] = sum(p for _, p in result["items"])
    finally:
        print("done", '\u00e9 \U0001F600')
    return result'''
OLDER = CODE.replace("tax=0.2", "tax=0.1").replace("continue  # nothing", "continue # nothing").replace(
    '    return result', '    # nothing to see here\n    return result')
MIDDLE = CODE[:CODE.index("\n        elif")]
SHORT = 'for i in range(3):\n    print("line", i)  # two spaces'

PAGE = r'''<!doctype html><meta charset="utf-8"><title>AutoTyper check</title>
<style>html,body{margin:0;height:100%} #box{position:absolute;inset:60px 40px 40px;border:1px solid #888}
textarea#box{font:14px monospace;box-sizing:border-box} .CodeMirror{height:100%}</style>
<p id="name" style="margin:16px 40px"></p>
<script>
const kind = new URLSearchParams(location.search).get("editor");
document.getElementById("name").textContent = kind;
let get = null, set = null, applied = 0, keys = [], error = "";
window.onerror = (m) => { error = String(m); };
function load(tag, attrs) {
  return new Promise((done, fail) => {
    const el = Object.assign(document.createElement(tag), attrs, {onload: done, onerror: () => fail("could not load " + (attrs.src || attrs.href))});
    document.head.append(el);
  });
}
function div() { const d = document.createElement("div"); d.id = "box"; document.body.append(d); return d; }
const cdn = "https://cdn.jsdelivr.net/npm/";
const start = {
  async textarea() {
    const t = document.createElement("textarea"); t.id = "box"; t.spellcheck = false; document.body.append(t);
    get = () => t.value; set = v => { t.value = v; t.setSelectionRange(0, 0); };
  },
  async codemirror() {
    const at = cdn + "codemirror@5.65.18/";
    await load("link", {rel: "stylesheet", href: at + "lib/codemirror.css"});
    await load("script", {src: at + "lib/codemirror.js"});
    await load("script", {src: at + "mode/python/python.js"});
    await load("script", {src: at + "addon/edit/closebrackets.js"});
    const cm = CodeMirror(div(), {mode: "python", indentUnit: 4, autoCloseBrackets: true, lineNumbers: true});
    get = () => cm.getValue(); set = v => cm.setValue(v);
  },
  async ace() {
    await load("script", {src: cdn + "ace-builds@1.36.5/src-min-noconflict/ace.js"});
    const ed = ace.edit(div()); ed.session.setMode("ace/mode/python");
    get = () => ed.getValue(); set = v => ed.setValue(v, -1);
  },
  async monaco() {
    const at = cdn + "monaco-editor@0.52.2/min/vs";
    await load("script", {src: at + "/loader.js"});
    require.config({paths: {vs: at}});
    await new Promise(done => require(["vs/editor/editor.main"], done));
    const ed = monaco.editor.create(div(), {value: "", language: "python", minimap: {enabled: false}});
    get = () => ed.getValue(); set = v => ed.setValue(v);
  },
};
document.addEventListener("keydown", e => {
  keys.push((e.metaKey ? "Cmd+" : "") + (e.ctrlKey ? "Ctrl+" : "") + (e.altKey ? "Opt+" : "") + (e.shiftKey ? "Shift+" : "") + e.key);
  keys = keys.slice(-40);
}, true);
async function report() {
  const box = document.getElementById("box"), r = box ? box.getBoundingClientRect() : {left: 0, top: 0, width: 0, height: 0};
  const left = screenX + r.left, top = screenY + (outerHeight - innerHeight) + r.top;
  const state = {kind, ready: !!get, value: get ? get() : "", applied, keys, error, focus: document.hasFocus(),
                 box: [left, top, left + r.width, top + r.height]};
  const todo = await (await fetch("/state", {method: "POST", body: JSON.stringify(state)})).json();
  if (todo.open && todo.open !== kind) { location.search = "?editor=" + todo.open; return; }
  if (get && todo.id > applied) { set(todo.text); keys = []; applied = todo.id; }
  setTimeout(report, 60);
}
start[kind]().catch(e => { error = String(e); });
report();
</script>'''


class Page:
    """The web page in Chrome: what is in its editor, and what it should do next."""

    def __init__(self):
        self.state, self.todo = {}, {"id": 0, "text": "", "open": "textarea"}
        page = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _answer(self, kind, body):
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._answer("text/html; charset=utf-8", PAGE.encode())

            def do_POST(self):
                page.state = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self._answer("application/json", json.dumps(page.todo).encode())

            def log_message(self, *args):
                pass

        # Not HTTPServer: it looks up its own name, and macOS then asks about local networks.
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/?editor=textarea"

    def open(self, kind):
        self.todo = dict(self.todo, open=kind)
        wait_until(lambda: self.state.get("kind") == kind and (self.state["ready"] or self.state["error"]), 40,
                   f"the {kind} page")
        if not self.state["ready"]:
            raise Skipped(self.state["error"])

    def fill(self, text):
        self.todo = dict(self.todo, id=self.todo["id"] + 1, text=text)
        wait_until(lambda: self.state.get("applied") == self.todo["id"], 10, "the page to take new text")

    def middle(self):
        x1, y1, x2, y2 = self.state["box"]
        return (x1 + x2) / 2, (y1 + y2) / 2

    def expect(self, text):
        try:
            wait_until(lambda: self.state.get("value") == text, 5, "the text")
        except AssertionError:
            raise AssertionError(f"wrong text.\nwanted {text!r}\ngot    {self.state.get('value')!r}\n"
                                 f"focus: {self.state.get('focus')}, last keys: {self.state.get('keys')}") from None


class Skipped(Exception):
    pass


def wait_until(condition, seconds, what):
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            raise AssertionError(f"waited {seconds} s for {what}")
        time.sleep(0.03)


# ---- a person at the keyboard: events without AutoTyper's mark, from the hardware's side ----

HARDWARE = mac.cg.CGEventSourceCreate(mac.HARDWARE_STATE)
F9, ESC, RETURN = 101, 53, 36


def user_key(code):
    for down in (True, False):
        event = mac.cg.CGEventCreateKeyboardEvent(HARDWARE, code, down)
        mac.cg.CGEventSetFlags(event, mac.FLAG_FN if code == F9 else 0)
        mac.cg.CGEventPost(mac.HID_TAP, event)
        mac.cf.CFRelease(event)
        time.sleep(0.06)


def user_click(x, y):
    for kind in (mac.MOUSE_MOVED, mac.LEFT_DOWN, mac.LEFT_UP):
        event = mac.cg.CGEventCreateMouseEvent(HARDWARE, kind, mac.CGPoint(x, y), 0)
        mac.cg.CGEventSetIntegerValueField(event, mac.FIELD_CLICK_STATE, 1)
        mac.cg.CGEventPost(mac.HID_TAP, event)
        mac.cf.CFRelease(event)
        time.sleep(0.1)


class Check:
    def __init__(self, app):
        self.app, self.page, self.chrome = app, Page(), None
        self.results = []

    def main(self, function, *args):
        """Run something on the main thread, where all of Tk has to happen."""
        answer = queue.Queue()

        def call():
            try:
                answer.put((True, function(*args)))
            except Exception as e:
                answer.put((False, e))
        self.app.after(0, call)
        ok, value = answer.get(timeout=20)
        if not ok:
            raise value
        return value

    def status(self):
        return self.main(lambda: self.app.status.cget("text"))

    def screenshot(self, name):
        subprocess.run(["/usr/sbin/screencapture", "-x", os.path.join(OUT, name + ".png")], timeout=20)

    def step(self, name, function, *args):
        started = time.monotonic()
        try:
            note = function(*args)
            result = "PASS"
        except Skipped as e:
            result, note = "SKIP", str(e)
        except Exception as e:
            result, note = "FAIL", f"{e}\n{traceback.format_exc(limit=-3)}"
            self.screenshot("fail-" + name.replace(" ", "-").replace(":", ""))
            if self.app.typer:
                self.app.typer.stop()
        self.idle()
        self.results.append((result, name))
        print(f"{result}  {name} ({time.monotonic() - started:.1f} s){': ' + str(note) if note else ''}", flush=True)
        if result == "FAIL":
            print(f"::error title=Mac check::{name}", flush=True)

    def idle(self):
        worker = self.app.worker
        if worker:
            worker.join(10)
        time.sleep(0.2)

    # ---- no permissions needed ----

    def basics(self):
        assert mac.foreground_window(), "no app in front"
        assert len(mac.cursor_pos()) == 2
        assert mac.window_exists(os.getpid()) and mac.window_title(os.getpid())
        assert not mac.window_exists(999999)
        started = time.monotonic()
        for _ in range(50):
            mac.foreground_window(), mac.cursor_pos()
        return (f"in front: {mac.window_title(mac.foreground_window())}, display: {mac._display_at(None)}, "
                f"focus check: {(time.monotonic() - started) * 20:.2f} ms")

    def layout(self):
        self.main(mac.read_keyboard_layout)
        letters = {ch: mac._characters.get(ch) for ch in "aA(1"}
        assert letters == {"a": (0, 0), "A": (0, mac.FLAG_SHIFT), "(": (25, mac.FLAG_SHIFT), "1": (18, 0)}, letters
        assert mac._letter_codes == {"a": 0, "c": 8, "v": 9}, mac._letter_codes
        return f"{len(mac._characters)} characters"

    def clipboard(self):
        text, before = "h\u00e9llo \U0001F600\nsecond line\t", mac.clipboard_sequence()
        mac.set_clipboard_text(text)
        assert mac.clipboard_text() == text and mac.clipboard_sequence() != before

    def permissions(self):
        problem = self.main(lambda: mac.permission_problem(capture=True))
        assert problem is None, problem
        wait_until(lambda: self.app.watcher.ok, 5, "the keyboard watcher")

    # ---- Chrome ----

    def start_chrome(self):
        if not os.path.exists(CHROME):
            raise AssertionError("Google Chrome is not installed")
        self.profile = tempfile.mkdtemp(prefix="autotyper-chrome-")
        self.chrome = subprocess.Popen(
            [CHROME, f"--user-data-dir={self.profile}", "--no-first-run", "--no-default-browser-check",
             "--disable-search-engine-choice-screen", "--use-mock-keychain", "--window-position=120,60",
             "--window-size=900,640", self.page.url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_until(lambda: self.page.state.get("ready"), 60, "Chrome to open the page")
        time.sleep(2)

    def ready(self, kind="textarea", text=""):
        """Chrome in front, with this editor holding this text and the text cursor in it."""
        self.page.open(kind)
        mac.bring_to_front(self.chrome.pid)
        self.page.fill(text)
        x, y = self.page.middle()
        mac.click_at(x, y)
        wait_until(lambda: mac.foreground_window() == self.chrome.pid, 5, "Chrome to be in front")

    def spaces(self):
        """What macOS does to two spaces, typed one by one, together, and next to one already there."""
        setting = subprocess.run(["defaults", "read", "-g", "NSAutomaticPeriodSubstitutionEnabled"],
                                 capture_output=True, text=True).stdout.strip() or "not set"
        results = {}
        for name, parts in (("one by one", ["a", " ", " ", "b"]), ("together", ["a", "  ", "b"]),
                            ("added later", ["a", " ", "b", mac.VK_LEFT, " "])):
            self.ready()
            for part in parts:
                mac.press(part) if isinstance(part, int) else mac.type_char(part)
                time.sleep(0.05)
            time.sleep(0.5)
            results[name] = self.page.state["value"]
        print(f"      period setting: {setting}, results: {results}", flush=True)
        assert results["together"] == "a  b", results

    def leftovers(self):
        """AutoTyper's own windows that are on screen."""
        return [(layer, r.width, r.height) for pid, layer, r in mac._windows() if pid == os.getpid() and r.height > 30]

    def begin(self, text, how="f9", **options):
        app = self.app
        choice = dict(mode="code", update_only=False, human=False, real_keys=False, delay_ms=5, wpm=300)
        choice.update(options)

        def fill():
            for name, value in choice.items():
                getattr(app, name).set(value)
            app.editor.delete("1.0", "end")
            app.editor.insert("1.0", text)
        self.main(fill)
        before = app.worker
        if how == "f9":
            user_key(F9)
        else:
            self.main(app.start, how)
        wait_until(lambda: app.worker is not before, 5, f"typing to start ({self.status()})")

    def finish(self, starts="Done"):
        worker = self.app.worker
        worker.join(60)
        assert not worker.is_alive(), "still typing after a minute"
        time.sleep(0.3)
        status = self.status()
        assert status.startswith(starts), status
        return status

    def types(self, kind, **options):
        self.ready(kind)
        # Real key presses are for VMs; in a Mac app two real spaces become a period.
        text = CODE.replace("  # nothing", " # nothing") if options.get("real_keys") else CODE
        self.begin(text, **options)
        self.finish()
        self.page.expect(text)

    def updates(self, kind):
        self.ready(kind, OLDER)
        mac.set_clipboard_text("what the user had copied")
        self.begin(CODE, update_only=True)
        status = self.finish()
        self.page.expect(CODE)
        assert mac.clipboard_text() == "what the user had copied", "the clipboard was not put back"
        return status.split(" Ready")[0]

    def picks(self):
        self.ready()
        self.main(mac.restore, self.app)
        self.main(self.app.focus_force)
        self.begin(SHORT, how="pick")
        wait_until(lambda: mac.foreground_window() == self.chrome.pid, 5, "Chrome to come back in front")
        user_click(*self.page.middle())
        self.finish()
        self.page.expect(SHORT)
        assert self.main(self.app.winfo_viewable), "the AutoTyper window did not come back"

    def pauses(self):
        self.ready()
        self.begin(MIDDLE, delay_ms=30)
        time.sleep(1.5)
        user_key(F9)
        wait_until(lambda: self.app.typer.paused, 3, "F9 to pause")
        time.sleep(0.3)
        held = self.page.state["value"]
        time.sleep(0.7)
        assert self.page.state["value"] == held != "", "kept typing while paused"
        user_key(F9)
        wait_until(lambda: not self.app.typer.paused, 5, "F9 to resume")
        self.finish()
        self.page.expect(MIDDLE)

    def loses_focus(self):
        self.ready()
        self.begin(MIDDLE, delay_ms=30)
        time.sleep(1.2)
        self.main(mac.restore, self.app)
        self.main(self.app.focus_force)
        wait_until(lambda: self.app.typer.paused, 5, "losing focus to pause typing")
        reason = self.status()
        self.main(self.app._resume)
        wait_until(lambda: not self.app.typer.paused, 8, "Resume to give focus back")
        self.finish()
        self.page.expect(MIDDLE)
        return reason.split(" To carry on")[0]

    def stops(self):
        self.ready()
        self.begin(CODE, delay_ms=30)
        time.sleep(1)
        user_key(ESC)
        self.finish(starts="Stopped with Esc")
        assert CODE.startswith(self.page.state["value"][:5]) and self.page.state["value"] != CODE

    def screenshot_of_screen(self):
        png, (left, top, width, height) = mac.capture_screen(self.chrome.pid)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        w, h = struct.unpack(">II", png[16:24])
        assert max(w, h) <= 1600 and abs(w / h - width / height) < 0.02, (w, h, width, height)
        return f"{w}x{h} of {width}x{height}"

    def finds(self, ask):
        """The Gemini route, with a stand-in for Gemini that knows where the box is."""
        self.ready()
        real = autotyper.ask_gemini_where

        def stand_in(png, hint, key, model=None, timeout=90):
            left, top, width, height = mac._display_at(mac.cursor_pos())
            x1, y1, x2, y2 = self.page.state["box"]
            box = tuple(round(v) for v in ((y1 - top) * 1000 / height, (x1 - left) * 1000 / width,
                                           (y2 - top) * 1000 / height, (x2 - left) * 1000 / width))
            return {"found": True, "box": box, "label": "the test editor", "has_text": False}
        autotyper.ask_gemini_where = stand_in
        try:
            self.main(lambda: (self.app.gemini_key.set("not-a-key"), self.app.confirm_click.set(ask)))
            self.begin(SHORT, how="gemini")
            wait_until(lambda: self.app.overlay is not None, 20, f"the outline ({self.status()})")
            time.sleep(0.6)
            self.screenshot("outline-ask" if ask else "outline")
            windows = self.leftovers()
            assert len(windows) == 1, f"expected only the outline on screen: {windows}"
            if ask:
                user_key(RETURN)
            self.finish()
            self.page.expect(SHORT)
        finally:
            autotyper.ask_gemini_where = real

    # ---- all of it ----

    def run(self):
        try:
            print(f"macOS {'.'.join(map(str, os.uname().release.split('.')[:2]))} (Darwin), {os.uname().machine}, "
                  f"Python {sys.version.split()[0]}, Tk {self.main(lambda: self.app.tk.call('info', 'patchlevel'))}",
                  flush=True)
            self.step("system calls", self.basics)
            self.step("keyboard layout", self.layout)
            self.step("clipboard", self.clipboard)
            self.step("permissions and keyboard watcher", self.permissions)
            self.main(self.app.update)
            self.screenshot("window")
            self.step("open Chrome", self.start_chrome)
            if self.results[-1][0] == "PASS":
                self.step("double spaces", self.spaces)
                self.step("text box: code mode", self.types, "textarea")
                self.step("text box: real key presses", lambda: self.types("textarea", real_keys=True))
                self.step("text box: plain mode", lambda: self.types("textarea", mode="plain"))
                self.step("text box: paste mode", lambda: self.types("textarea", mode="paste"))
                self.step("text box: human typing", lambda: self.types("textarea", human=True, wpm=500))
                self.step("text box: change what differs", self.updates, "textarea")
                self.step("F9 pauses and resumes", self.pauses)
                self.step("losing focus pauses", self.loses_focus)
                self.step("Esc stops", self.stops)
                self.step("pick a spot", self.picks)
                self.step("screenshot", self.screenshot_of_screen)
                self.step("find and confirm", self.finds, True)
                self.step("find without asking", self.finds, False)
                for kind in ("codemirror", "ace", "monaco"):
                    self.step(f"{kind}: code mode", self.types, kind)
                    self.step(f"{kind}: change what differs", self.updates, kind)
        except Exception:
            traceback.print_exc()
            self.results.append(("FAIL", "the check itself"))
        finally:
            if self.chrome:
                self.chrome.terminate()
                self.chrome.wait(10)
                shutil.rmtree(self.profile, ignore_errors=True)
            self.app.after(0, self.app.destroy)


def main():
    app = autotyper.App()
    check = Check(app)
    app.after(500, threading.Thread(target=check.run, daemon=True).start)
    app.mainloop()
    count = {kind: sum(result == kind for result, _ in check.results) for kind in ("PASS", "FAIL", "SKIP")}
    print(f"\n{count['PASS']} passed, {count['FAIL']} failed, {count['SKIP']} skipped. Screenshots: {OUT}")
    app.watcher.stop()
    sys.stdout.flush()
    os._exit(1 if count["FAIL"] or not count["PASS"] else 0)


if __name__ == "__main__":
    main()
