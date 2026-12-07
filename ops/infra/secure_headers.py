from ops.common import session, CONFIG
import json, boto3
from pathlib import Path

P = Path(__file__).resolve().parents[2]
d = json.loads((P / ".aws-state.json").read_text())
s = session()
cf = s.client("cloudfront")
policies = cf.list_response_headers_policies(Type="managed")[
    "ResponseHeadersPolicyList"
]["Items"]
pid = next(
    x["ResponseHeadersPolicy"]["Id"]
    for x in policies
    if x["ResponseHeadersPolicy"]["ResponseHeadersPolicyConfig"]["Name"]
    == "Managed-SecurityHeadersPolicy"
)
r = cf.get_distribution_config(Id=d["distributionId"])
cfg = r["DistributionConfig"]
cfg["DefaultCacheBehavior"]["ResponseHeadersPolicyId"] = pid
for b in cfg["CacheBehaviors"]["Items"]:
    b["ResponseHeadersPolicyId"] = pid
cf.update_distribution(
    Id=d["distributionId"], IfMatch=r["ETag"], DistributionConfig=cfg
)
print("Security response headers enabled")
