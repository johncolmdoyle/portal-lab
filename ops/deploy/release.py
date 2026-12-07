"""Deploy application artifacts to existing infrastructure from a clean checkout."""

import subprocess, sys, time, json, hashlib, os
from ops.common import P, CONFIG, session
from ops.deploy import state_store


def run(*args):
    """Run each release step as a fresh Python module from the repository root; stop
    immediately on failure.
    """
    if args and args[0].endswith(".py"):
        args = ("-m", args[0][:-3].replace("/", "."), *args[1:])
    subprocess.run([sys.executable, *args], cwd=P, check=True)


def wait_runtime():
    """Wait for a usable Runtime state and fail on terminal errors or timeout."""
    d = json.loads((P / ".deployment.json").read_text())
    c = session().client("bedrock-agentcore-control")
    for _ in range(120):
        r = c.get_agent_runtime(agentRuntimeId=d["agentRuntimeId"])
        if r["status"] == "READY":
            d["status"] = "READY"
            (P / ".deployment.json").write_text(json.dumps(d, indent=2))
            return
        if r["status"] not in ["CREATING", "UPDATING"]:
            raise RuntimeError("Runtime status: " + r["status"])
        time.sleep(5)
    raise TimeoutError("Runtime did not become READY")


def release():
    """Restore deployment state, validate inputs, build artifacts, update existing
    services and smoke-test HTTPS. Save checkpoints even if the Runtime/API update
    sequence fails.
    """
    state_store.restore()
    expected = (P / "data/sha256.txt").read_text().strip()
    assert (
        hashlib.sha256((P / "data/explorer.json").read_bytes()).hexdigest() == expected
    )
    run("ops/build/api_data.py")
    run("-m", "unittest", "discover", "-p", "test_*.py")
    run("ops/build/runtime.py")
    # Gateway Lambda code is released too; its IAM/configuration is infrastructure.
    import zipfile

    artifact = P / "dist/analysis-tools.zip"
    from ops.build.artifacts import build_tools

    build_tools()
    s = session()
    s.client("s3").upload_file(
        str(artifact), CONFIG["bucket"], "code/analysis-tools.zip"
    )
    lam = s.client("lambda")
    lam.update_function_code(
        FunctionName="PortalLabAnalysisTools",
        S3Bucket=CONFIG["bucket"],
        S3Key="code/analysis-tools.zip",
    )
    lam.get_waiter("function_updated_v2").wait(FunctionName="PortalLabAnalysisTools")
    try:
        run("ops/deploy/update_runtime.py")
        wait_runtime()
        state_store.save()
        run("ops/build/api.py")
        run("ops/deploy/deploy_web.py")
    finally:
        state_store.save()
    os.environ["PORTAL_URL"] = "https://" + CONFIG["domain"]
    run("ops/smoke.py")


if __name__ == "__main__":
    release()
