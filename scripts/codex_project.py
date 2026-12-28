"""Check or create this checkout's optional Codex defaults, without installing anything."""

import argparse
import json
import stat
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    raise SystemExit("Codex project preferences require Python 3.11 or newer.")

import tomllib

DEFAULTS = {"model": "gpt-6.3-astra", "model_reasoning_effort": "xhigh"}


def _exists(path: Path, *, directory: bool = False) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    # Reject junctions as well as symlinks, including on Python 3.11 on Windows.
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    attributes = getattr(info, "st_file_attributes", 0)
    if not expected(info.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Expected a local directory and a regular config file, not links.")
    return True


def configure(root: Path, *, apply: bool) -> str:
    folder = root / ".codex"
    path = folder / "config.toml"
    if not _exists(folder, directory=True):
        if not apply:
            return "missing"
        folder.mkdir(mode=0o700)
    created = False
    if not _exists(path):
        if not apply:
            return "missing"
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            for key, value in DEFAULTS.items():
                stream.write(f'{key} = "{value}"\n')
        created = True

    with path.open("rb") as stream:
        settings = tomllib.load(stream)
    if any(settings.get(key) != value for key, value in DEFAULTS.items()):
        return "different"
    return "created" if created else "matched"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--apply", action="store_true", help="Create a missing config; never replace one.")
    args = parser.parse_args()
    try:
        status = configure(Path(__file__).resolve().parents[1], apply=args.apply)
    except (OSError, ValueError):
        # Parser errors and existing settings can contain private values.
        print("Cannot safely access .codex/config.toml. Check its path, permissions and TOML.", file=sys.stderr)
        return 2
    print(json.dumps({"status": status, "expected": DEFAULTS}))
    return 0 if status in {"matched", "created"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
