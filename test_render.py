#!/usr/bin/env python3
"""Render test: runs the TUI against a fake stdscr to catch crashes and verify output."""
import sys, time, threading, json, urllib.request
sys.path.insert(0, '.')

# --- Fake curses module (run_tui references curses.* directly) ---
class FakeCurses:
    A_BOLD = 1; A_REVERSE = 2
    COLOR_CYAN=6; COLOR_GREEN=2; COLOR_YELLOW=3; COLOR_MAGENTA=5
    COLOR_RED=1; COLOR_BLUE=4; COLOR_WHITE=7
    @staticmethod
    def curs_set(n): pass
    @staticmethod
    def start_color(): pass
    @staticmethod
    def use_default_colors(): pass
    @staticmethod
    def init_pair(a, b, c): pass
    @staticmethod
    def color_pair(n): return n

import monitor
monitor.curses = FakeCurses

class FakeScr:
    def __init__(self, maxy=40, maxx=120):
        self.maxy, self.maxx = maxy, maxx
        self.frames = []
        self.current = []
        self._getch_count = 0

    def getmaxyx(self): return (self.maxy, self.maxx)
    def nodelay(self, flag): pass
    def erase(self): self.current = []
    def addstr(self, y, x, text, attr=0):
        self.current.append((y, x, text))
    def refresh(self): self.frames.append(list(self.current)); self.current = []
    def getch(self):
        self._getch_count += 1
        if self._getch_count > 6:   # quit after 6 frames
            return ord('q')
        return -1

def render_text(frames_idx=-1):
    scr = fake.frames[frames_idx]
    lines = {}
    for y, x, text in scr:
        lines.setdefault(y, []).append((x, text))
    out = []
    for y in sorted(lines):
        row = ""
        for x, text in sorted(lines[y]):
            pad = max(0, x - len(row))
            row += " " * pad + text
        out.append(row.rstrip())
    return "\n".join(out)

# --- Run ---
eps = monitor.discover_models()
print(f"discovered: {[e.name for e in eps]}")
assert eps, "no models discovered!"

fake = FakeScr()

# Fire a request so slots are busy during rendering
def fire():
    body = json.dumps({'model': 'qwen4', 'messages': [{'role':'user','content':'Count from 1 to 40 slowly.'}], 'max_tokens': 200}).encode()
    req = urllib.request.Request('http://127.0.0.1:11436/v1/chat/completions', data=body, headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: json.loads(r.read())
    except Exception as e:
        print(f"(fire error: {e})")

t = threading.Thread(target=fire, daemon=True)
t.start()

try:
    monitor.run_tui(fake, eps)
except Exception as e:
    import traceback
    print(f"\n❌ CRASH in run_tui:")
    traceback.print_exc()
    sys.exit(1)

print(f"\n✅ rendered {len(fake.frames)} frames without crashing\n")
print("=== last frame ===")
print(render_text())

# Sanity assertions on content
last = render_text()
checks = [
    ("WRITE" in last, "WRITE tps label"),
    ("PREFILL" in last, "PREFILL tps label"),
    ("slot#" in last, "slot rows"),
    ("ctx" in last.lower(), "context window info"),
]
print("\n=== content checks ===")
ok = True
for cond, name in checks:
    print(f"  {'✅' if cond else '❌'} {name}")
    ok = ok and cond
sys.exit(0 if ok else 1)