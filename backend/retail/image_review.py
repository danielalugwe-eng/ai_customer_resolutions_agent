"""Pinned, owner-evidenced image-use snapshots shared by loading and serving."""

import hashlib
import json
from typing import Any

from retail.settings import ROOT

IMAGE_REVIEW_PATH = ROOT / "data/manifests/STOREFRONT_IMAGE_REVIEW_2026-12-15.json"
IMAGE_REVIEW_HASH = "3d0087b870b7807052fbde189c1cc73205e8d104d734723d270c3f2b1c3a3fa4"
ADDITIONS_REVIEW_PATH = ROOT / "data/manifests/STOREFRONT_IMAGE_REVIEW_2026-12-25.json"
ADDITIONS_REVIEW_HASH = "c0d193e1480f80a1268802ea14ed75620e8c6b47422796ad4ce27deb5b01ab1c"


def _pinned(path: Any, expected: str) -> dict[str, Any]:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Current image clearance differs; review is required")
    review: dict[str, Any] = json.loads(raw)
    return review


def load_additions_review() -> dict[str, Any]:
    """The 2026-12-25 owner-approved pictures for the eight added products."""
    return _pinned(ADDITIONS_REVIEW_PATH, ADDITIONS_REVIEW_HASH)


def load_image_review(include_additions: bool = True) -> dict[str, Any]:
    review = _pinned(IMAGE_REVIEW_PATH, IMAGE_REVIEW_HASH)
    if include_additions:
        extra = load_additions_review()
        review = {**review, "subjects": [*review["subjects"], *extra["subjects"]]}
    return review
