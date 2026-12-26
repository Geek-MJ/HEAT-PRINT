"""Look through every file Git would include for real keys, private paths and files that must stay local. Read-only.

Key values are compared, never printed.

    python3 scripts/check_release.py
"""
from pathlib import Path
import re, subprocess, sys

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = re.compile(rb'sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY|' + re.escape(str(Path.home())).encode())
PRIVATE = re.compile(r'(^|/)\.env$|^data/|^models/|\.(joblib|pt|cbm|sqlite3?|log)$')


def main():
    env = ROOT / '.env'
    keys = [v.encode() for v in (x.split('=', 1)[1].strip().strip('"\'') for x in (env.read_text().splitlines() if env.exists() else []) if '=' in x and not x.startswith('#')) if len(v) >= 8]
    out = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], cwd=ROOT, capture_output=True, check=True).stdout.decode()
    files = [f for f in out.split('\0') if f and (ROOT / f).is_file()]
    found = []
    for f in files:
        data = (ROOT / f).read_bytes()
        if any(k in data for k in keys):
            found.append(f'{f}: holds a key from .env')
        if PATTERNS.search(data):
            found.append(f'{f}: key pattern or private path')
        if PRIVATE.search(f):
            found.append(f'{f}: must stay local')
    print(f'{len(files):,} files, {sum((ROOT / f).stat().st_size for f in files) / 1e6:.1f} MB, compared with {len(keys)} local keys')
    print('\n'.join(found) or 'Nothing private found')
    sys.exit(bool(found))


if __name__ == '__main__':
    main()
