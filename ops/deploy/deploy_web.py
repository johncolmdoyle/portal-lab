from ops.common import session, CONFIG

"""Update only the existing API and static assets."""
import boto3, json, mimetypes, time
from pathlib import Path

P = Path(__file__).resolve().parents[2]
d = json.loads((P / ".aws-state.json").read_text())
s = session()
assert s.client("sts").get_caller_identity()["Account"] == CONFIG["account_id"]
s3 = s.client("s3")
lam = s.client("lambda")
s3.upload_file(str(P / "dist/web-api.zip"), d["bucket"], "code/web-api.zip")
lam.update_function_code(
    FunctionName="PortalLabWebApi", S3Bucket=d["bucket"], S3Key="code/web-api.zip"
)
lam.get_waiter("function_updated_v2").wait(FunctionName="PortalLabWebApi")
cfg = lam.get_function_configuration(FunctionName="PortalLabWebApi")
env = cfg.get("Environment", {}).get("Variables", {})
env["PORTAL_ORIGIN"] = "https://" + CONFIG["domain"]
lam.update_function_configuration(
    FunctionName="PortalLabWebApi", Environment={"Variables": env}
)
lam.get_waiter("function_updated_v2").wait(FunctionName="PortalLabWebApi")
from ops.deploy.static_assets import upload as upload_static

upload_static(s, d["bucket"], CONFIG["account_id"], CONFIG["region"])

r = s.client("cloudfront").create_invalidation(
    DistributionId=d["distributionId"],
    InvalidationBatch={
        "Paths": {
            "Quantity": 1,
            "Items": ["/*"],
        },
        "CallerReference": str(time.time()),
    },
)
print("Updated API and static assets; invalidation", r["Invalidation"]["Id"])
