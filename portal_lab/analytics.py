"""Small anonymous daily counters; never store prompts, IPs or player names."""

import datetime, json, os, re
import boto3
from botocore.config import Config

_db = None
METRICS = {
    "page_views",
    "analyst_requests",
    "analyst_answers",
    "analyst_failures",
    "context_maps",
}


def record(actor, metric, event):
    """Count a known event against an anonymous browser/day. Persist test exclusions
    independently of expiring counters so reports can exclude earlier activity too.
    Never fail an application request because analytics is unavailable.
    """
    if not os.getenv("ANALYTICS_TABLE") or metric not in METRICS:
        return
    try:
        global _db
        if _db is None:
            _db = boto3.resource(
                "dynamodb",
                config=Config(
                    connect_timeout=2, read_timeout=2, retries={"max_attempts": 1}
                ),
            )
        table = _db.Table(os.environ["ANALYTICS_TABLE"])
        headers = {k.lower(): v for k, v in event.get("headers", {}).items()}
        internal = headers.get("x-portal-test") == "1"
        # Exclusions deliberately have no TTL: older daily rows must stay excluded.
        if internal:
            table.put_item(
                Item={
                    "pk": "exclude#" + actor,
                    "reason": "test browser or automated check",
                }
            )
        # This filters common bots, not a guarantee that every counted browser is human.
        ua = headers.get("user-agent", "")
        if re.search(r"bot|crawler|spider|headless", ua, re.I):
            return
        now = datetime.datetime.now(datetime.timezone.utc)
        day = now.date().isoformat()
        table.update_item(
            Key={"pk": day + "#" + actor},
            UpdateExpression="SET #day=:day, actor=:actor, expires=:ttl ADD #metric :one",
            ExpressionAttributeNames={"#day": "day", "#metric": metric},
            ExpressionAttributeValues={
                ":day": day,
                ":actor": actor,
                ":ttl": int((now + datetime.timedelta(days=90)).timestamp()),
                ":one": 1,
            },
        )
    except Exception as e:
        print(json.dumps({"analytics_error": type(e).__name__}))
