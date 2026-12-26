"""Apply the recorded catalogue-only approval; archive originals and protect later image progress."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

from export_product_images import STYLE, build_exports, csv_text, markdown_table

ROOT = Path(__file__).resolve().parents[1]


def approved_exports(fixture, source_hash, approval, approval_hash):
    baseline = build_exports(fixture, source_hash)
    if {name: hashlib.sha256(content.encode()).hexdigest() for name, content in baseline.items()} != approval['preapproval_export_sha256']:
        raise ValueError('Original export reproduction differs from the pinned pre-approval snapshot.')
    inventory = list(csv.DictReader(io.StringIO(baseline['CHATGPT_PRODUCT_IMAGE_INVENTORY.csv'])))
    manifest = list(csv.DictReader(io.StringIO(baseline['PRODUCT_IMAGE_MANIFEST.csv'])))
    if approval['image_sharing'] != 'SEPARATE':
        raise ValueError('This owner decision requires separate image subjects and outputs.')
    if set(approval['design_by_sku']) != {row['SKU'] for row in inventory} or set(approval['proposal_by_sku']) != set(approval['design_by_sku']):
        raise ValueError('Approved SKU mappings must cover the existing catalogue exactly.')
    variants = {row['id']: row for row in fixture['tables']['product_variants']}
    products = {row['id']: row for row in fixture['tables']['products']}
    by_subject = {row['Image subject ID']: row for row in manifest}
    prompts = {}
    for row in inventory:
        variant = variants[row['Variant ID']]
        product = products[row['Product ID']]
        design = approval['designs'][approval['design_by_sku'][row['SKU']]]
        source_facts = {'merchant_id': row['Merchant ID'], 'merchant_name': row['Merchant name'],
                        'product_record': product, 'variant_record': variant}
        visual = {'colour': variant['attributes']['color'], 'colour_rendering': approval['slate_rendering'],
                  'source_size': variant['attributes']['size'], **design}
        source_text = json.dumps(source_facts, sort_keys=True, ensure_ascii=False)
        visual_text = json.dumps(visual, sort_keys=True, ensure_ascii=False)
        row.update({
            'Subject identity status': 'OWNER_APPROVED_SEPARATE_SUBJECT',
            'Image-generation status': 'READY_FOR_GENERATION',
            'Missing attributes or ambiguities': 'Original source description/material/model/visible features remain NOT SPECIFIED; approved visual layer supplies fictional appearance. Account rights and human asset review remain unperformed.',
            'Verified source attributes': source_text,
            'Approved visual attributes': visual_text,
            'Visual proposal ID': approval['proposal_by_sku'][row['SKU']],
            'Visual approval ID': approval['approval_id'],
            'Image sharing': 'SEPARATE',
            'Source SHA256': source_hash,
            'Approval record SHA256': approval_hash,
        })
        subject_id = row['IMAGE_SUBJECT_ID']
        prompt = (
            f'Generate ONE new, independent main catalogue image for IMAGE_SUBJECT_ID: {subject_id}\n'
            f'Merchant ID: {row["Merchant ID"]}\nMerchant name: {row["Merchant name"]}\n'
            f'Product ID: {row["Product ID"]}\nVariant ID: {row["Variant ID"]}\nSKU: {row["SKU"]}\n'
            f'Product name: {row["Product name"]}\nCategory: {row["Category"]}\n'
            f'Intended filename: {row["Suggested image filename"]}\n'
            f'Approval: {approval["approval_id"]}; proposal {row["Visual proposal ID"]}; image sharing SEPARATE.\n\n'
            f'VERIFIED SOURCE FACTS: colour {variant["attributes"]["color"]}; size label {variant["attributes"]["size"]}. '
            'Original description/material/model/visible-feature fields remain NOT SPECIFIED in the source. '
            'Those legacy gaps are resolved for image preparation by the following owner-approved fictional design, '
            'not by changing the original source records. Do not ask to reconfirm these approved design choices.\n\n'
            f'OWNER-APPROVED VISUAL ATTRIBUTES:\nColour rendering: {approval["slate_rendering"]}\nMaterial: {design["material"]}\n'
            f'Model/design descriptor: {design["model"]}\nFull approved appearance and main view: {design["description"]}\n\n'
            f'{STYLE}\nNo logos of any kind; no visible lettering or certification marks. '
            'Merchant/product names, IDs and SKU are metadata only, never printed on the product or image. '
            'One assembled product only, with its explicitly specified integral components. '
            'Do not add detached accessories, extra products, invented functional features or performance claims. '
            'Use the specified main view only, not a collage, contact sheet or alternate view.\n'
            'Generate this subject independently even if another merchant has an identical approved design. '
            'Do not merge jobs, reuse another subject image or alias its output filename. '
            'Return subject ID and intended filename as chat text outside the image. '
            'Do not claim a downloaded file or human approval until the owner records that evidence.\n'
        )
        if approval['design_by_sku'][row['SKU']] == 'B':
            prompt += (
                'MAIN-VIEW FRAMING CONSTRAINT: keep the complete appliance and integral cord within frame; '
                'orient the unmarked plug from the cable-entry side or behind the rear base so electrical '
                'contacts/prongs are not visible. Do not invent regional plug geometry or voltage. '
                'This only selects which surfaces are visible; it does not change the approved appliance.\n'
            )
        prompts[subject_id] = prompt
        item = by_subject[subject_id]
        item.update({
            'Merchant name': row['Merchant name'], 'Product ID': row['Product ID'],
            'SKU': row['SKU'], 'Category': row['Category'],
            'Verified source attributes': source_text, 'Approved visual attributes': visual_text,
            'Visual design approval': 'APPROVED', 'Visual proposal ID': row['Visual proposal ID'],
            'Visual approval ID': approval['approval_id'], 'Image sharing': 'SEPARATE',
            'Main image prompt': prompt, 'Generation status': 'READY_FOR_GENERATION',
            'Prompt version': approval['approval_id'],
            'Prompt SHA256': hashlib.sha256(prompt.encode()).hexdigest(),
            'Approval record SHA256': approval_hash,
            'Provenance/source notes': f'Unchanged data/synthetic/retail_seed.json SHA256 {source_hash}; separate owner-approved overlay APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md; proposal SHA256 {approval["proposal_sha256"]}; prior exports retained in archive ZIP. No image produced.',
            'Notes': 'READY means approved prompt packet only. Image file/date/source/hash unknown; human visual and account/asset-rights reviews remain NOT_REVIEWED. SEPARATE merchant/product output; no cross-job reuse.',
        })

    summary = ('**2 merchants / 8 products / 8 variants / 8 separate image subjects / 8 READY_FOR_GENERATION / '
               '0 generated / 0 human-visual-approved. Image sharing: SEPARATE.**\n')
    inventory_md = (
        '# Complete product inventory — approved visual overlay\n\n'
        'November 10, 2026. Like five: each shop item keeps its original label and gets its own picture recipe. '
        'The owner chose the looks; no pictures have been made.\n\n' + summary + '\n'
        '## Two evidence layers\n\n'
        'Original source facts are unchanged in data/synthetic/retail_seed.json. The original inventory/'
        'prompts/manifest/handoff are preserved byte for byte in '
        '[the pre-approval ZIP](archive/2026-11-10-before-visual-approval.zip), with '
        '[hash evidence](archive/2026-11-10-before-visual-approval.json). Source description, material, '
        'model and visible-feature cells below remain NOT SPECIFIED. Separate Approved visual attributes '
        'columns contain the owner-approved fictional design; they are not retrospectively source facts.\n\n'
        '[Owner approval and full definitions](APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md) record V01–V08 APPROVED '
        'and image sharing SEPARATE. Historical SH sharing suggestions are superseded. Subject IDs, original '
        'variant IDs, SKUs and intended filenames are retained. Matching designs still require independently '
        'generated and independently reviewed outputs for the two merchants. No aliases or shared output files.\n\n'
        '## Complete variant inventory\n\n' + markdown_table(inventory) + '\n'
        'READY_FOR_GENERATION means text/specification readiness for owner-operated generation, not '
        'a generated file, asset-rights clearance, human visual approval or permission for application work. '
        'Source image_status remains awaiting_asset_level_license_verification inside Verified source '
        'attributes; that original status is not overwritten by the preparation-job status.\n\n'
        'Blender main framing avoids visible electrical contacts/prongs; no regional hardware is invented. '
        'A future prong-detail view needs a separate geometry choice. Current account availability/terms/input '
        'rights are checked by the owner before use. See [handoff](CHATGPT_IMAGES_HANDOFF.md) and '
        '[independent update QA](../../qa/PRODUCT_IMAGE_MANIFEST_UPDATE_QA.md).\n\n'
        'Learning: a SKU labels a sellable variant; a subject ID labels its image job. CSV stores structured '
        'rows as text. Future PostgreSQL/React integration must preserve merchant/product/variant mappings '
        'and serve only reviewed assets; no database or frontend change occurs here.\n'
    )
    prompts_md = (
        '# Owner-approved main-image prompts — eight separate jobs\n\n' + summary + '\n'
        'Use these current prompts, not the archived blocked templates. Full provenance is in '
        '[approved visual attributes](APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md). No image generation has run. '
        'Matching designs are not permission to reuse a merchant image.\n\n'
    )
    for subject_id, prompt in prompts.items():
        prompts_md += f'## {subject_id}\n\n```text\n{prompt}```\n\n'
    job_rows = [{'Merchant': row['Merchant name'], 'SKU': row['SKU'], 'Subject ID': row['IMAGE_SUBJECT_ID'],
                 'Intended filename': row['Suggested image filename'], 'Status': 'READY_FOR_GENERATION'}
                for row in inventory]
    handoff = (
        '# ChatGPT Images owner handoff — approved separate catalogue jobs\n\n'
        'Like five: take these eight picture recipes to ChatGPT Images. Make a separate picture for every '
        'shop label, check each picture, and bring back the pictures with their labels.\n\n' + summary + '\n'
        '## Current upload packet\n\n'
        'Upload CHATGPT_PRODUCT_IMAGE_INVENTORY.csv, CHATGPT_PRODUCT_IMAGE_INVENTORY.md, '
        'APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md, CHATGPT_PRODUCT_IMAGE_PROMPTS.md and the current '
        'PRODUCT_IMAGE_MANIFEST.csv. Copy the master prompt below; optionally attach this handoff. '
        'Do not upload archived blocked exports or the historical proposal as active instructions; the current '
        'approval supersedes them. Do not upload retail_seed.json (it also contains customers/orders/cases), '
        'private books, credentials or hidden evaluation answers. ChatGPT Images cannot read the local project.\n\n'
        '## Eight independent main images\n\n' + markdown_table(job_rows) + '\n'
        'Owner decision: V01–V08 APPROVED, sharing SEPARATE. Every job requires a new independent output; '
        'do not reduce eight jobs to four, reuse one merchant image or alias filenames. No optional alternate '
        'views are scheduled. Each result has its own generation record, rights check and human visual decision.\n\n'
        '## Before and during manual generation\n\n'
        'No catalogue design approval remains outstanding for these main views. Source NOT SPECIFIED cells '
        'stay historical facts; use the separate approved visual layer. Blender main view hides electrical '
        'prong/contact geometry by orientation/rear occlusion while keeping the full assembly in frame; '
        'a future contact-detail view would need a region choice. Do not invent voltage or certification.\n\n'
        'Before using your selected account, confirm image availability, actual current limits and applicable '
        'service terms/input rights. These account-specific checks have not been performed by this task. '
        '[Official image documentation](https://learn.chatgpt.com/docs/image-generation) records account/'
        'workspace-dependent availability and limits; no numeric quota or free entitlement is assumed. '
        'Use owner-operated manual batches, starting with one selected ready subject. Stop at actual service '
        'limits and resume manually; never switch to paid APIs or purchase credits by implication. '
        'No background batch continuation is promised.\n\n'
        'Maintain a working copy of the manifest. READY_FOR_GENERATION → GENERATED_UNREVIEWED only after '
        'an actual image/file is produced and saved; record UTC date, actual source, file path, MIME/dimensions '
        'and SHA256. Keep Visual review status NOT_REVIEWED until a human explicitly approves/rejects that '
        'particular output. Visual design approval APPROVED is not image approval. Record asset/account rights '
        'review separately; leave attribution unknown until reviewed. Never fabricate file evidence or dates.\n\n'
        'At each pause save the updated ledger, downloaded files, actual prompts and completed/revision/remaining '
        'subject IDs. Resume with the latest ledger and actual file list; skip completed jobs unless a human '
        'requests a versioned revision. A completed Juniper job never completes the matching Harbor job. '
        'The approval updater refuses changed export files, protecting later image/review progress. The old '
        'data/export_product_images.py is the historical pre-approval exporter; do not use it to reset the current '
        'packet or delete the current packet to force a rerun.\n\n'
        '## Return files and review\n\n'
        'Download each individual original, not a screenshot/contact sheet. Names are img-{full variant UUID}'
        '-main.png exactly as mapped; verify actual PNG bytes before using .png. If another format is supplied, '
        'record the true extension/MIME in a reviewed update instead of disguising it. Rename locally if the '
        'chat does not use the intended filename. Suggested private return folder is data/image_returns/{batch ID}/, '
        'not created or web-served by this task. Return eight independent files, working manifest, actual prompts, '
        'generation dates/hashes and rights/human-review evidence.\n\n'
        'Check subject→merchant→product→variant→SKU and filename for every image. Compare all approved material/'
        'colour/geometry/component details at full size and thumbnail size. Check laptop hinge/ports/inactive '
        'display; headphone earcups/integrated cord; shirt M/linen appearance/six front buttons/cuffs/wearer-left '
        'pocket; blender lid/dial/blades/handle/no visible prongs. Reject logos/text/wrong parts/extra accessories. '
        'Record each human decision independently. Preserve originals and provenance; optimization, asset '
        'import and app integration remain later reviewed work. No image is currently generated or approved.\n\n'
        '## Complete copyable master prompt\n\n```text\n'
        'Help me generate the eight fictional catalogue main images in the attached CURRENT packet. '
        'Use CHATGPT_PRODUCT_IMAGE_INVENTORY.csv for immutable identities and verified source facts; '
        'APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md for owner-approved fictional appearance; '
        'CHATGPT_PRODUCT_IMAGE_PROMPTS.md for the exact job prompts; PRODUCT_IMAGE_MANIFEST.csv for current '
        'progress. Source NOT SPECIFIED cells do not undo the explicit approved visual layer. Do not replace '
        'source facts or infer new products. You cannot access my local project directory.\n\n'
        'V01/V05 slate laptop, V02/V06 wired slate headphones, V03/V07 slate linen shirt, V04/V08 slate blender '
        'are owner-approved. Image sharing is SEPARATE: all eight IMAGE_SUBJECT_IDs require new independent '
        'outputs, unique mapped filenames and separate tracking, even where the design matches. Never merge '
        'Juniper and Harbor jobs or reuse/alias an existing image across them. Reconcile all eight rows first.\n\n'
        'Generate every remaining ready subject across owner-requested manual batches within your actual '
        'generation limits. Start with the subject I select; one main product per image. Skip only subjects '
        'with actual completed outputs in my latest ledger, or explain a concrete conflict and list that job. '
        'Do not silently drop ready subjects or ask to reapprove already approved material/design choices.\n\n'
        + STYLE + '\nNo logos of any kind. IDs/SKUs/merchant/product names remain chat metadata, never image text. '
        'Follow every subject-specific approved component/layout/main-view instruction exactly. For blenders '
        'do not depict unapproved regional electrical contact geometry; use the prescribed rear/cable-side '
        'occlusion. Produce no alternate views or extra accessories.\n\n'
        'Respect actual UI limits. Stop when reached, report remaining IDs and wait for me to resume. Do not '
        'use paid APIs, buy credits, automate mass generation or promise background completion. After each '
        'batch return subject IDs and intended filenames as chat text outside the images and an accurate '
        'progress ledger. Do not invent downloaded file paths, dates, hashes, rights clearance or my visual '
        'approval. Keep human visual review NOT_REVIEWED until I supply a decision. Unknown actual file data '
        'remains NOT SPECIFIED. A generated result is not an approved catalogue asset. On resume use my latest '
        'ledger and actual file list so completed jobs are not accidentally regenerated.\n```\n'
    )
    return {'CHATGPT_PRODUCT_IMAGE_INVENTORY.csv': csv_text(inventory),
            'CHATGPT_PRODUCT_IMAGE_INVENTORY.md': inventory_md,
            'CHATGPT_PRODUCT_IMAGE_PROMPTS.md': prompts_md,
            'PRODUCT_IMAGE_MANIFEST.csv': csv_text(manifest), 'CHATGPT_IMAGES_HANDOFF.md': handoff}


def main():
    export_dir = ROOT / 'data/exports'
    approval_bytes = (export_dir / 'APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md').read_bytes()
    match = re.search(r'```json\n(.*?)\n```', approval_bytes.decode('utf-8'), re.S)
    if match is None:
        raise ValueError('Approved visual record must contain its JSON overlay.')
    approval = json.loads(match.group(1))
    source = (ROOT / 'data/synthetic/retail_seed.json').read_bytes()
    proposal = (export_dir / 'PRODUCT_VISUAL_ATTRIBUTE_PROPOSALS.md').read_bytes()
    source_hash = hashlib.sha256(source).hexdigest()
    if source_hash != approval['source_sha256'] or hashlib.sha256(proposal).hexdigest() != approval['proposal_sha256']:
        raise ValueError('Source/proposal changed since this owner approval; reconcile before writing.')
    outputs = approved_exports(json.loads(source), source_hash, approval, hashlib.sha256(approval_bytes).hexdigest())
    current = {name: (export_dir / name).read_bytes() for name in outputs}
    for name, raw in current.items():
        allowed_previous = {approval['preapproval_export_sha256'][name], approval['superseded_preparation_sha256'][name]}
        if raw != outputs[name].encode() and hashlib.sha256(raw).hexdigest() not in allowed_previous:
            raise FileExistsError('Export differs from approved/original snapshots; preserve image/review progress: ' + name)
    archive_dir = export_dir / 'archive'
    archive = archive_dir / '2026-11-10-before-visual-approval.zip'
    evidence = archive.with_suffix('.json')
    if archive.exists():
        with zipfile.ZipFile(archive) as saved:
            if set(saved.namelist()) != set(outputs) or {name: hashlib.sha256(saved.read(name)).hexdigest() for name in saved.namelist()} != approval['preapproval_export_sha256']:
                raise ValueError('Archive differs from original snapshots; do not overwrite it.')
    else:
        if {name: hashlib.sha256(raw).hexdigest() for name, raw in current.items()} != approval['preapproval_export_sha256']:
            raise ValueError('Create the archive only from the intact original exports before updating.')
        archive_dir.mkdir(exist_ok=True)
        with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as saved:
            for name, raw in current.items():
                saved.writestr(name, raw)
    archive_evidence = {
        'original_base_path': 'data/exports/', 'scope': 'byte-exact five pre-approval catalogue exports',
        'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
        'members': approval['preapproval_export_sha256'],
    }
    evidence_bytes = (json.dumps(archive_evidence, indent=2) + '\n').encode()
    if evidence.exists() and evidence.read_bytes() != evidence_bytes:
        raise ValueError('Archive evidence differs; preserve it and investigate.')
    if not evidence.exists():
        with evidence.open('xb') as stream:
            stream.write(evidence_bytes)
    for name, content in outputs.items():
        path = export_dir / name
        if path.read_bytes() != current[name]:
            raise FileExistsError('Concurrent export edit detected; preserve progress: ' + name)
        if current[name] != content.encode():
            path.write_bytes(content.encode())
    print('Applied approved visual overlay: 8 products, 8 SEPARATE subjects, 8 READY_FOR_GENERATION; 0 generated/visually approved.')
    print('Original source/proposal unchanged; five original exports preserved in archive ZIP and hash evidence.')


if __name__ == '__main__':
    main()
