"""Initial infrastructure provisioning. Use an administrator, not the CI release role.
One Portal Lab stack per account; us-east-1. Re-run with its checkpoint after failures.
"""

import json, time, uuid
from ops.common import P, CONFIG, session
from ops.deploy.release import run, wait_runtime
from ops.deploy import state_store


def main():
    s = session()
    sp = P / ".aws-state.json"
    d = json.loads(sp.read_text()) if sp.exists() else {}
    d.update(modelId=CONFIG["model_id"], modelArns=CONFIG["model_arns"])
    acm = s.client("acm")
    if "certificateArn" not in d:
        d["certificateArn"] = acm.request_certificate(
            DomainName=CONFIG["domain"],
            ValidationMethod="DNS",
            IdempotencyToken="portallabcertificate",
            Tags=[{"Key": "Project", "Value": "PortalLab"}],
        )["CertificateArn"]
    sp.write_text(json.dumps(d, indent=2))
    for _ in range(30):
        cert = acm.describe_certificate(CertificateArn=d["certificateArn"])[
            "Certificate"
        ]
        if all(
            "ResourceRecord" in v for v in cert.get("DomainValidationOptions", [])
        ) and cert.get("DomainValidationOptions"):
            break
        time.sleep(2)
    run("ops/infra/bootstrap.py")
    s.client("s3").put_bucket_versioning(
        Bucket=CONFIG["bucket"],
        VersioningConfiguration={"Status": "Enabled"},
        ExpectedBucketOwner=CONFIG["account_id"],
    )
    state_store.save()
    acm.get_waiter("certificate_validated").wait(CertificateArn=d["certificateArn"])
    run("ops/build/runtime.py")
    d = json.loads(sp.read_text())
    if not (P / ".deployment.json").exists():
        import hashlib

        artifact = P / "dist/agentcore.zip"
        key = (
            "portal-lab/"
            + hashlib.sha256(artifact.read_bytes()).hexdigest()
            + "/agentcore.zip"
        )
        s.client("s3").upload_file(str(artifact), d["bucket"], key)
        tokenfile = P / ".deployment-request.json"
        token = (
            json.loads(tokenfile.read_text())["clientToken"]
            if tokenfile.exists()
            else str(uuid.uuid4())
        )
        tokenfile.write_text(json.dumps({"clientToken": token}))
        state_store.save()
        r = s.client("bedrock-agentcore-control").create_agent_runtime(
            agentRuntimeName="portal_lab_demo",
            agentRuntimeArtifact={
                "codeConfiguration": {
                    "code": {"s3": {"bucket": d["bucket"], "prefix": key}},
                    "runtime": "PYTHON_3_13",
                    "entryPoint": ["opentelemetry-instrument", "agent.py"],
                }
            },
            roleArn=d["runtimeRoleArn"],
            networkConfiguration={"networkMode": "PUBLIC"},
            lifecycleConfiguration={
                "idleRuntimeSessionTimeout": 300,
                "maxLifetime": 1800,
            },
            environmentVariables={
                "AWS_REGION": "us-east-1",
                "AGENTCORE_BIND_HOST": "0.0.0.0",
                "BEDROCK_MODEL_ID": CONFIG["model_id"],
            },
            clientToken=token,
            tags={"Project": "PortalLab"},
        )
        (P / ".deployment.json").write_text(
            json.dumps(
                {
                    k: r[k]
                    for k in [
                        "agentRuntimeArn",
                        "agentRuntimeId",
                        "agentRuntimeVersion",
                        "status",
                    ]
                },
                indent=2,
            )
        )
        state_store.save()
    wait_runtime()
    for script in ["ops/infra/provision_services.py", "ops/infra/context_catalog.py"]:
        run(script)
        state_store.save()
    d = json.loads(sp.read_text())
    ctx = s.client("context")
    for _ in range(120):
        status = ctx.get_agent_context(agentContextId=d["agentContextId"])["status"]
        if status == "ACTIVE":
            break
        if status not in ["CREATING", "UPDATING"]:
            raise RuntimeError("Context status: " + status)
        time.sleep(5)
    else:
        raise TimeoutError("Context did not become ACTIVE")
    for script in ["ops/infra/curate_context.py", "ops/deploy/update_runtime.py"]:
        run(script)
        state_store.save()
    wait_runtime()
    for script in [
        "ops/build/api.py",
        "ops/infra/hosting.py",
        "ops/infra/secure_headers.py",
        "ops/infra/provision_analytics.py",
    ]:
        run(script)
        state_store.save()
    print(
        "Infrastructure ready. Wait for CloudFront deployment/DNS, then run python -m ops.smoke."
    )


if __name__ == "__main__":
    main()
