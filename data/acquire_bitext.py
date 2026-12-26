"""Download public data and provenance only; standard library, no model calls."""
from pathlib import Path
import argparse
import collections
import csv
import hashlib
import io
import json
import re
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
PINNED_GITHUB = "72ea2203180d14a416b579c657033ecd21e59a11"
PINNED_HF = "430d1a89bd93bd1fa23c16f29dd53e73f0087443"
PINNED_SHA256 = "6f81102b0100b97b8468eb04368033a23206bf1fde9d53500d5806ec1001a434"


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "customer-resolution-readiness/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Explicitly inspect latest upstream revisions and replace local acquisition/provenance")
    args = parser.parse_args()
    revision = "main" if args.refresh else PINNED_GITHUB
    metadata_url = f"https://api.github.com/repos/bitext/customer-support-llm-chatbot-training-dataset/commits/{revision}"
    commit_data = fetch(metadata_url)
    commit = json.loads(commit_data)["sha"]
    if not args.refresh:
        assert commit == PINNED_GITHUB, "Unexpected upstream commit"
    base = f"https://raw.githubusercontent.com/bitext/customer-support-llm-chatbot-training-dataset/{commit}/"
    license_bytes = fetch(base + "LICENSE.txt")
    assert b"Community Data License Agreement" in license_bytes and b"Sharing" in license_bytes
    # License checked before downloading the CSV. Preserve provider credits and terms.
    filename = "Bitext_Sample_Customer_Support_Training_Dataset_27K_responses-v11.csv"
    raw = fetch(base + "data/" + filename)
    if not args.refresh:
        assert hashlib.sha256(raw).hexdigest() == PINNED_SHA256, "Pinned CSV checksum mismatch"
    hf_url = "https://huggingface.co/api/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset"
    if not args.refresh:
        hf_url += "/revision/" + PINNED_HF
    hf = fetch(hf_url)
    if not args.refresh:
        assert json.loads(hf)["sha"] == PINNED_HF, "Unexpected Hugging Face revision"
    folder = ROOT / "external" / "bitext"
    save(folder / "LICENSE.txt", license_bytes)
    save(folder / "README.upstream.md", fetch(base + "README.md"))
    save(folder / filename, raw)
    save(ROOT / "manifests" / "bitext_commit.json", commit_data)
    save(ROOT / "manifests" / "bitext_huggingface.json", hf)
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    columns = list(rows[0])
    assert set(columns) == {"flags", "instruction", "category", "intent", "response"}
    lengths = {}
    for column in ["instruction", "response"]:
        values = sorted(len(row[column]) for row in rows)
        lengths[column] = {"min": values[0], "p50": values[len(values)//2], "p95": values[int(len(values)*.95)], "max": values[-1], "unit": "Unicode characters, not tokens"}
    normalized = [re.sub(r"\W+", " ", row["instruction"].lower()).strip() for row in rows]
    profile = {
        "rows": len(rows), "columns": columns,
        "categories": dict(sorted(collections.Counter(r["category"] for r in rows).items())),
        "intents": dict(sorted(collections.Counter(r["intent"] for r in rows).items())),
        "empty_cells": {c: sum(not r[c].strip() for r in rows) for c in columns},
        "exact_duplicate_rows": len(rows)-len({tuple(r[c] for c in columns) for r in rows}),
        "exact_duplicate_instructions": len(rows)-len({r["instruction"] for r in rows}),
        "normalized_duplicate_instructions": len(rows)-len(set(normalized)),
        "placeholder_instruction_rows": sum("{{" in r["instruction"] for r in rows),
        "replacement_character_rows": sum(any("\ufffd" in r[c] for c in columns) for r in rows),
        "lengths": lengths,
        "split": "No split created. Dataset has no reliable event timestamps. Group near-duplicate/template families before any train/test split; chronological splits apply to synthetic business events, not invented timestamps on this dataset.",
        "limitations": "Normalization only detects a subset of lexical duplicates; no semantic deduplication or private-data certification performed. Responses are language examples, never authoritative policy or action evidence."
    }
    manifest = {
        "provider": "Bitext Innovations", "source_kind": "public_language_dataset",
        "access_date": datetime.now(ZoneInfo("America/Chicago")).date().isoformat(), "github_commit": commit,
        "source_url": base+"data/"+filename, "license_url": base+"LICENSE.txt",
        "license": "CDLA-Sharing-1.0", "hf_sha": json.loads(hf)["sha"],
        "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
        "local_file": str((folder / filename).relative_to(ROOT.parent)).replace("\\", "/"),
        "permitted_use": "Study, analysis, evaluation and computational use under license. If publishing received/enhanced data preserve attribution, license and change notices; Results are treated separately by section 3.5. No application training performed."
    }
    for name, obj in [("bitext.json",manifest),("bitext_profile.json",profile)]:
        save(ROOT/"manifests"/name, (json.dumps(obj,indent=2,ensure_ascii=False)+"\n").encode())
    print(json.dumps({"manifest":manifest,"profile":profile},indent=2))


if __name__ == "__main__":
    main()
