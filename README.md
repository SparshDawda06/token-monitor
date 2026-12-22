# Token Monitor & Workspace Dashboard

Unified real-time monitoring for the AI workspace — tracks token usage, context utilization, transcription progress, and system health.

## The four scripts

| Script | What it shows |
|---|---|
| `monitor.py` | Full-screen view: model speed, context estimate, 7-day activity. Keys: `r` refresh and measure speed again, `q` quit |
| `dashboard.py [--watch]` | Transcription progress, whether the runner and the local model are up, 7-day activity |
| `token_monitor.py [--watch]` | Checks the Instagram session, OpenRouter key, local model, GitHub login, disk space |
| `token_monitor_v2.py [--watch or --track]` | OpenRouter usage and limit, local model, context estimate |

- `token_monitor.py` contacts Instagram with your session cookie every time it checks.
- `token_monitor_v2.py --track` makes one real OpenRouter call.
- The speed test in `monitor.py` makes the local model write about 100 tokens. It runs once
  at the start and when you press `r`.
- The context breakdown is a fixed estimate, not a measurement.

## Install and run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python monitor.py
```

## Settings

| Variable | Default |
|---|---|
| `LOCAL_LLM_URL` | `http://127.0.0.1:8765/v1` |
| `LOCAL_LLM_MODEL` | `qwen4` |
| `REELS_PROJECT_DIR` | `~/instagram-reels-mcp` (its `.env` holds the API keys) |

Progress is read from `~/.cache/instagram_reels_mcp/`.

## Tests

```bash
.venv/bin/python -m unittest
```

The tests use no network, no model and no real account.

## Part of the AI Workspace

This is one component of the full AI study workspace:
- **Instagram Archive**: `~/scrape/instagram/aidendjohnston/` (161 posts, all transcribed)
- **Reels MCP**: `~/instagram-reels-mcp/` (543 reels, local transcription + OpenRouter analysis)
- **mdv-studio**: `~/mdv-studio/` (markdown viewer + AI panel)
- **Pi Fork**: `~/pi-fork/` (customized pi agent harness)
- **AI System Docs**: `~/AI_SYSTEM_BRAINSTORM.md` (complete system documentation)

## License

MIT — part of the personal AI study workspace.