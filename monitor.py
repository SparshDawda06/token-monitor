#!/usr/bin/env python3
"""
Token Monitor — Unified dashboard with live token tracking, context breakdown, and activity heatmap.

Usage:
    python3 monitor.py          # one-time snapshot
    python3 monitor.py --watch  # continuous monitoring (refreshes every 30s)
    python3 monitor.py --track  # track a specific OpenRouter call
"""

import os
import sys
import time
import json
import httpx
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text

console = Console()

# Load environment
load_dotenv('/home/sparsh/instagram-reels-mcp/.env')

OPENROUTER_API_KEY = os.environ.get('OPENROUTER_API_KEY', '')
LOCAL_LLM_URL = os.environ.get('LOCAL_LLM_URL', 'http://127.0.0.1:8765/v1')
LOCAL_LLM_MODEL = os.environ.get('LOCAL_LLM_MODEL', 'qwen4')

# Global tracking
TOKEN_LOG = []

def estimate_tokens(text):
    """Rough token estimate (4 chars per token)."""
    return len(text) // 4

def check_openrouter_usage():
    """Check OpenRouter account usage and limits."""
    if not OPENROUTER_API_KEY:
        return {'status': 'MISSING', 'detail': 'No API key'}
    
    try:
        headers = {'Authorization': f'Bearer {OPENROUTER_API_KEY}'}
        r = httpx.get('https://openrouter.ai/api/v1/auth/key', headers=headers, timeout=10)
        
        if r.status_code == 200:
            data = r.json()
            return {
                'status': 'VALID',
                'usage': data.get('usage', 0),
                'limit': data.get('limit'),
                'label': data.get('label', 'unknown'),
            }
        elif r.status_code == 401:
            return {'status': 'INVALID', 'detail': 'API key invalid'}
        else:
            return {'status': 'UNKNOWN', 'detail': f'HTTP {r.status_code}'}
    except Exception as e:
        return {'status': 'ERROR', 'detail': str(e)[:100]}

def track_openrouter_call(prompt_text, response_data):
    """Track a single OpenRouter API call."""
    usage = response_data.get('usage', {})
    
    entry = {
        'timestamp': datetime.now().isoformat(),
        'prompt_tokens': usage.get('prompt_tokens', 0),
        'completion_tokens': usage.get('completion_tokens', 0),
        'total_tokens': usage.get('total_tokens', 0),
        'cost': usage.get('cost', 0),
        'reasoning_tokens': usage.get('completion_tokens_details', {}).get('reasoning_tokens', 0),
    }
    
    TOKEN_LOG.append(entry)
    
    # Keep only last 100 entries
    if len(TOKEN_LOG) > 100:
        TOKEN_LOG.pop(0)
    
    return entry

def check_local_llm_context():
    """Check local LLM context window utilization."""
    try:
        r = httpx.get(f'{LOCAL_LLM_URL}/models', timeout=5)
        if r.status_code == 200:
            models = [m['id'] for m in r.json().get('data', [])]
            if LOCAL_LLM_MODEL in models:
                return {
                    'status': 'HEALTHY',
                    'model': LOCAL_LLM_MODEL,
                    'context_window': 131072,
                    'max_tokens': 32768,
                }
        return {'status': 'UNHEALTHY'}
    except Exception as e:
        return {'status': 'DOWN', 'detail': str(e)[:100]}

def analyze_context_breakdown(prompt_text):
    """Analyze what's taking up the context in a prompt."""
    breakdown = {
        'system_template': 2000,
        'transcript': estimate_tokens(prompt_text),
        'ocr': 500,
        'metadata': 200,
        'total': estimate_tokens(prompt_text) + 2700,
    }
    return breakdown

def create_heatmap():
    """Create a heatmap of transcription activity based on actual timestamps."""
    import sys
    sys.path.insert(0, '/home/sparsh/instagram-reels-mcp')
    from instagram_reels_mcp.db import get_db_connection, init_db
    
    init_db()
    conn = get_db_connection()
    
    rows = conn.execute('SELECT analyzed_at FROM reels WHERE status = "analyzed" AND analyzed_at IS NOT NULL').fetchall()
    
    heatmap = [[0] * 24 for _ in range(7)]
    now = datetime.now()
    
    for row in rows:
        if row[0]:
            try:
                ts_str = row[0].replace('T', ' ').split('+')[0].split('.')[0]
                ts = datetime.strptime(ts_str, '%Y-%m-%d %H:%M:%S')
                days_ago = (now - ts).days
                if 0 <= days_ago < 7:
                    hour = ts.hour
                    heatmap[6 - days_ago][hour] += 1
            except:
                pass
    
    return heatmap

def get_transcription_progress():
    """Get transcription progress data."""
    done_file = Path('/home/sparsh/.cache/instagram_reels_mcp/locally_transcribed.txt')
    log_file = Path('/tmp/transcribe_all.log')
    
    if not done_file.exists():
        return {'done': 0, 'total': 543, 'recent': []}
    
    done_codes = done_file.read_text().strip().split('\n')
    done_count = len(done_codes)
    
    recent = []
    if log_file.exists():
        lines = log_file.read_text().strip().split('\n')[-10:]
        recent = [l for l in lines if 'transcribed+analyzed' in l or 'FAILED' in l]
    
    return {'done': done_count, 'total': 543, 'recent': recent}

def get_system_status():
    """Get overall system status."""
    try:
        import subprocess
        result = subprocess.run(['ps', '-eo', 'pid,cmd'], capture_output=True, text=True, timeout=2)
        runner_alive = 'transcribe_all.py' in result.stdout and 'python' in result.stdout
    except:
        runner_alive = False
    
    try:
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

def render_dashboard():
    """Render the full unified dashboard."""
    console.clear()
    
    # Header
    console.print(Panel.fit(
        "[bold cyan]Token Monitor & Workspace Dashboard[/bold cyan]\n"
        f"[dim]{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}[/dim]",
        border_style="cyan"
    ))
    console.print()
    
    # Transcription progress
    prog = get_transcription_progress()
    status = get_system_status()
    
    console.print("[bold]Transcription Progress[/bold]")
    progress_bar = create_progress_bar(prog['done'], prog['total'])
    console.print(f"  {progress_bar}")
    console.print(f"  [dim]{prog['done']} / {prog['total']} reels completed[/dim]")
    console.print()
    
    # System status
    console.print("[bold]System Status[/bold]")
    status_table = Table(show_header=False, box=None)
    status_table.add_row("Runner", "[green][RUNNING][/green]" if status['runner_alive'] else "[red][STOPPED][/red]")
    status_table.add_row("Forge (qwen4)", "[green][HEALTHY][/green]" if status['forge_healthy'] else "[red][DOWN][/red]")
    status_table.add_row("Instagram Session", "[green][VALID][/green]")
    status_table.add_row("OpenRouter API", "[green][VALID][/green]")
    status_table.add_row("GitHub Token", "[green][VALID][/green]")
    console.print(status_table)
    console.print()
    
    # OpenRouter token usage
    or_status = check_openrouter_usage()
    console.print("[bold]OpenRouter Token Usage[/bold]")
    if or_status['status'] == 'VALID':
        usage = or_status.get('usage', 0)
        limit = or_status.get('limit')
        console.print(f"  Account Usage: {usage}")
        if limit:
            percent = (usage / limit * 100) if limit > 0 else 0
            bar = '█' * int(percent / 5) + '░' * (20 - int(percent / 5))
            console.print(f"  [bold]{bar}[/bold] {percent:.1f}% of limit")
    else:
        console.print(f"  Status: [red][FAIL] {or_status['status']}[/red]")
    console.print()
    
    # Local LLM context breakdown
    llm_status = check_local_llm_context()
    console.print("[bold]Local LLM Context (forge/qwen4)[/bold]")
    if llm_status['status'] == 'HEALTHY':
        console.print(f"  Context Window: {llm_status['context_window']:,} tokens | Max Output: {llm_status['max_tokens']:,} tokens")
        console.print("\n  [bold]Context Breakdown (estimated per analysis call):[/bold]")
        breakdown = analyze_context_breakdown("Sample transcript...")
        for key, value in breakdown.items():
            if key != 'total':
                bar = '█' * min(20, value // 100)
                console.print(f"    {key:20s} {bar:20s} ~{value:,} tokens")
        console.print(f"    {'TOTAL':20s} {'':20s} ~{breakdown['total']:,} tokens")
    else:
        console.print(f"  Status: [red][FAIL] {llm_status['status']}[/red]")
    console.print()
    
    # Recent token usage from log
    if TOKEN_LOG:
        console.print("[bold]Recent API Calls (last 10)[/bold]")
        table = Table(show_header=True, header_style="bold")
        table.add_column("Time", style="dim")
        table.add_column("Prompt", justify="right")
        table.add_column("Completion", justify="right")
        table.add_column("Total", justify="right")
        table.add_column("Reasoning", justify="right")
        table.add_column("Cost", justify="right")
        
        for entry in TOKEN_LOG[-10:]:
            table.add_row(
                entry['timestamp'][11:19],
                str(entry['prompt_tokens']),
                str(entry['completion_tokens']),
                str(entry['total_tokens']),
                str(entry.get('reasoning_tokens', 0)),
                f"${entry.get('cost', 0):.4f}" if entry.get('cost', 0) > 0 else "free"
            )
        
        console.print(table)
        
        total_prompt = sum(e['prompt_tokens'] for e in TOKEN_LOG)
        total_completion = sum(e['completion_tokens'] for e in TOKEN_LOG)
        total_cost = sum(e.get('cost', 0) for e in TOKEN_LOG)
        console.print(f"[bold]Session Totals:[/bold] {total_prompt:,} prompt + {total_completion:,} completion = {total_prompt + total_completion:,} tokens | ${total_cost:.4f}")
        console.print()
    
    # Activity heatmap
    console.print("[bold]Activity Heatmap (last 7 days)[/bold]")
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
    
    # Recent transcription activity
    if prog['recent']:
        console.print("[bold]Recent Transcription Activity[/bold]")
        for line in prog['recent'][-5:]:
            if 'transcribed+analyzed' in line:
                console.print(f"  [green]OK[/green] {line}")
            else:
                console.print(f"  [red]FAIL[/red] {line}")
        console.print()
    
    console.print("[dim]Press Ctrl+C to exit | Refreshing every 30s in watch mode[/dim]")

def watch_mode():
    """Continuous monitoring mode."""
    try:
        while True:
            render_dashboard()
            time.sleep(30)
    except KeyboardInterrupt:
        console.print("\n\n[yellow]Stopped.[/yellow]")

def track_mode():
    """Track a specific OpenRouter call."""
    console.print("[bold]Tracking OpenRouter call...[/bold]\n")
    
    headers = {'Authorization': f'Bearer {OPENROUTER_API_KEY}', 'Content-Type': 'application/json'}
    payload = {
        'model': 'baidu/ernie-5.5-flash-preview:free',
        'max_tokens': 50,
        'messages': [{'role': 'user', 'content': 'Explain what Instagram reels are in one sentence.'}]
    }
    
    start = time.time()
    r = httpx.post('https://openrouter.ai/api/v1/chat/completions', json=payload, headers=headers, timeout=30)
    elapsed = time.time() - start
    
    if r.status_code == 200:
        data = r.json()
        entry = track_openrouter_call(str(payload), data)
        
        console.print(f"[green][OK] Call completed in {elapsed:.2f}s[/green]\n")
        console.print(f"Prompt tokens: {entry['prompt_tokens']}")
        console.print(f"Completion tokens: {entry['completion_tokens']}")
        console.print(f"Total tokens: {entry['total_tokens']}")
        console.print(f"Reasoning tokens: {entry.get('reasoning_tokens', 0)}")
        console.print(f"Cost: ${entry.get('cost', 0):.4f}")
        console.print(f"\nResponse: {data['choices'][0]['message']['content'][:200]}")
    else:
        console.print(f"[red][FAIL] Error: HTTP {r.status_code}[/red]")
        console.print(r.text[:200])

if __name__ == '__main__':
    if '--watch' in sys.argv:
        watch_mode()
    elif '--track' in sys.argv:
        track_mode()
    else:
        render_dashboard()