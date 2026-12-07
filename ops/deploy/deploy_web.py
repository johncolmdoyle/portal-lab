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
for f in (P / "static").iterdir():
    if f.is_file():
        s3.upload_file(
            str(f),
            d["bucket"],
            "web/" + f.name,
            ExtraArgs={
                "ContentType": mimetypes.guess_type(f.name)[0]
                or "application/octet-stream",
                "CacheControl": "max-age=60",
            },
        )
r = s.client("cloudfront").create_invalidation(
    DistributionId=d["distributionId"],
    InvalidationBatch={
        "Paths": {
            "Quantity": 4,
            "Items": ["/", "/app.js", "/style.css", "/context-map.js"],
        },
        "CallerReference": str(time.time()),
    },
)
print("Updated API and static assets; invalidation", r["Invalidation"]["Id"])
