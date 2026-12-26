"""Prepare deterministic workload profiles without generating load or changing data."""

import hashlib
import json
from pathlib import Path

from retail.seed import SOURCE_HASH


def prepare_profiles() -> dict:
    path = (
        Path(__file__).resolve().parents[1] / "data/synthetic/retail_catalogue_18.json"
    )
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_HASH:
        raise ValueError("Approved synthetic baseline differs")
    tables = json.loads(raw)["tables"]
    counts = {name: len(rows) for name, rows in tables.items()}
    return {
        "record_kind": "synthetic_workload_profiles_only",
        "baseline_sha256": SOURCE_HASH,
        "baseline_record_counts": counts,
        "generation_executed": False,
        "load_executed": False,
        "profiles": [
            {
                "volume_multiplier": factor,
                "merchant_count": counts["merchants"],
                "target_records_by_table": {
                    name: count if name == "merchants" else count * factor
                    for name, count in counts.items()
                },
                "fixture_seed": 20261206,
                "tenant_strategy": "Keep two merchants; scale each tenant's linked synthetic records independently",
                "identifier_strategy": "Namespaced deterministic IDs and unique per-replica SKUs/references; preserve original baseline IDs",
                "concurrency": None,
                "duration_seconds": None,
                "request_rate": None,
                "resource_abort_ceilings": None,
                "acceptance_latency_thresholds": None,
                "external_provider": "owned fake transport only",
                "status": "PENDING_TARGET_AND_CAPACITY_APPROVAL",
            }
            for factor in (1, 10, 100)
        ],
        "limitations": [
            "Target counts are preparation profiles, not generated records or measured performance.",
            "Real fixture expansion must validate every relationship before use.",
            "Only isolated disposable targets; no development database or paid provider load.",
            "100x is a stress experiment, not a supported-capacity guarantee.",
        ],
    }


def main() -> int:
    print(json.dumps(prepare_profiles(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
