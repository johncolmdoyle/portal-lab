"""Explicit source manifests for each AWS executable; no AWS calls."""

from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_MODULES = ("agent", "engine", "services", "context_graph", "rules")
TOOLS_MODULES = ("tools", "engine")
API_MODULES = ("api", "analytics")


def add_modules(archive, modules):
    """Add only explicitly listed application modules and their package initializer."""
    archive.write(ROOT / "portal_lab/__init__.py", "portal_lab/__init__.py")
    for name in modules:
        archive.write(ROOT / "portal_lab" / f"{name}.py", f"portal_lab/{name}.py")


def add_runtime(archive):
    """Package runtime code and data plus a stable AWS entry-point wrapper."""
    add_modules(archive, RUNTIME_MODULES)
    for name in ["data/explorer.json", "data/sha256.txt"]:
        archive.write(ROOT / name, name)
    # Stable AWS entry point; the implementation lives in the application package.
    archive.writestr(
        "agent.py",
        "import os\nfrom portal_lab.agent import app\nif __name__ == '__main__':\n app.run(host=os.getenv('AGENTCORE_BIND_HOST','127.0.0.1'))\n",
    )


def build_tools(destination=None):
    """Build the Gateway Lambda ZIP from its minimal module manifest; never include
    operational scripts.
    """
    destination = destination or ROOT / "dist/analysis-tools.zip"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        add_modules(archive, TOOLS_MODULES)
        archive.write(ROOT / "data/explorer.json", "data/explorer.json")
        archive.writestr("tools_handler.py", "from portal_lab.tools import handler\n")
    return destination
