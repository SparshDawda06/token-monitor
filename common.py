"""Shared by the monitors: where the reels project lives, and the pure calculations."""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REELS_DIR = Path(os.environ.get("REELS_PROJECT_DIR", Path.home() / "instagram-reels-mcp"))
DONE_FILE = Path.home() / ".cache" / "instagram_reels_mcp" / "locally_transcribed.txt"


def count_lines(path):
    """Number of non-empty lines, or 0 if the file is missing."""
    try:
        return sum(1 for line in Path(path).read_text().splitlines() if line.strip())
    except OSError:
        return 0


def openrouter_key_info(payload):
    """OpenRouter wraps the key details in a "data" object."""
    data = payload.get("data") or {}
    return {"usage": data.get("usage") or 0, "limit": data.get("limit"), "label": data.get("label", "unknown")}


def build_heatmap(timestamps, now=None):
    """7 rows (oldest day first, today last) of 24 hourly counts, in local time.

    Stored times without a zone are UTC, because that is how the reels project writes them.
    """
    now = (now or datetime.now()).astimezone()
    grid = [[0] * 24 for _ in range(7)]
    for raw in timestamps:
        try:
            ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ts = ts.astimezone(now.tzinfo)
        days_ago = (now.date() - ts.date()).days
        if 0 <= days_ago < 7:
            grid[6 - days_ago][ts.hour] += 1
    return grid


def day_labels(now=None):
    """Weekday names for the rows of build_heatmap."""
    today = (now or datetime.now()).date()
    return [(today - timedelta(days=6 - i)).strftime("%a") for i in range(7)]


def load_activity():
    """Times at which reels were analyzed. Empty if the reels project is not installed here."""
    if str(REELS_DIR) not in sys.path:
        sys.path.insert(0, str(REELS_DIR))
    try:
        from instagram_reels_mcp.db import get_db_connection, init_db
        init_db()
        conn = get_db_connection()
        try:
            rows = conn.execute(
                "SELECT analyzed_at FROM reels WHERE status = 'analyzed' AND analyzed_at IS NOT NULL"
            ).fetchall()
        finally:
            conn.close()
        return [row[0] for row in rows]
    except Exception:
        return []
