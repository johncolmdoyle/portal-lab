"""Build a portable, credential-free research dataset and held-out model coefficients."""

from pathlib import Path
import json, hashlib
import pandas as pd, numpy as np
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression

P = Path(__file__).resolve().parents[1]
D = P.parent / "transfer-explorer-data"
E = D / "entry-date-model"
d = pd.read_json(E / "all_games_rows.json")
features = [
    "before_mpg",
    "before_efg",
    "origin_rating",
    "history_missing",
    "hs_height",
    "log_recruit_rank",
    "recruit_missing",
]
cols = [
    "entry_all_" + f if f in ["before_mpg", "before_efg", "history_missing"] else f
    for f in features
]
models = []
fold_by = {}
for fold, (tr, te) in enumerate(
    StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=1729).split(
        d, d.draft_next_two, d.athlete_id
    )
):
    assert set(d.iloc[tr].athlete_id).isdisjoint(d.iloc[te].athlete_id)
    p = make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        StandardScaler(),
        LogisticRegression(C=1, max_iter=3000),
    )
    p.fit(d.iloc[tr][cols], d.iloc[tr].draft_next_two)
    models.append(
        {
            "fold": fold,
            "impute": p[0].statistics_.tolist(),
            "mean": p[1].mean_.tolist(),
            "scale": p[1].scale_.tolist(),
            "coef": p[2].coef_[0].tolist(),
            "intercept": float(p[2].intercept_[0]),
            "train_n": len(tr),
            "train_events": int(d.iloc[tr].draft_next_two.sum()),
        }
    )
    for i in te:
        fold_by[int(i)] = fold
players = []
fields = [
    "minutes",
    "points",
    "field_goals_made",
    "field_goals_attempted",
    "three_point_field_goals_made",
    "rebounds",
    "assists",
    "steals",
    "blocks",
    "turnovers",
]
manifest = pd.read_parquet(E / "included_games.parquet")
manifest["game_id"] = manifest.game_id.astype(str).str.replace(r"\.0$", "", regex=True)
for year in [2024, 2025]:
    box = pd.read_parquet(D / f"player_box_{year}.parquet").drop_duplicates(
        ["game_id", "athlete_id", "team_id"]
    )
    box["eid"] = box.athlete_id.astype("Int64").astype(str)
    box["gid"] = box.game_id.astype("Int64").astype(str)
    bidx = {(r.eid, r.gid): r for _, r in box.iterrows()}
    mg = {aid: g for aid, g in manifest[manifest.cohort == year].groupby("athlete_id")}
    for i, r in d[d.cohort == year].iterrows():
        gg = []
        for _, a in mg.get(r.athlete_id, manifest.iloc[:0]).iterrows():
            b = bidx[(str(r.espn_id), a.game_id)]
            gg.append(
                {
                    "date": a.game_date,
                    "id": a.game_id,
                    "opponent": b.opponent_team_display_name,
                    "home": b.home_away,
                    "values": [float(b[k]) if pd.notna(b[k]) else 0 for k in fields],
                }
            )
        gg.sort(key=lambda g: (g["date"], g["id"]))
        assert all(g["date"] < r.cutoff_date_exclusive for g in gg)
        clean = lambda v: None if pd.isna(v) else float(v)
        players.append(
            {
                "id": f"{year}-{int(r.athlete_id)}",
                "athlete_id": int(r.athlete_id),
                "name": r["name"],
                "origin": r.origin,
                "cohort": year,
                "entry": r.entry_date,
                "cutoff": r.cutoff_date_exclusive,
                "source": r.source,
                "height": clean(r.hs_height),
                "recruit_rank": (
                    round(np.exp(r.log_recruit_rank))
                    if pd.notna(r.log_recruit_rank)
                    else None
                ),
                "rating": float(r.origin_rating),
                "recruit_missing": int(r.recruit_missing),
                "log_recruit_rank": clean(r.log_recruit_rank),
                "fold": fold_by[int(i)],
                "drafted": bool(r.draft_next_two),
                "excluded_games": int(r.games_excluded_at_or_after),
                "games": gg,
            }
        )
blob = {
    "features": features,
    "game_fields": fields,
    "models": models,
    "players": players,
    "metadata": {
        "version": "entry-profile-oof-v1",
        "created": "2026-12-05",
        "design": "Retrospective, player-grouped 5-fold logistic regression; all positive-minute games. Training includes later draft outcomes. Not a historical forecast.",
        "sources": [
            "https://www.verbalcommits.com/transfers",
            "https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_mens_college_basketball_player_boxscores",
            "https://collegebasketballdata.com/",
        ],
        "players": len(players),
        "unique_athletes": d.athlete_id.nunique(),
        "game_observations": sum(len(p["games"]) for p in players),
        "limitations": [
            "Reported entry dates, not official NCAA timestamps. Same-day games excluded conservatively.",
            "Cohort membership was identified retrospectively.",
            "Historical high-school recruiting data are not certified archived snapshots.",
            "Model trained with later outcomes; scores are not calibrated draft probabilities.",
            "2021–2023 excluded because source event dates are inconsistent.",
        ],
    },
}
text = json.dumps(blob, separators=(",", ":"), allow_nan=False)
(P / "data/explorer.json").write_text(text)
(P / "data/sha256.txt").write_text(hashlib.sha256(text.encode()).hexdigest() + "\n")
print(
    len(players),
    "players",
    blob["metadata"]["game_observations"],
    "games",
    len(text),
    "bytes",
)
