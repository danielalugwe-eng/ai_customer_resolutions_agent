# Preparation data

Requirements: PROJECT_MASTER sections 10, 15, 16; D06, D08, D09, D12, D17, D18, D21. No application features or third-party executable code are installed here.

Run from project root with Python 3.12 (standard library only):

```powershell
python data/acquire_bitext.py
python data/generate_synthetic.py
python data/verify_preparation.py
```

Acquisition defaults to the recorded immutable GitHub commit `72ea2203180d14a416b579c657033ecd21e59a11` and Hugging Face metadata revision `430d1a89bd93bd1fa23c16f29dd53e73f0087443`. It checks the license before downloading CSV, verifies its pinned SHA256, and profiles the bytes. It fails rather than silently falling back to latest if pinned evidence is unavailable. Acquisition requires network access; synthetic generation and verification are offline.

Only `python data/acquire_bitext.py --refresh` requests latest upstream revisions and replaces the local dataset/provenance. Review its license, changed hashes, profile and report before treating a refreshed dataset as approved; refresh does not alter the script's original reproducibility pins. The access date reflects the actual run date in America/Chicago. Ordinary reruns retain the original revisions and dataset hash.

`external/bitext/` is provider data under its own preserved CDLA-Sharing-1.0 license and attribution, separate from `synthetic/`. Do not merge these sources into supposedly genuine linked business records. Preserve source credit and license if redistributing the public data. No public dataset was used to generate fictional customers.

Synthetic records use UUIDv5 identities, seed 20261110, a frozen clock, integer USD cents, fictional names and `example.invalid` addresses. They include two merchants, three customer/order journeys per merchant, product categories, inventory, carts, snapshots of purchase prices, simulated payments/shipping, returns, pending refund approvals, conversations, cases, evidence, notifications, and explicitly fictional action traces. Prices intentionally differ between catalogue and purchases. There are no issued refunds or actual model metrics. Policy windows/cutoffs are fixture parameters, not approved store policy.

All fixtures here are **developer-visible**, not held out. Never give a future customer-support agent access to all tenants' seed file, manifests, expected states or the development filesystem. Held-out scenarios/answers must be generated and stored by the independent evaluation runner under separate credentials and storage outside the support-agent runtime, with only customer-visible prompts and scoped tools exposed. That isolation has not been implemented or tested. Static files do not enforce permissions.

Reports: `docs/research/DATA_REPORT.md`; actual preparation output: `manifests/preparation_checks.json`. Human reproduction: run generation, inspect that headphones and laptop remain separate order items, and confirm refunds are pending, then run the corruption checks. No application behavioral result is implied by a preparation PASS.

## Catalogue image preparation update

The first product inventory snapshot is preserved in exports/archive/2026-11-10-before-visual-approval.zip with hash evidence. `python data/export_product_images.py` reproduces that historical blocked packet; it intentionally refuses the different current files. Do not delete current exports or a progressed manifest to force the old exporter to run. Source products/variants and the fixture generator are unchanged.

[Approved visual record](exports/APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md) now records V01–V08 APPROVED and image sharing SEPARATE. `python data/apply_approved_visuals.py` applies/reproduces the current approved packet, retaining original source columns and separate approved attributes. Eight products/variants across two merchants map to eight READY_FOR_GENERATION subjects; zero generated/visually approved. Exact original/known unreviewed preparation snapshots may be reconciled; unknown changed files and later image/review progress cause refusal. Identical reruns preserve bytes. The writer is not a multi-file database transaction; archived originals and recognized snapshots support explicit recovery.

[Current handoff](exports/CHATGPT_IMAGES_HANDOFF.md) supplies upload files, eight independent jobs, master prompt, manual batches/resumption and private returns. Never upload the full customer/order/case seed to an image chat. Current independent checks: [manifest-update QA](../qa/PRODUCT_IMAGE_MANIFEST_UPDATE_QA.md), command `python qa/verify_approved_product_images.py`. Earlier inventory/proposal checkers/reports describe their pinned historical stages; do not run the old blocked-status checker against the current approved schema.

## Returned images — proposed mappings, no final approval

Owner-supplied originals are in E:/ai_customer_resolutions/ChatGPT Image. [Import report](exports/CHATGPT_GENERATED_IMAGE_IMPORT_REPORT.md) supersedes the earlier preparation-only generation counts: 12 valid PNG downloads, 8 unique pictures, 4 duplicate downloads. Owner supplied the expected -1..-8 merchant/product order while reserving final approval. There are eight proposed mappings, four generally compatible candidates, two laptop-detail reviews, two shirt-correction reviews and zero owner-approved images.

`python data/import_chatgpt_images.py` reproduces current quarantine preparation using the explicit inspection/owner-evidence record in manifests/chatgpt_image_import_decisions.json. It reads/decode-checks supplied files, preserves source originals, prepares 8 unique raw copies, 16 WebP derivatives, 8 merchant-labelled proposed copies and 4 duplicate archive copies. No image generation or semantic editing. Full original/derivative hashes, dimensions and unverified date/provenance limits are in manifests/chatgpt_image_import.json. The ready-stage manifest is preserved byte for byte in exports/archive/2026-11-10-before-image-import.csv.

The active manifest retains original source facts and prepared prompts, with separate proposed-file/hash/source fields and pending mapping/visual decisions. Do not run the earlier approved-packet updater to reset import progress; its old-stage checker is historical for this stage. Current verification: `python qa/verify_generated_image_import.py`; [independent import QA](../qa/CHATGPT_PRODUCT_IMAGE_IMPORT_QA.md). The owner must review corrections/details, approve exact mappings and assets, verify applicable rights/attribution and separately authorize integration. No business record or application code changed.
