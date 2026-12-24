#!/usr/bin/env python3
"""
token-monitor: live view of the one local model, whichever engine runs it.

  * speed now, context fill, waiting requests, graphics card and memory
  * Qwen chats (My Qwen and Pi), last 7 days by hour, last weeks by day, whole year
  * point at any tile, bar or chat for its details
  * e  change the engine or the context (calls `qwen-engine`)      q  quit

Plain terminal output: bold, dim and reverse only, no colours.
Nothing on screen moves unless its value changed: every field has a fixed place and width, chart scales
move in steps, and only changed rows are written.
"""

import contextlib
import json
import os
import re
import select
import signal
import sqlite3
import subprocess
import sys
import termios
import threading
import time
from collections import deque
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

import pi_context
import who

HOME = Path.home()
APP = who.APP                                         # the chat programs' folder, found by its files
ENGINE = "http://127.0.0.1:11500"
SESSIONS_DIR = HOME / ".pi/agent/sessions"
QWEN_DIR = APP / "qwen/sessions"                      # My Qwen; not there on every computer
SWAP_DIR = HOME / "setup/local/llama-swap"
STATE = SWAP_DIR / "engine.json"
PROGRESS = SWAP_DIR / "engine-progress.json"
SWITCH = SWAP_DIR / "qwen-engine"
MODEL = "Qwen4-35B-A3B Obliterated"
K = 1024
BLOCKS = " ▁▂▃▄▅▆▇█"
SHADES = "·░▒▓█"
_FONT = {
    "0": ["███", "█ █", "█ █", "█ █", "███"], "1": [" █ ", "██ ", " █ ", " █ ", "███"],
    "2": ["███", "  █", "███", "█  ", "███"], "3": ["███", "  █", "███", "  █", "███"],
    "4": ["█ █", "█ █", "███", "  █", "  █"], "5": ["███", "█  ", "███", "  █", "███"],
    "6": ["███", "█  ", "███", "█ █", "███"], "7": ["███", "  █", "  █", "  █", "  █"],
    "8": ["███", "█ █", "███", "█ █", "███"], "9": ["███", "█ █", "███", "  █", "███"],
    " ": ["   "] * 5, "-": ["   ", "   ", "███", "   ", "   "],
}


def compact(n):
    n = float(n or 0)
    for suf, div in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if n >= div:
            v = n / div
            return f"{v:.0f}{suf}" if v >= 100 else f"{v:.1f}{suf}"
    return str(int(n))


def ctx_k(n):
    return "1M" if n == 1024 * K else f"{round(n / K)}k"


def fill(n):
    """A token count in the same units as ctx_k (1k = 1024 tokens), so "0.5k of 512k" reads as far from full,
    where "522 of 512k" reads as over it."""
    if n >= K * K:
        return f"{n / (K * K):.1f}M"
    return f"{n / K:.0f}k" if n >= 100 * K else f"{n / K:.1f}k"


def ago(sec):
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if sec >= size:
            return f"{int(sec / size)}{unit} ago"
    return "now"


def step_scale(v, steps=(50, 100, 200, 300, 400, 600, 1000, 2000, 5000, 10000, 20000, 50000)):
    return next((s for s in steps if v <= s), steps[-1])


def fetch(path, accept=None, timeout=2):
    with urlopen(Request(ENGINE + path, headers={"accept": accept} if accept else {}), timeout=timeout) as r:
        return r.read().decode()


def read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def prom(text):
    """Prometheus text -> {name without labels: value}."""
    out = {}
    for line in text.splitlines():
        if line and line[0] != "#" and "_bucket" not in line:
            name, _, val = line.rpartition(" ")
            with contextlib.suppress(ValueError):
                out[name.split("{")[0]] = float(val)
    return out


# ------------------------------------------------------------------ engine ----

TOTALS = ("total_read", "total_cached", "total_written")                     # counts since the engine started
ANSWER = ("ctx", "prompt", "done", "reused", "first", "written", "accept")   # figures of the latest answer


def keep_last(new, old, same_engine):
    """What the screen shows after one reading. A figure the engine did not report (None) is kept from the last
    reading, but only from the same engine, so an old engine's total never shows under a new one. A reported zero
    stays zero. While nothing runs, the latest answer's figures stay on screen until the next answer."""
    for k in TOTALS:
        if new[k] is None:
            new[k] = old[k] if same_engine else None
    if new["state"] == "idle":
        for k in ANSWER:
            if new[k] is None:
                new[k] = old[k]
    for k in ("ctx", "prompt", "done", "written"):
        if new[k] is None:
            new[k] = 0
    return new


class Live:
    """One set of figures, filled by whichever engine answers on port 11500."""

    # None means "this engine did not report it this time"; a reported 0 is a real zero
    FIELDS = dict(state="offline", speed=0.0, read_speed=0.0, ctx=0, prompt=0, done=0, reused=None, first=None,
                  written=0, accept=None, queue=0, total_read=None, total_cached=None, total_written=None)

    def __init__(self, start=True):
        self.lock = threading.Lock()
        self.d = dict(self.FIELDS)
        self.engine, self.ctx_max, self.label = "", 0, ""
        self.gpu, self.ram, self.progress = {}, {}, {}
        self.hist = deque(maxlen=600)          # (t, writing speed, reading speed)
        self._prev = None
        if start:
            threading.Thread(target=self._run, daemon=True).start()
            threading.Thread(target=self._machine, daemon=True).start()

    def _run(self):
        n = 0
        while True:
            t0 = time.time()
            with contextlib.suppress(Exception):
                self._tick(n)
            n += 1
            time.sleep(max(0.05, 0.5 - (time.time() - t0)))

    def _tick(self, n):
        st = read_json(STATE)
        eng = st.get("engine", "basalt")
        d = dict(self.FIELDS)
        try:
            {"basalt": self._basalt, "llamacpp": self._llamacpp, "extensa": self._extensa}[eng](d, n)
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            d = dict(self.FIELDS)
        p = read_json(PROGRESS)
        if p.get("state") == "working" and not _alive(p.get("pid")):
            p = {}
        with self.lock:
            same = eng == self.engine
            self.engine, self.ctx_max = eng, int(st.get("context", 0))
            self.d, self.progress = keep_last(d, self.d, same), p
            self.hist.append((time.time(), d["speed"], d["read_speed"]))

    def _rate(self, key, value):
        """tokens per second from a growing counter, over the last ~1.5 s."""
        now = time.time()
        if not self._prev or self._prev[0] != key or value < self._prev[1][-1][1]:
            self._prev = (key, deque([(now, value)], maxlen=4))
            return 0.0
        q = self._prev[1]
        q.append((now, value))
        return (value - q[0][1]) / max(0.1, now - q[0][0])

    def _basalt(self, d, n):
        s = json.loads(fetch("/slots"))
        s = s[0] if s else {}
        busy = s.get("is_processing")
        d.update(ctx=s.get("ctx_used"), prompt=s.get("prompt_tokens"), done=s.get("prefill_done"),
                 reused=s.get("reused"), first=s.get("ttft_s"), written=s.get("generated"))
        if s.get("drafts_offered"):
            d["accept"] = s["drafts_accepted"] / s["drafts_offered"]
        if not busy:
            d["state"] = "idle"
        elif s.get("state") == "prefill":
            d["state"] = "reading"
            d["read_speed"] = self._rate(("p", s.get("started")), d["done"] or 0)
        else:
            d["state"], d["speed"] = "writing", float(s.get("tok_s") or 0)
        if n % 4 == 0:
            m = prom(fetch("/metrics", "text/plain"))
            d.update(total_read=m.get("basalt_prompt_tokens_total"), queue=int(m.get("basalt_requests_waiting", 0)),
                     total_cached=m.get("basalt_prefix_cache_hit_tokens_total"),
                     total_written=m.get("basalt_generation_tokens_total"))
        else:
            d["queue"] = self.d["queue"]

    def _llamacpp(self, d, n):
        s = json.loads(fetch("/slots"))[0]
        nt = s.get("next_token")
        nt = (nt[0] if isinstance(nt, list) and nt else nt) or {}
        total, proc = int(s.get("n_prompt_tokens", 0)), int(s.get("n_prompt_tokens_processed", 0))
        written = int(nt.get("n_decoded") or 0)
        d.update(ctx=total, prompt=max(0, total - written), done=proc, written=written)
        if not s.get("is_processing"):
            d["state"] = "idle"
        elif written:
            d["state"], d["speed"] = "writing", self._rate(("w", s.get("id_task")), written)
        else:
            d["state"], d["read_speed"] = "reading", self._rate(("p", s.get("id_task")), proc)
        m = prom(fetch("/metrics", "text/plain"))
        cached = m.get("llamacpp:prompt_tokens_cached_total", 0)
        d.update(total_read=m.get("llamacpp:prompt_tokens_total", 0) + cached, total_cached=cached,
                 total_written=m.get("llamacpp:tokens_predicted_total", 0), queue=int(m.get("llamacpp:requests_deferred", 0)))
        if m.get("llamacpp:spec_decode_num_draft_tokens_total"):
            d["accept"] = (m["llamacpp:spec_decode_num_accepted_tokens_total"]
                           / m["llamacpp:spec_decode_num_draft_tokens_total"])

    def _extensa(self, d, n):
        """extensa reports running totals only, so speed comes from how fast they grow."""
        m = json.loads(fetch("/metrics"))
        sp, seen = m.get("speculative", {}), m["requests_total"]
        out = sp.get("rounds", 0) + sp.get("accepted", 0)      # tokens_processed also counts rejected guesses
        rate = self._rate("extensa", out)
        if seen != getattr(self, "_seen", None):
            self._seen, self._base = seen, out
        d.update(ctx=m.get("current_pos") or 0, written=out - self._base, total_written=out,
                 total_cached=m.get("radix_prefix_cache", {}).get("tokens_saved", 0))
        if sp.get("drafted"):
            d["accept"] = sp["accepted"] / sp["drafted"]
        waiting = in_flight()
        d["queue"] = max(0, waiting - 1)
        if rate > 1:
            d["state"], d["speed"] = "writing", rate
        else:
            d["state"] = "reading" if waiting else "idle"

    def _machine(self):
        while True:
            self._sample()
            time.sleep(3)

    def _sample(self):
        """One reading of the graphics card and of memory. Each is kept on its own: when one fails, the other still shows,
        and the last good value of the failed one stays."""
        gpu = ram = None
        with contextlib.suppress(Exception):
            r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,temperature.gpu,power.draw,utilization.gpu",
                                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
            a = [float(x) for x in r.stdout.strip().split(",")]
            gpu = dict(zip(("used", "total", "temp", "power", "util"), a))
        with contextlib.suppress(Exception):
            mem = dict(re.findall(r"(\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text()))
            ram = {"used": (int(mem["MemTotal"]) - int(mem["MemAvailable"])) / 1048576, "total": int(mem["MemTotal"]) / 1048576}
        with self.lock:
            if gpu:
                self.gpu = gpu
            if ram:
                self.ram = ram

    def snapshot(self):
        with self.lock:
            return (dict(self.d), list(self.hist), dict(self.gpu), dict(self.ram), dict(self.progress),
                    self.engine, self.ctx_max)


def in_flight():
    """How many requests the router is holding for the engine."""
    with urlopen("http://127.0.0.1:11436/api/events", timeout=2) as r:
        for line in r:
            if line.startswith(b"data:") and b'"type":"inflight"' in line[:40]:
                return len(json.loads(json.loads(line[5:])["data"]).get("requests") or [])
    return 0


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def switch_running():
    """True while an engine switch started by qwen-engine is still working (its progress file says so)."""
    p = read_json(PROGRESS)
    return p.get("state") == "working" and _alive(p.get("pid"))


# ---------------------------------------------------------------- pi usage ----

class Bucket:
    __slots__ = ("read", "cached", "written", "answers", "where")

    def __init__(self):
        self.read = self.cached = self.written = self.answers = 0
        self.where = {}

    @property
    def total(self):
        return self.read + self.cached + self.written

    def add(self, r, c, w, folder):
        self.read += r
        self.cached += c
        self.written += w
        self.answers += 1
        self.where[folder] = self.where.get(folder, 0) + r + c + w

    def tip(self, title):
        top = max(self.where, key=self.where.get) if self.where else "-"
        return [title, f"{compact(self.total)} tokens in {self.answers} answers", f"new text read   {compact(self.read)}",
                f"remembered      {compact(self.cached)}", f"written         {compact(self.written)}", f"most in {top}"]


class Usage:
    """Reads Pi's chat logs. Each file is read once, then only the part that was added."""

    def __init__(self, root=None, start=True):
        self.roots, self.lock = [Path(root)] if root else [SESSIONS_DIR, QWEN_DIR], threading.Lock()
        self.meters = {}
        self.files, self.days, self.hours, self.chats = {}, {}, {}, []
        self.scan()
        if start:
            threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            time.sleep(3)
            with contextlib.suppress(Exception):
                self.scan()

    def scan(self):
        for p in (p for root in self.roots for p in root.glob("*/*.jsonl")):
            try:
                st = p.stat()
            except OSError:
                continue
            f = self.files.setdefault(str(p), {"pos": 0, "ctx": 0, "today": {}, "cwd": p.parent.name.strip("-"), "last": 0,
                                                 "path": str(p), "mine": QWEN_DIR in p.parents})
            f["last"] = st.st_mtime
            if st.st_size > f["pos"]:
                self._read(p, f)
        chats = {}
        for f in self.files.values():                       # newest log of each folder is the open chat
            k = (f["cwd"], f["mine"])                       # My Qwen and Pi can both have a chat in one folder
            if not f["cwd"].startswith("/tmp/") and (k not in chats or f["last"] > chats[k]["last"]):
                chats[k] = f
        for f in chats.values():
            f["ctx"] = self.meters.setdefault(f["path"], pi_context.File(f["path"])).read()
        with self.lock:
            self.chats = sorted(({"cwd": f["cwd"], "ctx": f["ctx"], "last": f["last"], "mine": f["mine"]} for f in chats.values()),
                                key=lambda c: -c["last"])

    def _read(self, p, f):
        with open(p, "rb") as fh:
            fh.seek(f["pos"])
            data = fh.read()
        end = data.rfind(b"\n") + 1                         # a half-written last line waits for the next pass
        f["pos"] += end
        for line in data[:end].splitlines():
            if b'"cwd"' in line[:400] and b'"session"' in line[:60]:
                with contextlib.suppress(ValueError):
                    f["cwd"] = json.loads(line)["cwd"].replace(str(HOME), "~", 1)
            if b'"usage"' not in line:
                continue
            try:
                r = json.loads(line)
                u = (r.get("message") or {}).get("usage") or r.get("usage") or {}
                a, c, w = int(u.get("input", 0)), int(u.get("cacheRead", 0)), int(u.get("output", 0))
                t = datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")).astimezone()
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if a + c + w == 0:
                continue
            place = f["cwd"] + ("" if f["mine"] else "  (Pi)")
            with self.lock:
                self.days.setdefault(t.date(), Bucket()).add(a, c, w, place)
                self.hours.setdefault((t.date(), t.hour), Bucket()).add(a, c, w, place)


# ------------------------------------------------------------------ screen ----

class Screen:
    """A grid of cells. Text can never push other text around, and hover areas are recorded by the code
    that draws the tile, so they always match."""

    SGR = {"": "\x1b[0m", "b": "\x1b[0;1m", "d": "\x1b[0;2m", "r": "\x1b[0;7m"}

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.ch = [[" "] * w for _ in range(h)]
        self.st = [[""] * w for _ in range(h)]
        self.hot = []

    def put(self, x, y, text, style="", width=None):
        if width is not None:
            text = text[:width - 1] + "…" if len(text) > width > 0 else text
        if 0 <= y < self.h:
            for i, c in enumerate(text):
                if 0 <= x + i < self.w:
                    self.ch[y][x + i], self.st[y][x + i] = c, style

    def box(self, x, y, w, h, title="", style="d", fill=False):
        if fill:
            for r in range(y, y + h):
                self.put(x, r, " " * w)
        self.put(x, y, "╭" + "─" * (w - 2) + "╮", style)
        for r in range(y + 1, y + h - 1):
            self.put(x, r, "│", style)
            self.put(x + w - 1, r, "│", style)
        self.put(x, y + h - 1, "╰" + "─" * (w - 2) + "╯", style)
        if title:
            self.put(x + 2, y, f" {title} "[:w - 4])

    def card(self, x, y, w, h, title=""):
        """A box over other tiles, with one empty column on each side so lines behind never touch it."""
        for r in range(y, y + h):
            self.put(x - 1, r, " ")
            self.put(x + w, r, " ")
        self.box(x, y, w, h, title, style="", fill=True)

    def area(self, x, y, w, h, tip, mark=None):
        """`mark` = (x, y, w, h) that lights up while the pointer is on the area."""
        self.hot.append((x, y, w, h, tip, mark or (x, y, w, h)))

    def hover(self, mx, my):
        for x, y, w, h, tip, (ax, ay, aw, ah) in self.hot:
            if x <= mx < x + w and y <= my < y + h:
                for r in range(ay, min(ay + ah, self.h)):
                    for c in range(ax, min(ax + aw, self.w)):
                        self.st[r][c] = "r"
                room = self.w - 6                # long folder names are cut, so the box always fits
                lines = [q if len(q) <= room else q[:room - 1] + "…" for q in (tip() if callable(tip) else tip)]
                bw, bh = max(map(len, lines)) + 4, len(lines) + 2
                if not aw:                       # nothing to light up: the box belongs to the area itself
                    ax, ay, aw, ah = x + 1, y, w, h
                below, above = ay + ah + bh <= self.h, ay - bh >= 0
                if not (below or above):
                    return
                bx = max(0, min(ax, self.w - bw))
                self.card(bx, ay + ah if below else ay - bh, bw, bh)
                for i, q in enumerate(lines):
                    self.put(bx + 2, (ay + ah if below else ay - bh) + 1 + i, q, "b" if i == 0 else "")
                return

    def rows(self):
        out = []
        for chars, styles in zip(self.ch, self.st):
            row, last = [], None
            for c, s in zip(chars, styles):
                if s != last:
                    row.append(self.SGR[s])
                    last = s
                row.append(c)
            out.append("".join(row) + "\x1b[0m")
        return out


def vbar(s, x, y, h, frac, style="", w=1):
    """A bar of h rows with its foot at row y+h-1."""
    lv = round(max(0.0, min(1.0, frac)) * h * 8)
    if frac > 0:
        lv = max(1, lv)
    for r in range(h):
        n = max(0, min(8, lv - (h - 1 - r) * 8))
        s.put(x, y + r, BLOCKS[n] * w, style)


def hbar(s, x, y, w, frac):
    n = round(max(0.0, min(1.0, frac)) * w)
    s.put(x, y, "█" * n, "")
    s.put(x + n, y, "░" * (w - n), "d")


def shade(v, mx):
    return SHADES[0] if not v else SHADES[min(4, 1 + int(v / mx * 3.999))]


# ------------------------------------------------------------------ panels ----

NAMES = {"basalt": "Basalt", "extensa": "extensa", "llamacpp": "llama.cpp"}


def p_speed(s, x, y, w, h, live, hist, now):
    s.box(x, y, w, h, "Speed")
    st = live["state"]
    reading = st == "reading"
    win = [(t, r if reading else v) for t, v, r in hist if now - t <= 60]
    recent = [v for t, v in win if now - t <= 2 and v > 0]
    val = sum(recent) / len(recent) if recent and st in ("writing", "reading") else 0
    x0 = x + 3
    if h >= 9 and w >= 34:
        txt = f"{val:3.0f}" if val < 1000 else f"{val:.0f}"
        wide = 2 if w >= 50 and len(txt) <= 3 else 1
        for i, c in enumerate(txt):
            for r, row in enumerate(_FONT.get(c, _FONT[" "])):
                s.put(x0 + i * 4 * wide, y + 1 + r, "".join(q * wide for q in row), "b" if val else "d")
        tx = x0 + max(3, len(txt)) * 4 * wide + 2
    else:
        s.put(x0, y + 1, f"{val:5.0f}", "b")
        tx = x0 + 7
    say = {"writing": "writing", "reading": "reading your text", "idle": "idle", "offline": "engine not answering"}[st]
    s.put(tx, y + 1, "tokens a second", "d", width=x + w - 1 - tx)
    s.put(tx, y + 2, say, "b", width=x + w - 1 - tx)
    act = [v for _, v in win if v > 0]
    if h >= 9:
        s.put(tx, y + 4, f"average  {sum(act) / len(act) if act else 0:6.0f}", "d", width=x + w - 1 - tx)
        s.put(tx, y + 5, f"highest  {max(act, default=0):6.0f}", "d", width=x + w - 1 - tx)
    # one column = one fixed slice of time, so the chart shifts by whole columns and never shimmers
    ch = 2 if h >= 9 else max(1, h - 5)
    top = step_scale(max(act, default=0))
    lab = f"{top:,}"
    cols = w - 6 - len(lab)
    dt = 60 / cols
    got = {}
    for t, v in win:
        got.setdefault(int(t / dt), []).append(v)
    end, prev = int(now / dt), 0.0
    for i in range(cols):
        b = got.get(end - cols + 1 + i)
        prev = sum(b) / len(b) if b else (prev if i and dt < 0.6 else 0.0)
        vbar(s, x0 + i, y + h - 1 - ch, ch, prev / top)
    s.put(x + w - 2 - len(lab), y + h - 1 - ch, lab, "d")
    s.area(x + 1, y + h - 1 - ch, w - 2, ch, ["Last 60 seconds", f"top of chart    {top:,} tokens a second",
                                              f"average         {sum(act) / len(act) if act else 0:.0f}",
                                              f"highest         {max(act, default=0):.0f}"], mark=(0, 0, 0, 0))


def p_answer(s, x, y, w, h, live, gpu, ram, ctx_max):
    s.box(x, y, w, h, "This answer")
    lx, vx, room = x + 3, x + 16, w - 18
    used = live["ctx"] / ctx_max if ctx_max else 0
    tail = f" {fill(live['ctx']):>6} / {ctx_k(ctx_max)} {used * 100:3.0f}%"
    bar = max(4, room - len(tail) - 1)
    rows = []

    def row(label, value):
        rows.append((label, value))

    if live["state"] == "reading" and live["prompt"]:
        row("Reading", f"{fill(live['done'])} of {fill(live['prompt'])} tokens")
    elif live["reused"] is not None and live["prompt"]:
        row("Remembered", f"{live['reused'] / live['prompt'] * 100:.0f}% of the {compact(live['prompt'])} tokens sent")
    else:
        row("Sent", f"{compact(live['prompt'])} tokens" if live["prompt"] else "-")
    row("First word", f"{live['first']:.1f} s" if live["first"] is not None else "-")
    stuck = live["state"] == "writing" and live["written"] > 6000 and (live["accept"] or 0) > 0.96
    row("Written", f"{live['written']:,} tokens" + ("  may be repeating itself" if stuck else ""))
    row("In the queue", f"{live['queue']} waiting" if live["queue"] else "nobody waiting")
    row("Graphics", f"{gpu['used'] / K:.1f} of {gpu['total'] / K:.1f} GB  {gpu['temp']:.0f}°C  {gpu['power']:3.0f} W" if gpu else "-")
    row("Memory", f"{ram['used']:.0f} of {ram['total']:.0f} GB" if ram else "-")
    since = ([f"{compact(live['total_read'])} read"] if live["total_read"] is not None else []) +([f"{compact(live['total_written'])} written"] if live["total_written"] is not None else [])
    row("Since start", ", ".join(since) or "-")
    s.put(lx, y + 1, "Context", "d")
    hbar(s, vx, y + 1, bar, used)
    s.put(vx + bar, y + 1, tail)
    acc = f"{live['accept'] * 100:.0f}% of guessed words kept" if live["accept"] is not None else "no guesses yet"
    left = max(0, ctx_max - live["ctx"])
    s.area(x + 1, y + 1, w - 2, 1, ["Context of the latest answer, for any program", f"used        {live['ctx']:,} tokens", f"still free  {left:,} tokens", "each chat's own size is under Qwen chats"],
           mark=(vx, y + 1, 0, 0))
    for i, (a, b) in enumerate(rows[:h - 3]):
        s.put(lx, y + 2 + i, a, "d")
        s.put(vx, y + 2 + i, b, width=room)
        if a == "Written":
            s.area(x + 1, y + 2 + i, w - 2, 1, ["Written", b, acc], mark=(vx, y + 2 + i, len(b), 1))
        if a == "Since start":
            tip = ["Since the engine started", b]
            if live["total_read"] and live["total_cached"] is not None:       # only when both counts are reported
                tip.append(f"{live['total_cached'] / live['total_read'] * 100:.0f}% of the text read was remembered")
            s.area(x + 1, y + 2 + i, w - 2, 1, tip, mark=(vx, y + 2 + i, len(b), 1))


def p_chats(s, x, y, w, h, usage, ctx_max, now):
    s.box(x, y, w, h, "Qwen chats")
    today = date.fromtimestamp(now)
    with usage.lock:
        chats = list(usage.chats)
        where = dict(usage.days[today].where) if today in usage.days else {}
    c_today, c_ctx, c_last = x + w - 11 - 9, x + w - 11 - 9 - 8, x + w - 11
    s.put(c_ctx, y + 1, "  full", "d")
    s.put(c_today, y + 1, "  today", "d")
    s.put(c_last, y + 1, "     last", "d")
    for i, c in enumerate(chats[:h - 3]):
        r, live = y + 2 + i, now - c["last"] < 180
        s.put(x + 2, r, "●" if live else "○", "b" if live else "d")
        name = c["cwd"] + ("" if c.get("mine") else "  (Pi)")
        s.put(x + 4, r, name, "b" if live else "", width=max(4, c_ctx - x - 5))
        full = c["ctx"]                                     # None right after a chat was shortened, until its next answer
        pct = int(full * 100 // ctx_max) if ctx_max and full is not None else None
        s.put(c_ctx, r, f"{pct:5d}%" if pct is not None else "     -")
        s.put(c_today, r, f"{compact(where.get(name, 0)):>7}")
        s.put(c_last, r, f"{'live' if live else ago(now - c['last']):>9}", "b" if live else "d")
        s.area(x + 1, r, w - 2, 1, [c["cwd"], f"chat length     {full:,} tokens" if full is not None else "chat length     known after the next answer", f"window used     {pct}% of {ctx_k(ctx_max)}" if pct is not None else "",
                                   "opened in       " + ("My Qwen" if c.get("mine") else "Pi"),
                                   f"tokens today    {compact(where.get(name, 0))}",
                                   f"last activity   {datetime.fromtimestamp(c['last']):%d %b %H:%M}"], mark=(x + 4, r, len(name), 1))
    if not chats:
        s.put(x + 3, y + 2, "No chats found", "d")


def p_week(s, x, y, w, h, usage, now):
    s.box(x, y, w, h, "Last 7 days by hour")
    n = datetime.fromtimestamp(now)
    step = 3 if w - 10 >= 72 else 2 if w - 9 >= 48 else 1
    x0 = x + 7
    with usage.lock:
        hrs = {k: v for k, v in usage.hours.items() if (n.date() - k[0]).days < 7}
    mx = max((b.total for b in hrs.values()), default=1)
    total = sum(b.total for b in hrs.values())
    tail = x + w - 2 - 7                   # a free column right of the hours, only where nothing else is drawn
    if tail > x0 + 24 * step:
        s.put(tail, y + 2, "  total", "d")
        s.put(tail, y + 3, f"{compact(total):>7}", "b")
    for hr in range(0, 24, 3 if step > 1 else 6):
        s.put(x0 + hr * step, y + 1, f"{hr:02d}", "b" if hr == n.hour else "d")
    if n.hour % 3 and step > 1:                       # a ▼ over the current hour; skipped where a label already sits
        s.put(x0 + n.hour * step, y + 1, "▼", "b")
    for r in range(min(7, h - 3)):
        d = n.date() - timedelta(days=r)
        s.put(x + 2, y + 2 + r, f"{d:%a}" if r else "Now", "b" if r == 0 else "d")
        for hr in range(24):
            b = hrs.get((d, hr))
            if r == 0 and hr > n.hour:
                continue
            here = r == 0 and hr == n.hour
            s.put(x0 + hr * step, y + 2 + r, shade(b.total if b else 0, mx) * max(1, step - 1), "b" if here else ("" if b else "d"))
            if b:
                s.area(x0 + hr * step, y + 2 + r, step, 1, lambda b=b, d=d, hr=hr: b.tip(f"{d:%a %d %b}, {hr:02d}:00 to {(hr + 1) % 24:02d}:00"),
                       mark=(x0 + hr * step, y + 2 + r, max(1, step - 1), 1))


def p_days(s, x, y, w, h, usage, now):
    today = date.fromtimestamp(now)
    with usage.lock:
        days = dict(usage.days)

    def total(n):
        return sum(days[d].total for d in (today - timedelta(days=i) for i in range(n)) if d in days)

    s.box(x, y, w, h, "Tokens a day")
    note = [f"today    {compact(total(1)):>7}", f"7 days   {compact(total(7)):>7}", f"30 days  {compact(total(30)):>7}", f"60 days  {compact(total(60)):>7}"]
    nx = x + w - 19
    for i, t in enumerate(note[:h - 2]):
        s.put(nx, y + 1 + i, t, "b" if i == 0 else "")
    n = min(60, (nx - x - 4) // 2)
    bw = max(1, (nx - x - 4) // n - 1)
    mx = max((days[d].total for d in (today - timedelta(days=i) for i in range(n)) if d in days), default=1)
    for i in range(n):
        d = today - timedelta(days=n - 1 - i)
        b, cx = days.get(d), x + 3 + i * (bw + 1)
        if b:
            vbar(s, cx, y + 1, h - 2, b.total / mx, "b" if d == today else "", bw)
            s.area(cx, y + 1, bw + 1, h - 2, lambda b=b, d=d: b.tip(f"{d:%A %d %B}"), mark=(cx, y + 1, bw, h - 2))
        else:
            s.put(cx, y + h - 2, "·" * bw, "d")


def p_year(s, x, y, w, h, usage, now):
    today = date.fromtimestamp(now)
    with usage.lock:
        days = dict(usage.days)
    s.box(x, y, w, h, "This year")
    weeks = min(53, (w - 9) // 2)
    step = min(3, (w - 9) // weeks)
    first = today - timedelta(days=today.weekday() + 7 * (weeks - 1))      # weeks start on Monday
    mx = max((b.total for d, b in days.items() if d >= first), default=1)
    total = sum(b.total for d, b in days.items() if d >= first and d <= today)
    tail = x + w - 2 - 7
    if tail > x + 7 + weeks * step:
        s.put(tail, y + 2, "  total", "d")
        s.put(tail, y + 3, f"{compact(total):>7}", "b")
    free = 0
    for wk in range(weeks):
        cx = x + 7 + wk * step
        for r in range(7):
            d = first + timedelta(days=wk * 7 + r)
            if d.day == 1 and cx >= free and cx + 3 < x + w - 1:
                s.put(cx, y + 1, f"{d:%b}", "d")
                free = cx + 4
            if d > today:
                continue
            b = days.get(d)
            s.put(cx, y + 2 + r, shade(b.total if b else 0, mx) * (step - 1), "b" if d == today else ("" if b else "d"))
            if b:
                s.area(cx, y + 2 + r, step, 1, lambda b=b, d=d: b.tip(f"{d:%A %d %B %Y}"), mark=(cx, y + 2 + r, step - 1, 1))
    for r, name in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
        s.put(x + 2, y + 2 + r, name, "d")


# ----------------------------------------------------------- engine chooser ----

class Chooser:
    """The box behind the e key. Nothing is switched before y is pressed."""

    def __init__(self):
        self.open, self.ask, self.row, self.col, self.engines = False, False, 0, 0, []
        self.cur, self.spots, self.note = ("", 0), [], ""

    def show(self):
        import importlib.machinery
        import importlib.util
        ld = importlib.machinery.SourceFileLoader("qwen_engine", str(SWITCH))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("qwen_engine", ld))
        old, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            ld.exec_module(mod)
        except OSError:
            return
        finally:
            sys.dont_write_bytecode = old
        self.engines, self.cur = list(mod.ENGINES.items()), mod.current()
        self.row = [k for k, _ in self.engines].index(self.cur[0])
        self.col = self.engines[self.row][1]["contexts"].index(self.cur[1]) if self.cur[1] in self.engines[self.row][1]["contexts"] else 0
        self.open, self.ask, self.note = True, False, ""

    def choice(self):
        k, e = self.engines[self.row]
        return k, e["contexts"][min(self.col, len(e["contexts"]) - 1)]

    def key(self, k):
        if self.ask:
            self.ask = False
            if k == "y" and switch_running():
                self.note = "A switch is already running. Wait until it finishes, then try again."
            elif k == "y":
                eng, ctx = self.choice()
                subprocess.Popen([sys.executable, str(SWITCH), "set", eng, str(ctx)], start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.open = False
            return
        self.note = ""
        if k in ("esc", "e"):
            self.open = False
        elif k == "click":
            if self.at(MOUSE["x"], MOUSE["y"]):
                self.row, self.col = self.at(MOUSE["x"], MOUSE["y"])
        elif k in ("up", "down"):
            self.row = (self.row + (1 if k == "down" else -1)) % len(self.engines)
        elif k in ("left", "right"):
            n = len(self.engines[self.row][1]["contexts"])
            self.col = max(0, min(n - 1, min(self.col, n - 1) + (1 if k == "right" else -1)))
        elif k == "enter" and self.choice() != self.cur:
            self.ask = True

    def at(self, mx, my):
        """The (row, column) of the choice under the pointer, or None."""
        return next((c for x, y, w, c in self.spots if y == my and x <= mx < x + w), None)

    def facts(self, i, j):
        """What was measured for one choice, as (label, value) lines."""
        k, e = self.engines[i]
        ctx = e["contexts"][j]
        wait, new = e["new"]
        out = [("New chat, first answer", f"about {wait:.0f} s"), ("New chat, writing speed", f"{new} tokens a second")]
        if ctx in e["full"]:
            read, write, edit, back = e["full"][ctx]
            t = f"{read} s" if read < 100 else f"{read // 60} min {read % 60:02d} s"
            out += [(f"Full {ctx_k(ctx)} chat, first read", f"{t}, once per chat"), (f"Full {ctx_k(ctx)} chat, writing", f"{write} tokens a second"),
                    (f"Full {ctx_k(ctx)} chat, editing", f"{edit} tokens a second"), ("Back from another chat", f"{back} s")]
        return out

    def draw(self, s, mouse=None):
        n = len(self.engines)
        w, h = min(64, s.w - 2), n + 13
        if s.h < h or s.w < 52:
            s.put(0, s.h - 1, "Make the window bigger to choose an engine".ljust(s.w)[:s.w], "b")
            self.spots = []
            return
        x, y = (s.w - w) // 2, max(0, (s.h - h) // 2)
        s.hot, self.spots = [], []
        s.card(x, y, w, h, "Engine and context")
        chosen = (self.row, min(self.col, len(self.engines[self.row][1]["contexts"]) - 1))
        for i, (k, e) in enumerate(self.engines):
            r = y + 2 + i
            s.put(x + 2, r, "›" if i == self.row else " ", "b")
            s.put(x + 4, r, e["name"], "b" if k == self.cur[0] else "")
            for j, c in enumerate(e["contexts"]):
                cx = x + 16 + j * 8
                s.put(cx, r, f" {ctx_k(c):>4} ", "r" if (i, j) == chosen else ("b" if (k, c) == self.cur else "d"))
                self.spots.append((cx, r, 7, (i, j)))
        # the facts follow the pointer; without one on a choice they follow the arrows
        i, j = (self.at(*mouse) if mouse and not self.ask else None) or chosen
        k, e = self.engines[i]
        top = y + 3 + n
        s.put(x + 1, top, "─" * (w - 2), "d")
        now = "  (running now)" if (k, e["contexts"][j]) == self.cur else ""
        s.put(x + 3, top, f" {e['name']} {ctx_k(e['contexts'][j])}{now} ", "b")
        s.put(x + 3, top + 1, e["note"][:1].upper() + e["note"][1:], "", width=w - 5)
        for q, (a, b) in enumerate(self.facts(i, j)):
            s.put(x + 3, top + 2 + q, a, "d", width=27)
            s.put(x + 31, top + 2 + q, b, "", width=w - 33)
        eng, ctx = self.choice()
        if self.ask:
            t = f"Switch to {NAMES.get(eng, eng)} {ctx_k(ctx)}? y = yes, any other key = no"
        elif self.note:
            t = self.note
        elif (eng, ctx) == self.cur:
            t = "Point at a choice to compare, arrows or a click select, Esc closes"
        else:
            t = "Enter switches after the current answer, Esc closes"
        s.put(x + 3, y + h - 2, t, "b" if self.ask else "", width=w - 5)


# ------------------------------------------------------------------- frame ----

_WAIT = {"at": 0.0, "n": 0}


def waiting():
    """How many messages wait for approval in the chat programs. Read only, looked up every 5 seconds."""
    if time.time() - _WAIT["at"] > 5:
        _WAIT["at"] = time.time()
        try:
            c = sqlite3.connect(f"file:{ORCH_DB}?mode=ro", uri=True, timeout=0.2)
            _WAIT["n"] = c.execute("SELECT count(*) FROM actions WHERE state='pending'").fetchone()[0]
            c.close()
        except sqlite3.Error:
            _WAIT["n"] = 0
    return _WAIT["n"]


_WHO = {"at": 0.0, "names": []}
LINKS = {"o": "screen", "p": "qwen", "m": "mac", "w": "map"}      # other parts of orch, when the monitor was opened from there


def used_by():
    if who and time.time() - _WHO["at"] > 1:
        _WHO.update(at=time.time(), names=who.users())
    return _WHO["names"]


def go(key):
    """Leaves a note for the orch home page, which opens that part next."""
    path = os.environ.get("ORCH_HOME")
    if key in LINKS and path:
        Path(path).write_text(LINKS[key])
        return True
    return False


def build(live, usage, w, h, chooser=None, mouse=None, now=None):
    now = now or time.time()
    d, hist, gpu, ram, prog, engine, ctx_max = live.snapshot()
    s = Screen(w, h)
    # header: fixed places, newest switch message on the right
    s.put(1, 0, "TOKEN MONITOR", "b")
    info = f"{MODEL}  ·  {NAMES.get(engine, engine)}  ·  {ctx_k(ctx_max)} context"
    if w >= 60:
        s.put(17, 0, info, "", width=w - 26)
    s.put(w - 6, 0, f"{datetime.fromtimestamp(now):%H:%M}", "d")
    fresh = prog and (prog.get("state") == "working" or now - prog.get("at", 0) < 90)
    if fresh:
        s.put(1, h - 1, ("… " if prog["state"] == "working" else "") + prog.get("step", ""), "b", width=w - 2)
    else:
        keys = "e engine   o chats   p My Qwen   m Mac   w map   q back" if os.environ.get("ORCH_HOME") else "e  engine and context     q  quit     point at a tile for details"
        s.put(1, h - 1, keys[:w - 2], "d")
        wait = waiting()
        note = f"Claude chats: {wait} waiting for you" if wait else ""
        names = ", ".join(used_by())
        for more in ([f"Qwen is working for {names}"] if names else []):
            both = f"{more}   {note}".strip()
            note = both if len(keys) + len(both) + 6 <= w else more if len(keys) + len(more) + 6 <= w else note
        if note and len(keys) + len(note) + 6 <= w:
            s.put(w - 1 - len(note), h - 1, note, "")
    y, room = 1, h - 2
    if w >= 96:
        half = w // 2
        plan = [("top", 10), ("mid", 10), ("year", 10), ("days", 5)]
        use, left = [], room
        for name, need in plan:
            if left >= need:
                use.append(name)
                left -= need
        extra = {n: 0 for n in use}
        if "days" in use:
            extra["days"] = min(left, 6)
            left -= extra["days"]
        if "top" in use:
            extra["top"] = 0
        for name in [n for n in ("top", "mid", "days", "year") if n in use]:
            ph = dict(plan)[name] + extra[name]
            if name == "top":
                p_speed(s, 0, y, half, ph, d, hist, now)
                p_answer(s, half, y, w - half, ph, d, gpu, ram, ctx_max)
            elif name == "mid":
                p_chats(s, 0, y, half, ph, usage, ctx_max, now)
                p_week(s, half, y, w - half, ph, usage, now)
            elif name == "days":
                p_days(s, 0, y, w, ph, usage, now)
            else:
                p_year(s, 0, y, w, ph, usage, now)
            y += ph
        if not use and room >= 5:
            p_speed(s, 0, y, half, room, d, hist, now)
            p_answer(s, half, y, w - half, room, d, gpu, ram, ctx_max)
    elif w >= 40:
        plan = [("speed", 6), ("answer", 10), ("chats", 7), ("days", 5), ("year", 10)]
        if w >= 58:
            plan.append(("week", 10))
        for name, need in plan:
            if h - 1 - y < need:
                continue
            {"speed": lambda: p_speed(s, 0, y, w, need, d, hist, now),
             "answer": lambda: p_answer(s, 0, y, w, need, d, gpu, ram, ctx_max),
             "chats": lambda: p_chats(s, 0, y, w, need, usage, ctx_max, now),
             "days": lambda: p_days(s, 0, y, w, need, usage, now),
             "year": lambda: p_year(s, 0, y, w, need, usage, now),
             "week": lambda: p_week(s, 0, y, w, need, usage, now)}[name]()
            y += need
    elif h >= 4:
        s.put(1, 1, f"{d['speed'] or d['read_speed']:5.0f} tok/s", "b")
        s.put(1, 2, f"{d['state']}  {compact(d['ctx'])}/{ctx_k(ctx_max)}"[:w - 2])
    if chooser and chooser.open:
        chooser.draw(s, mouse)
    elif mouse:
        s.hover(*mouse)
    return s


# ---------------------------------------------------------- keys and mouse ----

MOUSE = {"x": -1, "y": -1}
_TOKEN = re.compile(rb"\x1b\[<(\d+);(\d+);(\d+)([Mm])|\x1b[\[O]([ABCD])|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b(?![\[O])|[^\x1b]")


def parse_input(buf):
    """bytes -> (keys, unread rest); mouse reports update MOUSE."""
    keys, pos = [], 0
    while pos < len(buf):
        m = _TOKEN.match(buf, pos)
        if not m:
            break
        pos = m.end()
        if m.group(1):
            MOUSE["x"], MOUSE["y"] = int(m.group(2)) - 1, int(m.group(3)) - 1
            if m.group(1) == b"0" and m.group(4) == b"M":
                keys.append("click")
        elif m.group(5):
            keys.append({b"A": "up", b"B": "down", b"C": "right", b"D": "left"}[m.group(5)])
        elif m.group(0) == b"\x1b":
            keys.append("esc")
        elif m.group(0) in (b"\r", b"\n"):
            keys.append("enter")
        elif len(m.group(0)) == 1:
            keys.append(m.group(0).decode("latin1").lower())
    return keys, buf[pos:]


ORCH_DB = APP / "state.db"
POINTER_HELPER = Path.home() / ".config/token-monitor/pointer-helper.json"


def start_agent(old, cols, rows):
    """macOS Terminal does not send pointer moves, so a small helper on the Mac streams the cell under the
    pointer. It is restarted when the window changes size, so tiles and pointer always match."""
    if old:
        old.terminate()
    if os.environ.get("TOKEN_MONITOR_NO_AGENT") or not os.environ.get("SSH_CONNECTION"):
        return None
    try:                                     # private: this file holds the login for the Mac, never put it in the code
        cmd = [a.format(cols=cols, rows=rows) for a in json.loads(POINTER_HELPER.read_text())["command"]]
    except (OSError, ValueError, KeyError, IndexError):
        return None
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return None

    def follow():
        for line in proc.stdout or ():
            a = line.split()
            if len(a) == 2:
                with contextlib.suppress(ValueError):
                    MOUSE["x"], MOUSE["y"] = int(a[0]), int(a[1])

    threading.Thread(target=follow, daemon=True).start()
    return proc


def paint(rows, prev, out):
    """Write only the rows that changed, in one go."""
    parts = [f"\x1b[{i + 1};1H{r}" for i, r in enumerate(rows) if i >= len(prev) or prev[i] != r]
    if parts:
        out.write("\x1b[?2026h" + "".join(parts) + "\x1b[?2026l")
        out.flush()
    return len(parts)


def main():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit("Run the token monitor in a terminal window.")
    live, usage, chooser = Live(), Usage(), Chooser()
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    raw = termios.tcgetattr(fd)
    raw[3] &= ~(termios.ICANON | termios.ECHO)
    termios.tcsetattr(fd, termios.TCSADRAIN, raw)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: sys.exit(0))
    sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[?1003h\x1b[?1006h\x1b[2J")
    sys.stdout.flush()
    size, prev, buf, agent, agent_at, next_data = None, [], b"", None, 0.0, 0.0
    try:
        while True:
            now_size = os.get_terminal_size(sys.stdout.fileno())
            if now_size != size:
                size, prev = now_size, []
                sys.stdout.write("\x1b[2J")
                agent, agent_at = start_agent(agent, size.columns, size.lines), time.time()
            elif agent and agent.poll() is not None and time.time() - agent_at > 15:      # the link to the Mac dropped
                MOUSE["x"] = MOUSE["y"] = -1
                agent, agent_at = start_agent(None, size.columns, size.lines), time.time()
            rows = build(live, usage, size.columns, size.lines, chooser, (MOUSE["x"], MOUSE["y"])).rows()
            paint(rows, prev, sys.stdout)
            prev = rows
            next_data = time.time() + 0.5
            seen = (MOUSE["x"], MOUSE["y"])
            while time.time() < next_data:              # figures twice a second, keys and pointer at once
                if select.select([fd], [], [], 0.04)[0]:
                    data = os.read(fd, 4096)
                    if not data:
                        return
                    keys, buf = parse_input(buf + data)
                    for k in keys:
                        if chooser.open:
                            chooser.key(k)
                        elif k == "q":
                            return
                        elif go(k):
                            return
                        elif k == "e":
                            chooser.show()
                    if keys:
                        break
                if (MOUSE["x"], MOUSE["y"]) != seen or os.get_terminal_size(sys.stdout.fileno()) != size:
                    break
    except KeyboardInterrupt:
        pass
    finally:
        if agent:
            agent.terminate()
        sys.stdout.write("\x1b[?1003l\x1b[?1006l\x1b[?7h\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


if __name__ == "__main__":
    main()
