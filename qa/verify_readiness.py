"""Independent static readiness checks. Not application security tests."""
from pathlib import Path
import hashlib
import importlib.util
import json
import re
import csv
import io
import collections

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('fixture_generator', ROOT / 'data/generate_synthetic.py')
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)
master = ROOT / 'PROJECT_MASTER.md'
attachment = Path('C:/Users/user/.codex/attachments/9260371d-0d9f-486a-9374-410ea3f1d9a2/Pasted text.txt')
digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
assert digest(master) == digest(attachment)
decisions = re.findall(r'\*\*(D\d{2} .*?)\*\* (.*)', master.read_text(encoding='utf-8'))
trace = (ROOT / 'docs/product/REQUIREMENTS_TRACEABILITY.md').read_text(encoding='utf-8')
assert len(decisions) == 24
assert all(f'{label} {body}' in trace for label, body in decisions)
broken_links = []
archived_relative_links = 0
for path in ROOT.rglob('*.md'):
    if '.git' in path.parts or 'external' in path.parts:
        continue
    for target in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
        if '://' in target or target.startswith(('#', 'mailto:')):
            continue
        target = target.split('#')[0]
        if 'evidence' in path.parts:
            archived_relative_links += 1
            continue
        if not (path.parent / target).exists():
            broken_links.append({'source':path.relative_to(ROOT).as_posix(),'target':target})
manifest = json.loads((ROOT / 'data/manifests/bitext.json').read_text(encoding='utf-8'))
raw = (ROOT / manifest['local_file']).read_bytes()
assert hashlib.sha256(raw).hexdigest() == manifest['sha256']
rows = list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
profile = json.loads((ROOT / 'data/manifests/bitext_profile.json').read_text(encoding='utf-8'))
assert len(rows) == profile['rows'] == 26872
assert dict(sorted(collections.Counter(r['category'] for r in rows).items())) == profile['categories']
assert dict(sorted(collections.Counter(r['intent'] for r in rows).items())) == profile['intents']
assert len(rows)-len({r['instruction'] for r in rows}) == profile['exact_duplicate_instructions']
normalized = [re.sub(r'\W+', ' ', r['instruction'].lower()).strip() for r in rows]
assert len(rows)-len(set(normalized)) == profile['normalized_duplicate_instructions']
for column in ('instruction','response'):
    lengths = sorted(len(row[column]) for row in rows)
    assert {k:profile['lengths'][column][k] for k in ('min','p50','p95','max')} == {
        'min': lengths[0], 'p50':lengths[len(lengths)//2],
        'p95':lengths[int(len(lengths)*.95)], 'max':lengths[-1],
    }
for number in range(1,7):
    gate = (ROOT / f'milestones/MILESTONE_{number}_GATE.md').read_text(encoding='utf-8')
    assert 'NOT AUTHORIZED' in gate and 'Owner acceptance: PENDING' in gate
probes = {}
for name in ('refund_wrong_payment','refund_excess_amount','policy_approval_wrong_actor_type'):
    fixture = generator.build()
    if name == 'refund_wrong_payment':
        fixture['tables']['refund_requests'][0]['payment_id'] = fixture['tables']['payments'][0]['id']
    elif name == 'refund_excess_amount':
        fixture['tables']['refund_requests'][0]['amount_cents'] = 999999
    else:
        fixture['tables']['policy_approvals'][0]['actor_id'] = fixture['tables']['products'][0]['id']
    try:
        generator.verify(fixture)
        probes[name] = 'INVALID FIXTURE ACCEPTED'
    except (AssertionError, KeyError, ValueError):
        probes[name] = 'REJECTED'
result = {
    'scope':'Independent static preparation checks; application NOT TESTED',
    'date':'2026-11-10',
    'master_sha256':digest(master),
    'master_matches_attachment':True,
    'verbatim_decisions_mapped':len(decisions),
    'bitext_hash_rows_class_counts_verified':True,
    'broken_markdown_links':broken_links,
    'archived_relative_links_not_local_contracts':archived_relative_links,
    'additional_fixture_integrity_probes':probes,
}
(ROOT / 'qa/static_checks.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result,indent=2))
