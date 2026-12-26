"""Independent file integrity and import-boundary checks; never generates or approves an image."""
from collections import Counter, defaultdict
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

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE_HASHES = {
    'ChatGPT Image Nov 10, 2026, 11_42_09 AM-1.png': 'd91d39d2adc1ce30e1191d69cea439f090df769c5adb528e2782b8baed2e9ed0',
    'ChatGPT Image Nov 10, 2026, 11_42_10 AM-2.png': '401bf370f6bb863f9c43d716e9bbf2f113c1d35a1098268972656bf19cbd33c0',
    'ChatGPT Image Nov 10, 2026, 11_42_12 AM-3.png': '46ce7c4eacbd66c04bb899a56d5b9beea86e6b5d76ce68a6d497c7cda7f57412',
    'ChatGPT Image Nov 10, 2026, 11_42_13 AM-4.png': '9ee9ffe87510de1e775435ac24e16aac39de065b3e415d15059d93bc2988184f',
    'ChatGPT Image Nov 10, 2026, 11_42_14 AM-5.png': '6fdb3a3dc3786adfd136f9ae7af623d25e3e374476214149b7e7ee9846a8031d',
    'ChatGPT Image Nov 10, 2026, 11_42_16 AM-6.png': '785eb53ffcceaaab4378e2345d785aa7851fe456732e37b5dfa41b4ced8abb60',
    'ChatGPT Image Nov 10, 2026, 11_42_18 AM-7.png': '7607dc6ec6174d9afac0abcf92ccf92548d5b5cbd4a5c7aaa64ac95aecfa3160',
    'ChatGPT Image Nov 10, 2026, 11_42_19 AM-8.png': 'cc639e64aa9260b1b36ba2f54503829dd3fb2ec518aaeb904c9f974724929e36',
    'ChatGPT Image Nov 10, 2026, 11_43_19 AM-1.png': 'd91d39d2adc1ce30e1191d69cea439f090df769c5adb528e2782b8baed2e9ed0',
    'ChatGPT Image Nov 10, 2026, 11_43_20 AM-2.png': '401bf370f6bb863f9c43d716e9bbf2f113c1d35a1098268972656bf19cbd33c0',
    'ChatGPT Image Nov 10, 2026, 11_43_22 AM-3.png': '46ce7c4eacbd66c04bb899a56d5b9beea86e6b5d76ce68a6d497c7cda7f57412',
    'ChatGPT Image Nov 10, 2026, 11_43_23 AM-4.png': '9ee9ffe87510de1e775435ac24e16aac39de065b3e415d15059d93bc2988184f',
}
PROTECTED_HASHES = {
    'PROJECT_MASTER.md': 'f9242dbedaf7b60d3c283549d446a604811eea6179e6bffb4656725785237910',
    'AGENTS.md': 'f8a93aead5fa2a74b9af28a9caf8bbd4c15b7d42a4fd9d635519b89725163c87',
    'docs/engineering/ARCHITECTURE.md': 'adfa2e9657d2c6462411d32a9d96b516fe8dfd62dcbf9e673d58a0f70a9005ab',
    'docs/product/OPEN_DECISIONS.md': 'ee7b61170a357614f57ff1117af3bd93fa9fae2255bdd1b8fb3581365146b18e',
    'data/synthetic/retail_seed.json': '6c69a67a738f35e045d34c8c25327fa767724ebe55b690d1ea0d8ba7582fff27',
    'data/generate_synthetic.py': '1f349031d699b39482ed7f7e447ffb08bdb7a904472c42bfdc3b51deb453c9da',
    'data/exports/APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md': 'cf0ec24898fa88759fd979edcf6733ce9d5726e54aae4538d8526b69189b1e3f',
    'data/exports/PRODUCT_VISUAL_ATTRIBUTE_PROPOSALS.md': '64435ef24ead16dfea1da3d1a719e6565000eaca14d725ff0ab134b00879af29',
}
MANIFEST_BEFORE_HASH = '15efe5fa62163292196a6e26df23a4ad5d5fc340171ce92924222f4bfca0dfac'


def verify_sources():
    folder = ROOT / 'ChatGPT Image'
    files = {path.name: path for path in folder.rglob('*') if path.is_file()}
    assert set(files) == set(SOURCE_HASHES), 'Supplied source file set changed'
    records = []
    for name, path in sorted(files.items()):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == SOURCE_HASHES[name], 'Original supplied bytes changed'
        with Image.open(path) as image:
            assert image.format == 'PNG' and image.size == (1254, 1254) and image.mode == 'RGB'
            image.verify()
        with Image.open(path) as image:
            image.load()
            records.append({'path': path.relative_to(ROOT).as_posix(), 'sha256': digest,
                            'pixel_sha256': hashlib.sha256(image.convert('RGBA').tobytes()).hexdigest(),
                            'format': image.format, 'dimensions': list(image.size), 'bytes': path.stat().st_size})
    assert len({row['sha256'] for row in records}) == 8
    assert len({row['pixel_sha256'] for row in records}) == 8
    assert sorted(Counter(row['sha256'] for row in records).values()) == [1, 1, 1, 1, 2, 2, 2, 2]
    for path, expected in PROTECTED_HASHES.items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == expected, 'Protected source changed: ' + path
    return records


def verify_import(index, rows, baseline_rows, decisions, source_records):
    by_path = {row['path']: row for row in source_records}
    by_digest = defaultdict(list)
    for row in source_records:
        by_digest[row['sha256']].append(row)
    assert len(index['files']) == len(by_path) == 12, 'Input evidence coverage differs'
    assert {row['source_path'] for row in index['files']} == set(by_path)
    for record in index['files']:
        source = by_path[record['source_path']]
        assert record['valid'] is True and record['format'] == 'PNG'
        assert (record['width'], record['height'], record['mode']) == (1254, 1254, 'RGB')
        assert record['sha256'] == source['sha256'] and record['bytes'] == source['bytes']
        assert record['decoded_rgba_sha256'] == source['pixel_sha256']
    counts = index['counts']
    for key, expected in {'files_found': 12, 'valid_images': 12, 'invalid_files': 0,
                          'unique_images': 8, 'duplicate_downloads': 4, 'expected_subjects': 8,
                          'confirmed_mappings': 0, 'proposed_mappings': 8,
                          'generally_compatible_candidates': 4, 'detail_review_candidates': 2,
                          'unresolved_subjects': 8,
                          'correction_candidates': 2, 'owner_approved_images': 0}.items():
        assert counts[key] == expected, 'False import count: ' + key
    assert decisions['assignments'] == {}, 'Unconfirmed mapping promoted to final'
    assert decisions['final_mapping_approved'] is False
    assert 'EXPECTED mapping' in decisions['owner_mapping_statement']
    assert 'final approval' in decisions['owner_mapping_statement']
    assert 'not confirmation that the actual image contents match' in decisions['owner_mapping_statement']
    source_names = [
        'ChatGPT Image Nov 10, 2026, 11_42_09 AM-1.png',
        'ChatGPT Image Nov 10, 2026, 11_42_10 AM-2.png',
        'ChatGPT Image Nov 10, 2026, 11_42_12 AM-3.png',
        'ChatGPT Image Nov 10, 2026, 11_42_13 AM-4.png',
        'ChatGPT Image Nov 10, 2026, 11_42_14 AM-5.png',
        'ChatGPT Image Nov 10, 2026, 11_42_16 AM-6.png',
        'ChatGPT Image Nov 10, 2026, 11_42_18 AM-7.png',
        'ChatGPT Image Nov 10, 2026, 11_42_19 AM-8.png',
    ]
    by_sku = {row['SKU']: row for row in baseline_rows}
    skus = [f'DEMO-{merchant}-{kind}' for merchant in range(2) for kind in range(4)]
    expected_assignments = {by_sku[sku]['Image subject ID']: SOURCE_HASHES[name]
                            for sku, name in zip(skus, source_names, strict=True)}
    assert decisions['expected_assignments'] == index['expected_assignments'] == expected_assignments
    assert index['pre_import_manifest_sha256'] == MANIFEST_BEFORE_HASH
    assert len(index['assets']) == 8 and {asset['sha256'] for asset in index['assets']} == set(by_digest)
    assert len({asset['original_copy'] for asset in index['assets']}) == 8
    observed_types = {
        SOURCE_HASHES['ChatGPT Image Nov 10, 2026, 11_42_09 AM-1.png']: 'laptop',
        SOURCE_HASHES['ChatGPT Image Nov 10, 2026, 11_42_10 AM-2.png']: 'headphones',
        SOURCE_HASHES['ChatGPT Image Nov 10, 2026, 11_42_12 AM-3.png']: 'shirt',
        SOURCE_HASHES['ChatGPT Image Nov 10, 2026, 11_42_13 AM-4.png']: 'blender',
        SOURCE_HASHES['ChatGPT Image Nov 10, 2026, 11_42_14 AM-5.png']: 'laptop',
        SOURCE_HASHES['ChatGPT Image Nov 10, 2026, 11_42_16 AM-6.png']: 'headphones',
        SOURCE_HASHES['ChatGPT Image Nov 10, 2026, 11_42_18 AM-7.png']: 'shirt',
        SOURCE_HASHES['ChatGPT Image Nov 10, 2026, 11_42_19 AM-8.png']: 'blender',
    }
    for asset in index['assets']:
        digest = asset['sha256']
        assert asset['product_type'] == observed_types[digest], 'Wrong observed product type'
        assert sorted(asset['source_paths']) == sorted(row['path'] for row in by_digest[digest])
        assert asset['decoded_rgba_sha256'] == by_digest[digest][0]['pixel_sha256']
        assert asset['mapped_subject_ids'] == [], 'Unconfirmed asset mapped to merchant'
        expected_subjects = [subject for subject, value in expected_assignments.items() if value == digest]
        assert asset['expected_subject_ids'] == expected_subjects
        assert set(asset['proposed_paths']) == set(expected_subjects)
        for subject, value in asset['proposed_paths'].items():
            target = ROOT / value
            source_row = next(row for row in baseline_rows if row['Image subject ID'] == subject)
            assert value == 'data/product_images/quarantine/proposed/' + source_row['Merchant ID'] + '/' + source_row['Intended filename']
            assert target.resolve().is_relative_to((ROOT / 'data/product_images/quarantine/proposed').resolve())
            assert hashlib.sha256(target.read_bytes()).hexdigest() == digest, 'Proposed file differs from expected source'
        assert asset['generation_source'] == 'ChatGPT Images'
        assert 'Owner' in asset['generation_source_basis'] and 'not independently verified' in asset['generation_source_basis']
        assert asset['generation_date'] == 'NOT SPECIFIED' and asset['generation_date_verified'] is False
        assert asset['owner_visual_review'] == asset['usage_rights_review'] == 'NOT_REVIEWED'
        if asset['product_type'] == 'shirt':
            assert asset['ai_review_status'] == 'CORRECTION_OR_OWNER_EXCEPTION_REQUIRED'
            assert 'button' in asset['observations']
        elif asset['product_type'] == 'laptop':
            assert asset['ai_review_status'] == 'HUMAN_DETAIL_REVIEW_REQUIRED'
        else:
            assert asset['ai_review_status'] == 'HUMAN_REVIEW_REQUIRED'
        original = ROOT / asset['original_copy']
        assert original.resolve().is_relative_to((ROOT / 'data/product_images/quarantine').resolve())
        assert hashlib.sha256(original.read_bytes()).hexdigest() == digest, 'Prepared original differs'
        assert (asset['format'], asset['width'], asset['height']) == ('PNG', 1254, 1254)
        assert asset['bytes'] == original.stat().st_size
        assert len(asset['derivatives']) == 2
        assert {entry['width'] for entry in asset['derivatives']} == {640, 1254}
        for derivative in asset['derivatives']:
            path = ROOT / derivative['path']
            assert path.resolve().is_relative_to((ROOT / 'data/product_images/quarantine/webp').resolve())
            assert path.stat().st_size == derivative['bytes']
            assert hashlib.sha256(path.read_bytes()).hexdigest() == derivative['sha256'], 'Derivative hash differs'
            assert derivative['format'] == 'WEBP' and derivative['quality'] == 85
            with Image.open(path) as image:
                image.load()
                assert image.format == 'WEBP' and image.size == (derivative['width'], derivative['height'])
            assert derivative['height'] == derivative['width'] <= 1254, 'Crop/aspect/upscale differs'

    before = {row['Image subject ID']: row for row in baseline_rows}
    assert len(rows) == 8 and {row['Image subject ID'] for row in rows} == set(before)
    mutable = {'Generation status', 'Notes', 'Provenance/source notes'}
    kinds = {'Juniper Laptop': 'laptop', 'Harbor Headphones': 'headphones',
             'Linen Shirt': 'shirt', 'Countertop Blender': 'blender'}
    for row in rows:
        original = before[row['Image subject ID']]
        assert all(row[key] == value for key, value in original.items() if key not in mutable), 'Original manifest field lost/changed'
        expected_digest = expected_assignments[row['Image subject ID']]
        expected_status = 'GENERATED_NEEDS_CORRECTION' if kinds[row['Product name']] == 'shirt' else 'GENERATED_PENDING_MAPPING_APPROVAL'
        assert row['Generation status'] == expected_status
        assert row['Mapping status'] == 'EXPECTED_BY_OWNER_NOT_FINAL_APPROVAL'
        assert row['Import status'] == 'PROPOSED_MAPPING_PENDING_OWNER'
        assert row['Expected source SHA256'] == row['Proposed original SHA256'] == expected_digest
        proposed = 'data/product_images/quarantine/proposed/' + row['Merchant ID'] + '/' + row['Intended filename']
        assert row['Proposed file location'] == proposed
        assert row['Proposed actual MIME/dimensions'] == 'image/png; 1254x1254'
        assert row['Proposed generation source'] == 'ChatGPT Images (owner assertion)'
        assert row['Visual review status'] == row['Usage-rights review'] == 'NOT_REVIEWED'
        for key in ('File location', 'Original SHA256', 'Generation date', 'Image source', 'Actual MIME/dimensions'):
            assert row[key] == 'NOT SPECIFIED', 'False per-subject generation evidence'
        candidates = {part.strip() for part in row['Candidate source hashes'].split(';')}
        expected_candidates = {digest for digest, kind in observed_types.items() if kind == kinds[row['Product name']]}
        assert candidates == expected_candidates, 'Wrong candidate type/coverage'
        assert row['Image sharing'] == 'SEPARATE'
    assert len({row['Intended filename'] for row in rows}) == 8
    assert Counter(row['Merchant name'] for row in rows) == {'Juniper General Demo': 4, 'Harbor Retail Demo': 4}
    assert len(index['duplicate_archives']) == 4
    expected_duplicate_names = {name for name in SOURCE_HASHES if '11_43_' in name}
    assert {Path(row['source_path']).name for row in index['duplicate_archives']} == expected_duplicate_names
    for duplicate in index['duplicate_archives']:
        source = ROOT / duplicate['source_path']
        target = ROOT / duplicate['archive_path']
        original = ROOT / duplicate['same_as_source']
        assert target.resolve().is_relative_to((ROOT / 'data/product_images/quarantine/duplicate_downloads').resolve())
        assert target.name == source.name
        assert hashlib.sha256(source.read_bytes()).hexdigest() == duplicate['sha256']
        assert target.read_bytes() == source.read_bytes() == original.read_bytes(), 'Duplicate archive is not byte-identical'


def verify_derivative_recipe(index):
    reproduced = 0
    for asset in index['assets']:
        with Image.open(ROOT / asset['original_copy']) as source:
            for derivative in asset['derivatives']:
                width = derivative['width']
                expected = source.convert('RGB')
                if expected.width != width:
                    expected = expected.resize((width, width), Image.Resampling.LANCZOS)
                buffer = io.BytesIO()
                expected.save(buffer, format='WEBP', quality=85, method=6)
                assert buffer.getvalue() == (ROOT / derivative['path']).read_bytes(), 'Derivative differs from declared resize/encoding recipe'
                reproduced += 1
    assert reproduced == 16


def verify_importer_roundtrip(baseline, live_manifest):
    with tempfile.TemporaryDirectory(prefix='generated-image-import-qa-') as temporary:
        isolated = Path(temporary).resolve()
        assert isolated.is_relative_to(Path(tempfile.gettempdir()).resolve())
        for relative in ('data/import_chatgpt_images.py', 'data/export_product_images.py',
                         'data/synthetic/retail_seed.json', 'data/exports/APPROVED_PRODUCT_VISUAL_ATTRIBUTES.md',
                         'data/manifests/chatgpt_image_import_decisions.json'):
            destination = isolated / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, destination)
        source_directory = isolated / 'ChatGPT Image'
        source_directory.mkdir()
        for name in SOURCE_HASHES:
            shutil.copyfile(ROOT / 'ChatGPT Image' / name, source_directory / name)
        manifest = isolated / 'data/exports/PRODUCT_IMAGE_MANIFEST.csv'
        manifest.write_bytes(baseline)
        command = [sys.executable, str(isolated / 'data/import_chatgpt_images.py')]
        subprocess.run(command, capture_output=True, text=True, check=True)
        assert manifest.read_bytes() == live_manifest, 'Isolated initial import differs from live manifest'
        imported = json.loads((isolated / 'data/manifests/chatgpt_image_import.json').read_text(encoding='utf-8'))
        assert imported['counts']['proposed_mappings'] == 8 and imported['counts']['confirmed_mappings'] == 0
        before = {path.relative_to(isolated).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in isolated.rglob('*') if path.is_file() and '__pycache__' not in path.parts}
        subprocess.run(command, capture_output=True, text=True, check=True)
        after = {path.relative_to(isolated).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in isolated.rglob('*') if path.is_file() and '__pycache__' not in path.parts}
        assert before == after, 'Identical rerun changed evidence/assets/progress'
        manifest.write_bytes(manifest.read_bytes() + b'\nQA-HUMAN-PROGRESS-CANARY\n')
        protected = {path.relative_to(isolated).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in isolated.rglob('*') if path.is_file() and '__pycache__' not in path.parts}
        failed = subprocess.run(command, capture_output=True, text=True)
        assert failed.returncode != 0 and 'Manifest contains later progress' in failed.stderr
        remaining = {path.relative_to(isolated).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in isolated.rglob('*') if path.is_file() and '__pycache__' not in path.parts}
        assert protected == remaining, 'Later manifest progress was overwritten'
        assert hashlib.sha256((isolated / 'data/synthetic/retail_seed.json').read_bytes()).hexdigest() == PROTECTED_HASHES['data/synthetic/retail_seed.json']


def verify_navigation_and_inventory():
    for relative in ('qa/CHATGPT_PRODUCT_IMAGE_IMPORT_QA.md', 'data/exports/CHATGPT_GENERATED_IMAGE_IMPORT_REPORT.md'):
        document = ROOT / relative
        for target in re.findall(r'\]\(([^)]+)\)', document.read_text(encoding='utf-8')):
            if target.startswith(('https:', 'http:', '#', 'mailto:')):
                continue
            assert (document.parent / target.split('#')[0].strip('<>')).exists(), 'Broken report navigation: ' + target
    inventory = json.loads((ROOT / 'docs/engineering/file_inventory.json').read_text(encoding='utf-8'))
    actual = {path.relative_to(ROOT).as_posix() for path in ROOT.rglob('*') if path.is_file()
              and not ({'.git', '__pycache__'} & set(path.relative_to(ROOT).parts))}
    listed = {entry['path'] for entry in inventory['files']}
    assert actual == listed and len(listed) == len(inventory['files']) == 166, 'Live inventory reconciliation differs'
    actual_directories = {path.relative_to(ROOT).as_posix() + '/' for path in ROOT.rglob('*') if path.is_dir()
                          and not ({'.git', '__pycache__'} & set(path.relative_to(ROOT).parts))}
    assert actual_directories == set(inventory['directories']) and len(actual_directories) == 32
    static = json.loads((ROOT / 'qa/preparation_audit.json').read_text(encoding='utf-8'))
    assert static['status'] == 'PASS' and static['source_byte_equal'] is True
    assert static['decisions_preserved'] == 24 and static['milestone_gates'] == 6
    assert static['broken_local_markdown_links'] == static['failures'] == []


def main():
    records = verify_sources()
    index_path = ROOT / 'data/manifests/chatgpt_image_import.json'
    index = json.loads(index_path.read_text(encoding='utf-8'))
    decisions_path = ROOT / 'data/manifests/chatgpt_image_import_decisions.json'
    decisions = json.loads(decisions_path.read_text(encoding='utf-8'))
    baseline = (ROOT / index['pre_import_manifest_path']).read_bytes()
    assert hashlib.sha256(baseline).hexdigest() == MANIFEST_BEFORE_HASH
    baseline_rows = list(csv.DictReader(io.StringIO(baseline.decode('utf-8'))))
    manifest = ROOT / 'data/exports/PRODUCT_IMAGE_MANIFEST.csv'
    rows = list(csv.DictReader(manifest.open(encoding='utf-8', newline='')))
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == index['applied_manifest_sha256']
    assert hashlib.sha256(decisions_path.read_bytes()).hexdigest() == index['decision_record_sha256']
    verify_import(index, rows, baseline_rows, decisions, records)
    verify_derivative_recipe(index)
    mutations = {
        'false_mapping': lambda meta, ledger: meta['assets'][0].update(mapped_subject_ids=[ledger[0]['Image subject ID']]),
        'false_owner_approval': lambda meta, ledger: meta['assets'][0].update(owner_visual_review='APPROVED'),
        'false_generation_date': lambda meta, ledger: meta['assets'][0].update(generation_date='2026-11-10', generation_date_verified=True),
        'invented_manifest_file': lambda meta, ledger: ledger[0].update({'File location': meta['assets'][0]['original_copy']}),
        'false_generated_subject': lambda meta, ledger: ledger[0].update({'Generation status': 'GENERATED'}),
        'wrong_derivative_hash': lambda meta, ledger: meta['assets'][0]['derivatives'][0].update(sha256='0' * 64),
        'wrong_derivative_dimensions': lambda meta, ledger: meta['assets'][0]['derivatives'][0].update(width=900),
        'lost_sku': lambda meta, ledger: ledger[0].update({'SKU': 'WRONG'}),
        'duplicate_download_count': lambda meta, ledger: meta['counts'].update(unique_images=12),
        'shirt_issue_suppressed': lambda meta, ledger: next(asset for asset in meta['assets'] if asset['product_type'] == 'shirt').update(ai_review_status='APPROVED'),
        'proposed_merchant_swap': lambda meta, ledger: ledger[0].update({'Proposed file location': ledger[-1]['Proposed file location']}),
        'expected_source_swap': lambda meta, ledger: ledger[0].update({'Expected source SHA256': ledger[-1]['Expected source SHA256']}),
        'duplicate_archive_missing': lambda meta, ledger: meta['duplicate_archives'].pop(),
    }
    rejected = []
    for name, mutation in mutations.items():
        corrupted_index, corrupted_rows = copy.deepcopy((index, rows))
        mutation(corrupted_index, corrupted_rows)
        try:
            verify_import(corrupted_index, corrupted_rows, baseline_rows, decisions, records)
        except AssertionError:
            rejected.append(name)
        else:
            raise AssertionError('Corrupt import accepted: ' + name)
    verify_importer_roundtrip(baseline, manifest.read_bytes())
    verify_navigation_and_inventory()
    print(json.dumps({'status': 'TECHNICAL PREPARATION PASS; FINAL MAPPING/ASSET ACCEPTANCE BLOCKED',
                      'valid_source_files': len(records), 'unique_byte_images': 8,
                      'unique_decoded_images': 8, 'duplicate_extra_downloads': 4,
                      'quarantined_originals_verified': 8, 'webp_derivatives_verified': 16,
                      'derivative_recipe_reproduced': 16, 'proposed_file_copies_verified': 8,
                      'duplicate_archive_copies_verified': 4,
                      'isolated_initial_import': 'PASS', 'identical_rerun_unchanged': True,
                      'human_progress_overwrite_refused': True,
                      'inventory_files_verified': 166, 'inventory_directories_verified': 32,
                      'import_report_local_links': 'PASS',
                      'confirmed_subject_mappings': 0, 'unresolved_subjects': 8,
                      'shirt_correction_candidates': 2, 'corruptions_rejected': rejected,
                      'owner_visual_approvals': 0, 'application_tests': 'NOT TESTED'}, indent=2))


if __name__ == '__main__':
    main()
