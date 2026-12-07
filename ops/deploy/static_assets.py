"""Publish the UI and reproducible public exports without changing runtime code."""

import mimetypes
from pathlib import Path
from ops.build.datasets import build

ROOT = Path(__file__).resolve().parents[2]


def upload(session, bucket, account_id, region):
    """Publish data before its manifest/UI so download links never lead deployment."""
    build(source={"bucket": bucket, "account_id": account_id, "region": region})
    files = [p for p in (ROOT / "static").iterdir() if p.is_file()]
    # Retain content-addressed versions already in S3; old tabs can still download.
    files.sort(
        key=lambda p: (
            0 if p.suffix in {".csv", ".zip"} else 1 if p.suffix == ".json" else 2,
            p.name,
        )
    )
    for path in files:
        session.client("s3").upload_file(
            str(path),
            bucket,
            "web/" + path.name,
            ExtraArgs={
                "ContentType": (
                    "text/javascript"
                    if path.suffix == ".mjs"
                    else mimetypes.guess_type(path.name)[0]
                    or "application/octet-stream"
                ),
                "CacheControl": "max-age=60",
            },
        )


def main():
    """Use the configured account guard and invalidate only after uploads succeed."""
    import json
    import time
    from ops.common import session, CONFIG

    state = json.loads((ROOT / ".aws-state.json").read_text())
    aws = session()
    upload(aws, state["bucket"], CONFIG["account_id"], CONFIG["region"])
    result = aws.client("cloudfront").create_invalidation(
        DistributionId=state["distributionId"],
        InvalidationBatch={
            "Paths": {"Quantity": 1, "Items": ["/*"]},
            "CallerReference": str(time.time()),
        },
    )
    print(
        "Published static UI and datasets; invalidation", result["Invalidation"]["Id"]
    )


if __name__ == "__main__":
    main()
