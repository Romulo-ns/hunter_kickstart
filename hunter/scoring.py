import math
import re
from typing import List, Tuple, Optional

def pain_score(text: str, pain_words: List[str]) -> Tuple[float, Optional[str]]:
    if not text:
        return 0.0, None
        
    counts = {}
    total_hits = 0
    text_lower = text.lower()
    
    for word in pain_words:
        # word boundaries, dealing with spaces inside words
        pattern = r'\b' + re.escape(word.lower()) + r'\b'
        matches = len(re.findall(pattern, text_lower))
        if matches > 0:
            counts[word] = matches
            total_hits += matches
            
    if total_hits == 0:
        return 0.0, None
        
    score = min(1.0, total_hits / 5.0)
    most_frequent = max(counts.items(), key=lambda x: x[1])[0]
    return score, most_frequent

def solvability_score(text: str, solv_words: List[str]) -> float:
    if not text:
        return 0.0
        
    unique_hits = 0
    text_lower = text.lower()
    
    for word in solv_words:
        pattern = r'\b' + re.escape(word.lower()) + r'\b'
        if re.search(pattern, text_lower):
            unique_hits += 1
            
    if unique_hits == 0:
        return 0.0
    elif unique_hits == 1:
        return 0.5
    else:
        return 1.0

def engagement_score(upvotes: int, num_comments: int) -> float:
    raw = math.log10(1 + upvotes + num_comments)
    return min(1.0, raw / math.log10(1000))

def recency_score(created_utc: int, now_utc: int) -> float:
    age_days = (now_utc - created_utc) / 86400.0
    return max(0.0, 1.0 - age_days / 365.0)

def opportunity_score(pain: float, solv: float, eng: float, rec: float) -> float:
    return 0.40 * pain + 0.25 * solv + 0.20 * eng + 0.15 * rec

