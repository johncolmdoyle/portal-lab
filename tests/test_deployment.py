"""Deployment portability and wrong-account protection, without AWS access."""

import importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]


class DeploymentTests(unittest.TestCase):
    def test_configuration_is_for_the_deployers_account(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "ops").mkdir()
            script = Path(td) / "ops/configure.py"
            script.write_text((ROOT / "ops/configure.py").read_text())
            subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--account",
                    "123456789012",
                    "--domain",
                    "portal.example.org",
                    "--zone-id",
                    "ZEXAMPLE",
                    "--repository",
                    "someone/their-fork",
                ],
                check=True,
                capture_output=True,
            )
            config = json.loads((Path(td) / "environments/production.json").read_text())
            self.assertEqual(config["bucket"], "portal-lab-123456789012-us-east-1")
            self.assertEqual(config["repository"], "someone/their-fork")
            self.assertIn(":123456789012:", config["model_arns"][-1])
            self.assertNotIn("johndoyle", json.dumps(config))

    def test_wrong_aws_account_is_rejected(self):
        spec = importlib.util.spec_from_file_location(
            "deployment_common", ROOT / "ops/common.py"
        )
        module = importlib.util.module_from_spec(spec)
        with patch.dict(
            os.environ,
            {
                "PORTAL_CONFIG_JSON": json.dumps(
                    {"account_id": "123456789012", "region": "us-east-1"}
                )
            },
        ):
            spec.loader.exec_module(module)
        session = MagicMock()
        session.client.return_value.get_caller_identity.return_value = {
            "Account": "999999999999"
        }
        with patch.object(module.boto3, "Session", return_value=session):
            with self.assertRaisesRegex(RuntimeError, "does not match"):
                module.session()


if __name__ == "__main__":
    unittest.main()
