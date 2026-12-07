"""Build Linux ARM64 / Python 3.13 AgentCore artifact. Does not contact AWS."""

import importlib.metadata, subprocess, sys, tempfile, zipfile, json, hashlib
from pathlib import Path
from ops.build.artifacts import add_runtime

P = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix="portal-agentcore-") as td:
    target = Path(td)
    packages = ["-r", str(P / "requirements-runtime.lock")]
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--platform",
            "manylinux2014_aarch64",
            "--python-version",
            "3.13",
            "--only-binary=:all:",
            "--target",
            str(target),
            *packages,
        ],
        check=True,
    )
    (P / "dist").mkdir(exist_ok=True)
    with zipfile.ZipFile(P / "dist/agentcore.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in target.rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f.relative_to(target))
        add_runtime(z)
    artifact = P / "dist/agentcore.zip"
    meta = {
        "artifact": artifact.name,
        "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "bytes": artifact.stat().st_size,
        "runtime": "PYTHON_3_13",
        "architecture": "ARM64",
        "entryPoint": ["opentelemetry-instrument", "agent.py"],
        "packages": packages,
        "cloud_deployed": False,
    }
    (P / "dist/manifest.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))
