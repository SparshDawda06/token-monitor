#!/usr/bin/env python3
"""
Token Monitor TUI — Live TPS, context breakdown, activity heatmap.
Built with Textual for a proper terminal UI.

Usage:
    python3 monitor.py
"""

import time
import httpx
from datetime import datetime, timedelta
from pathlib import Path
from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical, Grid
from textual.widgets import Header, Footer, Static, RichLog, Button
from textual.reactive import reactive
from textual.message import Message
from rich.text import Text
from rich.panel import Panel
from rich.table import Table

LOCAL_LLM_URL = "http://127.0.0.1:8765/v1"
LOCAL_LLM_MODEL = "qwen4"
CONTEXT_WINDOW = 131072

# OpenRouter for analysis (no local model for reels)
OPENROUTER_MODELS = [
    "nvidia/nemotron-3.5-lightning:free",
    "baidu/ernie-5.5-flash-preview:free",
    "google/gemma-4-31b-it:free",
    "qwen/qwen4-35b-a3b",
]


def get_tps():
    """Measure live tokens per second from the local model."""
    try:
        payload = {
            "model": LOCAL_LLM_MODEL,
            "max_tokens": 100,
            "messages": [{"role": "user", "content": "Count from 1 to 30."}],
        }
        start = time.time()
        r = httpx.post(f"{LOCAL_LLM_URL}/chat/completions", json=payload, timeout=30)
        elapsed = time.time() - start
        if r.status_code == 200:
            usage = r.json().get("usage", {})
            tokens = usage.get("completion_tokens", 0)
            tps = tokens / elapsed if elapsed > 0 else 0
            return {"tps": round(tps, 1), "tokens": tokens, "time": round(elapsed, 2)}
    except Exception:
        pass
    return None


def get_context_breakdown():
    """Estimate context usage for analysis calls."""
    return {
        "system_template": 2000,
        "transcript": 800,
        "ocr": 500,
        "metadata": 200,
        "total_used": 3500,
        "total_window": CONTEXT_WINDOW,
        "free": CONTEXT_WINDOW - 3500,
    }


def get_heatmap_data():
    """Get activity heatmap from DB."""
    import sys
    sys.path.insert(0, "/home/sparsh/instagram-reels-mcp")
    try:
        from instagram_reels_mcp.db import get_db_connection, init_db
        init_db()
        conn = get_db_connection()
        rows = conn.execute(
            'SELECT analyzed_at FROM reels WHERE status = "analyzed" AND analyzed_at IS NOT NULL'
        ).fetchall()
        conn.close()

        heatmap = [[0] * 24 for _ in range(7)]
        now = datetime.now()
        for row in rows:
            if row[0]:
                try:
                    ts_str = row[0].replace("T", " ").split("+")[0].split(".")[0]
                    ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
                    days_ago = (now - ts).days
                    if 0 <= days_ago < 7:
                        heatmap[6 - days_ago][ts.hour] += 1
                except Exception:
                    pass
        return heatmap
    except Exception:
        return [[0] * 24 for _ in range(7)]


def render_heatmap(heatmap):
    """Render the heatmap as a styled string."""
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    hours = list(range(24))

    # Color blocks based on activity level
    def color_block(val):
        if val == 0:
            return "  "
        elif val <= 2:
            return "[dim].[/dim]"
        elif val <= 5:
            return "[yellow]-[/yellow]"
        elif val <= 10:
            return "[green]+[/green]"
        elif val <= 20:
            return "[bright_green]*[/bright_green]"
        else:
            return "[bold red]# [/bold red]"

    # Header
    header = "     " + "".join(f"{h:2d}" for h in hours[::2])
    lines = [f"[bold]{header}[/bold]"]

    for i, row in enumerate(heatmap):
        blocks = "".join(color_block(v) for v in row)
        lines.append(f"[bold]{days[i]:3s}[/bold] {blocks}")

    return "\n".join(lines)


def render_tps_display(tps_data):
    """Render the TPS display."""
    if not tps_data:
        return "[red]Measurement failed[/red]"

    tps = tps_data["tps"]
    tokens = tps_data["tokens"]
    elapsed = tps_data["time"]

    # Color based on TPS
    if tps >= 50:
        color = "bold green"
    elif tps >= 20:
        color = "green"
    elif tps >= 10:
        color = "yellow"
    else:
        color = "red"

    return f"[{color}]{tps} tok/s[/{color}]  ({tokens} tokens in {elapsed}s)"


def render_context_display(ctx):
    """Render the context breakdown."""
    lines = []
    lines.append(f"Window: {ctx['total_window']:,} tokens")
    lines.append(f"Used:   {ctx['total_used']:,} tokens (per analysis)")
    lines.append(f"Free:   {ctx['free']:,} tokens")
    lines.append("")
    lines.append("Breakdown:")
    for key in ["system_template", "transcript", "ocr", "metadata"]:
        val = ctx[key]
        bar_len = min(30, val // 100)
        bar = "#" * bar_len
        lines.append(f"  {key:20s} {bar:30s} ~{val:,}")
    return "\n".join(lines)


class TokenMonitorApp(App):
    """Token Monitor TUI Application."""

    CSS = """
    Screen {
        layout: grid;
        grid-size: 2;
        grid-gutter: 1;
    }
    #tps-panel {
        border: thick cyan;
        padding: 1 2;
        height: 100%;
    }
    #context-panel {
        border: thick cyan;
        padding: 1 2;
        height: 100%;
    }
    #heatmap-panel {
        border: thick cyan;
        padding: 1 2;
        column-span: 2;
        height: 12;
    }
    #status-bar {
        dock: bottom;
        height: 1;
        background: cyan;
        color: black;
        padding: 0 1;
    }
    """

    BINDINGS = [("q", "quit", "Quit"), ("r", "refresh", "Refresh")]

    tps_data = reactive(None)
    context_data = reactive(None)
    heatmap_data = reactive(None)

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="tps-panel"):
                yield Static("Live Throughput", id="tps-title")
                yield Static("Measuring...", id="tps-display")
                yield Static("", id="tps-details")
            with Vertical(id="context-panel"):
                yield Static("Context Window", id="context-title")
                yield Static("Loading...", id="context-display")
        with Vertical(id="heatmap-panel"):
            yield Static("Activity Heatmap (last 7 days)", id="heatmap-title")
            yield Static("Loading...", id="heatmap-display")
        yield Static("Press 'q' to quit, 'r' to refresh", id="status-bar")
        yield Footer()

    def on_mount(self) -> None:
        self.update_all()
        self.set_interval(5.0, self.update_all)

    def update_all(self) -> None:
        """Update all displays."""
        # TPS
        self.tps_data = get_tps()
        tps_display = self.query_one("#tps-display", Static)
        tps_details = self.query_one("#tps-details", Static)
        if self.tps_data:
            tps_display.update(render_tps_display(self.tps_data))
            tps_details.update(
                f"Model: {LOCAL_LLM_MODEL}\n"
                f"Endpoint: {LOCAL_LLM_URL}\n"
                f"Status: ONLINE"
            )
        else:
            tps_display.update("[red]OFFLINE[/red]")
            tps_details.update("Could not reach local model")

        # Context
        self.context_data = get_context_breakdown()
        context_display = self.query_one("#context-display", Static)
        context_display.update(render_context_display(self.context_data))

        # Heatmap
        self.heatmap_data = get_heatmap_data()
        heatmap_display = self.query_one("#heatmap-display", Static)
        heatmap_display.update(render_heatmap(self.heatmap_data))

    def action_refresh(self) -> None:
        self.update_all()


if __name__ == "__main__":
    app = TokenMonitorApp()
    app.run()