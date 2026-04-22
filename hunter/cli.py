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
    pass

@app.command()
def report(search_id: int, min: float = 0.55, limit: int = 20, sub: str = None):
    pass

@app.command()
def export(search_id: int, top: int = 20, out: str = "data/"):
    pass

@app.command()
def topics():
    pass

if __name__ == "__main__":
    app()

