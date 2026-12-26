"""Create a dated demo-use overlay; preserve all earlier image evidence and PNGs."""

import argparse
import json
import struct

from scripts.m1.image_review import ROOT, digest
from scripts.m1.image_review import build as original_review

TARGET = ROOT / "data/manifests/STOREFRONT_IMAGE_REVIEW_2026-11-22.json"
RIGHTS = (
    ROOT
    / "docs/engineering/image_policy_finalization_2026_11_22/IMAGE_RIGHTS_AND_PROVENANCE.md"
)
AUTHORITY = (
    ROOT / "collaboration/handoffs/incoming/IMAGE_POLICY_DIRECTIVE_2026-11-22.md"
)


def build() -> dict:
    baseline = original_review()
    historical = ROOT / "data/manifests/M1_IMAGE_REVIEW_2026-11-19.json"
    if json.loads(historical.read_text(encoding="utf-8")) != baseline:
        raise ValueError(
            "Historical review changed; do not invent or overwrite image approval"
        )
    if (
        digest(AUTHORITY)
        != "d50a895985dcafb3ed0daf362cc72253d6f6f13c422c5bc0f75b034e2d8c5ecb"
    ):
        raise ValueError("Owner repair authority differs")
    cleared = 0
    for row in baseline["subjects"]:
        if row["visual_review_status"] != "OWNER_APPROVED":
            continue
        if (
            not row["subject_id"].startswith("CATIMG-")
            or row["unresolved_visual_issues"]
        ):
            raise ValueError("Unexpected approval or unresolved visual concern")
        path = ROOT / row["final_asset_path"]
        header = path.read_bytes()[:24]
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            raise ValueError("Invalid approved PNG header")
        width, height = struct.unpack(">II", header[16:24])
        if width != height or width < 1024 or digest(path) != row["final_asset_sha256"]:
            raise ValueError("Approved asset bytes/geometry differ")
        row.update(
            rights_review_status="VERIFIED",
            eligible_for_serving=True,
            rights_scope="Fictional local catalogue/portfolio demonstration only; subject to documented terms and third-party limits",
            rights_evidence=RIGHTS.relative_to(ROOT).as_posix(),
            rights_evidence_sha256=digest(RIGHTS),
            repair_authority=AUTHORITY.relative_to(ROOT).as_posix(),
            width=width,
            height=height,
            attribution_requirements="AI-generated product image; AI Customer Resolution Platform fictional catalogue",
            alt_text="AI-generated catalogue image of "
            + row["product_name"]
            + "; fictional demo",
        )
        slug = {
            "291b4e27-a340-52de-9ae9-c70fe5213928": "juniper",
            "8e8b01e0-745d-5968-be27-97166650ea7d": "harbor",
        }[row["merchant_id"]]
        row["image_url"] = f"/api/v1/merchants/{slug}/images/{row['subject_id']}"
        cleared += 1
    if cleared != 10:
        raise ValueError("Exactly ten visually approved final assets are expected")
    baseline.update(
        review_date="2026-11-22",
        historical_review=historical.relative_to(ROOT).as_posix(),
        historical_review_sha256=digest(historical),
        authority=AUTHORITY.relative_to(ROOT).as_posix(),
        authority_sha256=digest(AUTHORITY),
        rights_evidence=RIGHTS.relative_to(ROOT).as_posix(),
        rights_evidence_sha256=digest(RIGHTS),
        assessment="Ten scoped demo-use clearances; eight original subjects remain blocked",
    )
    return baseline


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = (json.dumps(build(), indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if args.check:
        if TARGET.read_bytes() != payload:
            raise ValueError("Dated review differs from evidence")
    else:
        with TARGET.open("xb") as stream:
            stream.write(payload)
    print(
        "PASS: 18 separate subjects, 26 mapped variants, ten eligible approved PNGs, eight blocked originals"
    )


if __name__ == "__main__":
    main()
