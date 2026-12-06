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