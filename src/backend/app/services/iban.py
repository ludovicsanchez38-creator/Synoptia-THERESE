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


_ENTRE = r"[\s.\-_/|·*]{0,6}"
_COMPTE = re.compile(rf"(?<![A-Z0-9])(?=([A-Z]{{2}}){_ENTRE}(\d){_ENTRE}(\d)((?:{_ENTRE}[A-Z0-9]){{8,30}}))")


def _cle_juste(compact: str) -> bool:
    return int("".join(str(int(c, 36)) for c in compact[4:] + compact[:4])) % 97 == 1


def comptes_bancaires(texte: str) -> list[str]:
    """Les IBAN écrits dans un texte, rendus sans espaces.

    Un compte français se reconnaît à sa forme, même avec une clé fausse : c'est ce que la personne lirait qui compte. Ailleurs,
    la forme ne suffit pas (« commande no 2026001234567 » ressemble à un compte norvégien) : la clé doit être juste."""
    trouves: dict[str, None] = {}
    for m in _COMPTE.finditer(texte.upper()):
        motif = FORMATS.get(m[1])
        if motif and (suite := re.match(motif, re.sub(r"[^A-Z0-9]", "", m[4]))):
            compact = m[1] + m[2] + m[3] + suite[0]
            if m[1] == "FR" or _cle_juste(compact):
                trouves[compact] = None
    return list(trouves)


def iban_sur_papier(valeur: str) -> str:
    compact = normaliser_iban(valeur)
    return " ".join(compact[i:i + 4] for i in range(0, len(compact), 4))


IBAN_DU_PROFIL = (
    "Retire le numéro de compte. L’IBAN se saisit dans Paramètres, rubrique Profil. "
    "THÉRÈSE l’imprime sur les prochaines factures, jamais sur un devis. "
    "Ne le demande pas dans la conversation et ne le recopie ni dans le brouillon ni dans le mail."
)


def compte_dans_le_texte(texte: str) -> bool:
    """Refuser aussi un numéro inventé dont la clé est fausse, avant la carte."""
    from app.services.memory_card_security import _contient_iban

    if _contient_iban(texte):
        return True
    # Une mention comme « l’IBAN figure sur la facture » reste possible.
    texte = texte.upper()
    if re.search(r"\bIBAN\s*[:=]?\s*[A-Z]{2}[\s.-]*[0-9]{2}", texte):
        return True
    for debut in re.finditer(r"(?<![A-Z0-9])([A-Z]{2})[0-9]{2}", texte):
        motif = FORMATS.get(debut[1])
        if motif:
            suite = re.sub(r"[\s.-]", "", texte[debut.end():debut.end() + 128])
            if re.match(motif, suite):
                return True
    return False
