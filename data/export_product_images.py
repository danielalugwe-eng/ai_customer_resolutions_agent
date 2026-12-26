"""Export catalogue-only image planning; never generate images or change source records."""
from collections import Counter, defaultdict
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'data/synthetic/retail_seed.json'
EXPORTS = ROOT / 'data/exports'
MISSING = 'NOT SPECIFIED'
STYLE = (
    'Photorealistic e-commerce studio photography. Square 1:1 composition. '
    'Warm off-white background. Soft realistic lighting. Product centred, fully visible, '
    'approximately 75–85% frame occupancy. Accurate materials, colours and construction '
    'as explicitly confirmed in the product specification. No invented logos. '
    'No text, watermarks or pricing. No additional products or accessories unless specified.'
)


def csv_text(rows):
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def markdown_table(rows):
    def cell(value):
        return str(value).replace('|', '&#124;').replace('\n', '<br>')

    columns = list(rows[0])
    lines = ['| ' + ' | '.join(columns) + ' |', '| ' + ' | '.join('---' for _ in columns) + ' |']
    lines.extend('| ' + ' | '.join(cell(row[column]) for column in columns) + ' |' for row in rows)
    return '\n'.join(lines) + '\n'


def build_exports(fixture, source_hash):
    tables = fixture['tables']
    merchants = {row['id']: row for row in tables['merchants']}
    products = {row['id']: row for row in tables['products']}
    variants = tables['product_variants']
    duplicate_products = sum(count - 1 for count in Counter(json.dumps(row, sort_keys=True) for row in tables['products']).values())
    duplicate_variants = sum(count - 1 for count in Counter(json.dumps(row, sort_keys=True) for row in variants).values())
    if len(products) != len(tables['products']) or len({row['id'] for row in variants}) != len(variants):
        raise ValueError('Duplicate product/variant IDs require source review; no silent row removal.')
    if {row['product_id'] for row in variants} != set(products):
        raise ValueError('Every product must have a mapped variant; review missing or foreign references.')

    inventory = []
    prompts = {}
    manifest = []
    known_appearance = defaultdict(list)
    for variant in sorted(variants, key=lambda row: (row['merchant_id'], row['sku'], row['id'])):
        product = products[variant['product_id']]
        merchant = merchants[product['merchant_id']]
        if variant['merchant_id'] != merchant['id']:
            raise ValueError('Variant/product merchant mismatch.')
        attributes = variant['attributes']
        subject_id = 'IMG-' + variant['id']
        filename = 'img-' + variant['id'] + '-main.png'
        fields = {
            'Product description': product.get('description', MISSING),
            'Colour': attributes.get('color', MISSING),
            'Material': attributes.get('material', MISSING),
            'Model': attributes.get('model', MISSING),
            'Size or variant': attributes.get('size', MISSING),
            'Important visible features': attributes.get('visible_features', MISSING),
        }
        missing = [key for key, value in fields.items() if value == MISSING]
        notes = 'Missing source fields: ' + ', '.join(missing) + '. '
        notes += ('Size label standard gives no measured dimensions. ' if fields['Size or variant'] == 'standard' else 'Size label does not establish cut or construction. ')
        notes += 'Display name is not material/model/brand evidence; no cross-merchant visual identity established.'
        status = 'BLOCKED_MISSING_ATTRIBUTES' if missing else 'PENDING_SPEC_REVIEW'
        row = {
            'Merchant ID': merchant['id'],
            'Merchant name': merchant.get('name', MISSING),
            'Product ID': product['id'],
            'Variant ID': variant['id'],
            'SKU': variant['sku'],
            'Product name': product['name'],
            'Category': product['category'],
            **fields,
            'IMAGE_SUBJECT_ID': subject_id,
            'Subject identity status': 'PROVISIONAL_SEPARATE_SUBJECT',
            'Suggested image filename': filename,
            'Image-generation status': status,
            'Missing attributes or ambiguities': notes,
        }
        inventory.append(row)
        known_appearance[(product['name'], product['category'], *fields.values())].append(row)
        facts = '\n'.join(f'{key}: {row[key]}' for key in (
            'Merchant ID', 'Merchant name', 'Product ID', 'Variant ID', 'SKU', 'Product name',
            'Category', *fields.keys(),
        ))
        prompt = (
            f'IMAGE_SUBJECT_ID: {subject_id}\nIntended filename: {filename}\n'
            f'Current status: {status}; do not generate until missing visual details are explicitly clarified.\n'
            f'Exact known catalogue facts and missing fields:\n{facts}\n\n'
            f'{STYLE}\n'
            'Product and merchant display names are identification labels only; do not render Juniper, Harbor '
            'or any name as a logo or visible text. Do not infer linen fabric from the name Linen Shirt. '
            'NOT SPECIFIED is missing information, never an invitation to invent material, model, '
            'shape, controls, ports, seams, fasteners, dimensions or included parts. '
            'Ask for the missing specification and human confirmation before generation. '
            'Once clarified, use only the recorded confirmed facts; make one main image of this subject, '
            'not a collage, contact sheet or additional variant.\n'
        )
        prompts[subject_id] = prompt
        manifest.append({
            'Image subject ID': subject_id,
            'Associated product IDs/SKUs': product['id'] + ' / ' + variant['sku'],
            'Variant IDs': variant['id'],
            'Merchant ID': merchant['id'],
            'Product name': product['name'],
            'Intended filename': filename,
            'Main image prompt': prompt,
            'Generation status': status,
            'Visual review status': 'NOT_REVIEWED',
            'Image source': MISSING,
            'Planned image source': 'ChatGPT Images (owner-operated; not executed)',
            'Generation date': MISSING,
            'Usage-rights review': 'NOT_REVIEWED',
            'Attribution requirements': MISSING,
            'File location': MISSING,
            'Original SHA256': MISSING,
            'Actual MIME/dimensions': MISSING,
            'Terms URL/access date': MISSING,
            'Prompt version': 'owner-style-2026-11-10-v1',
            'Prompt SHA256': hashlib.sha256(prompt.encode('utf-8')).hexdigest(),
            'Source SHA256': source_hash,
            'Notes': notes + ' No image exists or has been reviewed; filename is planned, not a file claim.',
        })

    candidates = [rows for rows in known_appearance.values() if len(rows) > 1]
    count_summary = (
        f'Merchants inspected: **{len(merchants)}**. Product records: **{len(tables["products"])}**. '
        f'Product variants: **{len(variants)}**. Exact duplicate product records: **{duplicate_products}**; '
        f'exact duplicate variant records: **{duplicate_variants}**. '
        f'Provisional image subjects/main-image slots: **{len(inventory)}**. '
        f'Confirmed image-sharing groups: **0**. Matching-known-description candidate groups: **{len(candidates)}**. '
        f'Subjects requiring clarification: **{sum(row["Image-generation status"] == "BLOCKED_MISSING_ATTRIBUTES" for row in inventory)}**. '
        'Images ready for generation: **0**; generated/reviewed images: **0**.\n'
    )
    provenance = (
        'Authoritative records: `data/synthetic/retail_seed.json`, tables merchants/products/product_variants; '
        f'SHA256 `{source_hash}`. Generator `data/generate_synthetic.py` reproduces the fixture; '
        'it is not a second catalogue. Data manifests are count/hash evidence, not extra products. '
        'Public Bitext contains support language, not this store catalogue. No other local retail product '
        'dataset or stored product image was found during the project file search.\n\n'
        'Join variant.product_id to product.id and require matching merchant_id; join merchant.id to '
        'product.merchant_id. Preserve every product ID, variant ID and SKU. One inventory row represents '
        'one source variant. Product/category labels retain their original spelling (including home_goods). '
        'No product records were changed or added.\n'
    )
    duplicate_note = (
        'Exact duplicate means an entire source record, including identity, matches. There are no such '
        'duplicates in this source. The four repeated name/category/colour/size patterns across merchants '
        'are candidate similarities only: absent material/model/construction cannot prove visual equality. '
        'No cross-merchant sharing is asserted. All eight planned subjects remain separate pending review. '
        'There are no multi-size or multi-colour siblings within one source product; no size-only sharing '
        'is demonstrated. Laptop/headphones/shirt/blender differ in type and remain separate. '
        'The actual minimum count of physically unique appearances is unresolved; eight is a conservative '
        'planning count. No four-product catalogue is inferred from repeated names.\n'
    )
    candidate_table = []
    for rows in candidates:
        candidate_table.append({
            'Repeated label': rows[0]['Product name'],
            'Subject IDs': '; '.join(row['IMAGE_SUBJECT_ID'] for row in rows),
            'SKUs': '; '.join(row['SKU'] for row in rows),
            'Decision': 'KEEP SEPARATE; shared appearance NOT CONFIRMED',
        })
    inventory_md = (
        '# Complete product inventory for ChatGPT Images\n\n'
        'Prepared November 10, 2026. D05/D06/D21/D24; O17 principle approved; application coding/O18 still open.\n\n'
        'Like five: these are the shop labels for every pretend item. Some picture instructions are missing, '
        'so we ask questions instead of making up the item.\n\n' + count_summary + '\n'
        '## Source, completeness and relationships\n\n' + provenance + '\n'
        'Source fields absent from the dataset are exactly `NOT SPECIFIED`. Computed subject IDs, '
        'filenames, statuses and gap notes are export planning metadata, not invented product attributes. '
        'Material is missing even for Linen Shirt; the name does not establish its fabric. '
        'No prompts contain customer, staff, order, payment, case or credential records.\n\n'
        '## Complete variant inventory\n\n' + markdown_table(inventory) + '\n'
        '## Duplicate and visual-subject analysis\n\n' + duplicate_note + '\n' + markdown_table(candidate_table) + '\n'
        'Stable mapping: IMAGE_SUBJECT_ID = IMG- followed by the full original variant UUID; filename '
        '= img-{variant UUID}-main.png. Both survive input reordering and price/name edits. '
        'These are provisional identity mappings, not visual fingerprints. If reviewed subjects later '
        'share an asset, retain both mappings and record explicit owner-approved aliasing; never silently '
        'delete or merge a product.\n\n'
        '## Learning: small words first, then technical words\n\n'
        '| Idea | Like five | Technical explanation |\n|---|---|---|\n'
        '| Product inventory | A list of everything on the pretend shelves. | A structured export of product/variant facts and provenance. Physical stock quantities live in a separate inventory table. |\n'
        '| SKU | A shop label for one sellable choice. | A merchant-scoped stock-keeping unit; preserve it with product and variant IDs. |\n'
        '| Product and variant | A shirt is the item; its selected colour/size is a choice. | Product is the parent record; ProductVariant identifies a sellable configuration. This source has one variant per product. |\n'
        '| Variant pictures | Two colours need different pictures; some sizes may share. | Share only after visible colour/material/geometry/construction are confirmed identical; matching names or missing fields are insufficient. |\n'
        '| CSV | A spreadsheet stored as plain text. | Comma-separated rows/columns; quotes protect commas/newlines. Open as UTF-8; import IDs/SKUs as text. |\n'
        '| PostgreSQL and React | The database keeps labels; the webpage shows their pictures. | Future importer maps merchant/product/variant to ProductImage/ResourceReference; backend returns only approved mapped derivatives and React renders them. No SQL or UI exists yet. |\n\n'
        'Related: [individual prompts](CHATGPT_PRODUCT_IMAGE_PROMPTS.md), [owner handoff](CHATGPT_IMAGES_HANDOFF.md), '
        '[independent QA](../../qa/PRODUCT_IMAGE_INVENTORY_QA.md).\n'
    )
    prompts_md = (
        '# Individual main-image prompts\n\n'
        'Owner-supplied style requirements: November 10, 2026 current inventory assignment, version '
        '`owner-style-2026-11-10-v1`. This is the current requested prompt style, not a recovered historical prompt. '
        'All prompts below are prepared, unexecuted and blocked by missing visual specifications. '
        'No wording here approves a generated asset. One provisional subject per source variant; no name-based merge.\n\n'
    )
    for subject_id, prompt in prompts.items():
        prompts_md += f'## {subject_id}\n\n```text\n{prompt}```\n\n'
    handoff = (
        '# Owner handoff: catalogue image generation in ChatGPT Images\n\n'
        'Like five: carry these small product lists to the picture maker, answer the missing-detail questions, '
        'and check each picture before bringing it back. The picture maker cannot read E:/ai_customer_resolutions.\n\n'
        + count_summary + '\n' + duplicate_note + '\n'
        '## What to upload\n\n'
        'Upload CHATGPT_PRODUCT_IMAGE_INVENTORY.csv (machine-readable source of truth), '
        'CHATGPT_PRODUCT_IMAGE_INVENTORY.md (explanation/ambiguity analysis), '
        'CHATGPT_PRODUCT_IMAGE_PROMPTS.md (individual prompts) and PRODUCT_IMAGE_MANIFEST.csv '
        '(mapping/progress ledger). Copy the master prompt below; optionally attach this handoff too. '
        'Upload only these catalogue exports and owner-confirmed visual clarifications. Do not upload '
        'retail_seed.json, which also contains customers, orders and support records, or private books, '
        'credentials, hidden evaluation answers or private account links.\n\n'
        '## Clarify before generating\n\n'
        'All eight subjects need product description, material, model/design identification and important visible '
        'features. Confirm physical dimensions/geometry and which components are included. Keep colour slate '
        'as recorded; standard is a label, not a measured size. Shirt size is M but fabric/cut/neckline/fasteners '
        'are not specified. Do not infer fabric from Linen Shirt or a real brand from Juniper/Harbor.\n\n'
        'Ask about laptop casing/screen/open state/keyboard/ports and included parts; headphone form/earpiece '
        'construction/headband/wiredness and included parts; shirt actual fabric/cut/sleeves/neckline/fasteners; '
        'blender base/jug/lid/controls/dimensions and included parts. These are questions, not proposed facts. '
        'Record answers against subject IDs in a separate owner-approved clarification packet/version; do not '
        'edit the existing retail source under this task. A reviewed preparation follow-up can reconcile exports '
        'and incorporate clarified per-subject facts. Until then ready-for-generation remains zero.\n\n'
        '## Manual batches and resuming\n\n'
        'Plan at most eight main images under the conservative separate-subject mapping; zero may be '
        'generated from the present incomplete specifications. Optional alternate views are not counted or '
        'scheduled. If confirmed equivalent subjects later share an image, revise the explicit mapping first.\n\n'
        'After clarification, verify the selected account/service terms and input rights using '
        '[the image workflow](../../docs/research/PRODUCT_IMAGE_WORKFLOW.md). The owner handles generation '
        'manually in ChatGPT Images. Start with one ready subject per batch, inspect it, then explicitly choose '
        'the next ready IDs. This is a workflow choice, not a claimed service limit. '
        '[Official image documentation](https://learn.chatgpt.com/docs/image-generation), inspected November 10, '
        '2026, says ChatGPT web availability/limits depend on plan and workspace settings; no numeric quota '
        'or account entitlement has been verified. Respect the actual UI limit, stop when reached, and resume '
        'manually after availability returns. Never purchase credits or switch to an API to bypass a limit.\n\n'
        'Keep a working copy of the manifest with prompt/spec version, batch ID, generated-at UTC, actual '
        'download path/hash/MIME/dimensions, terms/input-rights evidence and reviewer decision. '
        'Status progression is BLOCKED_MISSING_ATTRIBUTES → READY_AFTER_CLARIFICATION (only after explicit '
        'specification/rights checks) → GENERATED_UNREVIEWED (only after actual download) → APPROVED or '
        'REVISE/REJECTED (only from a human visual decision). Usage rights have their own reviewed status; '
        'a pretty image does not clear rights. Record attribution as required, or a documented not-required '
        'finding; do not prefill it. Never mark a limit/error response as generated.\n\n'
        'At every pause save the ledger and list completed subject IDs/files, rejected/revision IDs, blocked '
        'IDs and next ready IDs. Resume by uploading the latest working ledger and clarification packet. '
        'Skip subjects with an actual existing selected image unless a human requests a versioned revision. '
        'A chat completion statement is not evidence of a downloaded file or human approval. '
        'The exporter refuses any different existing output, protecting working progress from an accidental '
        'reset; do not delete or overwrite a progressed ledger to rerun it.\n\n'
        '## Returning files and checking mappings\n\n'
        'Download individual originals, not a screenshot/contact sheet. Intended names are '
        'img-{full original variant UUID}-main.png, exactly as in the manifest; confirm actual PNG bytes '
        'before using .png. If actual output has another format, record the real extension/MIME and a reviewed '
        'filename update rather than disguising it. Do not assume the chat automatically supplies the requested '
        'download filename; rename locally and verify. Proposed return location is a private local '
        'data/image_returns/{batch ID}/ directory, not created by this task and never web-served. '
        'Return originals plus the updated working manifest, clarification/actual prompt packet, generation '
        'dates and rights/human review evidence. No asset has yet been returned.\n\n'
        'Match each filename and subject ID to merchant_id/product_id/variant_id/SKU, compare the full-size '
        'image and thumbnail against confirmed colour/material/construction/components, reject text/logos/'
        'wrong variants, and verify no extra products are depicted. Record explicit human decisions. '
        'Keep originals immutable; approved derivative optimization/storage/import is a later reviewed step '
        'under the image workflow and O18. No automatic storefront integration or PostgreSQL mutation.\n\n'
        '## Complete copyable master prompt\n\n```text\n'
        'You are helping me produce fictional e-commerce catalogue images in ChatGPT Images. '
        'Use the attached CHATGPT_PRODUCT_IMAGE_INVENTORY.csv as the product source of truth, its Markdown '
        'companion for missing-detail analysis, CHATGPT_PRODUCT_IMAGE_PROMPTS.md for subject prompts, and '
        'the latest PRODUCT_IMAGE_MANIFEST.csv as the mapping/progress ledger. You cannot access my local '
        'project directory. Preserve every merchant ID, product ID, variant ID, SKU and IMAGE_SUBJECT_ID.\n\n'
        'First reconcile every inventory row to a manifest subject. Report blocked/ready/completed subjects '
        'and any conflicts. All current subjects are BLOCKED_MISSING_ATTRIBUTES. Ask one consolidated set of '
        'questions for missing specifications; DO NOT GENERATE an underspecified subject. Treat NOT SPECIFIED '
        'as unknown, not permission to choose details. Only my explicit per-subject confirmed specification '
        'can fill gaps; never infer a material from Linen Shirt or a brand/logo from Juniper/Harbor. '
        'If attachments conflict or a clarification is unmapped, stop and ask instead of guessing.\n\n'
        'After I supply and confirm the complete facts and choose ready subject IDs, generate one main image '
        'for every unique ready IMAGE_SUBJECT_ID, across as many owner-requested manual batches as your '
        'actual generation limits allow. Do not merge same-name subjects or create new products/variants. '
        'Do not generate blocked subjects. Do not silently skip ready subjects: list all remaining IDs.\n\n'
        + STYLE + '\n\n'
        'Use only confirmed product characteristics. Merchant/product names are metadata, not visible text '
        'or logos. No real brand logos, misleading features, performance claims, added accessories or '
        'invented certification marks. One subject per individual image; no collages or embedded labels. '
        'Return the IMAGE_SUBJECT_ID and intended filename separately in the chat, outside the image.\n\n'
        'At actual service limits stop, state the incomplete IDs and wait for me to resume; do not buy credits, '
        'use paid APIs or automate mass generation. Do not claim a background batch will continue after the '
        'chat stops. After each batch provide a copyable progress ledger with subject ID, intended filename, '
        'whether an image was actually produced, remaining/blocking details and next IDs. Do not invent '
        'downloaded file paths, timestamps, hashes, account limits, rights clearance or my visual approval. '
        'When unavailable record NOT SPECIFIED. Human visual review remains NOT_REVIEWED until I explicitly '
        'provide the decision. A generated image is not an approved catalogue asset.\n\n'
        'On resume use my latest ledger and actual returned-file list to avoid duplicates. Create alternatives '
        'or revisions only when I request them, preserve identity and record version/parent references. '
        'End by reporting completed, blocked, rejected/revision and remaining subjects accurately.\n```\n'
    )
    return {
        'CHATGPT_PRODUCT_IMAGE_INVENTORY.csv': csv_text(inventory),
        'CHATGPT_PRODUCT_IMAGE_INVENTORY.md': inventory_md,
        'CHATGPT_PRODUCT_IMAGE_PROMPTS.md': prompts_md,
        'PRODUCT_IMAGE_MANIFEST.csv': csv_text(manifest),
        'CHATGPT_IMAGES_HANDOFF.md': handoff,
    }


CATALOGUE_FOLDER = 'data/exports/catalogue_18'
CATALOGUE_FILES = tuple(CATALOGUE_FOLDER + '/' + name for name in (
    'CHATGPT_PRODUCT_IMAGE_INVENTORY.csv', 'CHATGPT_PRODUCT_IMAGE_INVENTORY.md',
    'CHATGPT_PRODUCT_IMAGE_PROMPTS.md', 'PRODUCT_IMAGE_MANIFEST.csv',
    'CHATGPT_IMAGES_HANDOFF.md', 'PRODUCT_VARIANT_IMAGE_MAP.csv',
    'catalogue_18_export_manifest.json',
))
CATALOGUE_SCRATCH = 'qa/runs/catalogue_18/g3'
CATALOGUE_PINS = {
    'data/synthetic/catalogue_expansion_preview.json': 'dfb39b53e0245a7bac8cedc58000bf8a363980cf98b8ac8c1ee9c255cde728db',
    'data/synthetic/retail_catalogue_18.json': '153a2949b85c205d046f8d896992aaab995df4eccf87f8d70f99929e410bb8bf',
    'data/manifests/catalogue_18_preparation.json': '910178c5f23a732fe17c4d4f2cbb5b6b37d454da1cebdeefcc40e443497239de',
    'data/manifests/catalogue_18_image_subject_mapping.json': 'eee4de3d77f47cce49f214c4d2a75000d0c172799fef3a118ce006f798aeff5d',
    'docs/engineering/CATALOGUE_G3_EXPORTER_CHANGE_PLAN.md': '486372b31f8ce6d96f2b1801d1eb1af1d65391f4a1c80d9b1b395bcff74a7bcf',
    'data/generate_catalogue_expansion.py': 'c1b4977fbb60ee426f06bc10e198f6092fd315a991eafc88e3e69a49e4166501',
    'qa/verify_catalogue_expansion.py': '692d5687c83e3ccbb5f474036941b07a9a999caea1f9979d14a7a0b614f4ccac',
}


def catalogue_pins():
    # Legacy standalone copies must not require the new mode's first-party modules.
    from generate_catalogue_expansion import INPUT_HASHES
    return {**INPUT_HASHES, **CATALOGUE_PINS}


def load_catalogue_inputs():
    return {name: (ROOT / name).read_bytes() for name in catalogue_pins()}


def check_catalogue_inputs(inputs):
    pins = catalogue_pins()
    if set(inputs) != set(pins):
        raise ValueError('Unexpected or missing catalogue input')
    for name, expected in pins.items():
        if hashlib.sha256(inputs[name]).hexdigest() != expected:
            raise ValueError('Accepted catalogue/progress input differs: ' + name)


def validate_catalogue(baseline, fixture, mapping, progress_rows, preparation):
    import generate_catalogue_expansion as catalogue
    pins = catalogue_pins()
    catalogue.validate_combined(baseline, fixture)
    catalogue.validate_mapping(mapping, fixture, progress_rows, catalogue.INPUT_HASHES)
    if catalogue.json_bytes(preparation['counts']) != catalogue.json_bytes({'baseline': 162, 'new': 46, 'combined': 208}):
        raise ValueError('Accepted preparation counts differ')
    if preparation['outputs'] != {name: pins[name] for name in (
            'data/synthetic/catalogue_expansion_preview.json',
            'data/synthetic/retail_catalogue_18.json',
            'data/manifests/catalogue_18_image_subject_mapping.json')}:
        raise ValueError('Accepted preparation output hashes differ')
    if preparation['code'] != {name: pins[name] for name in (
            'data/generate_catalogue_expansion.py', 'qa/verify_catalogue_expansion.py')}:
        raise ValueError('Accepted preparation code hashes differ')
    products = {row['id']: row for row in fixture['tables']['products']}
    variants = {row['id']: row for row in fixture['tables']['product_variants']}
    subjects = {row['subject_id']: row for row in mapping['subjects']}
    for link in mapping['variant_mappings']:
        variant = variants[link['variant_id']]
        product = products[link['product_id']]
        subject = subjects[link['subject_id']]
        if (variant['product_id'] != product['id'] or subject['product_id'] != product['id']
                or {link['merchant_id'], variant['merchant_id'], product['merchant_id'], subject['merchant_id']} != {product['merchant_id']}
                or link['sku'] != variant['sku']):
            raise ValueError('Variant/image link crosses product or merchant')


def catalogue_prompts(inputs):
    import generate_catalogue_expansion as catalogue
    path = 'collaboration/snapshots/2026-11-12-before-g1-g3-approval/PRODUCT_CATALOGUE_EXPANSION_PROPOSAL.md'
    text = inputs[path].decode('utf-8').replace('\r\n', '\n')
    section = text.split('## 5. Image-subject requirements and ten draft prompts', 1)[1].split('## 6.', 1)[0]
    prompts = {}
    for block in section.split('\n### ')[1:]:
        heading, body = block.split('\n\n', 1)
        prompts[heading.split()[0]] = body.split('\n\n', 1)[0].strip() + '\n'
    pending = 'Proposed presentation: one matching pair; this sale-unit/presentation choice awaits owner review.'
    if prompts['CATIMG-J01'].count(pending) != 1:
        raise ValueError('Frozen sneaker prompt differs from reviewed paragraph')
    prompts['CATIMG-J01'] = prompts['CATIMG-J01'].replace(pending, 'Show one matching pair, the owner-approved sale unit.')
    if set(prompts) != {'CATIMG-' + label for label, *_ in catalogue.PRODUCTS}:
        raise ValueError('Expected exactly ten reviewed draft paragraphs')
    return prompts


def build_catalogue_exports(inputs):
    import generate_catalogue_expansion as catalogue
    check_catalogue_inputs(inputs)
    pins = catalogue_pins()
    fixture = json.loads(inputs['data/synthetic/retail_catalogue_18.json'])
    baseline = json.loads(inputs['data/synthetic/retail_seed.json'])
    mapping = json.loads(inputs['data/manifests/catalogue_18_image_subject_mapping.json'])
    preparation = json.loads(inputs['data/manifests/catalogue_18_preparation.json'])
    progress = list(csv.DictReader(io.StringIO(inputs['data/exports/PRODUCT_IMAGE_MANIFEST.csv'].decode('utf-8'))))
    validate_catalogue(baseline, fixture, mapping, progress, preparation)
    new_prompts = catalogue_prompts(inputs)
    tables = fixture['tables']
    merchants = {row['id']: row for row in tables['merchants']}
    products = {row['id']: row for row in tables['products']}
    variants = {row['id']: row for row in tables['product_variants']}
    inventory_by_variant = {row['variant_id']: row for row in tables['inventory']}
    extras = ['Variant SKUs', 'Variant count', 'Prompt status', 'Generation readiness', 'Unresolved details']
    columns = list(progress[0]) + extras
    manifest = []
    inventory = []
    variant_map = []
    prompt_sections = []
    gaps = 'Owner prompt approval pending. Unspecified visible construction must not be invented; no technical or package claims.'
    for subject in mapping['subjects']:
        product = products[subject['product_id']]
        merchant = merchants[subject['merchant_id']]
        old = 'preserved_manifest_row' in subject
        if old:
            row = {column: subject['preserved_manifest_row'].get(column, '') for column in columns}
            row.update({'Variant SKUs': '; '.join(subject['skus']), 'Variant count': str(len(subject['variant_ids'])),
                        'Prompt status': 'PRESERVED_EXISTING_PROMPT', 'Generation readiness': 'EXISTING_PROGRESS_PRESERVED',
                        'Unresolved details': 'Existing mapping, rights and human visual decisions remain pending; preserved progress is authoritative.'})
        else:
            row = dict.fromkeys(columns, MISSING)
            row.update({
                'Image subject ID': subject['subject_id'], 'Associated product IDs/SKUs': product['id'] + ' / ' + '; '.join(subject['skus']),
                'Variant IDs': '; '.join(subject['variant_ids']), 'Merchant ID': merchant['id'], 'Merchant name': merchant['name'],
                'Product ID': product['id'], 'Product name': product['name'], 'SKU': '; '.join(subject['skus']), 'Category': product['category'],
                'Intended filename': subject['intended_filename'], 'Main image prompt': new_prompts[subject['subject_id']],
                'Generation status': 'NOT_GENERATED', 'Visual review status': 'NOT_REVIEWED', 'Usage-rights review': 'NOT_REVIEWED',
                'Planned image source': 'ChatGPT Images (owner-operated; not executed)',
                'Prompt version': 'catalogue-18-draft-2026-11-13',
                'Prompt SHA256': hashlib.sha256(new_prompts[subject['subject_id']].encode('utf-8')).hexdigest(),
                'Source SHA256': pins['data/synthetic/retail_catalogue_18.json'],
                'Verified source attributes': json.dumps({'product_id': product['id'], 'category': product['category'], 'variant_ids': subject['variant_ids']}, sort_keys=True),
                'Approved visual attributes': product['description'], 'Visual design approval': 'APPROVED_DESIGN_ONLY',
                'Visual approval ID': 'MOBILE-CAT-2026-11-11-01; CAT-G1 2026-11-12',
                'Image sharing': 'SAME_PRODUCT_APPROVED_SIZES_ONLY' if len(subject['variant_ids']) > 1 else 'SEPARATE',
                'Approval record SHA256': pins['docs/product/CATALOGUE_G1_G3_APPROVAL_2026-11-12.md'],
                'Provenance/source notes': 'Accepted synthetic CAT-G2 fixture; owner-approved CAT-G1 design/mapping. Frozen proposal paragraph retained, J01 pair decision applied. No image or rights approval.',
                'Notes': 'Draft prompt for owner review; no generated asset. ' + gaps,
                'Import status': 'NOT_IMPORTED', 'Mapping status': 'PLANNED_NO_ASSET',
                'Variant SKUs': '; '.join(subject['skus']), 'Variant count': str(len(subject['variant_ids'])),
                'Prompt status': 'DRAFT_PENDING_OWNER_REVIEW', 'Generation readiness': 'OWNER_PROMPT_REVIEW_REQUIRED', 'Unresolved details': gaps,
            })
        manifest.append(row)
        prompt = row['Main image prompt']
        prompt_sections.append(
            f"## {subject['subject_id']}\n\nMerchant: {merchant['name']} ({merchant['id']}). Product: {product['name']} ({product['id']}).\n\n"
            f"Variant IDs: {'; '.join(subject['variant_ids'])}. Intended filename: `{subject['intended_filename']}`.\n\n"
            f"Prompt status: {row['Prompt status']}. Generation status: {row['Generation status']}.\n\n```text\n"
            + prompt + ('' if prompt.endswith('\n') else '\n') + '```\n\n')
        for variant_id in subject['variant_ids']:
            variant = variants[variant_id]
            stock = inventory_by_variant[variant_id]
            core = {'merchant_id': merchant['id'], 'product_id': product['id'], 'variant_id': variant_id,
                    'name': product['name'], 'category': product['category'], 'sku': variant['sku'],
                    'attributes': variant['attributes'], 'catalogue_price_cents': variant['catalogue_price_cents'],
                    'currency': variant['currency'], 'on_hand': stock['on_hand'], 'reserved': stock['reserved'], 'source_kind': 'synthetic'}
            inventory.append({
                'Merchant ID': merchant['id'], 'Merchant name': merchant['name'], 'Product ID': product['id'],
                'Variant ID': variant_id, 'SKU': variant['sku'], 'Product name': product['name'], 'Category': product['category'],
                'Variant attributes': json.dumps(variant['attributes'], sort_keys=True), 'Catalogue price cents': variant['catalogue_price_cents'],
                'Currency': variant['currency'], 'On hand': stock['on_hand'], 'Reserved': stock['reserved'],
                'IMAGE_SUBJECT_ID': subject['subject_id'], 'Intended filename': subject['intended_filename'],
                'Source-record facts': json.dumps(core, sort_keys=True), 'Owner-approved visual attributes': row['Approved visual attributes'],
                'Generation status': row['Generation status'], 'Visual review status': row['Visual review status'],
                'Prompt status': row['Prompt status'], 'Generation readiness': row['Generation readiness'], 'Unresolved details': row['Unresolved details'],
            })
            variant_map.append({'Merchant ID': merchant['id'], 'Product ID': product['id'], 'Variant ID': variant_id,
                                'SKU': variant['sku'], 'Image subject ID': subject['subject_id'], 'Intended filename': subject['intended_filename']})
    prompt_md = ('# Catalogue 18 — subject prompts\n\n18 subjects for26 variants. Ten new paragraphs are DRAFT_PENDING_OWNER_REVIEW; zero new images authorized here. '
                 'The eight old prompt bodies are preserved historical instructions, not new permission to regenerate them. '
                 'Current staged manifest status is authoritative. Approve a draft and give separate generation instructions before any image production.\n\n'
                 + ''.join(prompt_sections))
    compact_inventory = [{key: row[key] for key in ('Merchant name', 'Product name', 'SKU', 'Variant attributes', 'On hand', 'IMAGE_SUBJECT_ID', 'Intended filename', 'Generation status')} for row in inventory]
    new_subjects = [{'Image subject ID': row['Image subject ID'], 'Merchant': row['Merchant name'], 'Product': row['Product name'],
                     'Approved visual attributes': row['Approved visual attributes'], 'Intended filename': row['Intended filename'],
                     'Readiness': row['Generation readiness']} for row in manifest if row['Image subject ID'].startswith('CATIMG-')]
    inventory_md = (
        '# Catalogue 18 — staged image inventory\n\n'
        'Like five: sizes are stock bins; a design picture can label several bins of the same approved product. '
        'Six sneaker sizes use one J01 picture and four hoodie sizes use one H05 picture. Different products and shops keep separate subjects.\n\n'
        '**2 merchants /18 products /26 variants /26 inventory rows /18 main subjects.** CAT-G2 acceptance verified; original162 rows preserved. '
        'Eight existing subjects retain their current progress; ten new subjects are NOT_GENERATED/NOT_REVIEWED, with draft prompts pending owner review. '
        'No image generation is authorized by this packet. Source-record facts are verified fictional fixture values; owner-approved visuals remain creative design facts, not measured physical claims.\n\n'
        '## Variant inventory\n\n' + markdown_table(compact_inventory) + '\n## Ten prepared new subjects\n\n' + markdown_table(new_subjects)
        + '\n## Mapping and review\n\nOne subject belongs to one product and merchant. Each variant retains its own SKU, price and inventory. '
        'Only approved size variants within J01 or H05 share.26 minus5 redundant sneaker slots minus3 hoodie slots equals18 subjects. '
        'The product-level photo makes no exact photographed-size claim. Standard is a size sentinel, not dimensions. '
        'Existing shirt correction and laptop detail reviews remain pending; nothing here accepts previous pixels or rights.\n\n'
        'Use [CSV](CHATGPT_PRODUCT_IMAGE_INVENTORY.csv), [prompts](CHATGPT_PRODUCT_IMAGE_PROMPTS.md), [variant map](PRODUCT_VARIANT_IMAGE_MAP.csv), '
        '[private local manifest](PRODUCT_IMAGE_MANIFEST.csv), [handoff](CHATGPT_IMAGES_HANDOFF.md) and [hash manifest](catalogue_18_export_manifest.json). '
        'The original eight-subject exports remain unchanged outside this folder.\n')
    handoff = (
        '# Catalogue 18 — ChatGPT Images review handoff\n\n'
        'Like five: carry the approved labels to the picture maker only after you approve the draft instructions. '
        'Do not give it the whole pretend customer/order database.\n\n'
        '**Preparation only. Ten new subjects have draft prompts; zero are authorized for generation by CAT-G3 tooling.** '
        'Approve the relevant prompt/main-view details and separately choose generation IDs. Do not invent unspecified visible construction, ports, controls, electrical details, dimensions or included accessories.\n\n'
        '## Catalogue-only transfer\n\n'
        'For a later explicitly authorized manual session, use CHATGPT_PRODUCT_IMAGE_INVENTORY.csv, its Markdown companion if useful, '
        'and only the selected new CATIMG sections of CHATGPT_PRODUCT_IMAGE_PROMPTS.md. These contain fictional catalogue facts and intended filenames. '
        'Keep PRODUCT_IMAGE_MANIFEST.csv, internal export/provenance/rights indices and private review notes local. '
        'Do not upload retail_seed.json, retail_catalogue_18.json, customer/order/support records, credentials, books or hidden evaluation answers.\n\n'
        '## Ten prepared subjects and intended outputs\n\n' + markdown_table(new_subjects)
        + '\n## Review, generation and return procedure\n\n'
        'First verify each selected subject against its merchant/product/variant mapping and approve its exact draft. '
        'The six J01 sizes share one matching-pair image; the four H05 sizes share one hoodie image; do not merge other products or merchants. '
        'No alternate views, batch automation or paid API use is authorized.\n\n'
        + STYLE + '\n\n'
        'After separate generation authorization, use only approved subject instructions, keep identity labels outside pixels and respect the actual service limits. '
        'Record the actual executed prompt, generation date/service when known, downloaded original and its SHA-256/MIME/dimensions, rights/attribution evidence and human decision. '
        'Unknown facts remain NOT SPECIFIED. A generated picture is not a visual or rights approval. '
        'Verify actual PNG bytes before applying an intended .png filename; record a reviewed real-format filename change if needed. '
        'Do not claim that any intended output below already exists.\n\n'
        'Keep the original eight subjects and their pending mappings/corrections intact. Old prompt blocks are retained for traceability; do not regenerate them by accident. '
        'Existing manifests may refer to assets relative to the repository root; they were not copied into this folder. '
        'The old importer is limited to its earlier eight-subject workflow. New image returns require a separate reviewed import scope; '
        'do not point the old importer at this staged CSV or replace current live exports. No storefront, database or deployment integration is performed.\n')
    outputs = {
        CATALOGUE_FILES[0]: csv_text(inventory).encode('utf-8'), CATALOGUE_FILES[1]: inventory_md.encode('utf-8'),
        CATALOGUE_FILES[2]: prompt_md.encode('utf-8'), CATALOGUE_FILES[3]: csv_text(manifest).encode('utf-8'),
        CATALOGUE_FILES[4]: handoff.encode('utf-8'), CATALOGUE_FILES[5]: csv_text(variant_map).encode('utf-8'),
    }
    code = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in ('data/export_product_images.py', 'qa/verify_catalogue_18_image_exports.py')}
    outputs[CATALOGUE_FILES[6]] = catalogue.json_bytes({
        'schema_version': 1, 'scope': 'CAT-G3 staged exports; owner review pending',
        'inputs': {name: hashlib.sha256(raw).hexdigest() for name, raw in inputs.items()}, 'code': code,
        'outputs': {name: hashlib.sha256(raw).hexdigest() for name, raw in outputs.items()},
        'counts': {'merchants': 2, 'products': 18, 'variants': 26, 'image_subjects': 18, 'new_image_subjects': 10},
        'progress_baseline_sha256': pins['data/exports/PRODUCT_IMAGE_MANIFEST.csv'], 'generation_authorized': False,
    })
    return outputs


def resolve_catalogue_root(value):
    import generate_catalogue_expansion as catalogue
    path = catalogue.checked_path(Path(value))
    allowed = {ROOT, *(ROOT / CATALOGUE_SCRATCH / name for name in ('repro-a', 'repro-b', 'negative-cases', 'refusal'))}
    if path in allowed:
        return path
    if path.parent == ROOT / CATALOGUE_SCRATCH and path.name.startswith('recovery-'):
        registry = catalogue.checked_path(ROOT / CATALOGUE_SCRATCH / 'recovery_roots.json')
        if registry.is_file() and path.relative_to(ROOT).as_posix() in json.loads(registry.read_bytes())['output_roots']:
            return path
    raise ValueError('Output root outside the exact CAT-G3 allowlist')


def write_catalogue_exports(outputs, output_root):
    import generate_catalogue_expansion as catalogue
    root = resolve_catalogue_root(output_root)
    if set(outputs) != set(CATALOGUE_FILES) or outputs != build_catalogue_exports(load_catalogue_inputs()):
        raise ValueError('Seven-file packet or accepted inputs differ at write boundary')
    destinations = {name: catalogue.checked_path(root / name) for name in CATALOGUE_FILES}
    existing = []
    for name, path in destinations.items():
        if path.exists():
            if not path.is_file() or path.read_bytes() != outputs[name]:
                raise FileExistsError('Conflicting staged export; no writes: ' + str(path))
            existing.append(name)
    if existing:
        if len(existing) != len(CATALOGUE_FILES):
            raise FileExistsError('Incomplete staged packet retained; use a recorded recovery root')
        return 'UNCHANGED'
    for name, path in destinations.items():
        check_catalogue_inputs(load_catalogue_inputs())
        catalogue.checked_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        catalogue.checked_path(path)
        with path.open('xb') as stream:
            stream.write(outputs[name])
    return 'CREATED'


def catalogue_main():
    parser = argparse.ArgumentParser(description='Prepare only the authorized catalogue-18 staged packet.')
    parser.add_argument('--catalogue-18', action='store_true', required=True)
    parser.add_argument('--output-root', type=Path, required=True)
    args = parser.parse_args()
    status = write_catalogue_exports(build_catalogue_exports(load_catalogue_inputs()), args.output_root)
    print(f'{status}: seven staged exports; 18 products; 26 variants; 18 subjects; 10 new draft prompts; no images generated')


def main():
    raw = SOURCE.read_bytes()
    outputs = build_exports(json.loads(raw), hashlib.sha256(raw).hexdigest())
    changed = [name for name, content in outputs.items()
               if (EXPORTS / name).exists() and (EXPORTS / name).read_bytes() != content.encode('utf-8')]
    if changed:
        raise FileExistsError('Existing exports differ; preserve generation/review progress and reconcile explicitly: ' + ', '.join(changed))
    EXPORTS.mkdir(exist_ok=True)
    for name, content in outputs.items():
        path = EXPORTS / name
        if not path.exists():
            with path.open('x', encoding='utf-8', newline='') as stream:
                stream.write(content)
    print('Prepared five catalogue-only export files; no source edits, image generation or application changes.')
    print('Inspect the inventory/handoff for actual counts, clarification blocks and conservative subject mapping.')


if __name__ == '__main__':
    if '--catalogue-18' in sys.argv[1:]:
        catalogue_main()
    else:
        main()
