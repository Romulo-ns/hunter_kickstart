import typer
from rich.console import Console
import os

from hunter.db import init_db as db_init, DB_PATH

app = typer.Typer(help="HUNTER — Reddit Pain-Point Hunter")
console = Console()

@app.command()
def init():
    """
    Initialize the hunter.db SQLite database.
    """
    db_init()
    console.print(f"[green]Database initialized successfully at {os.path.abspath(DB_PATH)}[/green]")

@app.command()
def search(topic: str, max_posts_per_query: int = 50):
    from hunter.pipeline import load_topic_map, run_search_pipeline
    from rich.table import Table
    from hunter.db import get_connection
    import sys
    
    ALIAS_MAP = {
        "igreja": "church",
        "escola em casa": "homeschool",
        "freelancer": "freelancer",
        "pequeno negocio": "smallbusiness",
        "dev indie": "indiedev"
    }
    
    topic = topic.lower()
    if topic in ALIAS_MAP:
        topic = ALIAS_MAP[topic]
        
    topic_map = load_topic_map()
    if topic not in topic_map:
        console.print(f"[red]Topic '{topic}' not found.[/red]")
        console.print("Available topics: " + ", ".join(topic_map.keys()))
        sys.exit(1)
        
    search_id = run_search_pipeline(topic, topic_map[topic], max_posts_per_query)
    
    with get_connection() as conn:
        cursor = conn.execute("SELECT COUNT(*) as cnt FROM posts WHERE search_id = ?", (search_id,))
        total_posts = cursor.fetchone()["cnt"]
        
        cursor = conn.execute("""
            SELECT title, opportunity_score 
            FROM posts 
            WHERE search_id = ? 
            ORDER BY opportunity_score DESC 
            LIMIT 5
        """, (search_id,))
        top_posts = cursor.fetchall()
        
    console.print(f"\n[green]Search #{search_id} completed![/green]")
    table = Table(title=f"Results summary (Total Posts: {total_posts})")
    table.add_column("Opportunity", justify="right", style="cyan")
    table.add_column("Title", style="magenta")
    
    for row in top_posts:
        table.add_row(f"{row['opportunity_score']:.2f}", row["title"][:60])
        
    console.print(table)

@app.command()
def report(search_id: int, min: float = 0.55, limit: int = 20, sub: str = None):
    from rich.table import Table
    from hunter.db import get_connection
    import sys

    with get_connection() as conn:
        query = """
            SELECT subreddit, opportunity_score, pain, solvability, dominant_pain_word, title, permalink
            FROM posts 
            WHERE search_id = ? AND opportunity_score >= ?
        """
        args = [search_id, min]
        if sub:
            query += " AND subreddit = ?"
            args.append(sub)
            
        query += " ORDER BY opportunity_score DESC LIMIT ?"
        args.append(limit)
        
        cursor = conn.execute(query, args)
        rows = cursor.fetchall()

    if not rows:
        console.print(f"[yellow]No opportunities found for search #{search_id} matching criteria.[/yellow]")
        sys.exit(0)

    table = Table(title=f"Top Opportunities (Search #{search_id})")
    table.add_column("Rank", justify="right", style="dim")
    table.add_column("Sub", style="cyan")
    table.add_column("Score", justify="right", style="green")
    table.add_column("Pain", justify="right")
    table.add_column("Solv", justify="right")
    table.add_column("Dominant Word", style="yellow")
    table.add_column("Title", style="magenta")
    table.add_column("Link", style="blue")

    for idx, row in enumerate(rows, 1):
        title = row["title"]
        if len(title) > 60:
            title = title[:57] + "..."
            
        dom_word = row["dominant_pain_word"] or "-"
        
        table.add_row(
            str(idx),
            row["subreddit"],
            f"{row['opportunity_score']:.2f}",
            f"{row['pain']:.2f}",
            f"{row['solvability']:.2f}",
            dom_word,
            title,
            f"https://reddit.com{row['permalink']}"
        )

    console.print(table)

@app.command()
def export(search_id: int, top: int = 20, out: str = "data/"):
    import json
    import os
    from datetime import datetime
    from hunter.db import get_connection
    import sys

    with get_connection() as conn:
        cursor = conn.execute("SELECT topic FROM searches WHERE id = ?", (search_id,))
        search_row = cursor.fetchone()
        if not search_row:
            console.print(f"[red]Search #{search_id} not found.[/red]")
            sys.exit(1)
            
        topic = search_row["topic"]
        
        cursor = conn.execute("""
            SELECT id, subreddit, title, body, permalink, opportunity_score, pain, solvability, engagement, recency, dominant_pain_word
            FROM posts
            WHERE search_id = ?
            ORDER BY opportunity_score DESC
            LIMIT ?
        """, (search_id, top))
        posts = cursor.fetchall()
        
        opportunities = []
        for rank, post in enumerate(posts, 1):
            post_id = post["id"]
            
            c_cursor = conn.execute("""
                SELECT body, upvotes, pain
                FROM comments
                WHERE post_id = ?
                ORDER BY upvotes DESC
            """, (post_id,))
            comments = c_cursor.fetchall()
            
            opportunities.append({
                "rank": rank,
                "subreddit": post["subreddit"],
                "title": post["title"],
                "body": post["body"],
                "permalink": f"https://reddit.com{post['permalink']}",
                "scores": {
                    "opportunity": round(post["opportunity_score"], 2),
                    "pain": round(post["pain"], 2),
                    "solvability": round(post["solvability"], 2),
                    "engagement": round(post["engagement"], 2),
                    "recency": round(post["recency"], 2)
                },
                "dominant_pain_word": post["dominant_pain_word"],
                "top_comments": [
                    {"body": c["body"], "upvotes": c["upvotes"], "pain": round(c["pain"], 2)}
                    for c in comments
                ]
            })

    output_data = {
        "topic": topic,
        "search_id": search_id,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "opportunities": opportunities
    }
    
    os.makedirs(out, exist_ok=True)
    date_str = datetime.utcnow().strftime("%Y%m%d")
    filename = f"export_{topic}_{date_str}.json"
    filepath = os.path.join(out, filename)
    
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(output_data, f, indent=2, ensure_ascii=False)
        
    console.print(f"[green]Exported to {filepath}[/green]")

@app.command()
def topics():
    from hunter.pipeline import load_topic_map
    topic_map = load_topic_map()
    console.print("Available topics:")
    for t in topic_map:
        console.print(f"- [cyan]{t}[/cyan]")

if __name__ == "__main__":
    app()

