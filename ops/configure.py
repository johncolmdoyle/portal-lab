"""Create an ignored deployment config for your account and Route53 domain."""

import argparse, json, re
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--account", required=True)
p.add_argument(
    "--domain",
    default="pre-transfer.example.com",
    help="Deployment hostname (default: pre-transfer.example.com); use a domain you control",
)
p.add_argument("--zone-id", required=True)
p.add_argument("--repository", required=True)
a = p.parse_args()
if not re.fullmatch(r"\d{12}", a.account):
    p.error("account must be a 12-digit AWS account ID")
if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", a.domain):
    p.error("provide a DNS hostname without https://")
if not re.fullmatch(r"[^/\s]+/[^/\s]+", a.repository):
    p.error("repository must be OWNER/REPO")
config = {
    "account_id": a.account,
    "region": "us-east-1",
    "domain": a.domain,
    "hosted_zone_id": a.zone_id.removeprefix("/hostedzone/"),
    "bucket": f"portal-lab-{a.account}-us-east-1",
    "model_id": "us.amazon.nova-2-lite-v1:0",
    "model_arns": [
        f"arn:aws:bedrock:{r}::foundation-model/amazon.nova-2-lite-v1:0"
        for r in ["us-east-1", "us-east-2", "us-west-2"]
    ]
    + [
        f"arn:aws:bedrock:us-east-1:{a.account}:inference-profile/us.amazon.nova-2-lite-v1:0"
    ],
    "state_key": "deployment/production/state.json",
    "repository": a.repository,
}
pth = Path(__file__).resolve().parents[1] / "environments/production.json"
pth.parent.mkdir(exist_ok=True)
pth.write_text(json.dumps(config, indent=2) + "\n")
print(
    "Wrote environments/production.json (gitignored). Use AWS_PROFILE locally or AWS credential-chain authentication."
)
