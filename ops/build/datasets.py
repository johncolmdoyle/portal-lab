"""Build public CSV downloads from the same rows used for Context ingestion."""

import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile
from ops.build.context_data import tables

ROOT = Path(__file__).resolve().parents[2]


def build(destination=None, source=None):
    """Write content-addressed exports and a manifest; never access AWS or private state."""
    destination = Path(destination or ROOT / "static")
    destination.mkdir(parents=True, exist_ok=True)
    files = {}
    manifest = {
        "database": "portal_lab_context",
        "snapshot_sha256": hashlib.sha256(
            (ROOT / "data/explorer.json").read_bytes()
        ).hexdigest(),
        "note": "Current frozen research snapshot, not a historical per-answer archive. CSV exports use the same table rows as Context ingestion; they are not copies of the S3 Parquet bytes. Blank CSV fields represent null. Join on player_id; apply game_date < cutoff. Later draft outcomes are excluded.",
        "tables": {},
    }
    for name, (description, rows, comments) in tables.items():
        buffer = io.StringIO(newline="")
        columns = list(rows[0])
        writer = csv.DictWriter(buffer, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        content = buffer.getvalue().encode("utf-8")
        digest = hashlib.sha256(content).hexdigest()
        filename = f"dataset-{name}-{digest}.csv"
        files[filename] = content
        manifest["tables"][name] = {
            "id": f"portal_lab_context.{name}",
            "description": description,
            "rows": len(rows),
            "columns": columns,
            "column_descriptions": comments,
            "aws_source": (
                {
                    "table_arn": f"arn:aws:glue:{source['region']}:{source['account_id']}:table/portal_lab_context/{name}",
                    "storage_location": f"s3://{source['bucket']}/context/tables/{name}/",
                }
                if source
                else None
            ),
            "sha256": digest,
            "bytes": len(content),
            "url": "/" + filename,
        }
    manifest_bytes = json.dumps(manifest, indent=2).encode()
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        # Fixed timestamps make identical snapshots produce identical ZIP hashes.
        for name, content in {
            **files,
            "manifest.json": manifest_bytes,
            "README.md": (ROOT / "data/README.md").read_bytes(),
        }.items():
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, content)
    content = archive.getvalue()
    digest = hashlib.sha256(content).hexdigest()
    filename = f"dataset-bundle-{digest}.zip"
    files[filename] = content
    manifest["bundle"] = {
        "url": "/" + filename,
        "sha256": digest,
        "bytes": len(content),
    }
    for name, content in files.items():
        (destination / name).write_bytes(content)
    (destination / "dataset-manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    build()
