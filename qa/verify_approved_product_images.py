"""Independent approved-packet/source checks and isolated preservation probes; no image generation."""
from collections import Counter
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL_HASHES = {
    'CHATGPT_IMAGES_HANDOFF.md': '4639fd2c1b1a243450330caf5f9137ca85b57c72c6eda24793cef90e83a32a5e',
    'CHATGPT_PRODUCT_IMAGE_INVENTORY.csv': '220552c72e463e9425f674d0783805c68b30fc25fd986c85d924da250f2818d6',
    'CHATGPT_PRODUCT_IMAGE_INVENTORY.md': '5df032fee1d5b0056607c74bff81b00e382e760cf975a42302c6c3b1264e8e67',
    'CHATGPT_PRODUCT_IMAGE_PROMPTS.md': '5fa16fdff4a48faeb9b2062976be7ad0e568743685bbc54f2a07cc84747b1acc',
    'PRODUCT_IMAGE_MANIFEST.csv': 'aeb44eb95e558279fe2e117f9e81a8496900a780910ea1cb00b3da8d6c15b618',
}
SOURCE_HASH = '6c69a67a738f35e045d34c8c25327fa767724ebe55b690d1ea0d8ba7582fff27'
PROPOSAL_HASH = '64435ef24ead16dfea1da3d1a719e6565000eaca14d725ff0ab134b00879af29'


def verify_packet(inventory, manifest, inventory_md, prompts_md, tables, approval, approval_hash, original_inventory):
    variants = {row['id']: row for row in tables['product_variants']}
    products = {row['id']: row for row in tables['products']}
    merchants = {row['id']: row for row in tables['merchants']}
    old = {row['Variant ID']: row for row in original_inventory}
    assert len(inventory) == len(manifest) == len(variants) == 8, 'Coverage count differs'
    assert {row['Variant ID'] for row in inventory} == set(variants), 'Variant coverage differs'
    assert {row['Product ID'] for row in inventory} == set(products), 'Product coverage differs'
    assert {row['Merchant ID'] for row in inventory} == set(merchants), 'Merchant coverage differs'
    assert len({row['IMAGE_SUBJECT_ID'] for row in inventory}) == 8, 'Merged subject IDs'
    assert len({row['Suggested image filename'] for row in inventory}) == 8, 'Reused filename'
    by_subject = {row['Image subject ID']: row for row in manifest}
    assert len(by_subject) == 8, 'Duplicate manifest subject'
    assert set(by_subject) == {row['IMAGE_SUBJECT_ID'] for row in inventory}, 'Manifest coverage differs'
    assert approval['image_sharing'] == 'SEPARATE'
    assert approval['approval_id'] == 'owner-visual-2026-11-10-v1'
    assert approval['approval_date'] == '2026-11-10'
    assert approval['source_sha256'] == SOURCE_HASH and approval['proposal_sha256'] == PROPOSAL_HASH
    assert approval['preapproval_export_sha256'] == ORIGINAL_HASHES
    assert 'Muted blue-grey' in approval['slate_rendering']
    expected_design = {f'DEMO-{merchant}-{kind}': design for merchant in range(2)
                       for kind, design in enumerate(('L', 'H', 'S', 'B'))}
    expected_proposal = {f'DEMO-{merchant}-{kind}': f'V{merchant * 4 + kind + 1:02d}'
                         for merchant in range(2) for kind in range(4)}
    assert approval['design_by_sku'] == expected_design, 'Wrong approved type mapping'
    assert approval['proposal_by_sku'] == expected_proposal, 'Wrong approved proposal mapping'
    critical_features = {
        'L': ('aluminium', '32 x 22', '2 cm', '105 degrees', 'central hinge', 'uniform bezel',
              'inactive screen', 'unlettered', 'without a number pad', 'centred rectangular trackpad',
              'two usb-c-shaped openings on the left', 'one usb-a-shaped opening on the right'),
        'H': ('over-ear', 'oval', 'polymer', 'synthetic-leather', 'woven fabric underside',
              'two narrow brushed-metal', 'lower left cup', '1.2 m', '3.5 mm-shaped',
              'strain relief', 'no microphone boom', 'no detached cable'),
        'S': ('plain-weave linen', 'slub', 'regular straight cut', 'long sleeves', 'point collar',
              'size m', 'six', 'one matching button on each cuff', "wearer's left chest",
              'curved hem', "viewer's right", 'no hanger'),
        'B': ('slate polymer', 'rounded square', '15 x 15', 'clear glass', '38 cm',
              "viewer's right", 'without a separate measuring cap', 'round slate front dial',
              'four stainless-steel blades', 'empty jug', 'power cord', 'rear',
              'regional plug/contact geometry', 'unspecified', 'undamaged'),
    }
    for design, phrases in critical_features.items():
        description = ' '.join(approval['designs'][design].values()).lower()
        assert all(phrase in description for phrase in phrases), 'Approved design feature missing'

    for row in inventory:
        variant = variants[row['Variant ID']]
        product = products[variant['product_id']]
        merchant = merchants[variant['merchant_id']]
        assert product['merchant_id'] == variant['merchant_id']
        expected = {'Merchant ID': merchant['id'], 'Merchant name': merchant['name'],
                    'Product ID': product['id'], 'Variant ID': variant['id'], 'SKU': variant['sku'],
                    'Product name': product['name'], 'Category': product['category'],
                    'Product description': 'NOT SPECIFIED', 'Material': 'NOT SPECIFIED',
                    'Model': 'NOT SPECIFIED', 'Important visible features': 'NOT SPECIFIED',
                    'Colour': variant['attributes']['color'], 'Size or variant': variant['attributes']['size']}
        assert all(row[key] == value for key, value in expected.items()), 'Source facts changed'
        facts = json.loads(row['Verified source attributes'])
        assert facts == {'merchant_id': merchant['id'], 'merchant_name': merchant['name'],
                         'product_record': product, 'variant_record': variant}, 'Source JSON changed'
        approved = {'colour': variant['attributes']['color'], 'colour_rendering': approval['slate_rendering'],
                    'source_size': variant['attributes']['size'],
                    **approval['designs'][expected_design[variant['sku']]]}
        assert json.loads(row['Approved visual attributes']) == approved, 'Approved visual differs'
        assert row['Visual proposal ID'] == expected_proposal[variant['sku']]
        assert row['Visual approval ID'] == approval['approval_id']
        assert row['Image sharing'] == 'SEPARATE', 'Wrong sharing state'
        assert row['Image-generation status'] == 'READY_FOR_GENERATION', 'False generation state'
        assert row['Subject identity status'] == 'OWNER_APPROVED_SEPARATE_SUBJECT'
        for key in ('IMAGE_SUBJECT_ID', 'Suggested image filename'):
            assert row[key] == old[variant['id']][key], 'Original mapping changed'
        assert row['Source SHA256'] == SOURCE_HASH
        assert row['Approval record SHA256'] == approval_hash
        item = by_subject[row['IMAGE_SUBJECT_ID']]
        for key in ('Merchant ID', 'Merchant name', 'Product ID', 'SKU', 'Category', 'Product name',
                    'Verified source attributes', 'Approved visual attributes', 'Visual proposal ID',
                    'Visual approval ID', 'Image sharing', 'Source SHA256', 'Approval record SHA256'):
            assert item[key] == row[key], 'Manifest/inventory disagreement'
        assert item['Variant IDs'] == variant['id']
        assert item['Associated product IDs/SKUs'] == product['id'] + ' / ' + variant['sku']
        assert item['Intended filename'] == row['Suggested image filename']
        assert item['Generation status'] == 'READY_FOR_GENERATION', 'False generated claim'
        assert item['Visual design approval'] == 'APPROVED'
        assert item['Visual review status'] == item['Usage-rights review'] == 'NOT_REVIEWED', 'False image approval'
        for key in ('Image source', 'Generation date', 'File location', 'Original SHA256',
                    'Actual MIME/dimensions', 'Terms URL/access date', 'Attribution requirements'):
            assert item[key] == 'NOT SPECIFIED', 'Invented file/rights evidence'
        prompt = item['Main image prompt']
        assert approved['description'] in prompt and approved['material'] in prompt and approved['model'] in prompt
        assert approval['slate_rendering'] in prompt
        for key in ('Merchant ID', 'Merchant name', 'Product ID', 'Variant ID', 'SKU', 'Product name', 'Category'):
            assert f'{key}: {row[key]}\n' in prompt, 'Prompt identity differs'
        assert f'IMAGE_SUBJECT_ID: {row["IMAGE_SUBJECT_ID"]}\n' in prompt
        assert f'Intended filename: {row["Suggested image filename"]}\n' in prompt
        assert item['Prompt SHA256'] == hashlib.sha256(prompt.encode()).hexdigest()
        for phrase in ('Photorealistic e-commerce studio photography', 'Square 1:1', 'Warm off-white',
                       'Soft realistic lighting', 'Product centred', 'fully visible', '75–85%',
                       'Accurate materials, colours and construction', 'No logos of any kind',
                       'No text, watermarks or pricing', 'No additional products or accessories',
                       'independently', 'Do not merge jobs'):
            assert phrase in prompt, 'Prompt style/isolation missing'
        if expected_design[variant['sku']] == 'B':
            assert 'contacts/prongs are not visible' in prompt and 'Do not invent regional plug geometry' in prompt

    sections = dict(re.findall(r'^## (IMG-[^\n]+)\n\n```text\n(.*?)```', prompts_md, re.M | re.S))
    assert len(sections) == 8 and set(sections) == set(by_subject)
    assert all(sections[key] == row['Main image prompt'] for key, row in by_subject.items()), 'Prompt file disagreement'
    lines = inventory_md.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith('| Merchant ID |'))
    columns = [cell.strip() for cell in lines[start].strip('|').split('|')]
    markdown_rows = []
    for line in lines[start + 2:]:
        if not line.startswith('|'):
            break
        cells = [cell.strip().replace('&#124;', '|').replace('<br>', '\n') for cell in line.strip('|').split('|')]
        markdown_rows.append(dict(zip(columns, cells, strict=True)))
    assert markdown_rows == inventory, 'Markdown/CSV disagreement'


def main():
    source = (ROOT / 'data/synthetic/retail_seed.json').read_bytes()
    assert hashlib.sha256(source).hexdigest() == SOURCE_HASH
    assert hashlib.sha256((ROOT / 'data/exports/PRODUCT_VISUAL_ATTRIBUTE_PROPOSALS.md').read_bytes()).hexdigest() == PROPOSAL_HASH
    export_dir = ROOT / 'data/exports'
    approval_raw = (export_dir / 'APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md').read_bytes()
    approval = json.loads(re.search(r'```json\n(.*?)\n```', approval_raw.decode(), re.S).group(1))
    archive_path = export_dir / 'archive/2026-11-10-before-visual-approval.zip'
    evidence = json.loads(archive_path.with_suffix('.json').read_text())
    assert evidence['archive_sha256'] == hashlib.sha256(archive_path.read_bytes()).hexdigest()
    assert evidence['members'] == ORIGINAL_HASHES
    with zipfile.ZipFile(archive_path) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist())) == 5
        assert set(archive.namelist()) == set(ORIGINAL_HASHES)
        originals = {name: archive.read(name) for name in archive.namelist()}
    assert {name: hashlib.sha256(raw).hexdigest() for name, raw in originals.items()} == ORIGINAL_HASHES
    original_inventory = list(csv.DictReader(io.StringIO(originals['CHATGPT_PRODUCT_IMAGE_INVENTORY.csv'].decode())))
    inventory = list(csv.DictReader(io.StringIO((export_dir / 'CHATGPT_PRODUCT_IMAGE_INVENTORY.csv').read_text(encoding='utf-8'))))
    manifest = list(csv.DictReader(io.StringIO((export_dir / 'PRODUCT_IMAGE_MANIFEST.csv').read_text(encoding='utf-8'))))
    inventory_md = (export_dir / 'CHATGPT_PRODUCT_IMAGE_INVENTORY.md').read_text(encoding='utf-8')
    prompts_md = (export_dir / 'CHATGPT_PRODUCT_IMAGE_PROMPTS.md').read_text(encoding='utf-8')
    tables = json.loads(source)['tables']
    exported_text = approval_raw.decode() + '\n'.join((export_dir / name).read_text(encoding='utf-8') for name in ORIGINAL_HASHES)
    assert not any(row['email'] in exported_text for table in ('customers', 'staff') for row in tables[table]), 'Customer/staff data exported'
    approval_hash = hashlib.sha256(approval_raw).hexdigest()
    verify_packet(inventory, manifest, inventory_md, prompts_md, tables, approval, approval_hash, original_inventory)
    mutations = {
        'missing_product': lambda rows, ledger: rows.pop(),
        'false_source_material': lambda rows, ledger: rows[0].update({'Material': 'aluminium'}),
        'wrong_merchant': lambda rows, ledger: rows[0].update({'Merchant ID': rows[-1]['Merchant ID']}),
        'merged_subject': lambda rows, ledger: rows[1].update({'IMAGE_SUBJECT_ID': rows[0]['IMAGE_SUBJECT_ID']}),
        'shared_filename': lambda rows, ledger: rows[1].update({'Suggested image filename': rows[0]['Suggested image filename']}),
        'wrong_sharing': lambda rows, ledger: rows[0].update({'Image sharing': 'SHARED'}),
        'wrong_approved_material': lambda rows, ledger: rows[0].update({'Approved visual attributes': json.dumps({**json.loads(rows[0]['Approved visual attributes']), 'material': 'titanium'})}),
        'false_generated_file': lambda rows, ledger: ledger[0].update({'Generation status': 'GENERATED', 'File location': 'invented.png'}),
        'false_visual_approval': lambda rows, ledger: ledger[0].update({'Visual review status': 'APPROVED'}),
        'wrong_prompt_design': lambda rows, ledger: ledger[0].update({'Main image prompt': ledger[0]['Main image prompt'].replace('aluminium', 'titanium')}),
    }
    rejected = []
    for name, mutation in mutations.items():
        rows, ledger = copy.deepcopy((inventory, manifest))
        mutation(rows, ledger)
        try:
            verify_packet(rows, ledger, inventory_md, prompts_md, tables, approval, approval_hash, original_inventory)
        except AssertionError:
            rejected.append(name)
        else:
            raise AssertionError('Corrupt packet accepted: ' + name)

    with tempfile.TemporaryDirectory(prefix='approved-images-qa-') as directory:
        isolated = Path(directory).resolve()
        for relative in ('data/apply_approved_visuals.py', 'data/export_product_images.py',
                         'data/synthetic/retail_seed.json', 'data/exports/APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md',
                         'data/exports/PRODUCT_VISUAL_ATTRIBUTE_PROPOSALS.md'):
            destination = isolated / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, destination)
        target = isolated / 'data/exports'
        for name, raw in originals.items():
            (target / name).write_bytes(raw)
        command = [sys.executable, str(isolated / 'data/apply_approved_visuals.py')]
        subprocess.run(command, capture_output=True, text=True, check=True)
        before = {name: (target / name).read_bytes() for name in originals}
        assert before == {name: (export_dir / name).read_bytes() for name in originals}, 'Isolated update differs'
        archive_before = {path.name: path.read_bytes() for path in (target / 'archive').iterdir()}
        subprocess.run(command, capture_output=True, text=True, check=True)
        assert before == {name: (target / name).read_bytes() for name in originals}, 'Rerun changes exports'
        assert archive_before == {path.name: path.read_bytes() for path in (target / 'archive').iterdir()}, 'Rerun changes archive'
        ledger_path = target / 'PRODUCT_IMAGE_MANIFEST.csv'
        ledger_path.write_bytes(ledger_path.read_bytes() + b'HUMAN-PROGRESS-CANARY\n')
        progress = {name: (target / name).read_bytes() for name in originals}
        blocked = subprocess.run(command, capture_output=True, text=True)
        assert blocked.returncode != 0 and 'FileExistsError' in blocked.stderr, 'Human progress not protected'
        assert progress == {name: (target / name).read_bytes() for name in originals}, 'Progress changed on refusal'
        assert (isolated / 'data/synthetic/retail_seed.json').read_bytes() == source
    print(json.dumps({'status': 'PASS', 'scope': 'independent catalogue preparation only',
                      'products': 8, 'variants': 8, 'merchants': 2, 'image_subjects': 8,
                      'ready_for_generation': 8, 'image_sharing': 'SEPARATE',
                      'generated': 0, 'visual_approved': 0, 'archive_members_preserved': 5,
                      'corruptions_rejected': rejected, 'isolated_initial_update': 'PASS',
                      'identical_rerun_unchanged': True, 'human_progress_overwrite_refused': True,
                      'source_unchanged': True, 'application_tests': 'NOT TESTED'}, indent=2))


if __name__ == '__main__':
    main()
