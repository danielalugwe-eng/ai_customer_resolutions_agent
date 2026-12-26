"""Reconcile the current ungenerated export baseline; reject corrupt mappings/status claims."""
from collections import Counter
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def verify(inventory, manifest, inventory_md, prompts_md, tables, source_hash):
    merchants = {row['id']: row for row in tables['merchants']}
    products = {row['id']: row for row in tables['products']}
    variants = {row['id']: row for row in tables['product_variants']}
    assert len(inventory) == len(variants), 'Variant count differs'
    assert len({row['Variant ID'] for row in inventory}) == len(inventory), 'Repeated variant'
    assert {row['Variant ID'] for row in inventory} == set(variants), 'Missing/extra variant'
    assert {row['Product ID'] for row in inventory} == set(products), 'Missing/extra product'
    assert {row['Merchant ID'] for row in inventory} == set(merchants), 'Missing merchant'
    assert len({row['IMAGE_SUBJECT_ID'] for row in inventory}) == len(inventory), 'Merged subjects'
    assert len({row['Suggested image filename'] for row in inventory}) == len(inventory), 'Repeated filename'
    assert len(manifest) == len(inventory), 'Manifest coverage differs'
    assert len({row['Image subject ID'] for row in manifest}) == len(manifest), 'Manifest duplicate'
    by_subject = {row['Image subject ID']: row for row in manifest}
    assert set(by_subject) == {row['IMAGE_SUBJECT_ID'] for row in inventory}, 'Manifest subjects differ'
    prompts = dict(re.findall(r'^## (IMG-[^\n]+)\n\n```text\n(.*?)```', prompts_md, re.M | re.S))
    assert set(prompts) == set(by_subject), 'Prompt subjects differ'

    lines = inventory_md.splitlines()
    table_start = next(i for i, line in enumerate(lines) if line.startswith('| Merchant ID |'))
    headers = [cell.strip() for cell in lines[table_start].strip('|').split('|')]
    md_rows = []
    for line in lines[table_start + 2:]:
        if not line.startswith('|'):
            break
        values = [cell.strip().replace('&#124;', '|').replace('<br>', '\n') for cell in line.strip('|').split('|')]
        assert len(values) == len(headers), 'Markdown cell count differs'
        md_rows.append(dict(zip(headers, values, strict=True)))
    assert md_rows == inventory, 'CSV and Markdown disagree'

    for row in inventory:
        variant = variants[row['Variant ID']]
        product = products[variant['product_id']]
        merchant = merchants[product['merchant_id']]
        assert variant['merchant_id'] == product['merchant_id'], 'Invalid source join'
        expected = {
            'Merchant ID': merchant['id'], 'Merchant name': merchant['name'],
            'Product ID': product['id'], 'Variant ID': variant['id'], 'SKU': variant['sku'],
            'Product name': product['name'], 'Category': product['category'],
            'Product description': product.get('description', 'NOT SPECIFIED'),
            'Colour': variant['attributes'].get('color', 'NOT SPECIFIED'),
            'Material': variant['attributes'].get('material', 'NOT SPECIFIED'),
            'Model': variant['attributes'].get('model', 'NOT SPECIFIED'),
            'Size or variant': variant['attributes'].get('size', 'NOT SPECIFIED'),
            'Important visible features': variant['attributes'].get('visible_features', 'NOT SPECIFIED'),
        }
        assert all(row[key] == value for key, value in expected.items()), 'Invented or changed source fact'
        subject = row['IMAGE_SUBJECT_ID']
        filename = row['Suggested image filename']
        assert subject == 'IMG-' + variant['id'], 'Unstable subject ID'
        assert filename == 'img-' + variant['id'] + '-main.png', 'Wrong filename'
        assert row['Subject identity status'] == 'PROVISIONAL_SEPARATE_SUBJECT'
        assert row['Image-generation status'] == 'BLOCKED_MISSING_ATTRIBUTES', 'False ready/generated status'
        for key in ('Product description', 'Material', 'Model', 'Important visible features'):
            assert key in row['Missing attributes or ambiguities'], 'Missing gap flag'
        item = by_subject[subject]
        assert item['Merchant ID'] == merchant['id']
        assert item['Product name'] == product['name']
        assert item['Associated product IDs/SKUs'] == product['id'] + ' / ' + variant['sku']
        assert item['Variant IDs'] == variant['id']
        assert item['Intended filename'] == filename
        assert item['Generation status'] == row['Image-generation status']
        assert item['Visual review status'] == item['Usage-rights review'] == 'NOT_REVIEWED'
        for key in ('Image source', 'Generation date', 'Attribution requirements', 'File location',
                    'Original SHA256', 'Actual MIME/dimensions', 'Terms URL/access date'):
            assert item[key] == 'NOT SPECIFIED', 'Invented generation/rights evidence'
        prompt = item['Main image prompt']
        assert prompt == prompts[subject], 'Manifest and individual prompt differ'
        assert item['Prompt SHA256'] == hashlib.sha256(prompt.encode()).hexdigest(), 'Prompt hash differs'
        assert item['Source SHA256'] == source_hash, 'Source hash differs'
        for key, value in expected.items():
            assert f'{key}: {value}\n' in prompt, 'Prompt fact differs'
        assert f'IMAGE_SUBJECT_ID: {subject}\n' in prompt
        assert f'Intended filename: {filename}\n' in prompt
        for phrase in ('do not generate until', 'Square 1:1', 'Warm off-white', 'Soft realistic lighting',
                       'Product centred', 'fully visible', '75–85%', 'No invented logos',
                       'No text, watermarks or pricing', 'No additional products or accessories',
                       'Do not infer linen fabric', 'NOT SPECIFIED is missing information'):
            assert phrase in prompt, 'Prompt boundary/style missing'
    duplicate_products = len(tables['products']) - len({json.dumps(row, sort_keys=True) for row in tables['products']})
    duplicate_variants = len(tables['product_variants']) - len({json.dumps(row, sort_keys=True) for row in tables['product_variants']})
    patterns = Counter((products[row['product_id']]['name'], products[row['product_id']]['category'],
                        json.dumps(row['attributes'], sort_keys=True)) for row in variants.values())
    return {'merchants': len(merchants), 'products': len(products), 'variants': len(variants),
            'provisional_image_subjects': len(by_subject), 'requiring_clarification': len(inventory),
            'ready_for_generation': 0, 'exact_duplicate_products': duplicate_products,
            'exact_duplicate_variants': duplicate_variants,
            'matching_known_description_groups': sum(count > 1 for count in patterns.values())}


def main():
    source = (ROOT / 'data/synthetic/retail_seed.json').read_bytes()
    tables = json.loads(source)['tables']
    export_dir = ROOT / 'data/exports'
    inventory = list(csv.DictReader(io.StringIO((export_dir / 'CHATGPT_PRODUCT_IMAGE_INVENTORY.csv').read_text(encoding='utf-8'))))
    manifest = list(csv.DictReader(io.StringIO((export_dir / 'PRODUCT_IMAGE_MANIFEST.csv').read_text(encoding='utf-8'))))
    inventory_md = (export_dir / 'CHATGPT_PRODUCT_IMAGE_INVENTORY.md').read_text(encoding='utf-8')
    prompts_md = (export_dir / 'CHATGPT_PRODUCT_IMAGE_PROMPTS.md').read_text(encoding='utf-8')
    source_hash = hashlib.sha256(source).hexdigest()
    assignment = Path('C:/Users/user/.codex/attachments/1bd5fccd-9daf-4ed5-9a1f-51232d872d0b/Pasted text.txt').read_text(encoding='utf-8').rstrip()
    pack = (ROOT / 'docs/engineering/MILESTONE_1_AUTHORIZATION_PACK.md').read_text(encoding='utf-8').rstrip()
    assert pack.endswith(assignment), 'Pasted assignment is not preserved at the pack end'
    exported_text = '\n'.join(path.read_text(encoding='utf-8') for path in export_dir.iterdir() if path.is_file())
    assert not any(row['email'] in exported_text for key in ('customers', 'staff') for row in tables[key]), 'Private fixture email exported'
    counts = verify(inventory, manifest, inventory_md, prompts_md, tables, source_hash)
    mutations = {
        'missing_variant': lambda rows, ledger: rows.pop(),
        'wrong_sku': lambda rows, ledger: rows[0].update({'SKU': 'INVENTED-SKU'}),
        'wrong_merchant': lambda rows, ledger: rows[0].update({'Merchant ID': rows[-1]['Merchant ID']}),
        'merged_subject': lambda rows, ledger: rows[1].update({'IMAGE_SUBJECT_ID': rows[0]['IMAGE_SUBJECT_ID']}),
        'duplicate_filename': lambda rows, ledger: rows[1].update({'Suggested image filename': rows[0]['Suggested image filename']}),
        'invented_material': lambda rows, ledger: rows[0].update({'Material': 'titanium'}),
        'false_ready_status': lambda rows, ledger: rows[0].update({'Image-generation status': 'READY'}),
        'false_generated_file': lambda rows, ledger: ledger[0].update({'Generation status': 'GENERATED', 'File location': 'imaginary.png'}),
        'false_visual_approval': lambda rows, ledger: ledger[0].update({'Visual review status': 'APPROVED'}),
        'unmapped_manifest': lambda rows, ledger: ledger[0].update({'Image subject ID': 'IMG-unmapped'}),
        'invented_prompt_fact': lambda rows, ledger: ledger[0].update({'Main image prompt': ledger[0]['Main image prompt'].replace('Material: NOT SPECIFIED', 'Material: titanium')}),
    }
    rejected = []
    reasons = {}
    for name, mutation in mutations.items():
        rows, ledger = copy.deepcopy((inventory, manifest))
        mutation(rows, ledger)
        mutated_md = inventory_md.splitlines()
        first_row = next(i for i, line in enumerate(mutated_md) if line.startswith('| Merchant ID |')) + 2
        mutated_md[first_row:first_row + len(inventory)] = ['| ' + ' | '.join(row.values()) + ' |' for row in rows]
        mutated_prompts = prompts_md
        if name == 'invented_prompt_fact':
            ledger[0]['Prompt SHA256'] = hashlib.sha256(ledger[0]['Main image prompt'].encode()).hexdigest()
            mutated_prompts = prompts_md.replace(manifest[0]['Main image prompt'], ledger[0]['Main image prompt'])
        try:
            verify(rows, ledger, '\n'.join(mutated_md), mutated_prompts, tables, source_hash)
        except AssertionError as error:
            rejected.append(name)
            reasons[name] = str(error)
        else:
            raise AssertionError('Corruption accepted: ' + name)
    assert reasons['wrong_sku'] == reasons['invented_material'] == 'Invented or changed source fact'
    assert reasons['invented_prompt_fact'] == 'Prompt fact differs'

    exporter = ROOT / 'data/export_product_images.py'
    with tempfile.TemporaryDirectory(prefix='product-image-qa-') as directory:
        isolated = Path(directory).resolve()
        (isolated / 'data/synthetic').mkdir(parents=True)
        script = isolated / 'data/export_product_images.py'
        script.write_bytes(exporter.read_bytes())
        (isolated / 'data/synthetic/retail_seed.json').write_bytes(source)
        command = [sys.executable, str(script)]
        subprocess.run(command, capture_output=True, text=True, check=True)
        generated = isolated / 'data/exports'
        before = {path.name: path.read_bytes() for path in generated.iterdir()}
        subprocess.run(command, capture_output=True, text=True, check=True)
        assert before == {path.name: path.read_bytes() for path in generated.iterdir()}, 'Rerun changed exports'
        baseline_rows = list(csv.DictReader(io.StringIO(before['CHATGPT_PRODUCT_IMAGE_INVENTORY.csv'].decode())))
        baseline_map = {row['Variant ID']: (row['IMAGE_SUBJECT_ID'], row['Suggested image filename']) for row in baseline_rows}
        reordered = json.loads(source)
        for key in ('merchants', 'products', 'product_variants'):
            reordered['tables'][key].reverse()
        reordered['tables']['products'][0]['name'] += ' QA name change'
        reordered['tables']['product_variants'][0]['catalogue_price_cents'] += 1
        other = isolated / 'changed-order-name-price/data'
        (other / 'synthetic').mkdir(parents=True)
        (other / 'export_product_images.py').write_bytes(exporter.read_bytes())
        (other / 'synthetic/retail_seed.json').write_text(json.dumps(reordered), encoding='utf-8')
        subprocess.run([sys.executable, str(other / 'export_product_images.py')], capture_output=True, text=True, check=True)
        changed_rows = list(csv.DictReader(io.StringIO((other / 'exports/CHATGPT_PRODUCT_IMAGE_INVENTORY.csv').read_text(encoding='utf-8'))))
        changed_map = {row['Variant ID']: (row['IMAGE_SUBJECT_ID'], row['Suggested image filename']) for row in changed_rows}
        assert baseline_map == changed_map, 'Identity mapping changed with order/name/price'
        ledger_path = generated / 'PRODUCT_IMAGE_MANIFEST.csv'
        ledger_path.write_bytes(ledger_path.read_bytes() + b'REVIEW-PROGRESS-CANARY\n')
        progress = {path.name: path.read_bytes() for path in generated.iterdir()}
        blocked = subprocess.run(command, capture_output=True, text=True)
        assert blocked.returncode != 0 and 'FileExistsError' in blocked.stderr, 'Progress reset was not refused'
        assert progress == {path.name: path.read_bytes() for path in generated.iterdir()}, 'Progress was overwritten'
        assert (isolated / 'data/synthetic/retail_seed.json').read_bytes() == source, 'Source changed'
    print(json.dumps({'status': 'PASS', 'scope': 'independent static catalogue/export preparation only',
                      'counts': counts, 'source_sha256': source_hash, 'corruptions_rejected': rejected,
                      'rejection_reasons': reasons,
                      'isolated_exporter_reproducibility': 'PASS', 'progress_overwrite_refused': True,
                      'mapping_stable_after_order_name_price_change': True,
                      'assignment_text_preserved_at_pack_end': True,
                      'source_unchanged': True, 'application_tests': 'NOT TESTED'}, indent=2))


if __name__ == '__main__':
    main()
