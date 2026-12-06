#!/usr/bin/env python3
"""
Advanced Token Monitor — tracks live token usage, context utilization, and rate limits.

Usage:
    python3 token_monitor_v2.py          # one-time check
    python3 token_monitor_v2.py --watch  # continuous monitoring (refreshes every 30s)
    python3 token_monitor_v2.py --track  # track a specific OpenRouter call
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
from rich.progress import Progress, BarColumn, TextColumn
from rich.layout import Layout
from rich.text import Text

console = Console()

# Load environment
load_dotenv('/home/sparsh/instagram-reels-mcp/.env')

OPENROUTER_API_KEY = os.environ.get('OPENROUTER_API_KEY', '')
LOCAL_LLM_URL = os.environ.get('LOCAL_LLM_URL', 'http://127.0.0.1:8765/v1')
LOCAL_LLM_MODEL = os.environ.get('LOCAL_LLM_MODEL', 'qwen4')

# Global tracking
TOKEN_LOG = []
CONTEXT_SLOTS = {
    'system_prompt': 0,
    'transcript': 0,
    'ocr': 0,
    'metadata': 0,
    'analysis_template': 0,
    'response': 0,
}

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
        # Check forge health and model info
        r = httpx.get(f'{LOCAL_LLM_URL}/models', timeout=5)
        if r.status_code == 200:
            models = [m['id'] for m in r.json().get('data', [])]
            if LOCAL_LLM_MODEL in models:
                # qwen4 has 131k context window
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
    # This is a rough estimate based on the analyzer.py prompt structure
    breakdown = {
        'system_template': 2000,  # The analysis template
        'transcript': estimate_tokens(prompt_text),
        'ocr': 500,  # Rough estimate
        'metadata': 200,
        'total': estimate_tokens(prompt_text) + 2700,
    }
    return breakdown

def render_token_dashboard():
    """Render the token monitoring dashboard."""
    console.clear()
    
    # Header
    console.print(Panel.fit(
        "[bold cyan]🔍 Advanced Token Monitor[/bold cyan]\n"
        f"[dim]{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}[/dim]",
        border_style="cyan"
    ))
    console.print()
    
    # OpenRouter status
    or_status = check_openrouter_usage()
    console.print("[bold]🌐 OpenRouter API[/bold]")
    if or_status['status'] == 'VALID':
        usage = or_status.get('usage', 0)
        limit = or_status.get('limit')
        console.print(f"  Status: [green]✓ VALID[/green]")
        console.print(f"  Usage: {usage}")
        if limit:
            console.print(f"  Limit: {limit}")
            percent = (usage / limit * 100) if limit > 0 else 0
            bar = '█' * int(percent / 5) + '░' * (20 - int(percent / 5))
            console.print(f"  [bold]{bar}[/bold] {percent:.1f}%")
    else:
        console.print(f"  Status: [red]✗ {or_status['status']}[/red]")
        console.print(f"  Detail: {or_status.get('detail', 'unknown')}")
    console.print()
    
    # Local LLM status
    llm_status = check_local_llm_context()
    console.print("[bold]🧠 Local LLM (forge/qwen4)[/bold]")
    if llm_status['status'] == 'HEALTHY':
        console.print(f"  Status: [green]✓ HEALTHY[/green]")
        console.print(f"  Model: {llm_status['model']}")
        console.print(f"  Context Window: {llm_status['context_window']:,} tokens")
        console.print(f"  Max Output: {llm_status['max_tokens']:,} tokens")
        
        # Show context breakdown
        console.print("\n  [bold]Context Breakdown (estimated):[/bold]")
        breakdown = analyze_context_breakdown("Sample transcript text here...")
        for key, value in breakdown.items():
            if key != 'total':
                bar = '█' * min(20, value // 100)
                console.print(f"    {key:20s} {bar:20s} ~{value:,} tokens")
        console.print(f"    {'TOTAL':20s} {'':20s} ~{breakdown['total']:,} tokens")
    else:
        console.print(f"  Status: [red]✗ {llm_status['status']}[/red]")
    console.print()
    
    # Recent token usage
    if TOKEN_LOG:
        console.print("[bold]📊 Recent Token Usage (last 10 calls)[/bold]")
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
        console.print()
        
        # Totals
        total_prompt = sum(e['prompt_tokens'] for e in TOKEN_LOG)
        total_completion = sum(e['completion_tokens'] for e in TOKEN_LOG)
        total_cost = sum(e.get('cost', 0) for e in TOKEN_LOG)
        console.print(f"[bold]Session Totals:[/bold] {total_prompt:,} prompt + {total_completion:,} completion = {total_prompt + total_completion:,} tokens | ${total_cost:.4f}")
        console.print()
    
    # Transcription progress
    done_file = Path('/home/sparsh/.cache/instagram_reels_mcp/locally_transcribed.txt')
    if done_file.exists():
        done_count = len(done_file.read_text().strip().split('\n'))
        console.print(f"[bold]📝 Transcription:[/bold] {done_count} / 543 reels completed")
        console.print()
    
    console.print("[dim]Press Ctrl+C to exit | Refreshing every 30s in watch mode[/dim]")

def watch_mode():
    """Continuous monitoring mode."""
    try:
        while True:
            render_token_dashboard()
            time.sleep(30)
    except KeyboardInterrupt:
        console.print("\n\n[yellow]Stopped.[/yellow]")

def track_mode():
    """Track a specific OpenRouter call."""
    console.print("[bold]Tracking OpenRouter call...[/bold]\n")
    
    # Make a test call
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
        
        console.print(f"[green]✓ Call completed in {elapsed:.2f}s[/green]\n")
        console.print(f"Prompt tokens: {entry['prompt_tokens']}")
        console.print(f"Completion tokens: {entry['completion_tokens']}")
        console.print(f"Total tokens: {entry['total_tokens']}")
        console.print(f"Reasoning tokens: {entry.get('reasoning_tokens', 0)}")
        console.print(f"Cost: ${entry.get('cost', 0):.4f}")
        console.print(f"\nResponse: {data['choices'][0]['message']['content'][:200]}")
    else:
        console.print(f"[red]✗ Error: HTTP {r.status_code}[/red]")
        console.print(r.text[:200])

if __name__ == '__main__':
    if '--watch' in sys.argv:
        watch_mode()
    elif '--track' in sys.argv:
        track_mode()
    else:
        render_token_dashboard()