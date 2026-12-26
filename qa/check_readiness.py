"""Static preparation audit; does not test an application or certify security."""
from pathlib import Path
import hashlib
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    failures = []
    master = ROOT / 'PROJECT_MASTER.md'
    digest = hashlib.sha256(master.read_bytes()).hexdigest()
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    source_equal = None
    if source:
        source_equal = source.read_bytes() == master.read_bytes()
        if not source_equal:
            failures.append('Master differs from supplied source')
    trace = (ROOT / 'docs/product/REQUIREMENTS_TRACEABILITY.md').read_text(encoding='utf-8')
    decisions = re.findall(r'\*\*(D\d{2} .*?)\*\* (.*)', master.read_text(encoding='utf-8'))
    for label, body in decisions:
        if f'{label} {body}' not in trace:
            failures.append(f'Decision not preserved: {label}')
    broken = []
    # Raw upstream snapshots retain upstream-relative links, not local navigation.
    documents = [p for p in ROOT.rglob('*.md') if not any(part in {'.git', 'external', 'books', 'evidence'} for part in p.relative_to(ROOT).parts)]
    for document in documents:
        for target in re.findall(r'\]\(([^)]+)\)', document.read_text(encoding='utf-8')):
            if target.startswith(('https:', 'http:', '#', 'mailto:', 'plugin:')):
                continue
            target = target.split('#')[0].strip('<>')
            if not (document.parent / target).exists():
                broken.append(f'{document.relative_to(ROOT)} -> {target}')
    failures.extend(broken)
    gates = list((ROOT / 'milestones').glob('MILESTONE_*_GATE.md'))
    if len(gates) != 6:
        failures.append('Expected six milestone gates')
    result = {
        'date': '2026-11-10', 'scope': 'static preparation artifacts only',
        'status': 'PASS' if not failures else 'REVISE',
        'master_sha256': digest, 'source_byte_equal': source_equal,
        'decisions_preserved': len(decisions), 'milestone_gates': len(gates),
        'markdown_files_scanned': len(documents), 'broken_local_markdown_links': broken,
        'failures': failures,
    }
    (ROOT / 'qa/preparation_audit.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2))
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
