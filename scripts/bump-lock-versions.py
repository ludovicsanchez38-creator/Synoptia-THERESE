#!/usr/bin/env python3
"""Aligne les entrées locales de Cargo et d’uv sans résoudre les dépendances."""

import re
import sys
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOCKS = (
    ("src/frontend/src-tauri/Cargo.lock", "therese", None),
    ("uv.lock", "therese-backend", {"editable": "."}),
)


def align_lock(path: Path, name: str, source: dict | None, version: str) -> bytes:
    original = path.read_bytes()
    blocks = re.split(rb"(?m)(?=^\[\[package\]\][ \t]*\r?$)", original)
    positions = []
    for index, block in enumerate(blocks[1:], 1):
        package = tomllib.loads(block.decode())["package"][0]
        if package["name"] == name and package.get("source") == source:
            positions.append(index)
    if len(positions) != 1:
        raise ValueError(f"{path.name} doit contenir exactement une entrée locale {name}")

    index = positions[0]
    blocks[index], count = re.subn(
        rb'(?m)^(version[ \t]*=[ \t]*")[^"\r\n]+(")',
        rb"\g<1>" + version.encode("ascii") + rb"\g<2>",
        blocks[index],
    )
    if count != 1:
        raise ValueError(f"version introuvable ou ambiguë pour {name} dans {path.name}")
    return b"".join(blocks)


def main(version: str) -> None:
    updates = [
        (relative, align_lock(ROOT / relative, name, source, version))
        for relative, name, source in LOCKS
    ]
    for relative, content in updates:
        (ROOT / relative).write_bytes(content)
        print(f"  OK  {relative}")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (OSError, ValueError) as error:
        sys.exit(f"  ERREUR  {error}")
