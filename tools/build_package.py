"""Build the main snapshot from tracked public inputs, never local drafts."""
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
NAME = 'nai5-prompt-director'
SCOPE = ('SKILL.md', 'LICENSE', 'README.md', 'docs', 'references', 'examples', 'tools', 'tests')
PUBLIC_FILES = frozenset({
    'LICENSE',
    'examples/fixtures/sample-artists.csv',
    'examples/fixtures/sample-artists.docx',
    'examples/fixtures/sample-artists.json',
    'examples/fixtures/sample-artists.txt',
    'examples/fixtures/sample-artists.xlsx',
})
PRIVATE_NAMES = frozenset({'current_tags.md', '.nai5-local', 'artists.normalized.json'})
TEXT_SUFFIXES = frozenset({'.md', '.py', '.txt', '.csv', '.json'})


def _is_public(rel, mode):
    path = Path(rel)
    if mode not in {'100644', '100755'}:
        return False
    if any(part.casefold() in PRIVATE_NAMES for part in path.parts):
        return False
    current = ROOT
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            return False
    return rel in PUBLIC_FILES or path.suffix in {'.md', '.py'}


def _tracked_entries():
    tracked = subprocess.check_output(['git', 'ls-files', '-s', '-z', '--', *SCOPE], cwd=ROOT)
    for record in tracked.decode('utf-8').split('\0'):
        if record:
            meta, rel = record.split('\t', 1)
            yield rel, meta.split(' ', 1)[0]


def main():
    paths = sorted(rel for rel, mode in _tracked_entries() if _is_public(rel, mode))
    if not {'SKILL.md', 'LICENSE', 'tools/check_tags.py'} <= set(paths):
        raise SystemExit('Build from a staged checkout.')
    DIST.mkdir(exist_ok=True)
    target = DIST / f'{NAME}-main.zip'
    with ZipFile(target, 'w') as package:
        for rel in paths:
            data = (ROOT / rel).read_bytes()
            if rel == 'LICENSE' or Path(rel).suffix in TEXT_SUFFIXES:
                data = data.replace(b'\r\n', b'\n')
            package.writestr(ZipInfo(f'{NAME}/{rel}'), data, compress_type=ZIP_DEFLATED)
    (DIST / 'sample-output.md').write_bytes((ROOT / 'examples/sample-output.md').read_bytes())
    print(f'{target.name}: {len(paths)} files')


if __name__ == '__main__':
    main()
