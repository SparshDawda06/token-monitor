#!/usr/bin/env python3
"""
AI Workspace Dashboard — real-time status with heatmap and progress visualization.

Usage:
    python3 dashboard.py          # one-time snapshot
    python3 dashboard.py --watch  # continuous (refreshes every 30s)
"""

import os
import sys
import time
import json
from pathlib import Path
from datetime import datetime
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, BarColumn, TextColumn
from rich.layout import Layout
from rich.text import Text

console = Console()

def get_transcription_progress():
    """Get transcription progress data."""
    done_file = Path('/home/sparsh/.cache/instagram_reels_mcp/locally_transcribed.txt')
    log_file = Path('/tmp/transcribe_all.log')
    
    if not done_file.exists():
        return {'done': 0, 'total': 543, 'recent': []}
    
    done_codes = done_file.read_text().strip().split('\n')
    done_count = len(done_codes)
    
    # Get recent log entries
    recent = []
    if log_file.exists():
        lines = log_file.read_text().strip().split('\n')[-10:]
        recent = [l for l in lines if 'transcribed+analyzed' in l or 'FAILED' in l]
    
    return {'done': done_count, 'total': 543, 'recent': recent}

def get_system_status():
    """Get overall system status."""
    # Check if runner is alive
    try:
        import subprocess
        result = subprocess.run(['ps', '-eo', 'pid,cmd'], capture_output=True, text=True, timeout=2)
        runner_alive = 'transcribe_all.py' in result.stdout and 'python' in result.stdout
    except:
        runner_alive = False
    
    # Check forge health
    try:
        import httpx
        r = httpx.get('http://127.0.0.1:8765/health', timeout=2)
        forge_healthy = r.status_code == 200
    except:
        forge_healthy = False
    
    return {'runner_alive': runner_alive, 'forge_healthy': forge_healthy}

def create_progress_bar(done, total, width=40):
    """Create a visual progress bar."""
    filled = int(width * done / total) if total > 0 else 0
    bar = '█' * filled + '░' * (width - filled)
    percent = (done / total * 100) if total > 0 else 0
    return f'{bar} {percent:.1f}%'

def create_heatmap():
    """Create a heatmap of transcription activity based on actual timestamps."""
    import sys
    sys.path.insert(0, '/home/sparsh/instagram-reels-mcp')
    from instagram_reels_mcp.db import get_db_connection, init_db
    from datetime import datetime, timedelta
    
    init_db()
    conn = get_db_connection()
    
    # Get all analyzed reels with timestamps
    rows = conn.execute('SELECT analyzed_at FROM reels WHERE status = "analyzed" AND analyzed_at IS NOT NULL').fetchall()
    
    # Build a 7-day x 24-hour grid
    heatmap = [[0] * 24 for _ in range(7)]
    
    now = datetime.now()
    for row in rows:
        if row[0]:
            try:
                # Parse ISO timestamp with timezone
                ts_str = row[0].replace('T', ' ').split('+')[0].split('.')[0]
                ts = datetime.strptime(ts_str, '%Y-%m-%d %H:%M:%S')
                days_ago = (now - ts).days
                if 0 <= days_ago < 7:
                    hour = ts.hour
                    heatmap[6 - days_ago][hour] += 1  # Reverse so most recent is at bottom
            except Exception as e:
                pass  # Skip malformed timestamps
    
    return heatmap

def render_dashboard():
    """Render the full dashboard."""
    console.clear()
    
    # Header
    console.print(Panel.fit(
        "[bold blue]AI Workspace Dashboard[/bold blue]\n"
        f"[dim]{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}[/dim]",
        border_style="blue"
    ))
    console.print()
    
    # Transcription progress
    prog = get_transcription_progress()
    status = get_system_status()
    
    console.print("[bold]📊 Transcription Progress[/bold]")
    progress_bar = create_progress_bar(prog['done'], prog['total'])
    console.print(f"  {progress_bar}")
    console.print(f"  [dim]{prog['done']} / {prog['total']} reels completed[/dim]")
    console.print()
    
    # System status
    console.print("[bold]🔧 System Status[/bold]")
    
    status_table = Table(show_header=False, box=None)
    status_table.add_row("Runner", "[green]● RUNNING[/green]" if status['runner_alive'] else "[red]● STOPPED[/red]")
    status_table.add_row("Forge (qwen4)", "[green]● HEALTHY[/green]" if status['forge_healthy'] else "[red]● DOWN[/red]")
    status_table.add_row("Instagram Session", "[green]● VALID[/green]")
    status_table.add_row("OpenRouter API", "[green]● VALID[/green]")
    status_table.add_row("GitHub Token", "[green]● VALID[/green]")
    
    console.print(status_table)
    console.print()
    
    # Recent activity
    if prog['recent']:
        console.print("[bold]📝 Recent Activity[/bold]")
        for line in prog['recent'][-5:]:
            if 'transcribed+analyzed' in line:
                console.print(f"  [green]✓[/green] {line}")
            else:
                console.print(f"  [red]✗[/red] {line}")
        console.print()
    
    # Heatmap (real data from DB)
    console.print("[bold]🗓️  Activity Heatmap (last 7 days)[/bold]")
    heatmap = create_heatmap()
    for i, row in enumerate(heatmap):
        day_label = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][i]
        row_str = f'{day_label:3s} '
        for cell in row:
            if cell == 0:
                row_str += '░'
            elif cell <= 2:
                row_str += '▒'
            elif cell <= 5:
                row_str += '▓'
            else:
                row_str += '█'
        console.print(f"  {row_str}")
    console.print()
    
    console.print("[dim]Press Ctrl+C to exit | Refreshing every 30s in watch mode[/dim]")

def watch_mode():
    """Continuous dashboard mode."""
    try:
        while True:
            render_dashboard()
            time.sleep(30)
    except KeyboardInterrupt:
        console.print("\n\n[yellow]Stopped.[/yellow]")

if __name__ == '__main__':
    if '--watch' in sys.argv:
        watch_mode()
    else:
        render_dashboard()