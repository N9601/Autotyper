# AutoTyper

Types text into any window as real keystrokes, with the spacing and
indentation exactly as you wrote it.
Works on Windows and macOS. Python 3 standard library only, nothing to install.

## Run it

**Windows:** double-click `AutoTyper.bat`, or:

```
python autotyper.py
```

**macOS:** see [On a Mac](#on-a-mac) for the one-time setup, then:

```
python3 autotyper.py
```

## Use it

1. Paste your code into the big box (or use **Load file...**).
2. Pick what you are typing into (see below). For a code editor in Chrome,
   keep **Code editor**.
3. Press **Pick spot & type**. AutoTyper minimizes; click where the code
   should go (an empty line in the editor). Typing starts right after the click.

Or click into the target yourself and press **F9**. That types at the
current cursor.

Or let Gemini find the spot: press **Find with Gemini & type** (see below).

**To pause:** press **F9** while it types, and **F9** again to carry on from
the same character. AutoTyper also pauses by itself if you click another window
or a different app takes focus, so keystrokes never land somewhere else. Go
back to the window (Alt+Tab keeps the text cursor in place) and press **F9**,
or press **Resume** in AutoTyper.

**To stop:** press **Esc**, or slam the mouse into the top-left corner of the
screen. While paused, Esc works normally in your other apps, so use the
**Stop** button instead.

## On a Mac

Needs macOS 11 or newer and Python 3.10 or newer from
[python.org](https://www.python.org/downloads/). The Python that comes with
Apple's developer tools is too old. With Homebrew, also install `python-tk`.

1. Run `python3 autotyper.py` in Terminal, or double-click `AutoTyper.command`.
2. macOS asks to let Terminal control your computer. Open **System Settings >
   Privacy & Security > Accessibility** and turn on **Terminal** (or whichever
   app you started AutoTyper from). Until then macOS drops the keystrokes.
3. Only for **Find with Gemini**: turn on the same app under **Screen
   Recording**, then quit Terminal and AutoTyper and open them again.

What is different from Windows:

- The hotkey is **Fn+F9**, because F9 alone is a media key on most Macs.
- Where this page says Ctrl+A, C, V or Z, AutoTyper uses **Cmd**. Home and End
  become Cmd+arrow keys, since they only scroll in most Mac apps.
- AutoTyper hides itself instead of minimizing. Click its Dock icon to get it back.
- Switching apps pauses typing, the same as on Windows. Go back with Cmd+Tab.
- If the top-left corner of your screen is a Hot Corner, stopping with the mouse
  also triggers that.
- Apps like Notes and TextEdit can change what is typed (smart quotes,
  autocorrect). Turn that off in System Settings > Keyboard, or use Paste mode
  there. With **Send real key presses**, also turn off the period after two spaces.
- If macOS asks whether AutoTyper may paste from other apps, allow it. The
  compare mode reads the code there through the clipboard.

macOS support is new. If something does not work, please open an issue.

## Modes

| Mode | Use it for | What it does |
| --- | --- | --- |
| Code editor | Coding sites, VS Code, PyCharm, IDLE, also plain text boxes | Types the code and undoes what editors add on their own: auto-indent after Enter, auto-closed `)` `]` `}` and quotes, re-indenting `else:` or `}` while you type, and autocomplete popups grabbing Enter. |
| Plain text box | Notepad, chat boxes, terminals, editors with auto-indent off | Types every character exactly as is. |
| Paste (Ctrl+V) | Anywhere pasting is allowed | Copies the text and presses Ctrl+V once. Fastest. |

Options:

- **Turn tabs into spaces**: on by default. In Chrome a real Tab key jumps
  to the next field instead of indenting.
- **Press Esc to close autocomplete popups**: on by default. **Turn it off
  for Jupyter and Google Colab**, where Esc leaves the cell editor.
- **Send real key presses**: use for VMs, remote desktop or games that ignore
  normal typed characters. Characters your keyboard layout cannot produce
  still go through the normal way.
- **Delay per key**: 12 ms is a good default. Slow it down if a site drops
  characters or lags.

## Change only what differs

Tick **Compare with the code already there and change only what differs** when
the editor already has an older version of your code. Start it the usual way
(pick a spot, F9 or Gemini) with the text cursor anywhere in that code.

1. It copies the code in the editor (Ctrl+A, Ctrl+C) and compares it with the
   text in the box.
2. It goes to each difference and edits only that: a changed line only gets its
   changed part retyped, new lines are added and extra lines removed. Matching
   lines are not touched.
3. It reads the code back at the end and tells you what changed and whether it
   matches.

It checks where the text cursor is before every edit, and stops without changing
anything if it cannot tell, if the site blocks copying, or if the text there has
almost nothing in common with yours. Blank lines at the end of the file are
ignored, and so are spaces at the ends of lines in Code editor mode.

- The box should hold the whole file, not just the new part. Anything in the
  editor that is not in the box gets removed.
- Works in browser editors (Monaco, CodeMirror, Ace) and plain text boxes. IDLE
  is not supported, and it is not for terminals, where Ctrl+C stops the program.
- Text on your clipboard is put back afterwards. Images and formatting are not.
- With Gemini, the "then" choice is ignored in this mode.

## Type like a human

Tick **Type like a human** for demos and screen recordings where the text should
look typed by hand. It works in Code editor and Plain text box modes.

- **Words per minute** sets the overall speed. The rhythm is uneven, with short
  pauses between sentences, words and lines.
- **Typos** go from none to lots: a wrong neighbouring key, swapped letters, a
  doubled letter or a missed one. It notices after a few letters, backspaces and
  retypes, so the finished text is always exactly what you wrote.
- Typos only happen inside plain words, never in brackets, quotes, numbers or
  indentation, so code editors stay in step.
- In Code editor mode, **Delay per key** still sets the speed of the cleanup keys
  (undoing auto-indent and auto-closed brackets).

## Find where to type with Gemini

**Find with Gemini & type** looks at your screen and finds the box to type in,
so you do not have to click it yourself.

1. Get a free API key at <https://aistudio.google.com/apikey> and paste it
   into **API key** (or set the `GEMINI_API_KEY` environment variable).
2. In **Type into**, describe the target in plain words, for example
   `the code editor`, `the Python editor on the right`, or `the comment box`.
3. Pick what happens after the click:
   - **go to the end and type below**: jumps to the end (Ctrl+End) and, if
     Gemini saw existing code there, starts on a new line under it.
   - **replace what is there**: Ctrl+A then delete, then types. Handy for
     clearing a site's starter code.
   - **type where it clicked**: types at the click.
4. Press the button. AutoTyper minimizes, takes a screenshot of the monitor
   your target window is on, and asks Gemini where the input is. A red
   outline shows what it found. Press **Enter** (or **Type here**) to go
   ahead, or **Esc** to cancel. Untick **Ask before clicking** to skip the
   question; it then waits about a second, so you can still press Esc.

Notes:

- This sends a screenshot of that whole monitor to Google. Close anything
  private first.
- **Model** defaults to `gemini-flash-latest`, an alias Google keeps
  pointed at the newest Flash model. You can type a fixed one instead, such
  as `gemini-3.8-flash`.
- Your key is saved in `autotyper_settings.json` next to the script.
  `.gitignore` keeps that file out of git.

## Tips and limits

- Start on an empty line. Code mode clears anything to the right of the
  cursor on the lines it types.
- If a site auto-formats code as you type (rare), the result may differ.
  Turn that off in the site's editor settings or use Paste mode.
- HTML in VS Code-style editors can auto-complete closing tags when you type
  `</`. Use Paste mode for HTML if that happens.
- Editors in Vim mode are not supported.
- On Windows, if the target app runs as administrator, the keystrokes are
  blocked. Run AutoTyper as administrator too.
- Your text and settings are saved to `autotyper_settings.json` next to the
  script when you close the app.
- Do not touch the keyboard while it types. Anything you type goes into the
  same window and mixes with the code. Press F9 to pause first, and put the text
  cursor back where it was before you resume.

## Files

| File | What it holds |
| --- | --- |
| `autotyper.py` | The window, the typing plans, compare mode and Gemini. Same on every system. |
| `autotyper_windows.py` | Keystrokes, clicks, clipboard and screenshots on Windows. |
| `autotyper_mac.py` | The same functions for macOS. |
| `autotyper_keys.py` | Key names both of them use. |

---

Built by [G Nandakishore Reddy](https://www.nandakishore.dev) · more projects at [nandakishore.dev](https://www.nandakishore.dev)
