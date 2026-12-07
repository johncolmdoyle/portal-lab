"""Shared explicit target; uses AWS_PROFILE locally or the CI credential chain."""

import json, os
from pathlib import Path
import boto3

P = Path(__file__).resolve().parents[1]
CONFIG = (
    json.loads(os.environ["PORTAL_CONFIG_JSON"])
    if os.getenv("PORTAL_CONFIG_JSON")
    else json.loads(
        Path(
            os.environ.get("PORTAL_CONFIG", P / "environments/production.json")
        ).read_text()
    )
)
if CONFIG["region"] != "us-east-1":
    raise ValueError(
        "This stack currently supports us-east-1 only (Context, ACM and WAF)."
    )


def session():
    """Create a credential-chain session and verify the account before operational AWS
    calls.
    """
    s = boto3.Session(region_name=CONFIG["region"])
    actual = s.client("sts").get_caller_identity()["Account"]
    if actual != CONFIG["account_id"]:
        raise RuntimeError("AWS account does not match the deployment config")
    return s
