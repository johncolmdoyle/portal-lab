"""Build the API Lambda ZIP. AWS credentials are not required to package code."""

import json, zipfile
from pathlib import Path
from ops.build.artifacts import ROOT, add_modules, API_MODULES
from ops.build.api_data import build


def build_api(runtime_archive, version, destination=None):
    """Bundle API handlers, lookups and the runtime version using the runtime
    artifact's pinned AWS SDK dependencies. This builds files only; it does not call
    AWS.
    """
    build()
    destination = destination or ROOT / "dist/web-api.zip"
    with zipfile.ZipFile(runtime_archive) as src, zipfile.ZipFile(
        destination, "w", zipfile.ZIP_DEFLATED
    ) as out:
        for name in src.namelist():
            if (
                name.startswith(
                    (
                        "boto3/",
                        "botocore/",
                        "s3transfer/",
                        "jmespath/",
                        "dateutil/",
                        "urllib3/",
                    )
                )
                or name == "six.py"
            ):
                out.writestr(name, src.read(name))
        add_modules(out, API_MODULES)
        out.writestr("handler.py", "from portal_lab.api import handler\n")
        out.writestr(
            "portal_lab/runtime-version.json", json.dumps({"version": str(version)})
        )
        for name in ["catalog.json", "outcomes.json"]:
            out.write(ROOT / "dist/api" / name, "portal_lab/" + name)
    return destination


if __name__ == "__main__":
    deployment = json.loads((ROOT / ".deployment.json").read_text())
    print(
        "Built",
        build_api(ROOT / "dist/agentcore.zip", deployment["agentRuntimeVersion"]),
    )
