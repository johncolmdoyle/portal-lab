from ops.common import session, CONFIG

"""Create isolated Portal Lab resources in the explicitly authorized AWS account."""
import json
from pathlib import Path
import boto3

P = Path(__file__).resolve().parents[2]
state = P / ".aws-state.json"
d = json.loads(state.read_text())
s = session()
account = CONFIG["account_id"]
assert s.client("sts").get_caller_identity()["Account"] == account
save = lambda: state.write_text(json.dumps(d, indent=2))
bucket = CONFIG["bucket"]
s3 = s.client("s3")
try:
    s3.head_bucket(Bucket=bucket, ExpectedBucketOwner=account)
except s3.exceptions.ClientError as e:
    if e.response["Error"]["Code"] not in ["404", "NoSuchBucket"]:
        raise
    s3.create_bucket(Bucket=bucket)
s3.put_public_access_block(
    Bucket=bucket,
    PublicAccessBlockConfiguration={
        k: True
        for k in [
            "BlockPublicAcls",
            "IgnorePublicAcls",
            "BlockPublicPolicy",
            "RestrictPublicBuckets",
        ]
    },
)
s3.put_bucket_encryption(
    Bucket=bucket,
    ServerSideEncryptionConfiguration={
        "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]
    },
)
s3.put_bucket_tagging(
    Bucket=bucket, Tagging={"TagSet": [{"Key": "Project", "Value": "PortalLab"}]}
)
d["bucket"] = bucket
save()
iam = s.client("iam")
name = "PortalLabAgentCoreRuntime"
trust = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
            "Action": "sts:AssumeRole",
            "Condition": {
                "StringEquals": {"aws:SourceAccount": account},
                "ArnLike": {
                    "aws:SourceArn": f"arn:aws:bedrock-agentcore:us-east-1:{account}:*"
                },
            },
        }
    ],
}
try:
    role = iam.get_role(RoleName=name)["Role"]
except iam.exceptions.NoSuchEntityException:
    role = iam.create_role(
        RoleName=name,
        AssumeRolePolicyDocument=json.dumps(trust),
        Tags=[{"Key": "Project", "Value": "PortalLab"}],
    )["Role"]
policy = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": ["bedrock:InvokeModel"],
            "Resource": d["modelArns"],
        },
        {
            "Effect": "Allow",
            "Action": ["s3:GetObject"],
            "Resource": f"arn:aws:s3:::{bucket}/portal-lab/*",
        },
        {
            "Effect": "Allow",
            "Action": [
                "logs:CreateLogGroup",
                "logs:CreateLogStream",
                "logs:DescribeLogStreams",
                "logs:PutLogEvents",
            ],
            "Resource": f"arn:aws:logs:us-east-1:{account}:log-group:/aws/bedrock-agentcore/runtimes/portal_lab_demo-*",
        },
        {
            "Effect": "Allow",
            "Action": "logs:DescribeLogGroups",
            "Resource": f"arn:aws:logs:us-east-1:{account}:log-group:*",
        },
    ],
}
iam.put_role_policy(
    RoleName=name,
    PolicyName="PortalLabRuntimeAccess",
    PolicyDocument=json.dumps(policy),
)
d["runtimeRoleArn"] = role["Arn"]
save()
cert = s.client("acm").describe_certificate(CertificateArn=d["certificateArn"])[
    "Certificate"
]
rr = [
    v["ResourceRecord"]
    for v in cert.get("DomainValidationOptions", [])
    if "ResourceRecord" in v
]
if rr:
    s.client("route53").change_resource_record_sets(
        HostedZoneId=CONFIG["hosted_zone_id"],
        ChangeBatch={
            "Changes": [
                {
                    "Action": "UPSERT",
                    "ResourceRecordSet": {
                        "Name": r["Name"],
                        "Type": r["Type"],
                        "TTL": 300,
                        "ResourceRecords": [{"Value": r["Value"]}],
                    },
                }
                for r in rr
            ]
        },
    )
    print("Certificate DNS validation records configured")
print("Isolated bucket and runtime role ready")
