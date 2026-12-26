"""Verify the stored demo against its published file manifest, with no network calls."""
import hashlib
import json
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "demo"


def main() -> None:
    manifest = json.loads((DEMO / "files.json").read_text(encoding="utf-8"))
    entries = manifest["sha256"]
    if not entries or "active.json" not in entries:
        raise SystemExit("The demo manifest must include the active snapshot pointer.")
    for name, expected in entries.items():
        path = (DEMO / name).resolve()
        if not path.is_relative_to(DEMO) or not path.is_file():
            raise SystemExit(f"Missing or invalid demo file: {name}")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise SystemExit(f"Checksum mismatch: {name}")
    print(f"Verified {len(entries):,} files for {manifest['observed']}.")


if __name__ == "__main__":
    main()
