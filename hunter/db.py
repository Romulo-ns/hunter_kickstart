import sqlite3
import os

DB_PATH = "hunter.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    queries_json TEXT NOT NULL,
    subreddits_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id INTEGER NOT NULL REFERENCES searches(id),
    reddit_id TEXT UNIQUE NOT NULL,
    subreddit TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT,
    permalink TEXT NOT NULL,
    upvotes INTEGER NOT NULL,
    num_comments INTEGER NOT NULL,
    created_utc INTEGER NOT NULL,
    pain REAL,
    engagement REAL,
    recency REAL,
    solvability REAL,
    opportunity_score REAL,
    dominant_pain_word TEXT,
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL REFERENCES posts(id),
    reddit_id TEXT UNIQUE NOT NULL,
    body TEXT NOT NULL,
    upvotes INTEGER NOT NULL,
    created_utc INTEGER NOT NULL,
    pain REAL
);

CREATE TABLE IF NOT EXISTS request_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    status_code INTEGER,
    requested_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_posts_search ON posts(search_id);
CREATE INDEX IF NOT EXISTS idx_posts_score ON posts(opportunity_score DESC);
CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id);
CREATE INDEX IF NOT EXISTS idx_request_recent ON request_log(requested_at);
"""

def get_connection() -> sqlite3.Connection:
    """Returns a connection to the SQLite database."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Initializes the database with the required schema."""
    with get_connection() as conn:
        conn.executescript(SCHEMA)

