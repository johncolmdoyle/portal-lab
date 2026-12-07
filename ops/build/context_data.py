"""Shared public table definitions for Context ingestion and offline exports.

Importing this module performs no AWS calls. Outcomes and visitor data are excluded.
"""

from portal_lab.engine import PLAYERS, stats

RULES = {
    "strict_cutoff": "Include a game only when game_date < min(selected_date, reported portal-entry cutoff). Exclude the entire cutoff day. Never include future games.",
    "reported_dates": "Portal entry dates are public Verbal Commits reports, not official NCAA timestamps. Source URL is retained. Conflicts and ambiguous identity matches were excluded.",
    "retrospective_model": "Rankings use a fixed, retrospectively trained logistic model. The selected athlete and their other transfer appearances are excluded from its training fold. Rank is an ordinal within the transfer cohort, not a draft probability or a causal effect.",
    "score_change": "Ranking-change contributions are coefficient-weighted standardized input changes, in log-odds units. Their sum explains score change; rank also changes when peers change.",
    "similarity": "Same-cohort peers: >=5 games, >=3 shared inputs. Distance uses shared MPG, eFG%, prior-year team strength, HS height and log recruiting rank. Only shared dimensions contribute. Outcomes excluded.",
    "missing_inputs": "Model inputs missing at the cutoff use training-fold medians plus missing-data indicators. Similarity uses only jointly observed dimensions. Height and recruiting rank are high-school records, not current measurements.",
    "join_identity": "Join transfers, game logs and entry metrics on player_id, a player-cohort ID. athlete_id identifies repeated athletes across cohorts. Name search is application logic, not a graph-proven identity match.",
}
METRICS = {
    "games": "Count of positive-minute game records strictly before the cutoff.",
    "minutes": "Sum of minutes in included games, measured in minutes.",
    "mpg": "Minutes per game = total included minutes / included games.",
    "efg": "Effective field-goal percentage = 100 * (field goals made + 0.5 * three-pointers made) / field goals attempted.",
    "ppg": "Points per game = included points / included games.",
    "rebounds_per40": "Rebounds per 40 minutes = 40 * included rebounds / included minutes. NEVER rebounds per game (RPG).",
    "assists_per40": "Assists per 40 minutes = 40 * included assists / included minutes. NEVER assists per game (APG).",
    "blocks_per40": "Blocks per 40 minutes = 40 * included blocks / included minutes. NEVER blocks per game.",
}
tables = {}
transfers = [
    {
        k: p[k]
        for k in [
            "id",
            "athlete_id",
            "name",
            "origin",
            "cohort",
            "entry",
            "cutoff",
            "source",
            "height",
            "recruit_rank",
            "rating",
        ]
    }
    for p in PLAYERS.values()
]
for p in transfers:
    p["player_id"] = p.pop("id")
tables["transfers"] = (
    "One record per player-cohort transfer. Public Verbal Commits entry-date records matched to ESPN/sportsdataverse games. JOIN on player_id. No later draft outcomes.",
    transfers,
    {
        "player_id": RULES["join_identity"],
        "entry": RULES["reported_dates"],
        "cutoff": RULES["strict_cutoff"],
        "source": "Verbal Commits player source URL.",
        "height": "High-school height in inches; missing values remain null.",
        "recruit_rank": "High-school recruiting rank; missing values remain null.",
        "rating": "Prior-year team rating from CollegeBasketballData; fixed across cutoff dates.",
    },
)
games = []
for p in PLAYERS.values():
    for g in p["games"]:
        games.append(
            {
                "player_id": p["id"],
                "game_id": g["id"],
                "game_date": g["date"],
                "opponent": g["opponent"],
                **dict(
                    zip(
                        [
                            "minutes",
                            "points",
                            "field_goals_made",
                            "field_goals_attempted",
                            "three_pointers_made",
                            "rebounds",
                            "assists",
                            "steals",
                            "blocks",
                            "turnovers",
                        ],
                        g["values"],
                    )
                ),
            }
        )
tables["game_logs"] = (
    "ESPN / sportsdataverse matched player-game box scores. Grain: player_id + game_id. Game records on or after entry excluded from bundle; selected-date queries must additionally apply strict_cutoff.",
    games,
    {
        "player_id": RULES["join_identity"],
        "game_date": RULES["strict_cutoff"],
        "minutes": "Minutes played in this game. Aggregate to minutes or MPG using metric definitions.",
        "assists": "Count of assists in this game. Aggregate per 40 minutes using assists_per40; do not relabel it APG.",
    },
)
metrics = []
for p in PLAYERS.values():
    row = stats(p, p["cutoff"])
    row.pop("units")
    metrics.append({"player_id": p["id"], **row})
tables["entry_metrics"] = (
    "Precomputed statistics at reported portal entry, derived from game_logs. These are entry-date totals only; earlier user-selected dates require recalculation by the analysis tools.",
    metrics,
    {**METRICS, "cutoff": RULES["strict_cutoff"], "player_id": RULES["join_identity"]},
)
tables["analysis_rules"] = (
    "Reviewed Portal Lab analysis rules. Each column description is the rule text; each value contains the same reviewed rule. These govern interpretation of the research data.",
    [RULES],
    RULES,
)
tables["metric_definitions"] = (
    "Reviewed metric definitions and units. Each column describes one derived statistic, with the same definition stored as its value. Apply to game_logs and entry_metrics.",
    [METRICS],
    METRICS,
)
