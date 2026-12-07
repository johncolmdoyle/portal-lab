"""Import deployed entry points from isolated ZIP contents, outside the checkout."""

import json, os, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
from ops.build.artifacts import add_runtime, build_tools
from ops.build.api import build_api


class ArtifactTests(unittest.TestCase):
    def test_packaged_entry_points_and_dataset_paths(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            runtime = root / "runtime.zip"
            with zipfile.ZipFile(runtime, "w") as z:
                add_runtime(z)
            tools = build_tools(root / "tools.zip")
            api = build_api(runtime, "test-version", root / "api.zip")
            cases = [
                (
                    runtime,
                    "import agent; from portal_lab.engine import snapshot; assert snapshot('2024-7326','2024-04-10')['stats']['minutes']==975",
                ),
                (
                    tools,
                    "import tools_handler; from portal_lab.engine import PLAYERS; assert len(PLAYERS)==2529",
                ),
                (
                    api,
                    "import handler; from portal_lab.api import RUNTIME_VERSION; assert RUNTIME_VERSION=='test-version'; assert handler.handler({'rawPath':'/api/status'},None)['statusCode']==200",
                ),
            ]
            for archive, code in cases:
                dest = root / archive.stem
                dest.mkdir()
                with zipfile.ZipFile(archive) as z:
                    self.assertFalse(
                        any(
                            n.startswith(("ops/", "local/", "research/", "tests/"))
                            for n in z.namelist()
                        )
                    )
                    z.extractall(dest)
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if k not in ["PYTHONPATH", "AWS_PROFILE", "ANALYTICS_TABLE"]
                }
                env.update(
                    AWS_ACCESS_KEY_ID="test",
                    AWS_SECRET_ACCESS_KEY="test",
                    AWS_DEFAULT_REGION="us-east-1",
                    AWS_EC2_METADATA_DISABLED="true",
                )
                subprocess.run(
                    [sys.executable, "-c", code],
                    cwd=dest,
                    env=env,
                    check=True,
                    capture_output=True,
                )
