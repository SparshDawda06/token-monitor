#!/usr/bin/env python3
"""Runs on the Mac. macOS Terminal does not send pointer moves over ssh, so this prints the text cell under the pointer
("column row", from 0; "-1 -1" when the pointer is elsewhere) for the Terminal window that shows live.py.
  mouse-agent.py COLUMNS ROWS      Reads only the pointer position and where text is drawn, never what it says.
  mouse-agent.py --check           Compares its cell for some letters with where macOS says they are."""
import subprocess, sys, time
try:
    import ApplicationServices as A, Quartz as Q
    from AppKit import NSWorkspace
except ImportError:     # not on a Mac: only the arithmetic below can be used
    A = Q = NSWorkspace = None
CELL = 1.881            # height / width of one text cell; only used when macOS does not tell where the letters are


def cell_at(x, y, grid, cols, rows):
    """The text cell under a point. grid is (left, top, width, height) of the first cell."""
    c, r = int((x - grid[0]) // grid[2]), int((y - grid[1]) // grid[3])
    return (c, r) if 0 <= c < cols and 0 <= r < rows else (-1, -1)


def guess(f, cols, rows):
    w = f[2] / cols; h = w * CELL
    return f[0], f[1] + max(0, f[3] - rows * h), w, h


def attr(e, k):
    return A.AXUIElementCopyAttributeValue(e, k, None)[1]


def text_area():
    """The monitor's text area in Terminal, found by the window title."""
    def walk(e, d=0):
        if attr(e, "AXRole") == "AXTextArea":
            return e
        for k in (attr(e, "AXChildren") or []) if d < 5 else []:
            got = walk(k, d + 1)
            if got:
                return got
    for a in NSWorkspace.sharedWorkspace().runningApplications():
        if a.bundleIdentifier() == "com.apple.Terminal":
            for w in attr(A.AXUIElementCreateApplication(a.processIdentifier()), "AXWindows") or []:
                if "live.py" in (attr(w, "AXTitle") or ""):
                    return walk(w)


def letter(area, i):
    """Where the i-th visible letter is drawn: (left, top, width, height), or None."""
    v = attr(area, "AXVisibleCharacterRange")
    if v is None:
        return None
    first, n = A.AXValueGetValue(v, A.kAXValueCFRangeType, None)[1]
    b = A.AXUIElementCopyParameterizedAttributeValue(area, "AXBoundsForRange", A.AXValueCreate(A.kAXValueCFRangeType, (first + i, 1)), None)[1] if i < n else None
    q = A.AXValueGetValue(b, A.kAXValueCGRectType, None)[1] if b else None
    return (q.origin.x, q.origin.y, q.size.width, q.size.height) if q and q.size.width > 2 and q.size.height > 4 else None


def grid(f, cols, rows):
    """The first cell as macOS draws it. Falls back to a guess from the window size."""
    try:
        area = text_area(); g = letter(area, 0) if area else None
    except Exception:
        g = None
    return g if g and g[2] * cols <= f[2] + g[2] and g[3] * rows <= f[3] + g[3] else guess(f, cols, rows)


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


def watch(cols, rows):
    f, g, due, last, seen = None, None, 0.0, None, None
    while True:
        if time.time() > due:
            f, due = frame(), time.time() + 2
            g = grid(f, cols, rows) if f else None
        p = Q.CGEventGetLocation(Q.CGEventCreate(None)); here = (p.x, p.y, f, g)
        if here != seen:
            seen, cell = here, (-1, -1)
            if f:
                cell = cell_at(p.x, p.y, g, cols, rows)
                if cell != (-1, -1) and not on_top(p.x, p.y, f):
                    cell = (-1, -1)
            if cell != last:
                last = cell
                try:
                    print(*cell, flush=True)
                except BrokenPipeError:
                    return
        time.sleep(0.04)


def check():
    """Every line is `cols` letters and a line end, so letter i is in column i % (cols + 1) while lines are full."""
    f, area = frame(), text_area(); g = grid(f, 500, 500) if not area else letter(area, 0); old = guess(f, 122, 37); bad = n = far = 0
    for i in range(0, 4400, 97):
        q = letter(area, i)
        if q:
            n += 1; mid = (q[0] + q[2] / 2, q[1] + q[3] / 2); want = (round((q[0] - g[0]) / g[2]), round((q[1] - g[1]) / g[3]))
            bad += cell_at(*mid, g, 500, 500) != want; far += cell_at(*mid, old, 500, 500) != want
    print(f"letters checked {n}, wrong now {bad}, wrong with the old guess {far}, cell {g[2]:g} x {g[3]:g}")


if __name__ == "__main__":
    check() if sys.argv[1:] == ["--check"] else watch(int(sys.argv[1]), int(sys.argv[2]))
