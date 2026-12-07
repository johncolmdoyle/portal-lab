"""Configure an already-created fork's production environment and variables."""

import json, subprocess, sys
from pathlib import Path
from ops.common import CONFIG

repo = CONFIG["repository"]
role = f"arn:aws:iam::{CONFIG['account_id']}:role/PortalLabGitHubDeploy"


def api(path, data):
    return json.loads(
        subprocess.check_output(
            ["gh", "api", "--method", "PUT", path, "--input", "-"],
            input=json.dumps(data).encode(),
        )
    )


api(
    f"repos/{repo}/environments/production",
    {
        "deployment_branch_policy": {
            "protected_branches": False,
            "custom_branch_policies": True,
        }
    },
)
policies = json.loads(
    subprocess.check_output(
        [
            "gh",
            "api",
            f"repos/{repo}/environments/production/deployment-branch-policies",
        ]
    )
)
if not any(p["name"] == "main" for p in policies["branch_policies"]):
    subprocess.run(
        [
            "gh",
            "api",
            "--method",
            "POST",
            f"repos/{repo}/environments/production/deployment-branch-policies",
            "--input",
            "-",
        ],
        input=json.dumps({"name": "main", "type": "branch"}).encode(),
        check=True,
    )
for key, value in [
    ("AWS_DEPLOY_ROLE_ARN", role),
    ("PORTAL_CONFIG_JSON", json.dumps(CONFIG)),
]:
    subprocess.run(
        ["gh", "variable", "set", key, "--repo", repo, "--body", value], check=True
    )
print("Production deployment environment and variables configured for " + repo)
