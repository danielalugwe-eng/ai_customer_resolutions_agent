"""Capture this workstream's test evidence without exporting local credentials."""

import argparse
import json
import os
import subprocess
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = Path(__file__).resolve().parent / "evidence"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--cwd", type=Path, default=ROOT)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.label.replace("_", "").isalnum() or not args.command:
        parser.error("A simple label and command are required")
    command = args.command[1:] if args.command[0] == "--" else args.command
    secrets = []
    for key, value in dotenv_values(ROOT / ".local/m1.env").items():
        if value and "URL" in key:
            password = make_url(value).password
            if password:
                secrets.append(password)
        elif value and key == "APP_SECRET":
            secrets.append(value)
    values = json.loads(
        (ROOT / ".local/postgresql-private.json").read_text(encoding="utf-8")
    )
    secrets.extend(
        value for value in values.values() if isinstance(value, str) and len(value) > 12
    )
    result = subprocess.run(
        command,
        cwd=args.cwd,
        env=os.environ,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=360,
        check=False,
    )
    output = result.stdout + result.stderr
    for value in secrets:
        output = output.replace(value, "[REDACTED]")
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    for report in EVIDENCE.glob("*.xml"):
        original = report.read_text(encoding="utf-8")
        cleaned = original
        for value in secrets:
            cleaned = cleaned.replace(value, "[REDACTED]")
        if cleaned != original:
            report.write_text(cleaned, encoding="utf-8")
    (EVIDENCE / (args.label + ".txt")).write_text(output, encoding="utf-8")
    (EVIDENCE / (args.label + ".json")).write_text(
        json.dumps(
            {"command": command, "cwd": str(args.cwd), "exit_code": result.returncode},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(output)
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
