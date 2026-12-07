from ops.common import session, CONFIG

"""Provision scoped AgentCore Memory, Gateway and telemetry for Portal Lab."""
import boto3, json, time, zipfile
from botocore.config import Config
from pathlib import Path

P = Path(__file__).resolve().parents[2]
sp = P / ".aws-state.json"
d = json.loads(sp.read_text())
dep = json.loads((P / ".deployment.json").read_text())
s = session()
account = CONFIG["account_id"]
assert s.client("sts").get_caller_identity()["Account"] == account
save = lambda: sp.write_text(json.dumps(d, indent=2))
iam = s.client("iam")
ctl = s.client("bedrock-agentcore-control")
logs = s.client(
    "logs",
    config=Config(
        use_fips_endpoint=True,
        connect_timeout=5,
        read_timeout=20,
        retries={"max_attempts": 2},
    ),
)
lam = s.client("lambda")
s3 = s.client("s3")


def role(name, service, statements, condition=None):
    trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": service},
                "Action": "sts:AssumeRole",
                **({"Condition": condition} if condition else {}),
            }
        ],
    }
    try:
        r = iam.get_role(RoleName=name)["Role"]
    except iam.exceptions.NoSuchEntityException:
        r = iam.create_role(
            RoleName=name,
            AssumeRolePolicyDocument=json.dumps(trust),
            Tags=[{"Key": "Project", "Value": "PortalLab"}],
        )["Role"]
        time.sleep(8)
    iam.put_role_policy(
        RoleName=name,
        PolicyName="PortalLabServices",
        PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}),
    )
    return r["Arn"]


if "memoryId" not in d:
    r = ctl.create_memory(
        name="PortalLabConversations",
        description="Browser-scoped Portal Lab research conversations",
        eventExpiryDuration=30,
        clientToken="portal-lab-memory-v1",
        tags={"Project": "PortalLab"},
    )["memory"]
    d.update(memoryId=r["id"], memoryArn=r["arn"])
    save()
    print("Memory created", d["memoryId"], flush=True)
name = "PortalLabAnalysisTools"
arn = f"arn:aws:lambda:us-east-1:{account}:function:{name}"
rolearn = role(
    name,
    "lambda.amazonaws.com",
    [
        {
            "Effect": "Allow",
            "Action": [
                "logs:CreateLogGroup",
                "logs:CreateLogStream",
                "logs:PutLogEvents",
            ],
            "Resource": f"arn:aws:logs:us-east-1:{account}:log-group:/aws/lambda/{name}:*",
        }
    ],
)
from ops.build.artifacts import build_tools

build_tools()
s3.upload_file(
    str(P / "dist/analysis-tools.zip"), d["bucket"], "code/analysis-tools.zip"
)
try:
    lam.get_function(FunctionName=name)
    lam.update_function_code(
        FunctionName=name, S3Bucket=d["bucket"], S3Key="code/analysis-tools.zip"
    )
    lam.get_waiter("function_updated_v2").wait(FunctionName=name)
except lam.exceptions.ResourceNotFoundException:
    lam.create_function(
        FunctionName=name,
        Runtime="python3.13",
        Role=rolearn,
        Handler="tools_handler.handler",
        Code={"S3Bucket": d["bucket"], "S3Key": "code/analysis-tools.zip"},
        Timeout=30,
        MemorySize=1024,
        Architectures=["arm64"],
        Tags={"Project": "PortalLab"},
    )
    lam.get_waiter("function_active_v2").wait(FunctionName=name)
grole = role(
    "PortalLabGateway",
    "bedrock-agentcore.amazonaws.com",
    [{"Effect": "Allow", "Action": "lambda:InvokeFunction", "Resource": arn}],
    {
        "StringEquals": {"aws:SourceAccount": account},
        "ArnLike": {
            "aws:SourceArn": f"arn:aws:bedrock-agentcore:us-east-1:{account}:gateway/*"
        },
    },
)
if "gatewayId" not in d:
    r = ctl.create_gateway(
        name="portal-lab-tools",
        roleArn=grole,
        protocolType="MCP",
        authorizerType="AWS_IAM",
        clientToken="portal-lab-gateway-v1-0000000000000000",
        tags={"Project": "PortalLab"},
    )
    d.update(
        gatewayId=r["gatewayId"], gatewayArn=r["gatewayArn"], gatewayUrl=r["gatewayUrl"]
    )
    save()
    print("Gateway created", d["gatewayId"], flush=True)
for _ in range(12):
    r = ctl.get_gateway(gatewayIdentifier=d["gatewayId"])
    if r["status"] == "READY":
        break
    time.sleep(5)
props = {
    "player_id": {"type": "string", "description": "Exact player-cohort ID"},
    "date": {"type": "string", "description": "Exclusive statistics cutoff YYYY-MM-DD"},
    "baseline": {"type": "string", "description": "Comparison cutoff YYYY-MM-DD"},
}
schemas = []
for n, desc in [
    ("snapshot", "Player statistics and cohort ranking before cutoff"),
    ("similar", "Nearest comparable players before cutoff"),
    ("explain", "Exact contributions to ranking changes"),
    ("overview", "Full explorer statistics, comparisons, explanation and timeline"),
]:
    schemas.append(
        {
            "name": n,
            "description": desc,
            "inputSchema": {
                "type": "object",
                "properties": props,
                "required": ["player_id", "date"]
                + (["baseline"] if n in ["overview", "explain"] else []),
            },
        }
    )
schemas.append(
    {
        "name": "search_players",
        "description": "Find player IDs and cohorts by name",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "cohort": {"type": "integer"}},
            "required": ["query"],
        },
    }
)
if "gatewayTargetId" not in d:
    r = ctl.create_gateway_target(
        gatewayIdentifier=d["gatewayId"],
        name="analysis",
        targetConfiguration={
            "mcp": {
                "lambda": {"lambdaArn": arn, "toolSchema": {"inlinePayload": schemas}}
            }
        },
        credentialProviderConfigurations=[
            {"credentialProviderType": "GATEWAY_IAM_ROLE"}
        ],
        clientToken="portal-lab-target-v1-00000000000000000",
    )
    d["gatewayTargetId"] = r["targetId"]
    save()
# Only this runtime receives Memory and Gateway data-plane permissions.
iam.put_role_policy(
    RoleName="PortalLabAgentCoreRuntime",
    PolicyName="PortalLabManagedServices",
    PolicyDocument=json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "bedrock-agentcore:CreateEvent",
                        "bedrock-agentcore:ListEvents",
                        "bedrock-agentcore:ListSessions",
                    ],
                    "Resource": d["memoryArn"],
                },
                {
                    "Effect": "Allow",
                    "Action": "bedrock-agentcore:InvokeGateway",
                    "Resource": d["gatewayArn"],
                },
                {
                    "Effect": "Allow",
                    "Action": [
                        "xray:PutTraceSegments",
                        "xray:PutTelemetryRecords",
                        "xray:GetSamplingRules",
                        "xray:GetSamplingTargets",
                    ],
                    "Resource": "*",
                },
            ],
        }
    ),
)
# Transaction Search is an account-level prerequisite; preserve existing indexing if already enabled.
x = s.client("xray")
previous = x.get_trace_segment_destination()
d.setdefault("priorTraceDestination", previous["Destination"])
save()
policy = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "PortalLabTransactionSearch",
            "Effect": "Allow",
            "Principal": {"Service": "xray.amazonaws.com"},
            "Action": "logs:PutLogEvents",
            "Resource": [
                f"arn:aws:logs:us-east-1:{account}:log-group:aws/spans:*",
                f"arn:aws:logs:us-east-1:{account}:log-group:/aws/application-signals/data:*",
                f'arn:aws:logs:us-east-1:{account}:log-group:/aws/bedrock-agentcore/runtimes/{dep["agentRuntimeId"]}-*:*',
            ],
            "Condition": {
                "StringEquals": {"aws:SourceAccount": account},
                "ArnLike": {"aws:SourceArn": f"arn:aws:*:us-east-1:{account}:*"},
            },
        }
    ],
}
logs.put_resource_policy(
    policyName="PortalLabTransactionSearch", policyDocument=json.dumps(policy)
)
if previous["Destination"] != "CloudWatchLogs":
    x.update_trace_segment_destination(Destination="CloudWatchLogs")
    x.update_indexing_rule(
        Name="Default", Rule={"Probabilistic": {"DesiredSamplingPercentage": 1.0}}
    )
# Service-provided traces and application logs for Memory and Gateway.
for kind in ["memory", "gateway"]:
    rid = d[kind + "Id"]
    rarn = d[kind + "Arn"]
    group = "/aws/vendedlogs/bedrock-agentcore/portal-lab/" + kind
    try:
        logs.create_log_group(logGroupName=group)
    except logs.exceptions.ResourceAlreadyExistsException:
        pass
    logs.put_retention_policy(logGroupName=group, retentionInDays=30)
    for typ in ["APPLICATION_LOGS", "TRACES"]:
        key = kind + typ + "Delivery"
        if key in d:
            continue
        source = logs.put_delivery_source(
            name="portal-lab-" + kind + "-" + typ.lower(), resourceArn=rarn, logType=typ
        )["deliverySource"]
        kwargs = (
            {"deliveryDestinationType": "XRAY"}
            if typ == "TRACES"
            else {
                "deliveryDestinationType": "CWL",
                "deliveryDestinationConfiguration": {
                    "destinationResourceArn": f"arn:aws:logs:us-east-1:{account}:log-group:{group}"
                },
            }
        )
        dest = logs.put_delivery_destination(
            name="portal-lab-" + kind + "-" + typ.lower(), **kwargs
        )["deliveryDestination"]
        existing = [
            v
            for v in logs.describe_deliveries().get("deliveries", [])
            if v["deliverySourceName"] == source["name"]
            and v["deliveryDestinationArn"] == dest["arn"]
        ]
        r = (
            existing[0]
            if existing
            else logs.create_delivery(
                deliverySourceName=source["name"], deliveryDestinationArn=dest["arn"]
            )["delivery"]
        )
        d[key] = r["id"]
        save()
print("Memory, Gateway and observability provisioned", flush=True)
