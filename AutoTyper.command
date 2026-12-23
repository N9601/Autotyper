#!/bin/sh
# Double-click this on a Mac to start AutoTyper.
cd "$(dirname "$0")" || exit 1
if ! python3 -c 'import sys, tkinter; sys.exit(sys.version_info < (3, 10) or tkinter.TkVersion < 8.6)' 2>/dev/null; then
    echo "AutoTyper needs Python 3.10 or newer with Tk 8.6 or newer."
    echo "Get it from https://www.python.org/downloads/ and try again."
    exit 1
fi
exec python3 autotyper.py
