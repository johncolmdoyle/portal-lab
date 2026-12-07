"""Start both processes; Ctrl-C stops only this launcher's children."""

import os, subprocess, sys, time
from pathlib import Path

P = Path(__file__).resolve().parents[1]
from ops.build.datasets import build as build_datasets

build_datasets()

children = []
try:
    if not os.getenv("AGENTCORE_RUNTIME_ARN"):
        children.append(
            subprocess.Popen([sys.executable, "-m", "portal_lab.agent"], cwd=P)
        )
    children.append(
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "local.server:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8767",
            ],
            cwd=P,
        )
    )
    print("Portal Lab: http://127.0.0.1:8767", flush=True)
    while all(p.poll() is None for p in children):
        time.sleep(0.5)
    if any(p.returncode not in (None, 0) for p in children):
        raise SystemExit(
            "A demo process exited. Check whether its port is already in use."
        )
except KeyboardInterrupt:
    pass
finally:
    for p in children:
        if p.poll() is None:
            p.terminate()
    for p in children:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
