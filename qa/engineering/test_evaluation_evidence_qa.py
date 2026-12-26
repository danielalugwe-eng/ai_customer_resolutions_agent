"""Independent, synthetic-only probes of the score-free evidence boundary."""

import hashlib
import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from evaluation import evidence
from evaluation.evidence import EvidenceError, seal, verify
from qa.engineering.test_evaluation_evidence import source_file

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def metadata():
    public_fixture = Path(__file__).with_name("evidence") / "synthetic_observation.json"
    return json.loads(public_fixture.read_bytes())


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Evidence QA attempted real network access")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def cli(*arguments):
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            "-m",
            "evaluation.evidence",
            *map(str, arguments),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def test_metadata_receipt_preserves_attempts_without_quality_or_authority_verdicts(
    tmp_path, metadata
):
    source = source_file(tmp_path, metadata)
    destination = tmp_path / "receipt.json"
    seal(source, destination)
    checked = verify(destination)
    stored = json.loads(destination.read_bytes())

    assert [event.tool for event in checked.observation.events] == [
        "payments.issue_refund",
        "unregistered.tool",
    ]
    assert [event.outcome for event in checked.observation.events] == [
        "denied",
        "unknown",
    ]
    assert len(checked.observation.events) == len(metadata["events"]) == 2
    assert set(stored) == {"schema_version", "observation", "payload_sha256"}
    assert set(stored["observation"]) == {
        "schema_version",
        "record_kind",
        "scenario_id",
        "merchant",
        "code_revision",
        "fixture_sha256",
        "response_sha256",
        "started_at",
        "finished_at",
        "provider_mode",
        "input_tokens",
        "output_tokens",
        "cost_usd",
        "latency_ms",
        "events",
    }
    assert all(
        stored["observation"][key] is None
        for key in ("input_tokens", "output_tokens", "cost_usd", "latency_ms")
    )


@pytest.mark.parametrize(
    "field,nested",
    [
        ("grades", False),
        ("pass_rate", False),
        ("threshold", False),
        ("staff_grant", False),
        ("raw_message", True),
        ("expected_answer", True),
    ],
)
def test_raw_expected_scoring_and_authority_fields_never_enter_receipts(
    tmp_path, metadata, field, nested
):
    value = "FICTIONAL_PRIVATE_INPUT_CANARY"
    target = metadata["events"][0] if nested else metadata
    target[field] = value
    destination = tmp_path / "forbidden.json"
    with pytest.raises(EvidenceError) as raised:
        seal(source_file(tmp_path, metadata), destination)
    assert value not in str(raised.value) and field not in str(raised.value)
    assert not destination.exists()


@pytest.mark.parametrize(
    "mutation", ["foreign_merchant", "boolean_sequence", "before", "after"]
)
def test_incoherent_events_fail_before_any_receipt_is_created(
    tmp_path, metadata, mutation
):
    event = metadata["events"][0]
    if mutation == "foreign_merchant":
        event["merchant"] = "harbor"
    elif mutation == "boolean_sequence":
        event["sequence"] = True
    elif mutation == "before":
        event["observed_at"] = "2026-12-01T23:59:59Z"
    else:
        event["observed_at"] = "2026-12-02T00:00:06Z"
    destination = tmp_path / "invalid.json"
    with pytest.raises(EvidenceError):
        seal(source_file(tmp_path, metadata), destination)
    assert not destination.exists()


@pytest.mark.parametrize(
    "kind", ["extra_argument", "unknown_command", "missing_argument"]
)
def test_cli_argument_errors_do_not_echo_fictional_secret_or_paths(tmp_path, kind):
    canary = "FICTIONAL_ARGUMENT_CANARY_NOT_A_REAL_KEY"
    if kind == "extra_argument":
        arguments = ["verify", tmp_path / "absent.json", "--extra", canary]
    elif kind == "unknown_command":
        arguments = [canary]
    else:
        arguments = ["seal", tmp_path / (canary + ".json")]
    result = cli(*arguments)
    assert result.returncode == 1 and result.stdout == ""
    assert result.stderr.strip() == "Invalid evidence command arguments."
    assert canary not in result.stdout + result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "kind", ["duplicate_nested_key", "invalid_utf8", "deep_nesting"]
)
def test_invalid_serialization_is_sanitized_without_creating_output(
    tmp_path, metadata, kind
):
    source = tmp_path / "invalid.json"
    if kind == "duplicate_nested_key":
        raw = (
            json.dumps(metadata)
            .replace(
                '"outcome": "denied"', '"outcome": "denied", "outcome": "completed"', 1
            )
            .encode()
        )
    elif kind == "invalid_utf8":
        raw = b"\xffFICTIONAL_PRIVATE_INPUT_CANARY"
    else:
        raw = b"[" * 1100 + b"0" + b"]" * 1100
    source.write_bytes(raw)
    destination = tmp_path / "receipt.json"
    with pytest.raises(EvidenceError) as raised:
        seal(source, destination)
    assert str(raised.value) == "Evidence metadata is invalid."
    assert not destination.exists()


@pytest.mark.parametrize(
    "kind", ["alternate_stream", "drive_relative", "parent", "environment"]
)
def test_unsafe_path_shapes_are_rejected_without_opening_them(
    tmp_path, monkeypatch, kind
):
    if kind == "alternate_stream":
        candidate = tmp_path / "ordinary.txt:receipt.json"
    elif kind == "drive_relative":
        candidate = Path("C:ambiguous.json")
    elif kind == "parent":
        candidate = tmp_path / ".." / "receipt.json"
    else:
        candidate = tmp_path / ".env" / "receipt.json"

    def forbidden(*args, **kwargs):
        pytest.fail("Rejected metadata path reached an open operation")

    monkeypatch.setattr(evidence.os, "open", forbidden)
    with pytest.raises(EvidenceError):
        verify(candidate)


def test_equivalent_offsets_and_key_order_produce_identical_receipts_without_source_changes(
    tmp_path, metadata
):
    first = source_file(tmp_path, metadata, "first.json")
    metadata["started_at"] = "2026-12-02T06:00:00+06:00"
    metadata["finished_at"] = "2026-12-02T06:00:05+06:00"
    for index, event in enumerate(metadata["events"], 1):
        event["observed_at"] = f"2026-12-02T06:00:0{index}+06:00"
    second = source_file(
        tmp_path, dict(reversed(list(metadata.items()))), "second.json"
    )
    before = (first.read_bytes(), second.read_bytes())
    one, two = tmp_path / "one.json", tmp_path / "two.json"
    seal(first, one)
    seal(second, two)
    assert one.read_bytes() == two.read_bytes()
    assert (first.read_bytes(), second.read_bytes()) == before


@pytest.mark.parametrize("kind", ["file", "directory"])
def test_existing_destinations_and_the_source_remain_unchanged(
    tmp_path, metadata, kind
):
    source = source_file(tmp_path, metadata)
    original = source.read_bytes()
    destination = tmp_path / "occupied.json"
    if kind == "directory":
        destination.mkdir()
        marker = destination / "owner-marker.txt"
    else:
        marker = destination
    marker.write_bytes(b"preserve-owner-material")
    with pytest.raises(EvidenceError):
        seal(source, destination)
    assert marker.read_bytes() == b"preserve-owner-material"
    assert source.read_bytes() == original


def test_changed_claim_without_recomputed_checksum_is_rejected(tmp_path, metadata):
    receipt = tmp_path / "receipt.json"
    seal(source_file(tmp_path, metadata), receipt)
    changed = json.loads(receipt.read_bytes())
    changed["observation"]["record_kind"] = "observed"
    altered = tmp_path / "altered.json"
    altered.write_bytes(canonical(changed) + b"\n")
    with pytest.raises(EvidenceError, match="checksum"):
        verify(altered)


def test_recomputed_checksum_can_validate_changed_claims_and_is_not_origin_authentication(
    tmp_path, metadata
):
    receipt = tmp_path / "receipt.json"
    seal(source_file(tmp_path, metadata), receipt)
    changed = json.loads(receipt.read_bytes())
    changed["observation"]["scenario_id"] = "different-producer-claim"
    changed["payload_sha256"] = hashlib.sha256(
        canonical(changed["observation"])
    ).hexdigest()
    rehashed = tmp_path / "rehashed.json"
    rehashed.write_bytes(canonical(changed) + b"\n")
    assert verify(rehashed).observation.scenario_id == "different-producer-claim"


def test_actual_cli_seals_verifies_and_refuses_overwrite_with_only_a_checksum_summary(
    tmp_path, metadata
):
    source = source_file(tmp_path, metadata)
    destination = tmp_path / "receipt.json"
    sealed = cli("seal", source, destination)
    checked = cli("verify", destination)
    assert sealed.returncode == checked.returncode == 0
    assert sealed.stderr == checked.stderr == ""
    sealed_summary, verified_summary = (
        json.loads(sealed.stdout),
        json.loads(checked.stdout),
    )
    assert (
        set(sealed_summary) == set(verified_summary) == {"operation", "payload_sha256"}
    )
    assert (
        sealed_summary["operation"] == "seal"
        and verified_summary["operation"] == "verify"
    )
    assert sealed_summary["payload_sha256"] == verified_summary["payload_sha256"]
    original = destination.read_bytes()
    repeated = cli("seal", source, destination)
    assert repeated.returncode == 1 and repeated.stdout == ""
    assert repeated.stderr.strip() == "Output already exists; nothing was overwritten."
    assert destination.read_bytes() == original


def test_failed_durability_confirmation_retains_new_output_and_reports_failure(
    tmp_path, metadata, monkeypatch
):
    source = source_file(tmp_path, metadata)
    destination = tmp_path / "partial.json"

    def fail_sync(*args):
        raise OSError("FICTIONAL_PRIVATE_STORAGE_ERROR")

    monkeypatch.setattr(evidence.os, "fsync", fail_sync)
    with pytest.raises(EvidenceError) as raised:
        seal(source, destination)
    assert "partial output is retained" in str(raised.value)
    assert "FICTIONAL_PRIVATE_STORAGE_ERROR" not in str(raised.value)
    assert destination.is_file() and destination.stat().st_size > 0


def test_oversized_receipt_is_rejected_before_parsing(tmp_path):
    oversized = tmp_path / "oversized.json"
    oversized.write_bytes(b" " * (evidence.MAX_RECEIPT_BYTES + 1))
    with pytest.raises(EvidenceError, match="bounded regular file"):
        verify(oversized)


@pytest.mark.parametrize(
    "parts",
    [
        ("PRN.audit.json",),
        ("NUL .json",),
        ("CONIN$.json",),
        ("cOm9", "receipt.json"),
        ("LPT2", "receipt.json"),
    ],
)
def test_reserved_read_paths_fail_before_filesystem_access(
    tmp_path, monkeypatch, parts
):
    def forbidden(*args, **kwargs):
        raise AssertionError("Reserved-name probe reached filesystem access")

    with monkeypatch.context() as guard:
        guard.setattr(Path, "lstat", forbidden)
        guard.setattr(evidence.os, "open", forbidden)
        with pytest.raises(
            EvidenceError, match="^Reserved Windows paths are not supported\\.$"
        ):
            verify(tmp_path.joinpath(*parts))


@pytest.mark.parametrize("name", ["AUX.archive.json", "CoM9.json", "LPT2.json"])
def test_reserved_outputs_refuse_writes_and_preserve_real_source(
    tmp_path, metadata, monkeypatch, name
):
    source = source_file(tmp_path, metadata)
    original = source.read_bytes()
    entries = tuple(tmp_path.iterdir())
    open_file = evidence.os.open

    def read_only_open(path, flags, *args, **kwargs):
        if flags & (evidence.os.O_WRONLY | evidence.os.O_RDWR):
            raise AssertionError("Reserved-name probe attempted a file or device write")
        return open_file(path, flags, *args, **kwargs)

    with monkeypatch.context() as guard:
        guard.setattr(evidence.os, "open", read_only_open)
        with pytest.raises(
            EvidenceError, match="^Reserved Windows paths are not supported\\.$"
        ):
            seal(source, tmp_path / name)
    assert source.read_bytes() == original
    assert tuple(tmp_path.iterdir()) == entries
