#!/usr/bin/env python3
"""
Token Monitor — tracks all API tokens, rate limits, and system health for the AI workspace.

Usage:
    python3 token_monitor.py          # one-time check
    python3 token_monitor.py --watch  # continuous monitoring (refreshes every 60s)
"""

import os
import sys
import time
import json
import httpx
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# Load environment
load_dotenv('/home/sparsh/instagram-reels-mcp/.env')

INSTAGRAM_SESSION_ID = os.environ.get('INSTAGRAM_SESSION_ID', '')
OPENROUTER_API_KEY = os.environ.get('OPENROUTER_API_KEY', '')
LOCAL_LLM_URL = os.environ.get('LOCAL_LLM_URL', 'http://127.0.0.1:8765/v1')
LOCAL_LLM_MODEL = os.environ.get('LOCAL_LLM_MODEL', 'qwen4')

def check_instagram_session():
    """Check if Instagram session token is valid."""
    if not INSTAGRAM_SESSION_ID:
        return {'status': 'MISSING', 'detail': 'No INSTAGRAM_SESSION_ID in .env'}
    
    try:
        # Try a simple API call to check validity
        headers = {
            'cookie': f'sessionid={INSTAGRAM_SESSION_ID}',
            'user-agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36'
        }
        r = httpx.get('https://www.instagram.com/accounts/activity/', headers=headers, timeout=10)
        
        if r.status_code == 200:
            return {'status': 'VALID', 'detail': 'Session token is working'}
        elif r.status_code == 302 or r.status_code == 401:
            return {'status': 'EXPIRED', 'detail': 'Session token expired or invalid'}
        else:
            return {'status': 'UNKNOWN', 'detail': f'HTTP {r.status_code}'}
    except Exception as e:
        return {'status': 'ERROR', 'detail': str(e)[:100]}

def check_openrouter():
    """Check OpenRouter API key status and rate limits."""
    if not OPENROUTER_API_KEY:
        return {'status': 'MISSING', 'detail': 'No OPENROUTER_API_KEY in .env'}
    
    try:
        headers = {'Authorization': f'Bearer {OPENROUTER_API_KEY}'}
        r = httpx.get('https://openrouter.ai/api/v1/auth/key', headers=headers, timeout=10)
        
        if r.status_code == 200:
            data = r.json()
            return {
                'status': 'VALID',
                'detail': f"Key: {data.get('label', 'unknown')}",
                'usage': data.get('usage'),
                'limit': data.get('limit'),
            }
        elif r.status_code == 401:
            return {'status': 'INVALID', 'detail': 'API key is invalid'}
        else:
            return {'status': 'UNKNOWN', 'detail': f'HTTP {r.status_code}'}
    except Exception as e:
        return {'status': 'ERROR', 'detail': str(e)[:100]}

def check_local_llm():
    """Check local forge/qwen4 server health."""
    try:
        r = httpx.get(f'{LOCAL_LLM_URL}/models', timeout=5)
        if r.status_code == 200:
            models = [m['id'] for m in r.json().get('data', [])]
            if LOCAL_LLM_MODEL in models:
                return {'status': 'HEALTHY', 'detail': f'{LOCAL_LLM_MODEL} available', 'models': models}
            else:
                return {'status': 'MODEL_MISSING', 'detail': f'{LOCAL_LLM_MODEL} not in {models}'}
        else:
            return {'status': 'UNHEALTHY', 'detail': f'HTTP {r.status_code}'}
    except Exception as e:
        return {'status': 'DOWN', 'detail': str(e)[:100]}

def check_github_token():
    """Check GitHub CLI token status."""
    try:
        import subprocess
        result = subprocess.run(['gh', 'auth', 'status'], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            return {'status': 'VALID', 'detail': result.stdout.strip()[:100]}
        else:
            return {'status': 'INVALID', 'detail': result.stderr.strip()[:100]}
    except Exception as e:
        return {'status': 'ERROR', 'detail': str(e)[:100]}

def check_transcription_progress():
    """Check transcription runner progress."""
    done_file = Path('/home/sparsh/.cache/instagram_reels_mcp/locally_transcribed.txt')
    log_file = Path('/tmp/transcribe_all.log')
    
    if not done_file.exists():
        return {'status': 'NOT_STARTED', 'detail': 'No transcription done yet'}
    
    done_count = len(done_file.read_text().strip().split('\n'))
    total = 543
    
    # Check if runner is alive
    try:
        import subprocess
        result = subprocess.run(['ps', '-eo', 'pid,cmd'], capture_output=True, text=True, timeout=2)
        runner_alive = 'transcribe_all.py' in result.stdout and 'python' in result.stdout
    except:
        runner_alive = False
    
    # Get last few log lines
    last_lines = []
    if log_file.exists():
        last_lines = log_file.read_text().strip().split('\n')[-3:]
    
    return {
        'status': 'RUNNING' if runner_alive else 'STOPPED',
        'detail': f'{done_count} / {total} transcribed',
        'progress': done_count / total * 100,
        'runner_alive': runner_alive,
        'recent_log': last_lines,
    }

def check_disk_space():
    """Check disk space."""
    try:
        import shutil
        total, used, free = shutil.disk_usage('/')
        return {
            'status': 'OK',
            'detail': f'{free // (1024**3)}GB free / {total // (1024**3)}GB total',
            'free_gb': free // (1024**3),
            'used_percent': used / total * 100,
        }
    except Exception as e:
        return {'status': 'ERROR', 'detail': str(e)[:100]}

def print_status():
    """Print all status checks in a nice format."""
    print('=' * 60)
    print('TOKEN & SYSTEM MONITOR')
    print(f'Time: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
    print('=' * 60)
    
    checks = [
        ('Instagram Session', check_instagram_session()),
        ('OpenRouter API', check_openrouter()),
        ('Local LLM (forge)', check_local_llm()),
        ('GitHub Token', check_github_token()),
        ('Transcription Runner', check_transcription_progress()),
        ('Disk Space', check_disk_space()),
    ]
    
    for name, result in checks:
        status = result['status']
        detail = result['detail']
        
        # Color coding
        if status in ['VALID', 'HEALTHY', 'OK', 'RUNNING']:
            icon = '✅'
        elif status in ['EXPIRED', 'INVALID', 'UNHEALTHY', 'STOPPED', 'MISSING']:
            icon = '❌'
        else:
            icon = '⚠️'
        
        print(f'{icon} {name}: {status}')
        print(f'   {detail}')
        
        if 'progress' in result:
            print(f'   Progress: {result["progress"]:.1f}%')
        
        print()
    
    print('=' * 60)

def watch_mode():
    """Continuous monitoring mode."""
    print('Starting watch mode (Ctrl+C to stop)...')
    print('Refreshing every 60 seconds...\n')
    
    try:
        while True:
            os.system('clear')
            print_status()
            print('\nPress Ctrl+C to exit')
            time.sleep(60)
    except KeyboardInterrupt:
        print('\n\nStopped.')

if __name__ == '__main__':
    if '--watch' in sys.argv:
        watch_mode()
    else:
        print_status()