# token-monitor

Live terminal view of the one local model (`qwen4`), whichever engine runs it.

    python3 ~/token-monitor/live.py

| Key | What it does |
|---|---|
| `e` | choose the engine (Basalt, extensa, llama.cpp) and the context; asks before switching |
| `q` | quit |
| point at a tile, bar or chat | shows its details for as long as the pointer stays there |

Panels: speed now (with total tokens processed since start), this answer (context, wait, queue, graphics card, memory), Pi chats, last 7 days by hour (with weekly total),
tokens a day (today, 7d, 30d, 60d totals), this year (with year total). Plain bold, dim and reverse text only, no colours.

The box shows, for each choice, the measured writing speed, the first wait in a new chat and in a full chat, and the wait when coming back from another chat. Point at a choice to compare it, click or use the arrows to select it. The figures live in `ENGINES` in `qwen-engine`.

The same switch works from any terminal: `qwen-engine` shows the choices, `qwen-engine set extensa 512k` switches.
It waits for the current answer, checks thinking, pictures and tools, updates Pi and OpenCode, and goes back by
itself if something fails.

The "Qwen chats" list covers Pi and My Qwen. Each size is counted by `pi_context.py` the way the chat counts it, and
grows live while an answer is written. The last line names the programs that use the model now (`who.py`).

Tests: `python3 test_context.py`, `python3 test_live_render.py` (sizes, hover, steadiness) and `python3 test_live_terminal.py` (real terminal).
The version before 24 December 2026 is in `old-2026-12-24/`. The rest of this page describes that version.

---

# Token Monitor & Workspace Dashboard

Unified real-time monitoring for the AI workspace — tracks token usage, context utilization, transcription progress, and system health.

## Features

- **Live Token Tracking**: Monitor OpenRouter API calls with prompt/completion/reasoning token counts
- **Context Breakdown**: See what's taking up the 131k context window (system template, transcript, OCR, metadata)
- **Activity Heatmap**: 7-day x 24-hour grid showing transcription activity from DB timestamps
- **System Status**: Runner, forge, Instagram session, OpenRouter, GitHub token — all in one view
- **Progress Bar**: Visual transcription progress (81/543 and counting)
- **Recent Activity**: Last 5 transcription events + last 10 API calls

## Usage

```bash
# One-time snapshot
python3 monitor.py

# Continuous monitoring (refreshes every 30s)
python3 monitor.py --watch

# Track a single OpenRouter call with full token details
python3 monitor.py --track
```

## Requirements

- Python 3.8+
- `rich` (for terminal UI)
- `httpx` (for API calls)
- `python-dotenv` (for env loading)
- Access to `/home/sparsh/instagram-reels-mcp/.env` for API keys

## Installation

```bash
cd ~/token-monitor
chmod +x monitor.py
python3 monitor.py --watch
```

## Integration

The monitor reads from:
- `/home/sparsh/instagram-reels-mcp/.env` — API keys
- `/home/sparsh/.cache/instagram_reels_mcp/locally_transcribed.txt` — transcription progress
- `/home/sparsh/.cache/instagram_reels_mcp/reels.db` — activity timestamps
- `http://127.0.0.1:8765/health` — forge server health

## Part of the AI Workspace

This is one component of the full AI study workspace:
- **Instagram Archive**: `~/scrape/instagram/aidendjohnston/` (161 posts, all transcribed)
- **Reels MCP**: `~/instagram-reels-mcp/` (543 reels, local transcription + OpenRouter analysis)
- **mdv-studio**: `~/mdv-studio/` (markdown viewer + AI panel)
- **Pi Fork**: `~/pi-fork/` (customized pi agent harness)
- **AI System Docs**: `~/AI_SYSTEM_BRAINSTORM.md` (complete system documentation)

## License

MIT — part of the personal AI study workspace.
## live.py (2026-12-06)

New plain-terminal live monitor — no Textual, no colors/backgrounds:

    python3 ~/token-monitor/live.py    # or: token-monitor-cli-v2

- big total-token counter, redrawn every 50 ms from llama-server `/metrics` (port 11500)
- live generation/prompt throughput, cache-hit %, speculative-decode acceptance, peak context
- live 60-minute token-usage heatmap (▁▂▃▄▅▆▇█)
- 7-day × 24-hour token heatmap reconstructed from pi session logs
- table of pi sessions currently/last using the local model (● = active <3 min), with location, model, total tokens, last activity — plus each session's current context fill vs the 131k window when the panel is wide enough

---

# live.py — the live TUI (current monitor)

Run: `python3 ~/token-monitor/live.py` (or `~/token-monitor-cli-v2`).
Plain terminal output only: bold/dim white, no colors, no backgrounds.
Refreshes at 20 fps while anything moves (generation, prompting, or cursor
motion in the last 2 s) and drops to 10 fps when idle; identical frames are
skipped entirely (frame-diff blit), so an idle monitor costs almost no CPU.
Data threads sample every 100 ms.

## What it shows

- **Header bar** — `TOKEN MONITOR` followed by the live server identity from
  `/props`: the model label (parent directory name of `model_path`, e.g.
  `qwen4-35b-a3b-obliterated-ud`), the endpoint `127.0.0.1:11500`, and the
  context window (`131k ctx`, from `n_ctx`). Degrades through progressively
  shorter forms at narrow widths (drops the endpoint, then the ctx figure,
  truncating rather than overflowing). The same `ctx_window` drives the
  "context now" stat row and the sessions-table ctx% column.
- **Left top panel** — big block-letter total token counter (`total tokens
  processed`), server phase, live prompt-ingest rate, cache hit %, spec-decode
  accept %, context now / peak context, tokens prompt / gen / cache read.
- **Right top panel** — big block-letter **generation speed** (actual measured
  1-second-window rate, one decimal, fixed-width field so it never shifts);
  the dim line under it repeats the same value; a 60-second speed sparkline
  below that, flanked by its min/max axis labels (`40.0 ███… 46.0`) on tall
  terminals (scale-2 digits, panel inner width ≥ 40) so the sparkline's
  vertical scale is readable at a glance; peak tok/s in the panel title.
  While the server is ingesting a prompt the panel switches to the **prompt
  ingest** rate — title becomes `prompt ingest · peak …`, the sub line
  `… tok/s prompt ingest · live` — because generation speed sits at 0 then
  and the ingest rate is the number worth watching. Rates ≥ 1000 tok/s widen
  the field to six block chars on wide panels (inner ≥ 40) and drop to whole
  numbers on narrow ones; the sub line always keeps the exact value. The axis
  labels are sized to the widest value in the 60 s window, so a four-digit
  rate never pushes the labelled row past the panel. No smoothing/averaging
  anywhere.
- **Middle left** — pi sessions on the local model (`forge` / `qwen4`), live
  ones marked `● live`, idle ones with a ticking `ago()`; a `ctx` column shows
  each session's current context (last request's prompt size) as a % of the
  131k window when the panel is wide enough (`-` when unknown); below it (when
  the terminal is tall enough) the live last-60-minutes tok/min heatmap.
- **Middle right** — Claude-Code-style 7-day × 24-hour heatmap: discrete tiles
  with gaps between them, faint `░` tiles for empty hours. When there is
  vertical room an hour ruler (`00 · 03 · … · 21`) sits on top, with a single ▼
  caret marking the current hour (skipped where a 3-hourly label already marks
  that hour).
- **Bottom, full width** — GitHub-contribution-style **rolling year grid**
  (`render_heatmap_year`): 52 Sunday-start week columns ending today, weekday
  rows (Mon/Wed/Fri labelled), month-name ruler above the first week column of
  each month, discrete tiles with gaps, faint `░` tiles for empty/future days,
  intensity ramp to `█` at the year peak; the panel title carries today's and
  the last 7 days' totals plus the year peak.
  Tiles are 2 chars wide so they stay square in a terminal cell and the grid
  never wraps; week count adapts to the panel width so nothing clips.
- **Hover tooltip + highlight** — point at any *used* heatmap tile (year day or
  7-day hour cell) and the tile lights up in reverse video (monochrome swap, no
  colors) with the exact usage spliced in (`Dec 6 Sun · 122.1M tok`, `today
  14:00 · 2.2M tok`), anchored so it always fits inside the panel; it fades
  after 2 s without cursor updates. Zero-usage cells stay completely silent:
  no tooltip, no highlight. The splice goes through `_replace_plain`, which
  counts terminal columns (skipping SGR escapes) so the hovered row keeps its
  exact width and the panel border stays intact. Terminal.app does not forward mouse
  motion, so the cursor is tracked by a Quartz agent on the Mac
  (`/tmp/mouse-agent.py`, spawned over ssh by `_mac_mouse_agent`) that streams
  the terminal cell under the pointer back to this process; xterm SGR mouse
  reporting (`?1003h?1006h?1000h`) is enabled as a fallback and restored on
  exit. Ctrl-C still quits.

## Data sources

- `http://127.0.0.1:11500/metrics` (Prometheus) — cumulative counters only
  flush on request completion in this llama-server build, so live speed comes
  from `/slots` (`n_prompt_tokens`, `n_prompt_tokens_processed`,
  `is_processing`, `id_task`) sampled every 100 ms.
- `http://127.0.0.1:11500/props` — server identity: `model_path` (the header
  model label is its parent directory name) and
  `default_generation_settings.n_ctx` (the context window used by the header,
  the "context now" row, and the sessions ctx% column). Fetched once per
  connection and re-fetched after a server restart (the model may have
  changed).
- Rate > 300 tok/s ⇒ prompting, else generating (cached prompts skip the
  processed counter). `id_task` changes clear the slot history so context
  jumps never fake speed spikes.
- Totals: `prompt + cached + predicted + live_extra`, where `live_extra`
  accumulates generation-phase tokens only and is absorbed exactly on counter
  flush — verified strictly monotonic, zero drops.
- Heatmaps + sessions: `~/.pi/agent/sessions/*/*.jsonl` (`model_change`,
  `usage`, `timestamp` lines), rescanned every 5 s.

## Render loop

Frames are rendered to a string with rich (`_render_lines`) and then blitted
straight to stdout with cursor-home escapes (`\x1b[H` + frame + `\x1b[J`).
Only a frame that actually changed is written (`frame != prev_frame`), and the
sleep adapts (50 ms while active, 100 ms idle). `_render_lines` returns
`splitlines()` on purpose: `Console.print` appends a trailing newline and
`split("\n")` would yield a phantom empty last row — one row more than the
exact height budget, which scrolled the screen at full-height terminals.
`test_live_render.py` renders the frame headless at a spread of terminal
sizes (idle/generating/prompting + offline) and asserts nothing overflows.
Do **not** feed the pre-rendered ANSI string back through `rich.Text` /
`Live.update`: rich's wrapping path (`Text.wrap` → `divide_line` →
`split_graphemes`) hangs or crawls on escape-laden lines — that stall is what
made the hover tooltip invisible for a while. `Live` is gone from the hot path;
the alternate screen (`\x1b[?1049h`) is managed manually.

Set `TOKEN_MONITOR_DEBUG=1` to append cursor/hover state and periodic
faulthandler stacks to `/tmp/tm-debug.txt` and `/tmp/tm-fault.txt`.

## Layout / height budget

`build(m, s, width, height)` fits everything on screen at any size: scale-2
block digits and full stats at height ≥ 36, degraded tiers below that (tiny
terminals drop the top panel and the bottom grid entirely). Verified at
123×36, 122×37 (the Mac window), 100×30, 160×45, 80×24, 60×20, 50×16, 40×12,
30×6, 25×5 — no scroll, no truncation. Block-digit glyphs widen spaces together with the
`█` chars (`big_text`), which is what keeps the big numbers from staggering.

## Where it runs on the Mac

Started from a Terminal window on the MacBook's **built-in (left) display**
(bounds `{-1512, 33, 0, 968}` pt, 122×37): `ssh -t sparsh@10.77.0.1
'TOKEN_MONITOR_DEBUG=1 python3 ~/token-monitor/live.py'`. Restart helper on the
Mac: `/tmp/relaunch.sh` — it closes `.command` windows, finds the window whose
name contains `live.py` (never by index: `.command` capture windows shift the
index), `do script`s the monitor into it and re-applies the bounds. The remote
command must be single-quoted inside the `do script` string, otherwise the Mac
shell expands `~` before ssh sends it. See the `mac-control` skill for the
full Mac-side toolchain.
