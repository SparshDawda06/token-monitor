#!/usr/bin/env python3
"""Runs on the Mac. macOS Terminal does not send pointer moves over ssh, so this prints the text cell under the pointer
("column row", from 0; "-1 -1" when the pointer is elsewhere) for the Terminal window that shows live.py.
  mouse-agent.py COLUMNS ROWS      Reads only the pointer position and window frames, never what is on the screen."""
import subprocess, sys, time
import Quartz as Q
cols, rows = int(sys.argv[1]), int(sys.argv[2])
CELL = 1.881            # height / width of one text cell in Terminal's standard font


def frame():
    """The monitor window's frame, by its title."""
    r = subprocess.run(["osascript", "-e", 'tell application "Terminal" to get bounds of (first window whose name contains "live.py")'], capture_output=True, text=True)
    try:
        a, b, c, d = (float(v) for v in r.stdout.split(","))
        return a, b, c - a, d - b
    except ValueError:
        return None


def on_top(x, y, f):
    """True when the window under the pointer is the monitor, not another window lying over it."""
    for w in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, Q.kCGNullWindowID) or []:
        if w.get("kCGWindowLayer", 1) != 0:
            continue
        b = w["kCGWindowBounds"]
        if b["X"] <= x < b["X"] + b["Width"] and b["Y"] <= y < b["Y"] + b["Height"]:
            return w.get("kCGWindowOwnerName") == "Terminal" and abs(b["X"] - f[0]) < 3 and abs(b["Y"] - f[1]) < 3
    return False


f, due, last, seen = None, 0.0, None, None
while True:
    if time.time() > due:
        f, due = frame(), time.time() + 2
    p = Q.CGEventGetLocation(Q.CGEventCreate(None)); here = (p.x, p.y, f)
    if here != seen:
        seen, cell = here, (-1, -1)
        if f:
            w = f[2] / cols; h = w * CELL; top = f[1] + max(0, f[3] - rows * h)
            c, r = int((p.x - f[0]) // w), int((p.y - top) // h)
            if 0 <= c < cols and 0 <= r < rows and on_top(p.x, p.y, f):
                cell = (c, r)
        if cell != last:
            last = cell
            try:
                print(*cell, flush=True)
            except BrokenPipeError:
                break
    time.sleep(0.04)
