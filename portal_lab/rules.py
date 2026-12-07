"""Reviewed analytical meanings shared by Context publishing and provenance.

These describe methodology; numerical enforcement remains in engine.py.
"""

RULES = {
    "strict_cutoff": "Include a game only when game_date < min(selected_date, reported portal-entry cutoff). Exclude the entire cutoff day. Never include future games.",
    "reported_dates": "Portal entry dates are public Verbal Commits reports, not official NCAA timestamps. Source URL is retained. Conflicts and ambiguous identity matches were excluded.",
    "retrospective_model": "Rankings use a fixed, retrospectively trained logistic model. The selected athlete and their other transfer appearances are excluded from its training fold. Rank is an ordinal within the transfer cohort, not a draft probability or a causal effect.",
    "score_change": "Ranking-change contributions are coefficient-weighted standardized input changes, in log-odds units. Their sum explains score change; rank also changes when peers change.",
    "similarity": "Same-cohort peers: >=5 games, >=3 shared inputs. Distance uses shared MPG, eFG%, prior-year team strength, HS height and log recruiting rank. Only shared dimensions contribute. Outcomes excluded.",
    "missing_inputs": "Model inputs missing at the cutoff use training-fold medians plus missing-data indicators. Similarity uses only jointly observed dimensions. Height and recruiting rank are high-school records, not current measurements.",
    "join_identity": "Join transfers, game logs and entry metrics on player_id, a player-cohort ID. athlete_id identifies repeated athletes across cohorts. Name search is application logic, not a graph-proven identity match.",
}
RULE_GROUP = "portal_lab_analysis_rules"


def rule_id(name):
    """Stable AWS concept identity; never derived from a search rank or request ID."""
    return "concept:portal_lab_rule_" + name


RULE_TABLES = {
    "strict_cutoff": ("game_logs", "entry_metrics"),
    "reported_dates": ("transfers",),
    "retrospective_model": ("entry_metrics",),
    "score_change": ("entry_metrics",),
    "similarity": ("transfers", "entry_metrics"),
    "missing_inputs": ("transfers", "entry_metrics"),
    "join_identity": ("transfers", "game_logs", "entry_metrics"),
}
