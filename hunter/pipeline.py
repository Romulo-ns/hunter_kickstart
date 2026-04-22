import json
import os
from datetime import datetime, timedelta
from rich.console import Console

from hunter.db import get_connection
from hunter.polite_client import check_cooldown_or_die, sleep_between_subreddits
from hunter.reddit import search_posts, fetch_top_comments
from hunter.scoring import pain_score, solvability_score, engagement_score, recency_score, opportunity_score

console = Console()

def load_words(filename: str) -> list[str]:
    path = os.path.join("data", filename)
    with open(path, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]

def load_topic_map() -> dict:
    path = os.path.join("data", "topic_map.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def run_search_pipeline(topic_key: str, topic_data: dict, max_posts_per_query: int) -> int:
    check_cooldown_or_die()
    
    pain_words = load_words("pain_words.txt")
    solv_words = load_words("solvability_words.txt")
    
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO searches (topic, queries_json, subreddits_json) VALUES (?, ?, ?)",
            (topic_key, json.dumps(topic_data["queries"]), json.dumps(topic_data["subs"]))
        )
        search_id = cursor.lastrowid
        conn.commit()
        
    for sub_idx, sub in enumerate(topic_data["subs"]):
        for query in topic_data["queries"]:
            console.print(f"[cyan]Searching r/{sub} for '{query}'...[/cyan]")
            posts = search_posts(sub, query)
            
            for post in posts[:max_posts_per_query]:
                with get_connection() as conn:
                    # Check if post exists and was fetched < 7 days ago
                    cursor = conn.execute(
                        "SELECT id, fetched_at FROM posts WHERE reddit_id = ?",
                        (post["reddit_id"],)
                    )
                    row = cursor.fetchone()
                    if row:
                        fetched_at = datetime.fromisoformat(row["fetched_at"])
                        if datetime.now() - fetched_at < timedelta(days=7):
                            continue # Skip
                
                # Fetch comments if upvotes >= 5
                comments = []
                if post["upvotes"] >= 5:
                    console.print(f"  Fetching comments for post {post['reddit_id']}...")
                    comments = fetch_top_comments(post["permalink"])
                    
                # Calculate scores
                now_utc = int(datetime.utcnow().timestamp())
                post_pain, dom_word = pain_score(post["title"] + " " + post["body"], pain_words)
                post_solv = solvability_score(post["title"] + " " + post["body"], solv_words)
                post_eng = engagement_score(post["upvotes"], post["num_comments"])
                post_rec = recency_score(post["created_utc"], now_utc)
                post_opp = opportunity_score(post_pain, post_solv, post_eng, post_rec)
                
                # Insert / Update post
                with get_connection() as conn:
                    conn.execute("""
                        INSERT INTO posts (
                            search_id, reddit_id, subreddit, title, body, permalink, 
                            upvotes, num_comments, created_utc, pain, engagement, 
                            recency, solvability, opportunity_score, dominant_pain_word, fetched_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                        ON CONFLICT(reddit_id) DO UPDATE SET
                            search_id=excluded.search_id,
                            subreddit=excluded.subreddit,
                            title=excluded.title,
                            body=excluded.body,
                            permalink=excluded.permalink,
                            upvotes=excluded.upvotes,
                            num_comments=excluded.num_comments,
                            created_utc=excluded.created_utc,
                            pain=excluded.pain,
                            engagement=excluded.engagement,
                            recency=excluded.recency,
                            solvability=excluded.solvability,
                            opportunity_score=excluded.opportunity_score,
                            dominant_pain_word=excluded.dominant_pain_word,
                            fetched_at=excluded.fetched_at
                    """, (
                        search_id, post["reddit_id"], sub, post["title"], post["body"],
                        post["permalink"], post["upvotes"], post["num_comments"], post["created_utc"],
                        post_pain, post_eng, post_rec, post_solv, post_opp, dom_word
                    ))
                    
                    cursor = conn.execute("SELECT id FROM posts WHERE reddit_id = ?", (post["reddit_id"],))
                    post_db_id = cursor.fetchone()["id"]
                    
                    for c in comments:
                        c_pain, _ = pain_score(c["body"], pain_words)
                        conn.execute("""
                            INSERT INTO comments (post_id, reddit_id, body, upvotes, created_utc, pain)
                            VALUES (?, ?, ?, ?, ?, ?)
                            ON CONFLICT(reddit_id) DO UPDATE SET
                                body=excluded.body,
                                upvotes=excluded.upvotes,
                                pain=excluded.pain
                        """, (
                            post_db_id, c["reddit_id"], c["body"], c["upvotes"], c["created_utc"], c_pain
                        ))
                    
                    conn.commit()

        if sub_idx < len(topic_data["subs"]) - 1:
            console.print("[dim]Sleeping before next subreddit...[/dim]")
            sleep_between_subreddits()
            
    return search_id

