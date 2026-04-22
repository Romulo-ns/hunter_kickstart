import urllib.parse
from datetime import datetime, timedelta
from typing import List, Dict, Any

from hunter.polite_client import get_json

def search_posts(subreddit: str, query: str) -> List[Dict[str, Any]]:
    """
    GET https://www.reddit.com/r/{subreddit}/search.json
        ?q={query}&restrict_sr=1&t=year&limit=100&sort=relevance&raw_json=1
    Filtra posts com created_utc < (agora - 365 dias).
    Retorna lista de dicts normalizados: reddit_id, title, body, permalink, upvotes, num_comments, created_utc.
    """
    encoded_query = urllib.parse.quote_plus(query)
    url = f"https://www.reddit.com/r/{subreddit}/search.json?q={encoded_query}&restrict_sr=1&t=year&limit=100&sort=relevance&raw_json=1"
    
    data = get_json(url)
    if not data or "data" not in data or "children" not in data["data"]:
        return []
        
    posts = []
    cutoff_time = (datetime.utcnow() - timedelta(days=365)).timestamp()
    
    for child in data["data"]["children"]:
        post_data = child.get("data", {})
        created_utc = post_data.get("created_utc", 0)
        
        if created_utc < cutoff_time:
            continue
            
        posts.append({
            "reddit_id": post_data.get("id", ""),
            "title": post_data.get("title", ""),
            "body": post_data.get("selftext", ""),
            "permalink": post_data.get("permalink", ""),
            "upvotes": post_data.get("score", 0),
            "num_comments": post_data.get("num_comments", 0),
            "created_utc": int(created_utc)
        })
        
    return posts

def fetch_top_comments(permalink: str, limit: int = 30) -> List[Dict[str, Any]]:
    """
    GET https://www.reddit.com{permalink}.json?limit={limit}&sort=top&raw_json=1
    Retorna lista de comentários top-level: reddit_id, body, upvotes, created_utc.
    Ignora comentários com body == '[deleted]' ou '[removed]'.
    """
    base_url = permalink.rstrip("/")
    url = f"https://www.reddit.com{base_url}.json?limit={limit}&sort=top&raw_json=1"
    
    data = get_json(url)
    
    if not data or not isinstance(data, list) or len(data) < 2:
        return []
        
    comments_listing = data[1]
    if "data" not in comments_listing or "children" not in comments_listing["data"]:
        return []
        
    comments = []
    for child in comments_listing["data"]["children"]:
        if child.get("kind") != "t1":
            continue
            
        comment_data = child.get("data", {})
        body = comment_data.get("body", "")
        
        if body in ("[deleted]", "[removed]"):
            continue
            
        comments.append({
            "reddit_id": comment_data.get("id", ""),
            "body": body,
            "upvotes": comment_data.get("score", 0),
            "created_utc": int(comment_data.get("created_utc", 0))
        })
        
    return comments

