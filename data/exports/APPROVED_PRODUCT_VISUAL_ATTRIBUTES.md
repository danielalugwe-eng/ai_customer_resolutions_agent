# Approved fictional product visual attributes

Owner decision recorded November 10, 2026, America/Chicago. Approval/version: **owner-visual-2026-11-10-v1**. Scope: catalogue image preparation only; no application feature implementation, paid calls, image generation or deployment.

## Like five

The owner has chosen how all eight pretend shop items should look. Each item keeps its own shop label and will get its own picture, even when two items look alike. The original shop records stay in their original box; this document holds the newly approved picture instructions.

## Exact owner decisions

- **V01 / V05 — Slate laptop:** APPROVED
- **V02 / V06 — Wired slate headphones:** APPROVED
- **V03 / V07 — Slate linen shirt:** APPROVED
- **V04 / V08 — Slate blender:** APPROVED
- **Image sharing across merchants:** **SEPARATE**
- Even where designs match, keep separate image subjects and separate intended image outputs for each merchant/product mapping.

These decisions apply to the fictional product-image preparation workflow only. They do not authorize application feature implementation. Earlier SH01–SH04 sharing suggestions are superseded by **SEPARATE**, not adopted. Earlier proposal and QA files remain unchanged historical records; their then-pending design ledger is superseded by this owner decision.

## Source facts and approved visual layer

`data/synthetic/retail_seed.json` remains authoritative for all merchant/product/variant identities, names, categories, SKUs, source colour/size, prices/currencies and original image-status fields. Its bytes are unchanged. Original absent description/material/model/visible-feature values remain **NOT SPECIFIED** in source-fact columns. The approved visual columns add deliberate fictional design instructions; they do not pretend those facts existed in the original dataset.

Approved designs are derived from [visual-proposals-v1](PRODUCT_VISUAL_ATTRIBUTE_PROPOSALS.md), including its four detailed design sheets, with the source/proposal hashes pinned below. The original [proposal QA](../../qa/PRODUCT_VISUAL_ATTRIBUTE_PROPOSALS_QA.md) assessed compatibility; current owner approval supplies the missing creative decision. No actual material measurement, product certification or image review is implied.

All eight existing full variant UUIDs, IMAGE_SUBJECT_IDs and intended filenames remain unchanged. Both merchants retain four independent image rows. Four design definitions serve eight separate jobs; do not copy, alias, reuse or deduplicate the image output from one job into another.

## Approved mapping

| Proposal | Merchant name | SKU | Approved design | Sharing |
|---|---|---|---|---|
| V01 | Juniper General Demo | DEMO-0-0 | L — slate laptop | SEPARATE |
| V02 | Juniper General Demo | DEMO-0-1 | H — wired slate headphones | SEPARATE |
| V03 | Juniper General Demo | DEMO-0-2 | S — slate linen shirt | SEPARATE |
| V04 | Juniper General Demo | DEMO-0-3 | B — slate blender | SEPARATE |
| V05 | Harbor Retail Demo | DEMO-1-0 | L — slate laptop | SEPARATE |
| V06 | Harbor Retail Demo | DEMO-1-1 | H — wired slate headphones | SEPARATE |
| V07 | Harbor Retail Demo | DEMO-1-2 | S — slate linen shirt | SEPARATE |
| V08 | Harbor Retail Demo | DEMO-1-3 | B — slate blender | SEPARATE |

## Complete approved visual definitions and reproducibility record

This JSON is the machine-readable approved overlay used by the preparation updater. Dimensions, materials, construction and model descriptors are owner-approved fictional visual details, not original source measurements or real manufacturer claims. The eight full identity mappings and source facts are retained in the current inventory and manifest.

```json
{
  "approval_id": "owner-visual-2026-11-10-v1",
  "approval_date": "2026-11-10",
  "source_sha256": "6c69a67a738f35e045d34c8c25327fa767724ebe55b690d1ea0d8ba7582fff27",
  "proposal_sha256": "64435ef24ead16dfea1da3d1a719e6565000eaca14d725ff0ab134b00879af29",
  "image_sharing": "SEPARATE",
  "slate_rendering": "Muted blue-grey interpretation of slate; no exact colour code asserted; original color=slate remains unchanged",
  "preapproval_export_sha256": {
    "CHATGPT_IMAGES_HANDOFF.md": "4639fd2c1b1a243450330caf5f9137ca85b57c72c6eda24793cef90e83a32a5e",
    "CHATGPT_PRODUCT_IMAGE_INVENTORY.csv": "220552c72e463e9425f674d0783805c68b30fc25fd986c85d924da250f2818d6",
    "CHATGPT_PRODUCT_IMAGE_INVENTORY.md": "5df032fee1d5b0056607c74bff81b00e382e760cf975a42302c6c3b1264e8e67",
    "CHATGPT_PRODUCT_IMAGE_PROMPTS.md": "5fa16fdff4a48faeb9b2062976be7ad0e568743685bbc54f2a07cc84747b1acc",
    "PRODUCT_IMAGE_MANIFEST.csv": "aeb44eb95e558279fe2e117f9e81a8496900a780910ea1cb00b3da8d6c15b618"
  },
  "superseded_preparation_sha256": {
    "CHATGPT_PRODUCT_IMAGE_INVENTORY.md": "b971de668bf71319155363247ce3fc8aecb3615600db0421534a4a651570874a",
    "CHATGPT_PRODUCT_IMAGE_INVENTORY.csv": "ea4febe07ca1639a1c370674884a587db5d1dcb8e88bacf84dff356839fc1e66",
    "CHATGPT_PRODUCT_IMAGE_PROMPTS.md": "921f2f5a8be9cd5b0916c841ce15fe4be3b0ebcbd05235586ace97e400a37962",
    "PRODUCT_IMAGE_MANIFEST.csv": "598eafef51055115689f87f923ac498844dd2446722edac9f89781a9bf27139b",
    "CHATGPT_IMAGES_HANDOFF.md": "2f85cad8cd0c96b30c363d32f4c86bafe814ed00d36ba585311dc319c448f65c"
  },
  "design_by_sku": {
    "DEMO-0-0": "L", "DEMO-0-1": "H", "DEMO-0-2": "S", "DEMO-0-3": "B",
    "DEMO-1-0": "L", "DEMO-1-1": "H", "DEMO-1-2": "S", "DEMO-1-3": "B"
  },
  "proposal_by_sku": {
    "DEMO-0-0": "V01", "DEMO-0-1": "V02", "DEMO-0-2": "V03", "DEMO-0-3": "V04",
    "DEMO-1-0": "V05", "DEMO-1-1": "V06", "DEMO-1-2": "V07", "DEMO-1-3": "V08"
  },
  "designs": {
    "L": {
      "material": "Satin slate aluminium outer casing; dark slate keycaps; unlit glass screen",
      "model": "Generic compact rounded rectangular clamshell laptop; no manufacturer model number",
      "description": "Smooth satin slate aluminium clamshell with rounded corners, approximately 32 x 22 cm closed footprint and 2 cm closed thickness. These are fictional appearance guides, not measured manufacturer specifications; source size remains standard. Lid open approximately 105 degrees; one continuous recessed central hinge; slim uniform bezel; dark inactive screen; compact unlettered dark slate keyboard without a number pad; broad centred rectangular trackpad. Two USB-C-shaped openings on the left edge, one USB-A-shaped opening on the right, no other visible ports. Port shapes do not assert connectivity, charging or technical standards. Front three-quarter main view, entire assembled laptop visible. One laptop only; no charger, mouse, bag, stickers, operating-system interface or packaging. No processor, storage, resolution or battery-performance claims. Any separately requested rear view must preserve the same hinge, edge openings and casing."
    },
    "H": {
      "material": "Matte slate moulded polymer shells; slate synthetic-leather cushions; slate woven fabric headband underside; brushed-metal adjustment sliders",
      "model": "Generic wired over-ear headphones; no manufacturer model number",
      "description": "Two smooth oval slate polymer earcups with slate synthetic-leather cushions, connected by a curved adjustable padded headband with a slate woven fabric underside and two narrow brushed-metal adjustment sliders. One integrated dark slate cord exits the lower left cup, approximately 1.2 m long, ending in one plain metal 3.5 mm-shaped plug with slate strain relief. Cord length is an approved fictional appearance guide, not a measured specification. No microphone boom, external control module, additional sockets or visible buttons. Relaxed three-quarter top view with both cushions and continuous headband visible; loosely loop the attached cord so the whole assembly fits in frame. Cord and plug belong to this single product; no detached cable, case, phone, adapter or spare parts. Source size remains standard. No wireless, noise-cancellation, impedance, compatibility or sound-quality claims."
    },
    "S": {
      "material": "Slate plain-weave linen with subtle visible slub and matching matte buttons",
      "model": "Generic regular straight-cut long-sleeve button-front shirt; source size M",
      "description": "Slate plain-weave linen shirt with subtle visible slub, regular straight cut, long sleeves and a point collar. Preserve source size M exactly; no numeric sizing chart or body measurements. Six small matching matte front buttons, one matching button on each cuff, one plain patch pocket on the wearer's left chest and a gently curved hem. No embroidery, printed pattern, contrasting trim or visible label. Front flat lay, shirt buttoned, sleeves slightly angled and unfolded, entire garment visible. Wearer's left pocket appears on the viewer's right in the front image; preserve the pocket side in any separately requested view. No hanger, mannequin, person or props. No fabric-composition percentage, organic certification, care-instruction or performance claims. Linen is an owner-approved fictional material, not an inferred original source fact."
    },
    "B": {
      "material": "Matte slate moulded polymer base and lid; clear glass jug and handle; stainless-steel blade assembly",
      "model": "Generic single-jug countertop blender; source size standard",
      "description": "Matte slate polymer base with rounded square footprint, approximately 15 x 15 cm, supporting one clear glass jug that tapers slightly toward the base; approximately 38 cm assembled height. Dimensions are approved fictional appearance guides, not measurements or capacity/power claims. One clear handle on the viewer's right in the main view; fitted matte slate lid without a separate measuring cap; one plain round slate front dial; four stainless-steel blades at the bottom of the empty jug. No scale markings, numbers, labels, illuminated display or branding. Integral power cord exits the rear and is loosely looped within the frame, with a plain unmarked plug. Regional plug/contact geometry, mains voltage and certifications remain unspecified; no electrical compatibility is asserted. Front three-quarter main view of one fully assembled empty undamaged blender, jug/lid/handle visible. Jug, lid, blades and cord are components, not additional catalogue products or accessories. No fruit, liquid, cups, spare jug or packaging. Preserve source size standard. Historical damaged-blender support records remain unchanged."
    }
  }
}
```

## Readiness and remaining production checks

The current owner decision resolves the catalogue design and sharing choices: **8 products / 8 separate image subjects / 8 prompt-ready jobs / 0 generated images / 0 visually approved assets**. `READY_FOR_GENERATION` means the approved text packet is prepared for owner-operated generation. It does not mean a file exists, rights were cleared for a selected account, a human inspected an image or application integration is authorized.

The blender definition intentionally does not select regional electrical hardware. Its main prompt uses a front three-quarter framing with any plug electrical contacts obscured by the rear base/seen from the cable-entry side. This is a view-only constraint that avoids inventing hardware; the appliance assembly stays fully inside the frame. A later view showing prongs would require a regional geometry choice. No prior approved design is reopened.

Preparation history: the first unreviewed render of this update omitted an explicit rendering of slate as the approved muted blue-grey. Its five exact output hashes are recorded as superseded_preparation_sha256, permitting only that known author draft to be replaced by the corrected packet. A preflight confirmed eight ready/not-reviewed rows with no actual file/date/hash progress. No owner image or review progress is in that draft. Unknown changed exports remain protected from replacement; this is not a force-overwrite option or another design approval.

Before using ChatGPT Images, confirm availability and applicable terms for your account and any reference inputs. No new reference image is required here. Generate each of the eight jobs separately, preserve independent outputs and per-subject dates/hashes, then perform human fidelity/rights/attribution review. No blanket asset approval or assumption of exclusive copyright is recorded.

## Original preservation and current files

The five pre-approval exports are preserved byte for byte in [the original-export ZIP](archive/2026-11-10-before-visual-approval.zip); [hash evidence](archive/2026-11-10-before-visual-approval.json) lists the original member hashes and ZIP hash. Archived Markdown keeps its original relative links and original base path; it is historical evidence, not the current upload packet. The source JSON and proposal file are untouched. Current source-fact columns retain their original values, while separate approved columns carry the new visual layer.

Use the current [inventory](CHATGPT_PRODUCT_IMAGE_INVENTORY.md), [CSV](CHATGPT_PRODUCT_IMAGE_INVENTORY.csv), [subject prompts](CHATGPT_PRODUCT_IMAGE_PROMPTS.md), [manifest](PRODUCT_IMAGE_MANIFEST.csv) and [handoff/master prompt](CHATGPT_IMAGES_HANDOFF.md). The [independent update QA](../../qa/PRODUCT_IMAGE_MANIFEST_UPDATE_QA.md) records actual checks. Earlier blocked/pending reports describe their original snapshots and do not override this owner approval.
