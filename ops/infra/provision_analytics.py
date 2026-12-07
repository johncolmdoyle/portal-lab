"""Administrator bootstrap: private access logs and 90-day anonymous usage counters."""

import json
from botocore.config import Config
from ops.common import P, CONFIG, session

s = session()
state = P / ".aws-state.json"
d = json.loads(state.read_text())
account = CONFIG["account_id"]
table = "PortalLabAnalytics"
db = s.client("dynamodb")
try:
    db.describe_table(TableName=table)
except db.exceptions.ResourceNotFoundException:
    db.create_table(
        TableName=table,
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
        BillingMode="PAY_PER_REQUEST",
    )
    db.get_waiter("table_exists").wait(TableName=table)
    db.update_time_to_live(
        TableName=table,
        TimeToLiveSpecification={"Enabled": True, "AttributeName": "expires"},
    )
s.client("iam").put_role_policy(
    RoleName="PortalLabWebApi",
    PolicyName="PortalLabAnalytics",
    PolicyDocument=json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": ["dynamodb:PutItem", "dynamodb:UpdateItem"],
                    "Resource": f"arn:aws:dynamodb:us-east-1:{account}:table/{table}",
                }
            ],
        }
    ),
)
lam = s.client("lambda")
lam.get_waiter("function_updated_v2").wait(FunctionName="PortalLabWebApi")
env = lam.get_function_configuration(FunctionName="PortalLabWebApi")["Environment"][
    "Variables"
]
env["ANALYTICS_TABLE"] = table
lam.update_function_configuration(
    FunctionName="PortalLabWebApi", Environment={"Variables": env}
)
lam.get_waiter("function_updated_v2").wait(FunctionName="PortalLabWebApi")
bucket = CONFIG["bucket"] + "-access-logs"
s3 = s.client("s3")
try:
    s3.head_bucket(Bucket=bucket, ExpectedBucketOwner=account)
except s3.exceptions.ClientError as e:
    if e.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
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
s3.put_bucket_lifecycle_configuration(
    Bucket=bucket,
    LifecycleConfiguration={
        "Rules": [
            {
                "ID": "ExpireAccessLogs",
                "Status": "Enabled",
                "Filter": {"Prefix": ""},
                "Expiration": {"Days": 90},
            }
        ]
    },
)
condition = {
    "StringEquals": {"aws:SourceAccount": account},
    "ArnLike": {"aws:SourceArn": f"arn:aws:logs:us-east-1:{account}:delivery-source:*"},
}
s3.put_bucket_policy(
    Bucket=bucket,
    Policy=json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Sid": "LogDeliveryCheck",
                    "Effect": "Allow",
                    "Principal": {"Service": "delivery.logs.amazonaws.com"},
                    "Action": ["s3:GetBucketAcl"],
                    "Resource": f"arn:aws:s3:::{bucket}",
                    "Condition": condition,
                },
                {
                    "Sid": "LogDeliveryWrite",
                    "Effect": "Allow",
                    "Principal": {"Service": "delivery.logs.amazonaws.com"},
                    "Action": ["s3:PutObject"],
                    "Resource": f"arn:aws:s3:::{bucket}/*",
                    "Condition": condition,
                },
            ],
        }
    ),
)
logs = s.client(
    "logs", config=Config(use_fips_endpoint=True, connect_timeout=5, read_timeout=20)
)
logs.put_delivery_source(
    name="portal-lab-access", resourceArn=d["distributionArn"], logType="ACCESS_LOGS"
)
dest = logs.put_delivery_destination(
    name="portal-lab-access-s3",
    outputFormat="json",
    deliveryDestinationConfiguration={
        "destinationResourceArn": f"arn:aws:s3:::{bucket}"
    },
)["deliveryDestination"]
if "accessLogDeliveryId" not in d:
    delivery = logs.create_delivery(
        deliverySourceName="portal-lab-access",
        deliveryDestinationArn=dest["arn"],
        recordFields=[
            "date",
            "time",
            "cs-method",
            "cs-uri-stem",
            "sc-status",
            "cs(User-Agent)",
            "x-edge-result-type",
            "time-taken",
        ],
        s3DeliveryConfiguration={"enableHiveCompatiblePath": True},
    )["delivery"]
    d["accessLogDeliveryId"] = delivery["id"]
d.update(analyticsTable=table, accessLogBucket=bucket)
state.write_text(json.dumps(d, indent=2))
print("Analytics table and CloudFront access log delivery enabled.")
