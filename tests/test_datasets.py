"""Offline exports must preserve source rows and omit retrospective outcomes."""

import csv
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from ops.build.datasets import build
from portal_lab.engine import PLAYERS


class DatasetTests(unittest.TestCase):
    def test_exports_preserve_rows_and_verify_checksums(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = build(root)
            self.assertEqual(
                set(manifest["tables"]),
                {
                    "transfers",
                    "game_logs",
                    "entry_metrics",
                    "analysis_rules",
                    "metric_definitions",
                },
            )
            for name, table in manifest["tables"].items():
                content = (root / table["url"].lstrip("/")).read_bytes()
                self.assertEqual(hashlib.sha256(content).hexdigest(), table["sha256"])
                rows = list(csv.DictReader(io.StringIO(content.decode())))
                self.assertEqual(len(rows), table["rows"])
                self.assertNotIn("drafted", table["columns"])
                if name == "game_logs":
                    self.assertEqual(
                        len(rows), sum(len(p["games"]) for p in PLAYERS.values())
                    )
                    for row in rows:
                        self.assertLess(
                            row["game_date"], PLAYERS[row["player_id"]]["cutoff"]
                        )
                if name == "transfers":
                    self.assertEqual({r["player_id"] for r in rows}, set(PLAYERS))
            bundle = (root / manifest["bundle"]["url"].lstrip("/")).read_bytes()
            self.assertEqual(
                hashlib.sha256(bundle).hexdigest(), manifest["bundle"]["sha256"]
            )
            with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
                self.assertIn("README.md", archive.namelist())
                self.assertEqual(
                    json.loads(archive.read("manifest.json"))["tables"],
                    manifest["tables"],
                )
                for table in manifest["tables"].values():
                    self.assertEqual(
                        archive.read(table["url"].lstrip("/")),
                        (root / table["url"].lstrip("/")).read_bytes(),
                    )
            self.assertEqual(
                build(root),
                manifest,
                "Identical data must produce stable export versions",
            )

    def test_deployed_manifest_identifies_real_catalog_and_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = build(
                directory,
                source={
                    "account_id": "123456789012",
                    "region": "us-east-1",
                    "bucket": "example-research",
                },
            )
            table = manifest["tables"]["game_logs"]
            self.assertEqual(
                table["aws_source"]["table_arn"],
                "arn:aws:glue:us-east-1:123456789012:table/portal_lab_context/game_logs",
            )
            self.assertEqual(
                table["aws_source"]["storage_location"],
                "s3://example-research/context/tables/game_logs/",
            )
