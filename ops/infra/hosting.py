from ops.common import session, CONFIG

"""Provision the isolated Portal Lab HTTPS frontend and private API."""
import json, time, mimetypes
from pathlib import Path
import boto3

P = Path(__file__).resolve().parents[2]
state = P / ".aws-state.json"
d = json.loads(state.read_text())
deployment = json.loads((P / ".deployment.json").read_text())
s = session()
account = CONFIG["account_id"]
assert s.client("sts").get_caller_identity()["Account"] == account
save = lambda: state.write_text(json.dumps(d, indent=2))
bucket = d["bucket"]
domain = CONFIG["domain"]
name = "PortalLabWebApi"
table = "PortalLabDemoUsage"
iam = s.client("iam")
lam = s.client("lambda")
s3 = s.client("s3")
cf = s.client("cloudfront")
ddb = s.client("dynamodb")
try:
    ddb.describe_table(TableName=table)
except ddb.exceptions.ResourceNotFoundException:
    ddb.create_table(
        TableName=table,
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
        BillingMode="PAY_PER_REQUEST",
        Tags=[{"Key": "Project", "Value": "PortalLab"}],
    )
    ddb.get_waiter("table_exists").wait(TableName=table)
    ddb.update_time_to_live(
        TableName=table,
        TimeToLiveSpecification={"Enabled": True, "AttributeName": "expires"},
    )
try:
    role = iam.get_role(RoleName=name)["Role"]
except iam.exceptions.NoSuchEntityException:
    role = iam.create_role(
        RoleName=name,
        AssumeRolePolicyDocument=json.dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": {"Service": "lambda.amazonaws.com"},
                        "Action": "sts:AssumeRole",
                    }
                ],
            }
        ),
    )["Role"]
    time.sleep(10)
statements = [
    {
        "Effect": "Allow",
        "Action": ["bedrock-agentcore:InvokeAgentRuntime"],
        "Resource": [
            deployment["agentRuntimeArn"],
            deployment["agentRuntimeArn"] + "/runtime-endpoint/*",
        ],
    },
    {
        "Effect": "Allow",
        "Action": ["dynamodb:UpdateItem"],
        "Resource": f"arn:aws:dynamodb:us-east-1:{account}:table/{table}",
    },
    {
        "Effect": "Allow",
        "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
        "Resource": f"arn:aws:logs:us-east-1:{account}:log-group:/aws/lambda/{name}:*",
    },
]
iam.put_role_policy(
    RoleName=name,
    PolicyName="PortalLabWebAccess",
    PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}),
)
s3.upload_file(str(P / "dist/web-api.zip"), bucket, "code/web-api.zip")
env = {
    "AGENTCORE_RUNTIME_ARN": deployment["agentRuntimeArn"],
    "BUDGET_TABLE": table,
    "CHAT_DAILY_LIMIT": "200",
    "PORTAL_ORIGIN": "https://" + domain,
}
try:
    lam.get_function(FunctionName=name)
    lam.update_function_code(
        FunctionName=name, S3Bucket=bucket, S3Key="code/web-api.zip"
    )
    lam.get_waiter("function_updated_v2").wait(FunctionName=name)
    lam.update_function_configuration(
        FunctionName=name, Environment={"Variables": env}, Timeout=60, MemorySize=512
    )
except lam.exceptions.ResourceNotFoundException:
    lam.create_function(
        FunctionName=name,
        Runtime="python3.13",
        Role=role["Arn"],
        Handler="handler.handler",
        Code={"S3Bucket": bucket, "S3Key": "code/web-api.zip"},
        Timeout=60,
        MemorySize=512,
        Architectures=["arm64"],
        Environment={"Variables": env},
        Tags={"Project": "PortalLab"},
    )
lam.get_waiter("function_active_v2").wait(FunctionName=name)
lam.put_function_concurrency(FunctionName=name, ReservedConcurrentExecutions=5)
try:
    url = lam.get_function_url_config(FunctionName=name)["FunctionUrl"]
except lam.exceptions.ResourceNotFoundException:
    url = lam.create_function_url_config(FunctionName=name, AuthType="AWS_IAM")[
        "FunctionUrl"
    ]
d["lambdaUrl"] = url
save()
for f in (P / "static").iterdir():
    if f.is_file():
        s3.upload_file(
            str(f),
            bucket,
            "web/" + f.name,
            ExtraArgs={
                "ContentType": mimetypes.guess_type(f.name)[0]
                or "application/octet-stream",
                "CacheControl": "max-age=60",
            },
        )
for kind in ["s3", "lambda"]:
    key = kind + "OacId"
    if key not in d:
        d[key] = cf.create_origin_access_control(
            OriginAccessControlConfig={
                "Name": "PortalLab-" + kind,
                "SigningProtocol": "sigv4",
                "SigningBehavior": "always",
                "OriginAccessControlOriginType": kind,
            }
        )["OriginAccessControl"]["Id"]
        save()
if "webAclArn" not in d:
    waf = s.client("wafv2")
    rules = []
    for i, (label, limit, path, constraint) in enumerate(
        [
            ("ChatRate", 20, "/api/chat", "EXACTLY"),
            ("ApiRate", 300, "/api/", "STARTS_WITH"),
        ]
    ):
        rules.append(
            {
                "Name": label,
                "Priority": i,
                "Action": {"Block": {}},
                "Statement": {
                    "RateBasedStatement": {
                        "Limit": limit,
                        "EvaluationWindowSec": 300,
                        "AggregateKeyType": "IP",
                        "ScopeDownStatement": {
                            "ByteMatchStatement": {
                                "SearchString": path.encode(),
                                "FieldToMatch": {"UriPath": {}},
                                "PositionalConstraint": constraint,
                                "TextTransformations": [
                                    {"Priority": 0, "Type": "NONE"}
                                ],
                            }
                        },
                    }
                },
                "VisibilityConfig": {
                    "SampledRequestsEnabled": False,
                    "CloudWatchMetricsEnabled": True,
                    "MetricName": "PortalLab" + label,
                },
            }
        )
    d["webAclArn"] = waf.create_web_acl(
        Name="PortalLabLimits",
        Scope="CLOUDFRONT",
        DefaultAction={"Allow": {}},
        Rules=rules,
        VisibilityConfig={
            "SampledRequestsEnabled": False,
            "CloudWatchMetricsEnabled": True,
            "MetricName": "PortalLabLimits",
        },
    )["Summary"]["ARN"]
    save()
if "distributionId" not in d:
    base = {
        "TargetOriginId": "static",
        "ViewerProtocolPolicy": "redirect-to-https",
        "TrustedSigners": {"Enabled": False, "Quantity": 0},
        "TrustedKeyGroups": {"Enabled": False, "Quantity": 0},
        "Compress": True,
        "CachePolicyId": "658327ea-f89d-4fab-a63d-7e88639e58f6",
        "AllowedMethods": {
            "Quantity": 2,
            "Items": ["GET", "HEAD"],
            "CachedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"]},
        },
    }
    api = {
        **base,
        "PathPattern": "/api/*",
        "TargetOriginId": "api",
        "CachePolicyId": "413f1606-5a2b-4c4b-a6f0-c8c9a5b6e7c9",
        "OriginRequestPolicyId": "b689b0a8-53d0-40ab-baf2-68738e2966ac",
        "AllowedMethods": {
            "Quantity": 7,
            "Items": ["GET", "HEAD", "OPTIONS", "PUT", "PATCH", "POST", "DELETE"],
            "CachedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"]},
        },
    }
    # Discover AWS managed CachingDisabled rather than rely on a copied identifier.
    api["CachePolicyId"] = next(
        x["CachePolicy"]["Id"]
        for x in cf.list_cache_policies(Type="managed")["CachePolicyList"]["Items"]
        if x["CachePolicy"]["CachePolicyConfig"]["Name"] == "Managed-CachingDisabled"
    )
    config = {
        "CallerReference": "portal-lab-v1",
        "Aliases": {"Quantity": 1, "Items": [domain]},
        "DefaultRootObject": "index.html",
        "Origins": {
            "Quantity": 2,
            "Items": [
                {
                    "Id": "static",
                    "DomainName": bucket + ".s3.us-east-1.amazonaws.com",
                    "OriginPath": "/web",
                    "S3OriginConfig": {"OriginAccessIdentity": ""},
                    "OriginAccessControlId": d["s3OacId"],
                },
                {
                    "Id": "api",
                    "DomainName": url.split("/")[2],
                    "CustomOriginConfig": {
                        "HTTPPort": 80,
                        "HTTPSPort": 443,
                        "OriginProtocolPolicy": "https-only",
                        "OriginSslProtocols": {"Quantity": 1, "Items": ["TLSv1.2"]},
                        "OriginReadTimeout": 60,
                        "OriginKeepaliveTimeout": 5,
                    },
                    "OriginAccessControlId": d["lambdaOacId"],
                },
            ],
        },
        "DefaultCacheBehavior": base,
        "CacheBehaviors": {"Quantity": 1, "Items": [api]},
        "Comment": "Portal Lab transfer research demo",
        "Enabled": True,
        "ViewerCertificate": {
            "ACMCertificateArn": d["certificateArn"],
            "SSLSupportMethod": "sni-only",
            "MinimumProtocolVersion": "TLSv1.2_2021",
        },
        "PriceClass": "PriceClass_100",
        "HttpVersion": "http2and3",
        "IsIPV6Enabled": True,
        "WebACLId": d["webAclArn"],
    }
    r = cf.create_distribution(DistributionConfig=config)["Distribution"]
    d.update(
        distributionId=r["Id"],
        distributionDomain=r["DomainName"],
        distributionArn=r["ARN"],
    )
    save()
source = d["distributionArn"]
s3.put_bucket_policy(
    Bucket=bucket,
    Policy=json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "cloudfront.amazonaws.com"},
                    "Action": "s3:GetObject",
                    "Resource": f"arn:aws:s3:::{bucket}/web/*",
                    "Condition": {"StringEquals": {"AWS:SourceArn": source}},
                }
            ],
        }
    ),
)
for action, sid in [
    ("lambda:InvokeFunctionUrl", "CloudFrontUrl"),
    ("lambda:InvokeFunction", "CloudFrontFunction"),
]:
    try:
        lam.add_permission(
            FunctionName=name,
            StatementId=sid,
            Action=action,
            Principal="cloudfront.amazonaws.com",
            SourceArn=source,
            **(
                {"FunctionUrlAuthType": "AWS_IAM"}
                if action.endswith("Url")
                else {"InvokedViaFunctionUrl": True}
            ),
        )
    except lam.exceptions.ResourceConflictException:
        pass
s.client("route53").change_resource_record_sets(
    HostedZoneId=CONFIG["hosted_zone_id"],
    ChangeBatch={
        "Changes": [
            {
                "Action": "UPSERT",
                "ResourceRecordSet": {
                    "Name": domain,
                    "Type": typ,
                    "AliasTarget": {
                        "HostedZoneId": "Z2FDTNDATAQYW2",
                        "DNSName": d["distributionDomain"],
                        "EvaluateTargetHealth": False,
                    },
                },
            }
            for typ in ["A", "AAAA"]
        ]
    },
)
cf.create_invalidation(
    DistributionId=d["distributionId"],
    InvalidationBatch={
        "Paths": {"Quantity": 1, "Items": ["/*"]},
        "CallerReference": str(time.time()),
    },
)
print(json.dumps(d, indent=2))
