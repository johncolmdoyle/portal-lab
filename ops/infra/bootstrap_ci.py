"""One-time OIDC trust and narrowly scoped application release permissions."""

import json, subprocess
from ops.common import CONFIG, P, session

s = session()
iam = s.client("iam")
account = CONFIG["account_id"]
state = json.loads((P / ".aws-state.json").read_text())
dep = json.loads((P / ".deployment.json").read_text())
provider = f"arn:aws:iam::{account}:oidc-provider/token.actions.githubusercontent.com"
try:
    iam.get_open_id_connect_provider(OpenIDConnectProviderArn=provider)
except iam.exceptions.NoSuchEntityException:
    provider = iam.create_open_id_connect_provider(
        Url="https://token.actions.githubusercontent.com",
        ClientIDList=["sts.amazonaws.com"],
        Tags=[{"Key": "Project", "Value": "PortalLab"}],
    )["OpenIDConnectProviderArn"]
claims = json.loads(
    subprocess.check_output(
        [
            "gh",
            "api",
            "repos/" + CONFIG["repository"] + "/actions/oidc/customization/sub",
        ]
    )
)
if not claims.get("use_default", True):
    raise RuntimeError(
        "Custom GitHub OIDC subject template requires an explicit reviewed trust mapping"
    )
subject_prefix = claims.get("sub_claim_prefix", "repo:" + CONFIG["repository"])
trust = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {"Federated": provider},
            "Action": "sts:AssumeRoleWithWebIdentity",
            "Condition": {
                "StringEquals": {
                    "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
                    "token.actions.githubusercontent.com:sub": subject_prefix
                    + ":environment:production",
                }
            },
        }
    ],
}
name = "PortalLabGitHubDeploy"
try:
    iam.get_role(RoleName=name)
    iam.update_assume_role_policy(RoleName=name, PolicyDocument=json.dumps(trust))
except iam.exceptions.NoSuchEntityException:
    iam.create_role(
        RoleName=name,
        AssumeRolePolicyDocument=json.dumps(trust),
        MaxSessionDuration=3600,
        Tags=[{"Key": "Project", "Value": "PortalLab"}],
    )
bucket = CONFIG["bucket"]
policy = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"],
            "Resource": [
                f"arn:aws:s3:::{bucket}/{prefix}*"
                for prefix in ["portal-lab/", "code/", "web/", "deployment/production/"]
            ],
        },
        {
            "Effect": "Allow",
            "Action": [
                "bedrock-agentcore:GetAgentRuntime",
                "bedrock-agentcore:UpdateAgentRuntime",
            ],
            "Resource": dep["agentRuntimeArn"],
        },
        {
            "Effect": "Allow",
            "Action": "iam:PassRole",
            "Resource": state["runtimeRoleArn"],
            "Condition": {
                "StringEquals": {
                    "iam:PassedToService": "bedrock-agentcore.amazonaws.com"
                }
            },
        },
        {
            "Effect": "Allow",
            "Action": [
                "lambda:UpdateFunctionCode",
                "lambda:GetFunction",
                "lambda:GetFunctionConfiguration",
                "lambda:UpdateFunctionConfiguration",
            ],
            "Resource": [
                f"arn:aws:lambda:us-east-1:{account}:function:{n}"
                for n in ["PortalLabWebApi", "PortalLabAnalysisTools"]
            ],
        },
        {
            "Effect": "Allow",
            "Action": "cloudfront:CreateInvalidation",
            "Resource": state["distributionArn"],
        },
    ],
}
iam.put_role_policy(
    RoleName=name, PolicyName="PortalLabRelease", PolicyDocument=json.dumps(policy)
)
print(f"arn:aws:iam::{account}:role/{name}")
