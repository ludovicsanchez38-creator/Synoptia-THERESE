"""D8 et R6. Les trois images du débat correspondent à l’inventaire."""

import hashlib
import json
from datetime import date
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]


def test_images_du_board_inventoriees() -> None:
    fichier = RACINE / "licenses" / "images-board.json"
    images = json.loads(fichier.read_text(encoding="utf-8"))["images"]
    assert sorted(image["fichier"] for image in images) == [
        "src/frontend/public/board/table-mobile.webp",
        "src/frontend/public/board/table.webp",
        "src/frontend/public/prototype/therese-character-atlas-v1.png",
    ]
    for image in images:
        assert date.fromisoformat(image["date"])
        assert all(image[champ].strip() for champ in ("origine", "outil", "consigne"))
        chemin = RACINE / image["fichier"]
        assert hashlib.sha256(chemin.read_bytes()).hexdigest() == image["sha256"]
