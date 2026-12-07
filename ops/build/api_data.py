"""Generate API lookup files from the checked-in data, without AWS or build ZIPs."""

import json, sys
from pathlib import Path

P = Path(__file__).resolve().parents[2]
from portal_lab.engine import catalog, PLAYERS


def build():
    """Generate browser catalog and separately revealed retrospective outcomes under
    ignored dist/api.
    """
    (P / "dist/api").mkdir(parents=True, exist_ok=True)
    (P / "dist/api/catalog.json").write_text(json.dumps(catalog()))
    (P / "dist/api/outcomes.json").write_text(
        json.dumps(
            {
                p["id"]: {
                    "drafted": p["drafted"],
                    "window": [p["cohort"], p["cohort"] + 1],
                    "note": "Later outcome, explicitly revealed for retrospective research. Never a model input.",
                }
                for p in PLAYERS.values()
            }
        )
    )


if __name__ == "__main__":
    build()
