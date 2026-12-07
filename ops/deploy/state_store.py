"""Versioned deployment checkpoints; contains resource IDs, never credentials."""

import argparse, json
from ops.common import P, CONFIG, session

FILES = [
    ".aws-state.json",
    ".deployment.json",
    ".deployment-request.json",
    "data/context-curation.json",
]


def save():
    """Write the allowed deployment checkpoint files to versioned S3; never include
    credential files.
    """
    s = session()
    s.client("s3").put_object(
        Bucket=CONFIG["bucket"],
        Key=CONFIG["state_key"],
        Body=json.dumps(
            {f: json.loads((P / f).read_text()) for f in FILES if (P / f).exists()}
        ).encode(),
        ServerSideEncryption="AES256",
        ContentType="application/json",
        ExpectedBucketOwner=CONFIG["account_id"],
    )


def restore():
    """Restore checkpoint files from the configured bucket and reject an incomplete
    deployment record.
    """
    s = session()
    r = s.client("s3").get_object(
        Bucket=CONFIG["bucket"],
        Key=CONFIG["state_key"],
        ExpectedBucketOwner=CONFIG["account_id"],
    )
    data = json.loads(r["Body"].read())
    for f in FILES:
        if f in data:
            (P / f).parent.mkdir(exist_ok=True, parents=True)
            (P / f).write_text(json.dumps(data[f], indent=2))
    for f in FILES[:2]:
        if f not in data:
            raise RuntimeError("Incomplete remote deployment checkpoint: " + f)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["save", "restore"])
    a = p.parse_args()
    globals()[a.action]()
    print("Deployment checkpoint " + a.action + " complete")
