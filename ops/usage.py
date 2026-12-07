"""Private usage report: AWS_PROFILE=... python -m ops.usage --days 7.
Visitor = anonymous cookie/browser, not a person. UTC days. Excludes known tests.
"""

import argparse, datetime, json
from ops.common import session

METRICS = [
    "page_views",
    "analyst_requests",
    "analyst_answers",
    "analyst_failures",
    "context_maps",
]


def summarize(items, start):
    """Aggregate anonymous browsers and event counts over UTC dates, excluding every
    row belonging to a marked test actor.
    """
    excluded = {r["pk"][8:] for r in items if r["pk"].startswith("exclude#")}
    rows = [r for r in items if r.get("day", "") >= start]

    def totals(rs):
        return {
            "visitors": len({r["actor"] for r in rs if r.get("page_views")}),
            "analyst_users": len({r["actor"] for r in rs if r.get("analyst_requests")}),
            **{m: sum(int(r.get(m, 0)) for r in rs) for m in METRICS},
        }

    public = [r for r in rows if r["actor"] not in excluded]
    internal = [r for r in rows if r["actor"] in excluded]
    return {
        "from_utc": start,
        "public": totals(public),
        "excluded_testing": totals(internal),
        "daily_public": {
            day: totals([r for r in public if r["day"] == day])
            for day in sorted({r["day"] for r in rows})
        },
    }


def main():
    """Scan the small TTL-bounded analytics table and print a private report; requires
    AWS read permissions.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()
    if not 1 <= args.days <= 90:
        parser.error("--days must be 1–90")
    table = session().resource("dynamodb").Table("PortalLabAnalytics")
    items = []
    kwargs = {}
    while True:
        r = table.scan(**kwargs)
        items.extend(r["Items"])
        if "LastEvaluatedKey" not in r:
            break
        kwargs = {"ExclusiveStartKey": r["LastEvaluatedKey"]}
    start = (
        datetime.datetime.now(datetime.timezone.utc).date()
        - datetime.timedelta(days=args.days - 1)
    ).isoformat()
    print(json.dumps(summarize(items, start), indent=2))


if __name__ == "__main__":
    main()
