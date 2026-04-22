import time
import random
import requests
import sqlite3
import os
from datetime import datetime, timedelta
from typing import Optional, Dict, Any

from hunter.db import get_connection

USER_AGENT = "nichr-hunter/0.1 (research tool, contact: igor@example.com)"
MIN_DELAY_SECONDS = 2.5
MAX_DELAY_SECONDS = 5.0
INTER_SUBREDDIT_MIN = 8.0
INTER_SUBREDDIT_MAX = 15.0
MAX_REQUESTS_PER_MINUTE = 30
MAX_RETRIES = 3
CONSECUTIVE_429_THRESHOLD = 3
COOLDOWN_HOURS_AFTER_BLOCK = 1
CACHE_TTL_DAYS = 7

COOLDOWN_FILE = ".hunter_cooldown"

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT})

consecutive_429_count = 0

def check_cooldown_or_die() -> None:
    """Lê .hunter_cooldown e levanta RuntimeError se ainda não passou 1h."""
    if os.path.exists(COOLDOWN_FILE):
        with open(COOLDOWN_FILE, "r") as f:
            ts_str = f.read().strip()
            if ts_str:
                cooldown_time = datetime.fromisoformat(ts_str)
                if datetime.now() < cooldown_time + timedelta(hours=COOLDOWN_HOURS_AFTER_BLOCK):
                    raise RuntimeError("Cooldown triggered, retry in 1h")
                else:
                    os.remove(COOLDOWN_FILE)

def sleep_between_subreddits() -> None:
    """Pausa longa entre mudanças de subreddit."""
    time.sleep(random.uniform(INTER_SUBREDDIT_MIN, INTER_SUBREDDIT_MAX))

def _enforce_rate_limit():
    """Token bucket logic using request_log."""
    with get_connection() as conn:
        cursor = conn.execute(
            "SELECT requested_at FROM request_log WHERE requested_at >= datetime('now', '-60 seconds') ORDER BY requested_at ASC"
        )
        rows = cursor.fetchall()
        if len(rows) >= MAX_REQUESTS_PER_MINUTE:
            oldest = datetime.strptime(rows[0]["requested_at"], "%Y-%m-%d %H:%M:%S")
            now_utc = datetime.utcnow()
            wait_time = 60 - (now_utc - oldest).total_seconds()
            if wait_time > 0:
                time.sleep(wait_time)

def _log_request(url: str, status_code: Optional[int]):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO request_log (url, status_code, requested_at) VALUES (?, ?, datetime('now'))",
            (url, status_code)
        )

def _is_cached(url: str) -> bool:
    with get_connection() as conn:
        cursor = conn.execute(
            f"SELECT 1 FROM request_log WHERE url = ? AND status_code = 200 AND requested_at >= datetime('now', '-{CACHE_TTL_DAYS} days') LIMIT 1",
            (url,)
        )
        return cursor.fetchone() is not None

def get_json(url: str) -> Optional[Dict[str, Any]]:
    """Faz GET respeitando todas as regras. Retorna dict ou None se falhou definitivamente."""
    global consecutive_429_count
    
    check_cooldown_or_die()
    
    if _is_cached(url):
        return {} # Returning empty dict so caller logic iterating over results gracefully does nothing.

    for attempt in range(MAX_RETRIES + 1):
        _enforce_rate_limit()
        time.sleep(random.uniform(MIN_DELAY_SECONDS, MAX_DELAY_SECONDS))
        
        status_code = None
        try:
            resp = session.get(url, timeout=10)
            status_code = resp.status_code
            _log_request(url, status_code)
            
            if status_code == 429:
                consecutive_429_count += 1
                if consecutive_429_count >= CONSECUTIVE_429_THRESHOLD:
                    with open(COOLDOWN_FILE, "w") as f:
                        f.write(datetime.now().isoformat())
                    raise RuntimeError("Cooldown triggered, retry in 1h")
                
                # Exponental backoff for 429
                time.sleep(2 ** attempt + random.uniform(0, 1))
                continue
                
            if status_code == 503:
                # Exponental backoff for 503
                time.sleep(2 ** attempt + random.uniform(0, 1))
                continue
                
            if status_code == 200:
                consecutive_429_count = 0
                return resp.json()
            
            # Other errors, just return None
            return None
            
        except requests.RequestException:
            _log_request(url, None)
            return None
    return None

