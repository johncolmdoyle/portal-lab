"""One entry point for common tasks. Run: python portal.py --help."""

import argparse, subprocess, sys
from pathlib import Path

COMMANDS = {
    "run": ("local.run", "Start the local UI and agent (no deployment)"),
    "test": ("unittest", "Run the automated tests (no AWS calls)"),
    "configure": ("ops.configure", "Write your ignored deployment configuration"),
    "build": ("ops.build.runtime", "Build the Linux ARM64 runtime ZIP (no deployment)"),
    "bootstrap": (
        "ops.infra.bootstrap_stack",
        "Provision AWS infrastructure using administrator credentials",
    ),
    "deploy": (
        "ops.deploy.release",
        "Release application code to the configured AWS stack",
    ),
    "smoke": (
        "ops.smoke",
        "Exercise the live HTTPS analyst; uses Bedrock and marks traffic as testing",
    ),
    "usage": ("ops.usage", "Read the private visitor report using AWS credentials"),
}


def main():
    "Dispatch a named task to its module with the same interpreter and repository root. Forward additional arguments without importing provisioning scripts."
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Extra arguments are forwarded to the selected command.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "command",
        choices=COMMANDS,
        help="; ".join(f"{k}: {v[1]}" for k, v in COMMANDS.items()),
    )
    args = parser.parse_args(sys.argv[1:2])
    extra = sys.argv[2:]
    if args.command == "test":
        extra = ["discover", "-s", "tests", *extra]
    return subprocess.call(
        [sys.executable, "-m", COMMANDS[args.command][0], *extra],
        cwd=Path(__file__).resolve().parent,
    )


if __name__ == "__main__":
    raise SystemExit(main())
