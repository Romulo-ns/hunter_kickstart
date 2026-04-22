from hunter.scoring import pain_score, solvability_score, engagement_score, recency_score, opportunity_score

def test_pain_score():
    words = ["hate", "spreadsheet", "manual"]
    
    # Empty
    assert pain_score("", words) == (0.0, None)
    
    # 5+ hits -> 1.0
    text_5 = "I hate this manual spreadsheet spreadsheet spreadsheet"
    score, word = pain_score(text_5, words)
    assert score == 1.0
    assert word == "spreadsheet"
    
    # 2 hits different -> returns most frequent? Wait, if tie, returns one of them
    text_tie = "I hate this spreadsheet"
    score, word = pain_score(text_tie, words)
    assert score == 0.4
    assert word in ["hate", "spreadsheet"]
    
    # 2 hits different frequency
    text_freq = "hate hate spreadsheet"
    score, word = pain_score(text_freq, words)
    assert score == 0.6
    assert word == "hate"

def test_solvability_score():
    words = ["track", "export", "template"]
    
    assert solvability_score("", words) == 0.0
    assert solvability_score("I need to track this", words) == 0.5
    assert solvability_score("track and export template", words) == 1.0

def test_engagement_score():
    assert engagement_score(0, 0) == 0.0
    assert engagement_score(500, 500) == 1.0

def test_recency_score():
    now = 1000000000
    assert recency_score(now, now) == 1.0
    assert recency_score(now - 365 * 86400, now) == 0.0

def test_opportunity_score():
    assert opportunity_score(1.0, 1.0, 1.0, 1.0) == 1.0
    assert opportunity_score(0.0, 0.0, 0.0, 0.0) == 0.0
    assert opportunity_score(0.5, 0.5, 0.5, 0.5) == 0.5

