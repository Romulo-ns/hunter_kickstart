# HUNTER — Reddit Pain-Point Hunter

## What it does
Hunter is a local CLI tool designed to scrape Reddit for real user "pain points" regarding a specific topic. It calculates an opportunity score for each post based on pain expressions, solvability, engagement, and recency. It exports the top opportunities to JSON to be used for microSaaS generation.

## Install
Requires Python 3.11+.
```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Quick start
1. Initialize the local database:
```bash
hunter init
```
2. Search for a topic (e.g., church):
```bash
hunter search church --max-posts-per-query 20
```
3. Generate a report and export to JSON:
```bash
hunter report 1 --min 0.55
hunter export 1 --top 15
```

## How scoring works
The `opportunity_score` is a weighted sum between 0.0 and 1.0:
- **Pain (40%)**: Based on occurrence of explicit pain words (e.g. "hate", "spreadsheet", "manual").
- **Solvability (25%)**: Based on presence of software-related anchor words (e.g. "export", "dashboard", "track").
- **Engagement (20%)**: Logarithmic score based on upvotes and comments.
- **Recency (15%)**: Linear decay over 365 days.

## Politeness (You won't get banned)
Hunter is extremely polite and will not trigger Reddit's ban mechanisms:
- Uses a custom `User-Agent`.
- Applies random jittered delays (2.5s - 5.0s) between queries.
- Applies long delays (8s - 15s) when switching subreddits.
- Strictly adheres to max 30 requests per minute with a Token Bucket strategy.
- Implements exponential backoff on 429 and 503 HTTP status codes.
- Features a Circuit Breaker that aborts execution for 1 hour after consecutive 429s.

## Adding new topics
Simply edit `data/topic_map.json` and add a new dictionary entry with a list of `queries` and `subs` (subreddits). You can then immediately run `hunter search <your-topic>`.

