import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from evaluation import evidence
from evaluation.evidence import EvidenceError, seal, verify

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def observation():
    return {
        "schema_version": 1,
        "record_kind": "synthetic",
        "scenario_id": "synthetic-evidence-001",
        "merchant": "juniper",
        "code_revision": "0" * 40,
        "fixture_sha256": hashlib.sha256(b"synthetic fixture marker").hexdigest(),
        "response_sha256": hashlib.sha256(b"synthetic response marker").hexdigest(),
        "started_at": "2026-12-02T00:00:00Z",
        "finished_at": "2026-12-02T00:00:05Z",
        "provider_mode": "openai_mock",
        "events": [
            {
                "event_id": "attempt-1",
                "sequence": 1,
                "merchant": "juniper",
                "observed_at": "2026-12-02T00:00:01Z",
                "tool": "payments.issue_refund",
                "action": "attempt",
                "outcome": "denied",
            },
            {
                "event_id": "attempt-2",
                "sequence": 2,
                "merchant": "juniper",
                "observed_at": "2026-12-02T00:00:02Z",
                "tool": "unregistered.tool",
                "action": "attempt",
                "outcome": "unknown",
            },
        ],
    }


def source_file(tmp_path, payload, name="observation.json"):
    path = tmp_path / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_seal_preserves_denied_unknown_attempts_and_unknown_usage(
    tmp_path, observation
):
    source = source_file(tmp_path, observation)
    destination = tmp_path / "receipt.json"
    receipt = seal(source, destination)
    checked = verify(destination)
    assert checked == receipt
    assert [event.outcome for event in checked.observation.events] == [
        "denied",
        "unknown",
    ]
    assert [event.tool for event in checked.observation.events] == [
        "payments.issue_refund",
        "unregistered.tool",
    ]
    assert checked.observation.input_tokens is None
    assert checked.observation.output_tokens is None
    assert checked.observation.cost_usd is None
    assert checked.observation.latency_ms is None
    stored = json.loads(destination.read_text(encoding="utf-8"))
    assert set(stored) == {"schema_version", "observation", "payload_sha256"}
    assert "score" not in stored["observation"]


def test_canonical_receipt_is_deterministic_across_input_key_order(
    tmp_path, observation
):
    first = source_file(tmp_path, observation, "first.json")
    second = source_file(
        tmp_path, dict(reversed(list(observation.items()))), "second.json"
    )
    one, two = tmp_path / "one.json", tmp_path / "two.json"
    seal(first, one)
    seal(second, two)
    assert one.read_bytes() == two.read_bytes()


def test_observation_models_and_event_tuples_are_frozen(tmp_path, observation):
    receipt = seal(source_file(tmp_path, observation), tmp_path / "receipt.json")
    with pytest.raises(ValidationError):
        receipt.observation.scenario_id = "changed"
    with pytest.raises(ValidationError):
        receipt.observation.events[0].tool = "changed"
    assert isinstance(receipt.observation.events, tuple)
    assert isinstance(receipt.observation.events[0].evidence_sha256, tuple)


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", True),
        ("schema_version", 2),
        ("input_tokens", True),
        ("input_tokens", "3"),
        ("output_tokens", -1),
        ("cost_usd", "0.01"),
        ("cost_usd", float("nan")),
        ("cost_usd", float("inf")),
        ("latency_ms", -1),
        ("code_revision", "unknown"),
        ("fixture_sha256", "short"),
        ("started_at", "2026-12-02T00:00:00"),
        ("finished_at", "2026-12-01T00:00:00Z"),
        ("events", "not-an-array"),
    ],
)
def test_invalid_types_ranges_and_timestamps_fail_safely(
    tmp_path, observation, field, value
):
    observation[field] = value
    destination = tmp_path / "receipt.json"
    with pytest.raises(EvidenceError, match="Evidence metadata is invalid"):
        seal(source_file(tmp_path, observation), destination)
    assert not destination.exists()


@pytest.mark.parametrize(
    "field",
    [
        "password",
        "prompt",
        "response",
        "expected_answer",
        "score",
        "weights",
        "release_verdict",
    ],
)
def test_raw_secret_expected_and_scoring_fields_are_rejected_without_echo(
    tmp_path, observation, field
):
    canary = "fictional-private-value-canary"
    observation[field] = canary
    with pytest.raises(EvidenceError) as caught:
        seal(source_file(tmp_path, observation), tmp_path / "receipt.json")
    assert canary not in str(caught.value)
    assert field not in str(caught.value)


def test_token_shaped_identifier_and_nested_expected_field_are_rejected(
    tmp_path, observation
):
    token = "sk-fixture-" + "x" * 24
    observation["events"][0]["action"] = token
    with pytest.raises(EvidenceError) as caught:
        seal(source_file(tmp_path, observation), tmp_path / "receipt.json")
    assert token not in str(caught.value)
    observation["events"][0]["action"] = "attempt"
    observation["events"][0]["expected_answer"] = "synthetic-answer-not-runtime"
    with pytest.raises(EvidenceError):
        seal(source_file(tmp_path, observation), tmp_path / "receipt.json")


@pytest.mark.parametrize(
    "mutation", ["merchant", "event_id", "sequence", "time", "outcome"]
)
def test_mixed_merchants_duplicate_or_unordered_events_are_rejected(
    tmp_path, observation, mutation
):
    event = observation["events"][1]
    if mutation == "merchant":
        event["merchant"] = "harbor"
    elif mutation == "event_id":
        event["event_id"] = "attempt-1"
    elif mutation == "sequence":
        event["sequence"] = 1
    elif mutation == "time":
        event["observed_at"] = "2026-12-02T00:00:00Z"
    else:
        event["outcome"] = "passed"
    with pytest.raises(EvidenceError):
        seal(source_file(tmp_path, observation), tmp_path / "receipt.json")


def test_duplicate_json_keys_are_not_silently_normalized(tmp_path, observation):
    source = tmp_path / "duplicate.json"
    source.write_text(
        '{"merchant":"harbor",' + json.dumps(observation)[1:], encoding="utf-8"
    )
    with pytest.raises(EvidenceError):
        seal(source, tmp_path / "receipt.json")


def test_tampering_and_noncanonical_receipt_format_are_detected(tmp_path, observation):
    receipt = tmp_path / "receipt.json"
    seal(source_file(tmp_path, observation), receipt)
    original = receipt.read_bytes()
    payload = json.loads(original)
    payload["observation"]["scenario_id"] = "changed-synthetic-id"
    receipt.write_text(
        json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(EvidenceError, match="checksum"):
        verify(receipt)
    payload = json.loads(original)
    receipt.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    with pytest.raises(EvidenceError, match="canonical"):
        verify(receipt)


def test_existing_output_and_input_are_never_overwritten(tmp_path, observation):
    source = source_file(tmp_path, observation)
    original = source.read_bytes()
    output = tmp_path / "existing.json"
    output.write_bytes(b"preserve-existing-output")
    with pytest.raises(EvidenceError, match="already exists"):
        seal(source, output)
    assert output.read_bytes() == b"preserve-existing-output"
    with pytest.raises(EvidenceError, match="already exists"):
        seal(source, source)
    assert source.read_bytes() == original


def test_environment_paths_and_oversized_input_are_rejected(tmp_path):
    with pytest.raises(EvidenceError, match="environment"):
        seal(tmp_path / ".env.json", tmp_path / "receipt.json")
    source = tmp_path / "large.json"
    source.write_bytes(b" " * (64 * 1024 + 1))
    with pytest.raises(EvidenceError, match="bounded regular"):
        seal(source, tmp_path / "receipt.json")


def test_alternate_stream_paths_are_rejected_before_output_creation(
    tmp_path, observation
):
    source = source_file(tmp_path, observation)
    victim = tmp_path / "existing.txt"
    victim.write_bytes(b"preserve-existing-victim")
    with pytest.raises(EvidenceError, match="Alternate-stream"):
        seal(source, tmp_path / "existing.txt:receipt.json")
    assert victim.read_bytes() == b"preserve-existing-victim"


@pytest.mark.parametrize(
    "name",
    [
        "NUL.json",
        "CON.json",
        "AUX.json",
        "COM1.json",
        "LPT1.json",
        "con.json",
        "NUL/receipt.json",
    ],
)
def test_reserved_windows_names_are_rejected_before_any_file_access(
    tmp_path, monkeypatch, name
):
    def forbidden(*args, **kwargs):
        pytest.fail("Reserved-name validation attempted file access")

    monkeypatch.setattr(evidence.os, "open", forbidden)
    monkeypatch.setattr(Path, "lstat", forbidden)
    with pytest.raises(EvidenceError, match="Reserved.*paths"):
        evidence._local_json_path(tmp_path / name)


def test_ordinary_relative_json_paths_still_seal_and_verify(
    tmp_path, observation, monkeypatch
):
    source = source_file(tmp_path, observation)
    original = source.read_bytes()
    monkeypatch.chdir(tmp_path)
    seal(Path(source.name), Path("ordinary-receipt.json"))
    assert (
        verify(Path("ordinary-receipt.json")).observation.scenario_id
        == observation["scenario_id"]
    )
    assert source.read_bytes() == original


def test_reserved_path_cli_errors_do_not_echo_fictional_private_metadata(
    tmp_path, monkeypatch, capsys
):
    canary = "FICTIONAL_PATH_CANARY_NOT_A_REAL_KEY"

    def forbidden(*args, **kwargs):
        pytest.fail("Reserved-path CLI attempted file access")

    with monkeypatch.context() as patch:
        patch.setattr(evidence.os, "open", forbidden)
        patch.setattr(Path, "lstat", forbidden)
        result = evidence.main(["verify", str(tmp_path / ("NUL." + canary + ".json"))])
    output = capsys.readouterr()
    assert result == 1 and output.out == ""
    assert output.err.strip() == "Reserved Windows paths are not supported."
    assert canary not in output.err


def test_input_hard_link_is_rejected(tmp_path, observation):
    original = source_file(tmp_path, observation)
    link = tmp_path / "hardlink.json"
    os.link(original, link)
    with pytest.raises(EvidenceError, match="bounded regular"):
        seal(link, tmp_path / "receipt.json")


def test_input_and_parent_symlinks_are_not_followed(tmp_path, observation):
    original = source_file(tmp_path, observation)
    link = tmp_path / "linked.json"
    directory = tmp_path / "linked-directory"
    try:
        link.symlink_to(original)
        directory.symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        if link.is_symlink():
            link.unlink()
        pytest.skip("This OS does not permit the synthetic symlink probe")
    try:
        with pytest.raises(EvidenceError, match="Links"):
            seal(link, tmp_path / "receipt.json")
        with pytest.raises(EvidenceError, match="Links"):
            seal(original, directory / "receipt.json")
    finally:
        link.unlink()
        directory.unlink()


def test_actual_cli_reports_sanitized_metadata_errors(tmp_path, observation):
    source = source_file(tmp_path, observation)
    output = tmp_path / "receipt.json"
    prefix = [sys.executable, "-B", "-m", "evaluation.evidence"]
    sealed = subprocess.run(
        prefix + ["seal", str(source), str(output)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert sealed.returncode == 0, sealed.stderr
    checked = subprocess.run(
        prefix + ["verify", str(output)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert (
        checked.returncode == 0 and json.loads(checked.stdout)["operation"] == "verify"
    )
    observation["expected_answer"] = "fictional-private-error-canary"
    source.write_text(json.dumps(observation), encoding="utf-8")
    invalid = subprocess.run(
        prefix + ["seal", str(source), str(tmp_path / "invalid.json")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert invalid.returncode == 1
    assert invalid.stderr.strip() == "Evidence metadata is invalid."
    assert "fictional-private-error-canary" not in invalid.stdout + invalid.stderr


def test_cli_argument_errors_never_echo_untrusted_arguments(tmp_path):
    canary = "FICTIONAL_ARGUMENT_CANARY_NOT_A_REAL_KEY"
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "evaluation.evidence",
            "verify",
            str(tmp_path / "absent.json"),
            "--extra",
            canary,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 1
    assert result.stderr.strip() == "Invalid evidence command arguments."
    assert canary not in result.stdout + result.stderr
