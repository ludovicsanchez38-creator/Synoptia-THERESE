"""Contrôle local d’un IBAN de facturation, sans interrogation d’une banque."""

import json
import re
from pathlib import Path

# Registre SWIFT 103, septembre 2026, https://www.swift.com/swift-resource/9606/download
# Format du compte national après les deux lettres du pays et la clé à deux chiffres.
# Le formulaire utilise les mêmes motifs. Le filtre des fiches mémoire, lui, doit
# continuer de reconnaître des contenus plus larges, ponctuation comprise.
FORMATS: dict[str, str] = json.loads(
    (Path(__file__).resolve().parents[1] / "data" / "formats_iban.json").read_text(encoding="utf-8")
)


def normaliser_iban(saisie: str) -> str:
    """Seule la chaîne vide demande le retrait. Une erreur ne recopie jamais le compte."""
    if saisie == "":
        return ""
    if len(saisie) > 128 or re.search(r"[^a-zA-Z0-9 \t\r\n\u00a0\u202f]", saisie):
        raise ValueError("Recopie uniquement l’IBAN, avec ou sans espaces.")
    compact = "".join(saisie.split()).upper()
    motif = FORMATS.get(compact[:2])
    if not motif or not re.fullmatch(r"[0-9]{2}" + motif, compact[2:]):
        raise ValueError("Cet IBAN est incomplet ou son format est incorrect. Vérifie-le sur ton relevé.")
    # MOD 97-10. 00, 01 et 99 sont exclus, même si le reste vaut 1.
    chiffres = "".join(str(int(c, 36)) for c in compact[4:] + compact[:4])
    if not 2 <= int(compact[2:4]) <= 98 or int(chiffres) % 97 != 1:
        raise ValueError("La clé de contrôle de cet IBAN est incorrecte. Vérifie chaque caractère sur ton relevé.")
    return compact


def iban_sur_papier(valeur: str) -> str:
    compact = normaliser_iban(valeur)
    return " ".join(compact[i:i + 4] for i in range(0, len(compact), 4))
