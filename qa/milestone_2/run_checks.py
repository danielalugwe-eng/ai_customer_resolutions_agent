"""Capture test evidence without exporting private connection values."""

import argparse
import json
import os
import subprocess
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--cwd", type=Path, default=ROOT)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.label.replace("_", "").isalnum() or not args.command:
        parser.error("A simple evidence label and executable command are required")
    command = args.command[1:] if args.command[0] == "--" else args.command
    secrets = []
    for name, value in dotenv_values(ROOT / ".local/m1.env").items():
        if value and "URL" in name:
            password = make_url(value).password
            if password:
                secrets.append(password)
        elif value and name == "APP_SECRET":
            secrets.append(value)
    result = subprocess.run(
        command,
        cwd=args.cwd,
        env=os.environ,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=300,
    )
    output = result.stdout + result.stderr
    for secret in secrets:
        output = output.replace(secret, "[REDACTED]")
    evidence = ROOT / "qa/milestone_2/evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    for report in evidence.glob("*.xml"):
        original = report.read_text(encoding="utf-8")
        redacted = original
        for secret in secrets:
            redacted = redacted.replace(secret, "[REDACTED]")
        if redacted != original:
            report.write_text(redacted, encoding="utf-8")
    (evidence / (args.label + ".txt")).write_text(output, encoding="utf-8")
    (evidence / (args.label + ".json")).write_text(
        json.dumps(
            {"command": command, "cwd": str(args.cwd), "exit_code": result.returncode}, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    print(output)
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
