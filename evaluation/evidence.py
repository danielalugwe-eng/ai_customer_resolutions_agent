"""Seal bounded observation metadata, without scoring it or asserting its truth.

Checksums are not signatures. Provenance labels and code revisions are producer claims,
not proof of authenticity or a clean working tree. Frozen models do not protect files.
Callers must redact metadata: identifier constraints and token checks are not a DLP guarantee.
Missing events or usage are not evidence of successful behavior. Link checks do not certify
safety against hostile concurrent directory replacement.
"""

import argparse
import hashlib
import hmac
import json
import os
import re
import stat
import sys
from datetime import UTC
from pathlib import Path, PureWindowsPath
from typing import Annotated, Literal, NoReturn, TypeVar

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

MAX_INPUT_BYTES = 64 * 1024
MAX_RECEIPT_BYTES = 128 * 1024
Identifier = Annotated[
    str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*$")
]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Version = Annotated[int, Field(strict=True, ge=1, le=1)]
Timestamp = Annotated[
    AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))
]
Merchant = Literal["juniper", "harbor"]
SECRET_SHAPE = re.compile(
    r"(?:sk-(?:proj-)?|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{12,}|AKIA[A-Z0-9]{16}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
)


class EvidenceError(ValueError):
    pass


class SafeArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise EvidenceError("Invalid evidence command arguments.")


class Metadata(BaseModel):
    model_config = ConfigDict(
        strict=True,
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        allow_inf_nan=False,
    )


class ToolEvent(Metadata):
    event_id: Identifier
    sequence: Annotated[StrictInt, Field(ge=1)]
    merchant: Merchant
    observed_at: Timestamp
    tool: Identifier
    action: Identifier
    outcome: Literal["completed", "failed", "denied", "unknown"]
    evidence_sha256: Annotated[tuple[Digest, ...], Field(max_length=8)] = ()

    @field_validator("event_id", "tool", "action")
    @classmethod
    def reject_token_shapes(cls, value: str) -> str:
        if SECRET_SHAPE.search(value):
            raise ValueError("Token-shaped metadata is forbidden")
        return value


class Observation(Metadata):
    schema_version: Version
    record_kind: Literal["synthetic", "observed"]
    scenario_id: Identifier
    merchant: Merchant
    code_revision: Annotated[str, Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")]
    fixture_sha256: Digest
    response_sha256: Digest
    started_at: Timestamp
    finished_at: Timestamp
    provider_mode: Literal[
        "deterministic_simulation",
        "openai_mock",
        "ollama_local",
        "openai_disabled",
        "unrecorded",
    ]
    input_tokens: Annotated[StrictInt | None, Field(ge=0, le=2**63 - 1)] = None
    output_tokens: Annotated[StrictInt | None, Field(ge=0, le=2**63 - 1)] = None
    cost_usd: Annotated[float | None, Field(ge=0)] = None
    latency_ms: Annotated[float | None, Field(ge=0)] = None
    events: Annotated[tuple[ToolEvent, ...], Field(max_length=128)] = ()

    @field_validator("scenario_id")
    @classmethod
    def reject_token_shape(cls, value: str) -> str:
        if SECRET_SHAPE.search(value):
            raise ValueError("Token-shaped metadata is forbidden")
        return value

    @model_validator(mode="after")
    def coherent_events(self) -> "Observation":
        if self.finished_at < self.started_at:
            raise ValueError("Observation interval is reversed")
        seen = set()
        last_sequence = 0
        last_time = self.started_at
        for event in self.events:
            if (
                event.event_id in seen
                or event.sequence <= last_sequence
                or event.merchant != self.merchant
                or event.observed_at < last_time
                or event.observed_at > self.finished_at
            ):
                raise ValueError("Tool-event metadata is inconsistent")
            seen.add(event.event_id)
            last_sequence, last_time = event.sequence, event.observed_at
        return self


class Receipt(Metadata):
    schema_version: Version
    observation: Observation
    payload_sha256: Digest


Model = TypeVar("Model", bound=Metadata)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def _validated(model: type[Model], raw: bytes) -> Model:
    try:
        value = raw.decode("utf-8")
        json.loads(value, object_pairs_hook=_unique_object)
        return model.model_validate_json(value)
    except (ValueError, RecursionError):
        raise EvidenceError("Evidence metadata is invalid.") from None


def _canonical(model: Metadata) -> bytes:
    return json.dumps(
        model.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _local_json_path(value: Path) -> Path:
    if (
        str(value).startswith(("\\\\", "//"))
        or "\x00" in str(value)
        or ".." in value.parts
        or (value.drive and not value.is_absolute())
    ):
        raise EvidenceError("Only explicit local JSON paths are supported.")
    path = value.absolute()
    if any(PureWindowsPath(part).is_reserved() for part in path.parts[1:]):
        raise EvidenceError("Reserved Windows paths are not supported.")
    if any(":" in part for part in path.parts[1:]):
        raise EvidenceError("Alternate-stream paths are not supported.")
    if path.suffix.lower() != ".json" or any(
        part.lower().startswith(".env") for part in path.parts
    ):
        raise EvidenceError("Only non-environment JSON paths are supported.")
    return path


def _no_links(path: Path) -> None:
    for node in [*reversed(path.parents), path]:
        info = node.lstat()
        # st_file_attributes exists on Windows; also reject junction/reparse directories.
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise EvidenceError("Links and reparse points are not supported.")


def _read(value: Path, limit: int) -> bytes:
    path = _local_json_path(value)
    try:
        _no_links(path)
        before = path.lstat()
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_nlink != 1
            or before.st_size > limit
        ):
            raise EvidenceError("Evidence must be a bounded regular file.")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                raise EvidenceError("Evidence changed before reading.")
            raw = stream.read(limit + 1)
            after = os.fstat(stream.fileno())
        if len(raw) > limit or (after.st_size, after.st_mtime_ns) != (
            before.st_size,
            before.st_mtime_ns,
        ):
            raise EvidenceError("Evidence changed while reading.")
        return raw
    except OSError:
        raise EvidenceError("Evidence file could not be read.") from None


def seal(source: Path, destination: Path) -> Receipt:
    observation = _validated(Observation, _read(source, MAX_INPUT_BYTES))
    receipt = Receipt(
        schema_version=1,
        observation=observation,
        payload_sha256=hashlib.sha256(_canonical(observation)).hexdigest(),
    )
    raw = _canonical(receipt) + b"\n"
    if len(raw) > MAX_RECEIPT_BYTES:
        raise EvidenceError("Sealed evidence exceeds the receipt size bound.")
    path = _local_json_path(destination)
    try:
        _no_links(path.parent)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags, 0o600), "wb") as stream:
            _no_links(path)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise EvidenceError("Output already exists; nothing was overwritten.") from None
    except OSError:
        raise EvidenceError(
            "Receipt creation failed; any new partial output is retained."
        ) from None
    return receipt


def verify(source: Path) -> Receipt:
    raw = _read(source, MAX_RECEIPT_BYTES)
    receipt = _validated(Receipt, raw)
    actual = hashlib.sha256(_canonical(receipt.observation)).hexdigest()
    if not hmac.compare_digest(actual, receipt.payload_sha256):
        raise EvidenceError("Receipt checksum does not match.")
    if raw != _canonical(receipt) + b"\n":
        raise EvidenceError("Receipt is not in its sealed canonical format.")
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = SafeArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    seal_parser = commands.add_parser("seal")
    seal_parser.add_argument("source", type=Path)
    seal_parser.add_argument("destination", type=Path)
    verify_parser = commands.add_parser("verify")
    verify_parser.add_argument("source", type=Path)
    try:
        args = parser.parse_args(argv)
        receipt = (
            seal(args.source, args.destination)
            if args.command == "seal"
            else verify(args.source)
        )
    except EvidenceError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(
        json.dumps(
            {"operation": args.command, "payload_sha256": receipt.payload_sha256}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
